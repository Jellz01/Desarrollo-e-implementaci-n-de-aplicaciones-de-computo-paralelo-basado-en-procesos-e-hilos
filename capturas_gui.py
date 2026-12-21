"""Genera automáticamente las capturas de la GUI para el informe (macOS).

Uso:  python capturas_gui.py
Requiere que la Terminal tenga permiso de «Grabación de pantalla»
(Ajustes del Sistema > Privacidad y seguridad). Las imágenes se guardan en
resultados/capturas/.

Secuencia: secuencial 100 000 días -> multiproceso 2 trabajadores ->
multiproceso cancelado -> pestañas de comparación y de procesos -> entrada inválida.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk

from distribucion.gui import AplicacionGUI
from distribucion.resultados import MODO_MULTIPROCESO, MODO_SECUENCIAL

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resultados", "capturas")
JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "caso_distribucion.json")


class Guion:
    def __init__(self):
        os.makedirs(CARPETA, exist_ok=True)
        self.raiz = tk.Tk()
        self.raiz.geometry("+60+60")
        # Ventana siempre al frente: la captura por región solo debe mostrar la GUI.
        self.raiz.attributes("-topmost", True)
        self.raiz.lift()
        self.raiz.focus_force()
        self.app = AplicacionGUI(self.raiz, JSON, silencioso=True)
        self.pasos = [
            lambda: self.ejecutar(MODO_SECUENCIAL, "100000"),
            lambda: self.capturar("01_secuencial_completado.png"),
            lambda: self.ejecutar(MODO_MULTIPROCESO, "100000"),
            lambda: self.capturar("02_multiproceso_completado.png"),
            lambda: self.ejecutar(MODO_MULTIPROCESO, "5000000", esperar=False),
            lambda: self.esperar_progreso(0.15),
            lambda: self.capturar("03_multiproceso_en_curso.png"),
            self.cancelar,
            lambda: self.capturar("04_multiproceso_cancelado.png"),
            lambda: self.pestana(1),
            lambda: self.capturar("05_comparacion_tiempos.png"),
            lambda: self.pestana(2),
            lambda: self.capturar("06_procesos_y_mensajes.png"),
            self.invalido,
            lambda: self.capturar("07_entrada_invalida.png"),
            self.raiz.destroy,
        ]
        self.raiz.after(800, self.siguiente)

    def siguiente(self):
        if self.pasos:
            paso = self.pasos.pop(0)
            esperar = paso()
            if esperar is None:
                self.raiz.after(600, self.siguiente)

    def esperar_fin(self):
        if self.app.ocupado:
            self.raiz.after(100, self.esperar_fin)
        else:
            self.raiz.after(600, self.siguiente)

    def ejecutar(self, modo, dias, esperar=True):
        self.app.cuaderno.select(0)
        self.app.vars["dias"].set(dias)
        self.app.vars["trabajadores"].set("2")
        self.app.ejecutar(modo)
        if esperar:
            self.esperar_fin()
            return True
        return None

    def esperar_progreso(self, fraccion):
        def revisar():
            if self.app.ejecutor.fraccion_progreso < fraccion:
                self.raiz.after(50, revisar)
            else:
                self.siguiente()
        revisar()
        return True

    def cancelar(self):
        self.app.cancelar()
        self.esperar_fin()
        return True

    def pestana(self, i):
        self.app.cuaderno.select(i)

    def invalido(self):
        self.app.cuaderno.select(0)
        self.app.vars["dias"].set("-5")
        self.app.ejecutar(MODO_SECUENCIAL)

    def capturar(self, nombre):
        self.raiz.lift()
        self.raiz.update()
        x, y = self.raiz.winfo_rootx(), self.raiz.winfo_rooty()
        w, h = self.raiz.winfo_width(), self.raiz.winfo_height()
        ruta = os.path.join(CARPETA, nombre)
        r = subprocess.run(["screencapture", "-x", "-o", f"-R{x},{y - 28},{w},{h + 28}", ruta])
        print(("OK  " if r.returncode == 0 else "ERR ") + ruta)


if __name__ == "__main__":
    if sys.platform != "darwin":
        sys.exit("Este guion usa 'screencapture' de macOS; en otro sistema capture manualmente.")
    Guion()
    tk.mainloop()
