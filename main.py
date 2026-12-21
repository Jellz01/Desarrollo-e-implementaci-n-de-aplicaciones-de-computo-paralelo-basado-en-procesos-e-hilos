"""Punto de entrada de la Práctica 04.

Uso:
    python main.py                                  # abre la GUI
    python main.py --json otro_caso.json            # GUI con otro archivo
    python main.py --experimentos resultados/experimentos.csv --cerrar
                                                    # GUI que corre las 18 mediciones
    python main.py --consola --modo multiproceso --trabajadores 2 --dias 23 --lote 10
                                                    # una ejecución sin GUI
"""
from __future__ import annotations

import argparse
import multiprocessing
import os
import sys

RUTA_JSON_PREDETERMINADA = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "caso_distribucion.json")


def _argumentos(argv=None):
    ap = argparse.ArgumentParser(description="Simulación de distribución urbana (Monte Carlo)")
    ap.add_argument("--json", default=RUTA_JSON_PREDETERMINADA, help="archivo del caso")
    ap.add_argument("--experimentos", metavar="CSV",
                    help="ejecutar en la GUI las 18 mediciones y guardarlas en CSV")
    ap.add_argument("--cerrar", action="store_true",
                    help="cerrar la GUI al terminar los experimentos")
    ap.add_argument("--consola", action="store_true", help="una ejecución sin GUI")
    ap.add_argument("--modo", choices=("secuencial", "multiproceso"), default="secuencial")
    for nombre in ("dias", "semilla", "trabajadores", "lote", "demora"):
        ap.add_argument(f"--{nombre}", type=int)
    ap.add_argument("--probabilidad", type=float)
    return ap.parse_args(argv)


def _consola(args) -> int:
    from distribucion.config import ErrorConfiguracion, cargar_configuracion
    from distribucion.multiproceso import CoordinadorMultiproceso
    from distribucion.resultados import COMPLETADA, formatear_resumen
    from distribucion.secuencial import EjecutorSecuencial
    try:
        cfg = cargar_configuracion(args.json)
        cambios = {k: v for k, v in {
            "dias": args.dias, "semilla": args.semilla, "trabajadores": args.trabajadores,
            "tamano_lote": args.lote, "demora_incidente": args.demora,
            "probabilidad_incidente": args.probabilidad}.items() if v is not None}
        parametros = cfg.parametros.con(**cambios)
    except ErrorConfiguracion as e:
        print(f"Error de configuración: {e}", file=sys.stderr)
        return 2
    clase = EjecutorSecuencial if args.modo == "secuencial" else CoordinadorMultiproceso
    ejecutor = clase(cfg.caso, parametros)
    try:
        res = ejecutor.ejecutar_hasta_terminar()
    except KeyboardInterrupt:
        print("Interrumpido: cancelando y cerrando trabajadores…", file=sys.stderr)
        ejecutor.cerrar_bloqueante()
        res = ejecutor.resultado
    for linea in getattr(ejecutor, "eventos", []):
        print("[proc]", linea)
    print(formatear_resumen(res, cfg.caso))
    return 0 if res.estado == COMPLETADA else 1


def main(argv=None) -> int:
    args = _argumentos(argv)
    if args.consola:
        return _consola(args)
    from distribucion.gui import lanzar_gui
    lanzar_gui(args.json, args.experimentos, args.cerrar)
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
