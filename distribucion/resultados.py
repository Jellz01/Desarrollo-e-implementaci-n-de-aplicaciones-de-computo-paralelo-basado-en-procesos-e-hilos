"""Resultados de una ejecución e indicadores empresariales (sección 5)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .config import CasoDistribucion, ParametrosEjecucion
from .simulacion import Acumulador

COMPLETADA = "completada"
CANCELADA = "cancelada"
FALLIDA = "fallida"
EN_CURSO = "en curso"

MODO_SECUENCIAL = "secuencial"
MODO_MULTIPROCESO = "multiproceso"

SIN_DATOS = "sin datos"


@dataclass(frozen=True)
class IndicadoresRuta:
    vehiculo_id: str
    porcentaje_puntuales: float
    entregas_tardias: int
    retraso_promedio: float


@dataclass(frozen=True)
class Indicadores:
    porcentaje_entregas_puntuales: float
    porcentaje_jornadas_puntuales: float
    retraso_promedio_por_entrega: float
    costo_promedio_diario: float
    por_ruta: List[IndicadoresRuta]
    meta: float

    @property
    def cumple_meta(self) -> bool:
        return self.porcentaje_jornadas_puntuales >= 100.0 * self.meta


def calcular_indicadores(acc: Acumulador, caso: CasoDistribucion) -> Optional[Indicadores]:
    """Devuelve ``None`` si no hay días completados (se muestra «sin datos»)."""
    if acc.dias == 0:
        return None
    entregas = caso.entregas_por_dia * acc.dias
    rutas = []
    for ruta in caso.rutas:
        r = acc.por_ruta.get(ruta.vehiculo_id)
        n = len(ruta.paradas) * acc.dias
        if r is None:
            continue
        rutas.append(IndicadoresRuta(ruta.vehiculo_id, 100.0 * r.puntuales / n, r.tardias,
                                     r.suma_retrasos / n))
    return Indicadores(
        porcentaje_entregas_puntuales=100.0 * acc.entregas_puntuales / entregas,
        porcentaje_jornadas_puntuales=100.0 * acc.dias_puntuales / acc.dias,
        retraso_promedio_por_entrega=acc.suma_retrasos / entregas,
        costo_promedio_diario=acc.suma_costos / acc.dias,
        por_ruta=rutas,
        meta=caso.meta_jornadas_puntuales,
    )


@dataclass
class ResultadoEjecucion:
    """Todo lo que la presentación necesita sobre una ejecución."""
    modo: str
    parametros: ParametrosEjecucion
    estado: str = EN_CURSO
    acumulador: Acumulador = field(default_factory=Acumulador)
    segundos: float = 0.0
    mensaje: str = ""
    pids: Dict[int, int] = field(default_factory=dict)        # id_trabajador -> PID
    codigos_salida: Dict[int, Optional[int]] = field(default_factory=dict)
    lotes_por_trabajador: Dict[int, int] = field(default_factory=dict)
    lotes_recibidos: int = 0
    lotes_totales: int = 0

    @property
    def dias_solicitados(self) -> int:
        return self.parametros.dias

    @property
    def dias_completados(self) -> int:
        return self.acumulador.dias

    @property
    def procesos(self) -> int:
        return self.parametros.trabajadores if self.modo == MODO_MULTIPROCESO else 0

    @property
    def es_valida_para_comparar(self) -> bool:
        """Solo ejecuciones completas sirven para la meta y el aceleramiento."""
        return self.estado == COMPLETADA and self.dias_completados == self.dias_solicitados

    def indicadores(self, caso: CasoDistribucion) -> Optional[Indicadores]:
        return calcular_indicadores(self.acumulador, caso)

    def clave_configuracion(self) -> tuple:
        p = self.parametros
        return (p.dias, p.semilla, p.tamano_lote, p.probabilidad_incidente, p.demora_incidente)


def formatear_resumen(res: ResultadoEjecucion, caso: CasoDistribucion) -> str:
    """Texto multilínea con los indicadores (lo usa la GUI y la línea de comandos)."""
    p = res.parametros
    lineas = [
        f"Modo: {res.modo}   Estado: {res.estado}",
        f"Escenarios solicitados: {res.dias_solicitados}   completados: {res.dias_completados}",
        f"Procesos trabajadores: {res.procesos if res.procesos else 'no aplica'}   "
        f"Lote: {p.tamano_lote}   Semilla: {p.semilla}",
        f"Prob. incidente: {p.probabilidad_incidente}   Demora: {p.demora_incidente} min",
        f"Tiempo: {res.segundos:.4f} s",
    ]
    if res.pids:
        lineas.append("PIDs: " + ", ".join(f"T{k}={v}" for k, v in sorted(res.pids.items())))
    if res.lotes_por_trabajador:
        lineas.append("Lotes por trabajador: " + ", ".join(
            f"T{k}={v}" for k, v in sorted(res.lotes_por_trabajador.items())))
    if res.mensaje:
        lineas.append(f"Mensaje: {res.mensaje}")
    ind = res.indicadores(caso)
    lineas.append("")
    if ind is None:
        lineas.append(f"Indicadores: {SIN_DATOS}")
        return "\n".join(lineas)
    lineas += [
        f"Entregas puntuales: {ind.porcentaje_entregas_puntuales:.3f} %",
        f"Jornadas completamente puntuales: {ind.porcentaje_jornadas_puntuales:.3f} %",
        f"Retraso promedio por entrega: {ind.retraso_promedio_por_entrega:.4f} min",
        f"Costo promedio diario: USD {ind.costo_promedio_diario:.4f}",
    ]
    for r in ind.por_ruta:
        lineas.append(f"  Ruta {r.vehiculo_id}: {r.porcentaje_puntuales:.3f} % puntuales, "
                      f"{r.entregas_tardias} entregas tardías, retraso medio {r.retraso_promedio:.4f} min")
    if res.es_valida_para_comparar:
        estado_meta = "ALCANZA" if ind.cumple_meta else "NO alcanza"
        lineas.append(f"Meta {100 * ind.meta:.0f} % de jornadas puntuales: {estado_meta} "
                      f"(estimación bajo los supuestos del modelo)")
    else:
        lineas.append("Meta: no se evalúa (ejecución no completada)")
    return "\n".join(lineas)
