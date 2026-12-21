"""Datos del entorno de ejecución para documentar los experimentos."""
from __future__ import annotations

import os
import platform
import subprocess
import sys


def _sysctl(clave: str) -> str:
    try:
        return subprocess.run(["sysctl", "-n", clave], capture_output=True, text=True,
                              timeout=5).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def _cpu_nombre() -> str:
    if sys.platform == "darwin":
        return _sysctl("machdep.cpu.brand_string") or platform.processor()
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for linea in f:
                    if linea.startswith("model name"):
                        return linea.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def _nucleos_fisicos() -> str:
    if sys.platform == "darwin":
        return _sysctl("hw.physicalcpu") or "desconocido"
    if sys.platform.startswith("linux"):
        try:
            pares = set()
            fisico = nucleo = None
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for linea in f:
                    if linea.startswith("physical id"):
                        fisico = linea.split(":")[1].strip()
                    elif linea.startswith("core id"):
                        nucleo = linea.split(":")[1].strip()
                        pares.add((fisico, nucleo))
            if pares:
                return str(len(pares))
        except OSError:
            pass
    return "desconocido"


def _ram_gb() -> str:
    try:
        if sys.platform == "darwin":
            return f"{int(_sysctl('hw.memsize')) / 2**30:.1f} GB"
        if hasattr(os, "sysconf"):
            return f"{os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**30:.1f} GB"
    except (ValueError, OSError):
        pass
    return "desconocida"


def describir_entorno(metodo_inicio: str = "spawn") -> dict:
    try:
        import tkinter
        tk_version = tkinter.Tcl().eval("info patchlevel")
    except Exception:  # noqa: BLE001
        tk_version = "no disponible"
    sistema = platform.platform()
    if sys.platform == "darwin":
        sistema = f"macOS {platform.mac_ver()[0]} ({platform.machine()})"
    afinidad = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    return {
        "sistema_operativo": sistema,
        "cpu": _cpu_nombre(),
        "nucleos_fisicos": _nucleos_fisicos(),
        "nucleos_logicos": os.cpu_count(),
        "nucleos_disponibles": afinidad,
        "ram": _ram_gb(),
        "python": platform.python_version(),
        "implementacion": platform.python_implementation(),
        "biblioteca_grafica": f"Tkinter (Tk {tk_version})",
        "metodo_inicio": metodo_inicio,
    }
