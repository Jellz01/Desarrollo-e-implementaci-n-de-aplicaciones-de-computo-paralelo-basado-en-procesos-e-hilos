"""Simulación Monte Carlo de una jornada y acumuladores de resultados.

Esta lógica es la misma para el modo secuencial y el multiproceso: no conoce
widgets, colas ni procesos. Un día es un escenario independiente cuyo
generador es ``random.Random(semilla_base + id_dia)``; por eso el resultado de
un día no depende del PID, del trabajador ni del lote que lo calcule.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional

from .config import CasoDistribucion, ParametrosEjecucion


@dataclass
class AcumuladoRuta:
    puntuales: int = 0
    tardias: int = 0
    suma_retrasos: int = 0
    incidentes: int = 0


@dataclass
class Acumulador:
    """Sumas enteras de un conjunto de jornadas; se combina con :meth:`fusionar`.

    Es lo que un trabajador devuelve por lote (un mensaje por lote, no por viaje).
    """
    dias: int = 0
    entregas_puntuales: int = 0
    entregas_tardias: int = 0
    dias_puntuales: int = 0
    suma_retrasos: int = 0
    suma_costos: float = 0
    incidentes: int = 0
    por_ruta: Dict[str, AcumuladoRuta] = field(default_factory=dict)

    def fusionar(self, otro: "Acumulador") -> None:
        self.dias += otro.dias
        self.entregas_puntuales += otro.entregas_puntuales
        self.entregas_tardias += otro.entregas_tardias
        self.dias_puntuales += otro.dias_puntuales
        self.suma_retrasos += otro.suma_retrasos
        self.suma_costos += otro.suma_costos
        self.incidentes += otro.incidentes
        for vid, r in otro.por_ruta.items():
            mio = self.por_ruta.setdefault(vid, AcumuladoRuta())
            mio.puntuales += r.puntuales
            mio.tardias += r.tardias
            mio.suma_retrasos += r.suma_retrasos
            mio.incidentes += r.incidentes

    # --- serialización simple (tipos básicos) para la cola de resultados ---
    def a_dict(self) -> dict:
        return {
            "dias": self.dias,
            "entregas_puntuales": self.entregas_puntuales,
            "entregas_tardias": self.entregas_tardias,
            "dias_puntuales": self.dias_puntuales,
            "suma_retrasos": self.suma_retrasos,
            "suma_costos": self.suma_costos,
            "incidentes": self.incidentes,
            "por_ruta": {k: [v.puntuales, v.tardias, v.suma_retrasos, v.incidentes]
                         for k, v in self.por_ruta.items()},
        }

    @staticmethod
    def desde_dict(d: dict) -> "Acumulador":
        a = Acumulador(**{k: v for k, v in d.items() if k != "por_ruta"})
        a.por_ruta = {k: AcumuladoRuta(*v) for k, v in d["por_ruta"].items()}
        return a


@dataclass
class EntregaDetalle:
    """Traza de una entrega (solo para validación manual y depuración)."""
    vehiculo_id: str
    cliente_id: str
    viaje: int
    incidente: bool
    descarga: int
    hora_fin: int
    retraso: int

    @property
    def puntual(self) -> bool:
        return self.retraso == 0


class SimuladorJornada:
    """Simula jornadas completas (ambos vehículos) para un caso y parámetros.

    ``fabrica_rng`` permite sustituir el generador en pruebas controladas; por
    defecto es ``random.Random`` sembrado con ``semilla + id_dia``.
    """

    def __init__(self, caso: CasoDistribucion, parametros: ParametrosEjecucion,
                 fabrica_rng: Optional[Callable[[int], random.Random]] = None):
        self.caso = caso
        self.parametros = parametros
        self._fabrica_rng = fabrica_rng or random.Random
        # Pre-cálculo de tuplas para que el bucle interno sea rápido.
        self._rutas = tuple(
            (r.vehiculo_id, tuple((p.cliente_id, p.viaje_min, p.viaje_max) for p in r.paradas))
            for r in caso.rutas
        )

    def semilla_dia(self, id_dia: int) -> int:
        return self.parametros.semilla + id_dia

    def acumular_dia(self, id_dia: int, acc: Acumulador) -> None:
        """Simula el día ``id_dia`` y suma sus resultados en ``acc``."""
        caso, par = self.caso, self.parametros
        rng = self._fabrica_rng(self.semilla_dia(id_dia))
        randint, rand = rng.randint, rng.random
        salida, limite = caso.hora_salida, caso.hora_limite
        dmin, dmax = caso.descarga_min, caso.descarga_max
        prob, demora = par.probabilidad_incidente, par.demora_incidente
        tardias_dia = 0
        retraso_dia = 0
        incidentes_dia = 0
        por_ruta = acc.por_ruta
        for vid, paradas in self._rutas:
            reloj = salida                      # cada vehículo arranca a la hora de salida
            punt_r = tard_r = ret_r = inc_r = 0
            for _cid, vmin, vmax in paradas:
                viaje = randint(vmin, vmax)     # 1) viaje
                incidente = rand() < prob       # 2) incidente (siempre se sortea)
                descarga = randint(dmin, dmax)  # 3) descarga
                reloj += viaje + (demora if incidente else 0) + descarga
                if incidente:
                    inc_r += 1
                if reloj <= limite:
                    punt_r += 1
                else:
                    tard_r += 1
                    ret_r += reloj - limite
            r = por_ruta.get(vid)
            if r is None:
                r = por_ruta[vid] = AcumuladoRuta()
            r.puntuales += punt_r
            r.tardias += tard_r
            r.suma_retrasos += ret_r
            r.incidentes += inc_r
            tardias_dia += tard_r
            retraso_dia += ret_r
            incidentes_dia += inc_r
        entregas = caso.entregas_por_dia
        acc.dias += 1
        acc.entregas_tardias += tardias_dia
        acc.entregas_puntuales += entregas - tardias_dia
        acc.suma_retrasos += retraso_dia
        acc.incidentes += incidentes_dia
        acc.suma_costos += caso.costo_fijo_diario + caso.penalizacion_tardia * tardias_dia
        if tardias_dia == 0:
            acc.dias_puntuales += 1

    def simular_rango(self, inicio: int, fin: int, acc: Optional[Acumulador] = None,
                      cancelado: Optional[Callable[[], bool]] = None) -> Acumulador:
        """Simula los días ``inicio..fin-1``. Si ``cancelado()`` es verdadero
        entre jornadas, se detiene y devuelve solo jornadas completas."""
        acc = acc if acc is not None else Acumulador()
        for id_dia in range(inicio, fin):
            if cancelado is not None and cancelado():
                break
            self.acumular_dia(id_dia, acc)
        return acc

    def detallar_dia(self, id_dia: int) -> List[EntregaDetalle]:
        """Misma lógica que :meth:`acumular_dia`, pero devuelve la traza completa."""
        caso, par = self.caso, self.parametros
        rng = self._fabrica_rng(self.semilla_dia(id_dia))
        detalle: List[EntregaDetalle] = []
        for vid, paradas in self._rutas:
            reloj = caso.hora_salida
            for cid, vmin, vmax in paradas:
                viaje = rng.randint(vmin, vmax)
                incidente = rng.random() < par.probabilidad_incidente
                descarga = rng.randint(caso.descarga_min, caso.descarga_max)
                reloj += viaje + (par.demora_incidente if incidente else 0) + descarga
                detalle.append(EntregaDetalle(vid, cid, viaje, incidente, descarga, reloj,
                                              max(0, reloj - caso.hora_limite)))
        return detalle


def lotes(dias: int, tamano_lote: int) -> Iterable[tuple]:
    """Genera ``(id_lote, inicio, fin)``; el último lote puede ser más corto."""
    for id_lote, inicio in enumerate(range(0, dias, tamano_lote)):
        yield id_lote, inicio, min(inicio + tamano_lote, dias)
