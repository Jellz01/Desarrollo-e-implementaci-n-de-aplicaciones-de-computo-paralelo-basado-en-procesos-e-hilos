"""Ejecución secuencial de referencia (sin procesos trabajadores).

Se procesa por bloques cortos para que la GUI, que llama a :meth:`avanzar`
desde su temporizador, siga respondiendo.
"""
from __future__ import annotations

import time

from .ejecutor import Ejecutor
from .resultados import CANCELADA, COMPLETADA, MODO_SECUENCIAL
from .simulacion import Acumulador, SimuladorJornada, lotes


class EjecutorSecuencial(Ejecutor):
    modo = MODO_SECUENCIAL

    def __init__(self, caso, parametros, presupuesto_tic: float = 0.03):
        super().__init__(caso, parametros)
        self.presupuesto_tic = presupuesto_tic   # segundos de cálculo por tic de la GUI
        self._simulador: SimuladorJornada | None = None
        self._lotes = None
        self._lote_actual = None
        self._cancelar = False

    def iniciar(self) -> None:
        self._t0 = time.perf_counter()
        self._simulador = SimuladorJornada(self.caso, self.parametros)
        # Se recorre por los mismos lotes que el modo multiproceso para que la
        # consolidación sea equivalente (acumulador por lote -> total).
        self._lotes = lotes(self.parametros.dias, self.parametros.tamano_lote)
        self.resultado.lotes_totales = -(-self.parametros.dias // self.parametros.tamano_lote)

    def avanzar(self) -> bool:
        if self.terminado:
            return True
        fin_tic = time.perf_counter() + self.presupuesto_tic
        sim = self._simulador
        while True:
            if self._cancelar:
                return self._finalizar(CANCELADA, "Cancelada por el usuario.")
            siguiente = next(self._lotes, None)
            if siguiente is None:
                return self._finalizar(COMPLETADA, "")
            _id, inicio, fin = siguiente
            acc_lote = sim.simular_rango(inicio, fin, Acumulador())
            self.resultado.acumulador.fusionar(acc_lote)
            self.resultado.lotes_recibidos += 1
            if time.perf_counter() >= fin_tic:
                return False

    def cancelar(self) -> None:
        self._cancelar = True

    def _finalizar(self, estado: str, mensaje: str) -> bool:
        self.resultado.segundos = time.perf_counter() - self._t0
        self.resultado.estado = estado
        self.resultado.mensaje = mensaje
        return True
