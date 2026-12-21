"""Configuración del caso: carga y validación de ``caso_distribucion.json``.

Las rutas, horarios, costos y rangos se leen siempre del archivo JSON; ninguna
de esas cifras se repite como constante en la lógica de simulación.
Los parámetros que la GUI puede modificar (días, semilla, trabajadores, lote,
probabilidad y demora de incidente) viven en :class:`ParametrosEjecucion`.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict, replace
from typing import Any, Dict, List, Tuple


class ErrorConfiguracion(Exception):
    """Error comprensible al cargar o validar la configuración."""


def _hora_a_minutos(texto: Any, campo: str) -> int:
    """Convierte 'HH:MM' en minutos desde medianoche."""
    if not isinstance(texto, str):
        raise ErrorConfiguracion(f"'{campo}' debe ser un texto con formato HH:MM.")
    partes = texto.strip().split(":")
    if len(partes) != 2 or not all(p.isdigit() for p in partes):
        raise ErrorConfiguracion(f"'{campo}' debe tener formato HH:MM (recibido: {texto!r}).")
    horas, minutos = int(partes[0]), int(partes[1])
    if not (0 <= horas <= 23 and 0 <= minutos <= 59):
        raise ErrorConfiguracion(f"'{campo}' no es una hora válida: {texto!r}.")
    return horas * 60 + minutos


def minutos_a_hora(minutos: int) -> str:
    """Convierte minutos desde medianoche en 'HH:MM' (puede superar 24 h)."""
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def _entero(datos: Dict[str, Any], campo: str, minimo: int | None = None) -> int:
    if campo not in datos:
        raise ErrorConfiguracion(f"Falta el campo obligatorio '{campo}'.")
    valor = datos[campo]
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErrorConfiguracion(f"'{campo}' debe ser un número entero (recibido: {valor!r}).")
    if minimo is not None and valor < minimo:
        raise ErrorConfiguracion(f"'{campo}' debe ser ≥ {minimo} (recibido: {valor}).")
    return valor


def _numero(datos: Dict[str, Any], campo: str, minimo: float | None = None,
            maximo: float | None = None) -> float:
    if campo not in datos:
        raise ErrorConfiguracion(f"Falta el campo obligatorio '{campo}'.")
    valor = datos[campo]
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErrorConfiguracion(f"'{campo}' debe ser numérico (recibido: {valor!r}).")
    if minimo is not None and valor < minimo:
        raise ErrorConfiguracion(f"'{campo}' debe ser ≥ {minimo} (recibido: {valor}).")
    if maximo is not None and valor > maximo:
        raise ErrorConfiguracion(f"'{campo}' debe ser ≤ {maximo} (recibido: {valor}).")
    return valor


@dataclass(frozen=True)
class Parada:
    """Un tramo de la ruta: viaje desde ``origen_id`` hasta ``cliente_id``."""
    cliente_id: str
    origen_id: str
    viaje_min: int
    viaje_max: int


@dataclass(frozen=True)
class Ruta:
    """Ruta fija de un vehículo: paradas en el orden del JSON."""
    vehiculo_id: str
    paradas: Tuple[Parada, ...]


@dataclass(frozen=True)
class CasoDistribucion:
    """Datos fijos del caso (no editables desde la GUI)."""
    descripcion: str
    hora_salida: int          # minutos desde medianoche
    hora_limite: int          # minutos desde medianoche (límite inclusivo)
    descarga_min: int
    descarga_max: int
    costo_vehiculo: float
    penalizacion_tardia: float
    meta_jornadas_puntuales: float
    rutas: Tuple[Ruta, ...]

    @property
    def entregas_por_dia(self) -> int:
        return sum(len(r.paradas) for r in self.rutas)

    @property
    def costo_fijo_diario(self) -> float:
        return self.costo_vehiculo * len(self.rutas)

    def a_dict(self) -> Dict[str, Any]:
        """Representación serializable (para enviar a los procesos)."""
        return asdict(self)

    @staticmethod
    def desde_dict(d: Dict[str, Any]) -> "CasoDistribucion":
        rutas = tuple(
            Ruta(r["vehiculo_id"], tuple(Parada(**p) for p in r["paradas"]))
            for r in d["rutas"]
        )
        return CasoDistribucion(**{**d, "rutas": rutas})


@dataclass(frozen=True)
class ParametrosEjecucion:
    """Parámetros ajustables desde la GUI (sección 6 del enunciado)."""
    dias: int
    semilla: int
    trabajadores: int
    tamano_lote: int
    probabilidad_incidente: float
    demora_incidente: int

    def validar(self) -> "ParametrosEjecucion":
        for nombre, minimo in (("dias", 1), ("semilla", 0), ("trabajadores", 1),
                               ("tamano_lote", 1), ("demora_incidente", 0)):
            valor = getattr(self, nombre)
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise ErrorConfiguracion(f"'{nombre}' debe ser un entero.")
            if valor < minimo:
                raise ErrorConfiguracion(f"'{nombre}' debe ser ≥ {minimo}.")
        p = self.probabilidad_incidente
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not (0.0 <= p <= 1.0):
            raise ErrorConfiguracion("'probabilidad_incidente' debe estar entre 0 y 1.")
        return self

    def con(self, **cambios: Any) -> "ParametrosEjecucion":
        return replace(self, **cambios).validar()

    def a_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ConfiguracionCompleta:
    caso: CasoDistribucion
    parametros: ParametrosEjecucion
    ruta_archivo: str = field(default="")


def _validar_rutas(datos: Dict[str, Any]) -> Tuple[Ruta, ...]:
    rutas_json = datos.get("rutas")
    if not isinstance(rutas_json, list) or not rutas_json:
        raise ErrorConfiguracion("'rutas' debe ser una lista no vacía.")
    rutas: List[Ruta] = []
    vehiculos = set()
    clientes = set()
    for i, r in enumerate(rutas_json):
        if not isinstance(r, dict):
            raise ErrorConfiguracion(f"La ruta #{i + 1} no es un objeto JSON.")
        vid = r.get("vehiculo_id")
        if not isinstance(vid, str) or not vid:
            raise ErrorConfiguracion(f"La ruta #{i + 1} no tiene 'vehiculo_id' válido.")
        if vid in vehiculos:
            raise ErrorConfiguracion(f"Vehículo repetido: {vid}.")
        vehiculos.add(vid)
        paradas_json = r.get("paradas")
        if not isinstance(paradas_json, list) or not paradas_json:
            raise ErrorConfiguracion(f"La ruta {vid} debe tener una lista no vacía de 'paradas'.")
        paradas: List[Parada] = []
        origen_esperado = None
        for j, p in enumerate(paradas_json):
            ctx = f"{vid}, parada #{j + 1}"
            if not isinstance(p, dict):
                raise ErrorConfiguracion(f"{ctx}: no es un objeto JSON.")
            cid, oid = p.get("cliente_id"), p.get("origen_id")
            if not isinstance(cid, str) or not cid or not isinstance(oid, str) or not oid:
                raise ErrorConfiguracion(f"{ctx}: 'cliente_id' y 'origen_id' deben ser textos.")
            if origen_esperado is not None and oid != origen_esperado:
                raise ErrorConfiguracion(
                    f"{ctx}: el origen {oid} no coincide con el cliente anterior {origen_esperado}.")
            if cid in clientes:
                raise ErrorConfiguracion(f"{ctx}: cliente repetido {cid}.")
            clientes.add(cid)
            vmin = _entero(p, "viaje_min_minutos", 0)
            vmax = _entero(p, "viaje_max_minutos", 0)
            if vmin > vmax:
                raise ErrorConfiguracion(f"{ctx}: viaje_min_minutos > viaje_max_minutos.")
            paradas.append(Parada(cid, oid, vmin, vmax))
            origen_esperado = cid
        rutas.append(Ruta(vid, tuple(paradas)))
    return tuple(rutas)


def cargar_configuracion(ruta_archivo: str) -> ConfiguracionCompleta:
    """Lee y valida el JSON. Lanza :class:`ErrorConfiguracion` con mensaje claro."""
    if not os.path.isfile(ruta_archivo):
        raise ErrorConfiguracion(f"No se encontró el archivo de configuración: {ruta_archivo}")
    try:
        with open(ruta_archivo, encoding="utf-8") as f:
            datos = json.load(f)
    except json.JSONDecodeError as e:
        raise ErrorConfiguracion(f"El archivo no es un JSON válido (línea {e.lineno}): {e.msg}") from e
    except OSError as e:
        raise ErrorConfiguracion(f"No se pudo leer el archivo: {e}") from e
    return configuracion_desde_dict(datos, ruta_archivo)


def configuracion_desde_dict(datos: Any, ruta_archivo: str = "") -> ConfiguracionCompleta:
    if not isinstance(datos, dict):
        raise ErrorConfiguracion("La raíz del JSON debe ser un objeto.")
    salida = _hora_a_minutos(datos.get("hora_salida"), "hora_salida")
    limite = _hora_a_minutos(datos.get("hora_limite"), "hora_limite")
    if limite < salida:
        raise ErrorConfiguracion("'hora_limite' debe ser posterior a 'hora_salida'.")
    dmin = _entero(datos, "descarga_min_minutos", 0)
    dmax = _entero(datos, "descarga_max_minutos", 0)
    if dmin > dmax:
        raise ErrorConfiguracion("descarga_min_minutos > descarga_max_minutos.")
    caso = CasoDistribucion(
        descripcion=str(datos.get("descripcion", "")),
        hora_salida=salida,
        hora_limite=limite,
        descarga_min=dmin,
        descarga_max=dmax,
        costo_vehiculo=_numero(datos, "costo_vehiculo_usd", 0),
        penalizacion_tardia=_numero(datos, "penalizacion_entrega_tardia_usd", 0),
        meta_jornadas_puntuales=_numero(datos, "meta_jornadas_puntuales", 0, 1),
        rutas=_validar_rutas(datos),
    )
    parametros = ParametrosEjecucion(
        dias=_entero(datos, "dias", 1),
        semilla=_entero(datos, "semilla_base", 0),
        trabajadores=_entero(datos, "trabajadores", 1),
        tamano_lote=_entero(datos, "tamano_lote", 1),
        probabilidad_incidente=_numero(datos, "probabilidad_incidente", 0, 1),
        demora_incidente=_entero(datos, "demora_incidente_minutos", 0),
    ).validar()
    return ConfiguracionCompleta(caso, parametros, ruta_archivo)
