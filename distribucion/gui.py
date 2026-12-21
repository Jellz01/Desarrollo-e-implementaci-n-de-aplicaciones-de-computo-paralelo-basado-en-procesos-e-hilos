"""Interfaz gráfica (Tkinter). Solo presentación y control.

La GUI vive en el proceso principal y es la única que toca widgets. No ejecuta
cálculo propio: delega en un :class:`~distribucion.ejecutor.Ejecutor` y lo hace
avanzar desde ``after()`` (temporizador de Tk), de modo que el bucle gráfico
nunca se bloquea ni durante la ejecución secuencial ni mientras se consultan
las colas del modo multiproceso.
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable, List, Optional

from .config import (ConfiguracionCompleta, ErrorConfiguracion, ParametrosEjecucion,
                     cargar_configuracion)
from .ejecutor import Ejecutor
from .entorno import describir_entorno
from .experimentos import (CorridaPlanificada, RegistroCSV, fila_csv, guardar_entorno,
                           plan_experimentos)
from .multiproceso import METODO_INICIO, CoordinadorMultiproceso
from .resultados import (COMPLETADA, MODO_MULTIPROCESO, MODO_SECUENCIAL, SIN_DATOS,
                         ResultadoEjecucion, formatear_resumen)
from .secuencial import EjecutorSecuencial

INTERVALO_TIC_MS = 1           # pausa entre tics: cede el control al bucle de Tk
PRESUPUESTO_TIC_SECUENCIAL_S = 0.05   # cálculo secuencial máximo por tic
INTERVALO_REFRESCO_S = 0.1     # actualización de progreso como máximo cada 100 ms
CAMPOS = (
    ("dias", "Días (N)", int),
    ("semilla", "Semilla", int),
    ("trabajadores", "Trabajadores", int),
    ("tamano_lote", "Tamaño de lote", int),
    ("probabilidad_incidente", "Prob. incidente (0–1)", float),
    ("demora_incidente", "Demora incidente (min)", int),
)


class AplicacionGUI:
    def __init__(self, raiz: tk.Tk, ruta_json: str, silencioso: bool = False):
        self.raiz = raiz
        self.silencioso = silencioso            # True en pruebas: sin cuadros modales
        self.configuracion: Optional[ConfiguracionCompleta] = None
        self.ejecutor: Optional[Ejecutor] = None
        self.historial: List[ResultadoEjecucion] = []
        self.ultimo_error = ""
        self._tic_id = None
        self._ultimo_refresco = 0.0
        self._cerrando = False
        self._al_terminar: Optional[Callable[[ResultadoEjecucion], None]] = None
        # experimentos automáticos
        self._plan: List[CorridaPlanificada] = []
        self._corrida_actual: Optional[CorridaPlanificada] = None
        self._registro: Optional[RegistroCSV] = None
        self._cerrar_al_finalizar_plan = False
        self._num_corrida = 0
        self._total_plan = 0
        self._base_experimentos: Optional[ParametrosEjecucion] = None

        raiz.title("Práctica 04 · Simulación de distribución urbana (multiprocessing)")
        raiz.protocol("WM_DELETE_WINDOW", self.al_cerrar)
        self._construir()
        self.cargar_json(ruta_json)

    # ================================================================ widgets
    def _construir(self) -> None:
        r = self.raiz
        r.columnconfigure(0, weight=1)
        r.rowconfigure(3, weight=1)

        marco_arch = ttk.Frame(r, padding=(8, 8, 8, 0))
        marco_arch.grid(row=0, column=0, sticky="ew")
        marco_arch.columnconfigure(1, weight=1)
        ttk.Label(marco_arch, text="Caso JSON:").grid(row=0, column=0, sticky="w")
        self.var_json = tk.StringVar(value="(sin cargar)")
        ttk.Label(marco_arch, textvariable=self.var_json).grid(row=0, column=1, sticky="w", padx=4)
        self.btn_json = ttk.Button(marco_arch, text="Cargar JSON…", command=self._elegir_json)
        self.btn_json.grid(row=0, column=2)

        marco_par = ttk.LabelFrame(r, text="Parámetros", padding=8)
        marco_par.grid(row=1, column=0, sticky="ew", padx=8, pady=6)
        self.vars = {}
        self.entradas = {}
        for i, (clave, etiqueta, _tipo) in enumerate(CAMPOS):
            fila, col = divmod(i, 3)
            ttk.Label(marco_par, text=etiqueta).grid(row=fila, column=col * 2, sticky="e", padx=(8, 2), pady=2)
            var = tk.StringVar()
            ent = ttk.Entry(marco_par, textvariable=var, width=12)
            ent.grid(row=fila, column=col * 2 + 1, sticky="w", pady=2)
            self.vars[clave], self.entradas[clave] = var, ent

        marco_ctl = ttk.Frame(r, padding=(8, 0))
        marco_ctl.grid(row=2, column=0, sticky="ew")
        self.btn_sec = ttk.Button(marco_ctl, text="Ejecutar secuencial",
                                  command=lambda: self.ejecutar(MODO_SECUENCIAL))
        self.btn_mp = ttk.Button(marco_ctl, text="Ejecutar multiproceso",
                                 command=lambda: self.ejecutar(MODO_MULTIPROCESO))
        self.btn_cancelar = ttk.Button(marco_ctl, text="Cancelar", command=self.cancelar,
                                       state="disabled")
        self.btn_exp = ttk.Button(marco_ctl, text="Experimentos (18 corridas)…",
                                  command=self._preguntar_experimentos)
        for c, b in enumerate((self.btn_sec, self.btn_mp, self.btn_cancelar, self.btn_exp)):
            b.grid(row=0, column=c, padx=(0, 6))

        self.var_estado = tk.StringVar(value="Estado: inactivo")
        ttk.Label(marco_ctl, textvariable=self.var_estado).grid(row=1, column=0, columnspan=4,
                                                                sticky="w", pady=(6, 0))
        self.barra = ttk.Progressbar(marco_ctl, length=560, mode="determinate", maximum=1000)
        self.barra.grid(row=2, column=0, columnspan=4, sticky="ew", pady=4)
        self.var_progreso = tk.StringVar(value="0 / 0 días (0.0 %)")
        ttk.Label(marco_ctl, textvariable=self.var_progreso).grid(row=3, column=0, columnspan=4, sticky="w")

        cuaderno = ttk.Notebook(r)
        cuaderno.grid(row=3, column=0, sticky="nsew", padx=8, pady=8)
        self.txt_resultado = tk.Text(cuaderno, height=18, width=96, font=("Menlo", 11))
        cuaderno.add(self.txt_resultado, text="Resultado actual")

        marco_cmp = ttk.Frame(cuaderno)
        columnas = ("n", "modo", "trab", "dias", "comp", "estado", "seg", "rend", "S", "E",
                    "jornadas", "costo")
        self.tabla = ttk.Treeview(marco_cmp, columns=columnas, show="headings", height=12)
        titulos = ("#", "Modo", "Trab.", "Días", "Complet.", "Estado", "Tiempo (s)",
                   "Días/s", "S", "E", "% jorn. punt.", "Costo prom.")
        anchos = (30, 100, 45, 70, 70, 85, 80, 80, 55, 55, 90, 85)
        for c, t, w in zip(columnas, titulos, anchos):
            self.tabla.heading(c, text=t)
            self.tabla.column(c, width=w, anchor="center")
        self.tabla.pack(fill="both", expand=True)
        ttk.Label(marco_cmp, text="S = Ts/Tp y E = S/p usan el promedio de las ejecuciones "
                  "secuenciales completas con la misma configuración (N, semilla, lote, "
                  "probabilidad, demora). Las canceladas o fallidas no se usan.",
                  wraplength=820).pack(anchor="w", pady=4)
        cuaderno.add(marco_cmp, text="Comparación de tiempos")

        self.txt_log = tk.Text(cuaderno, height=18, width=96, font=("Menlo", 11))
        cuaderno.add(self.txt_log, text="Procesos y mensajes")
        self.cuaderno = cuaderno

    # ================================================================ JSON
    def _elegir_json(self) -> None:
        ruta = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if ruta:
            self.cargar_json(ruta)

    def cargar_json(self, ruta: str) -> bool:
        try:
            self.configuracion = cargar_configuracion(ruta)
        except ErrorConfiguracion as e:
            self.configuracion = None
            self.var_json.set(f"(error) {ruta}")
            self._mostrar_error("Configuración inválida", str(e))
            self._actualizar_botones()
            return False
        caso, p = self.configuracion.caso, self.configuracion.parametros
        self.var_json.set(f"{os.path.basename(ruta)} — {caso.descripcion} "
                          f"({len(caso.rutas)} vehículos, {caso.entregas_por_dia} entregas/día)")
        for clave, _e, _t in CAMPOS:
            self.vars[clave].set(str(getattr(p, clave)))
        self._log(f"JSON cargado: {ruta}")
        self._actualizar_botones()
        return True

    # ================================================================ entradas
    def leer_parametros(self, modo: str) -> ParametrosEjecucion:
        valores = {}
        for clave, etiqueta, tipo in CAMPOS:
            texto = self.vars[clave].get().strip().replace(",", ".")
            if clave == "trabajadores" and modo == MODO_SECUENCIAL:
                valores[clave] = 1                     # no aplica en secuencial
                continue
            try:
                if tipo is int:
                    if not texto.lstrip("-").isdigit():
                        raise ValueError
                    valores[clave] = int(texto)
                else:
                    valores[clave] = float(texto)
            except ValueError:
                raise ErrorConfiguracion(f"«{etiqueta}» debe ser un número "
                                         f"{'entero' if tipo is int else 'real'} (recibido: {texto!r}).")
        return ParametrosEjecucion(**valores).validar()

    # ================================================================ ejecución
    @property
    def ocupado(self) -> bool:
        return self.ejecutor is not None and not self.ejecutor.terminado

    def ejecutar(self, modo: str, parametros: Optional[ParametrosEjecucion] = None) -> bool:
        if self.ocupado or self._cerrando:
            return False                                # sin ejecuciones superpuestas
        if self.configuracion is None:
            self._mostrar_error("Sin configuración", "Cargue un archivo JSON válido antes de ejecutar.")
            return False
        try:
            parametros = parametros or self.leer_parametros(modo)
        except ErrorConfiguracion as e:
            self._mostrar_error("Entrada inválida", str(e))
            return False
        caso = self.configuracion.caso
        if modo == MODO_SECUENCIAL:
            self.ejecutor = EjecutorSecuencial(caso, parametros, PRESUPUESTO_TIC_SECUENCIAL_S)
        else:
            self.ejecutor = CoordinadorMultiproceso(caso, parametros)
        self._actualizar_botones()
        self.txt_resultado.delete("1.0", "end")
        trab = parametros.trabajadores if modo == MODO_MULTIPROCESO else "no aplica"
        self._log(f"--- Ejecución {modo}: N={parametros.dias}, trabajadores={trab}, "
                  f"lote={parametros.tamano_lote}, semilla={parametros.semilla}")
        try:
            self.ejecutor.iniciar()                     # aquí arranca perf_counter
        except Exception as e:  # noqa: BLE001
            self.ejecutor.resultado.estado = "fallida"
            self.ejecutor.resultado.mensaje = f"No se pudo iniciar: {e}"
            self._finalizar_ejecucion()
            return False
        self._ultimo_refresco = 0.0
        self._refrescar_progreso(forzar=True)
        self._tic_id = self.raiz.after(INTERVALO_TIC_MS, self._tic)
        return True

    def _tic(self) -> None:
        self._tic_id = None
        ej = self.ejecutor
        if ej is None:
            return
        try:
            terminado = ej.avanzar()
        except Exception as e:  # noqa: BLE001 - nunca dejar la GUI colgada
            self._log(f"Error inesperado: {e!r}")
            ej.cerrar_bloqueante()
            ej.resultado.estado = "fallida"
            ej.resultado.mensaje = f"Error inesperado en el coordinador: {e}"
            terminado = True
        self._volcar_eventos()
        if terminado:
            self._finalizar_ejecucion()
        else:
            self._refrescar_progreso()
            self._tic_id = self.raiz.after(INTERVALO_TIC_MS, self._tic)

    def cancelar(self) -> None:
        if self.ocupado:
            self._log("Cancelación solicitada: se detiene el despacho y se activa el evento.")
            self.var_estado.set("Estado: cancelando…")
            self.ejecutor.cancelar()
            self._plan = []                             # también detiene los experimentos

    def _finalizar_ejecucion(self) -> None:
        ej = self.ejecutor
        res = ej.resultado
        self._volcar_eventos()
        self._refrescar_progreso(forzar=True)
        self.historial.append(res)
        caso = self.configuracion.caso
        self.txt_resultado.delete("1.0", "end")
        self.txt_resultado.insert("end", formatear_resumen(res, caso))
        self._agregar_a_tabla(res)
        self._log(f"Fin: {res.estado} ({res.dias_completados}/{res.dias_solicitados} días, "
                  f"{res.segundos:.4f} s). {res.mensaje}")
        if res.estado == "fallida" and not self._plan:
            self._mostrar_error("La ejecución falló", res.mensaje or "Fallo de un trabajador.")
        self._actualizar_botones()
        if self._al_terminar:
            self._al_terminar(res)

    # ================================================================ refresco
    def _refrescar_progreso(self, forzar: bool = False) -> None:
        ahora = time.perf_counter()
        if not forzar and ahora - self._ultimo_refresco < INTERVALO_REFRESCO_S:
            return
        self._ultimo_refresco = ahora
        ej = self.ejecutor
        if ej is None:
            return
        n, hechos = ej.parametros.dias, ej.dias_completados
        self.barra["value"] = 1000 * hechos / n
        self.var_progreso.set(f"{hechos} / {n} días ({100 * hechos / n:.1f} %)")
        res = ej.resultado
        if ej.modo == MODO_MULTIPROCESO:
            vivos = ej.procesos_vivos() if hasattr(ej, "procesos_vivos") else "?"
            trab = f"trabajadores: {ej.parametros.trabajadores} (vivos: {vivos})"
        else:
            trab = "trabajadores: no aplica"
        extra = f" — {self._corrida_actual.descripcion()} [{self._num_corrida}/{self._total_plan}]" \
            if self._corrida_actual else ""
        self.var_estado.set(f"Estado: {res.estado}   Modo: {ej.modo}   {trab}{extra}")

    def _agregar_a_tabla(self, res: ResultadoEjecucion) -> None:
        caso = self.configuracion.caso
        ind = res.indicadores(caso)
        rend = f"{res.dias_completados / res.segundos:,.0f}" if res.segundos > 0 and res.dias_completados else "—"
        s_txt = e_txt = "—"
        if res.modo == MODO_MULTIPROCESO and res.es_valida_para_comparar:
            ts = [h.segundos for h in self.historial if h.modo == MODO_SECUENCIAL
                  and h.es_valida_para_comparar and h.clave_configuracion() == res.clave_configuracion()]
            if ts:
                s = (sum(ts) / len(ts)) / res.segundos
                s_txt, e_txt = f"{s:.2f}", f"{s / res.parametros.trabajadores:.2f}"
        self.tabla.insert("", "end", values=(
            len(self.historial), res.modo, res.procesos or "n/a", res.dias_solicitados,
            res.dias_completados, res.estado, f"{res.segundos:.4f}", rend, s_txt, e_txt,
            f"{ind.porcentaje_jornadas_puntuales:.2f}" if ind else SIN_DATOS,
            f"{ind.costo_promedio_diario:.2f}" if ind else SIN_DATOS))

    def _volcar_eventos(self) -> None:
        ej = self.ejecutor
        eventos = getattr(ej, "eventos", None)
        if eventos:
            for e in eventos:
                self._log(e)
            eventos.clear()

    def _log(self, texto: str) -> None:
        self.txt_log.insert("end", time.strftime("%H:%M:%S ") + texto + "\n")
        self.txt_log.see("end")

    def _actualizar_botones(self) -> None:
        ocupado = self.ocupado
        listo = self.configuracion is not None and not ocupado and not self._cerrando
        for b in (self.btn_sec, self.btn_mp, self.btn_exp):
            b.configure(state="normal" if listo else "disabled")
        self.btn_json.configure(state="disabled" if ocupado else "normal")
        self.btn_cancelar.configure(state="normal" if ocupado else "disabled")
        for ent in self.entradas.values():                # bloquear parámetros
            ent.configure(state="disabled" if ocupado or self._plan else "normal")

    def _mostrar_error(self, titulo: str, mensaje: str) -> None:
        self.ultimo_error = f"{titulo}: {mensaje}"
        self.var_estado.set(f"Estado: ERROR — {mensaje}")
        self._log(f"ERROR — {titulo}: {mensaje}")
        if not self.silencioso:
            messagebox.showerror(titulo, mensaje, parent=self.raiz)

    # ================================================================ experimentos
    def _preguntar_experimentos(self) -> None:
        ruta = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="experimentos.csv",
                                            initialdir=os.path.abspath("resultados"))
        if ruta:
            self.iniciar_experimentos(ruta)

    def iniciar_experimentos(self, ruta_csv: str, cerrar_al_finalizar: bool = False,
                             tamanos=None, repeticiones=None) -> None:
        """Corre las 18 mediciones una por vez, con la misma GUI y temporizador."""
        if self.ocupado or self.configuracion is None:
            return
        caso, base = self.configuracion.caso, self.configuracion.parametros
        kwargs = {}
        if tamanos:
            kwargs["tamanos"] = tamanos
        if repeticiones:
            kwargs["repeticiones"] = repeticiones
        self._plan = plan_experimentos(**kwargs)
        self._total_plan, self._num_corrida = len(self._plan), 0
        self._registro = RegistroCSV(ruta_csv, [r.vehiculo_id for r in caso.rutas])
        self._base_experimentos = base                   # JSON original: lote 100, semilla 2026...
        self._cerrar_al_finalizar_plan = cerrar_al_finalizar
        guardar_entorno(os.path.splitext(ruta_csv)[0] + "_entorno.json",
                        describir_entorno(METODO_INICIO),
                        {"medicion": "aplicación con GUI Tkinter; tic con after("
                                     f"{INTERVALO_TIC_MS} ms); secuencial: bloques de hasta "
                                     f"{int(PRESUPUESTO_TIC_SECUENCIAL_S * 1000)} ms por tic; "
                                     "multiproceso: sondeo no bloqueante de la cola por tic; "
                                     "progreso refrescado cada "
                                     f"{int(INTERVALO_REFRESCO_S * 1000)} ms",
                         "parametros_base": base.a_dict(),
                         "json": os.path.basename(self.configuracion.ruta_archivo)})
        self._log(f"Experimentos: {self._total_plan} corridas -> {ruta_csv}")
        self._al_terminar = self._siguiente_experimento
        self._actualizar_botones()
        self.raiz.after(200, self._lanzar_siguiente)

    def _lanzar_siguiente(self) -> None:
        if not self._plan:
            self._fin_experimentos()
            return
        self._corrida_actual = self._plan.pop(0)
        self._num_corrida += 1
        p = self._corrida_actual.parametros(self._base_experimentos)
        if not self.ejecutar(self._corrida_actual.modo, p):
            self._plan = []
            self._fin_experimentos()

    def _siguiente_experimento(self, res: ResultadoEjecucion) -> None:
        corrida = self._corrida_actual
        if corrida is not None and self._registro is not None:
            self._registro.agregar(fila_csv(corrida, res, self.configuracion.caso))
        if res.estado != COMPLETADA:
            self._plan = []
        # pausa breve entre corridas: una configuración por vez
        self.raiz.after(300, self._lanzar_siguiente)

    def _fin_experimentos(self) -> None:
        self._log(f"Experimentos terminados. CSV: {self._registro.ruta if self._registro else '-'}")
        self._al_terminar = None
        self._corrida_actual = None
        self._actualizar_botones()
        self.cuaderno.select(1)
        if self._cerrar_al_finalizar_plan:
            self.raiz.after(500, self.al_cerrar)

    # ================================================================ cierre
    def al_cerrar(self) -> None:
        """Cierre ordenado: cancela, envía centinelas, drena y hace join()."""
        if self._cerrando:
            return
        self._cerrando = True
        self._plan = []
        if self._tic_id is not None:
            self.raiz.after_cancel(self._tic_id)
            self._tic_id = None
        if self.ocupado:
            self.var_estado.set("Estado: cerrando — esperando a los trabajadores…")
            self.raiz.update_idletasks()
            self.ejecutor.cerrar_bloqueante()
        self.raiz.destroy()


def lanzar_gui(ruta_json: str, experimentos_csv: Optional[str] = None,
               cerrar_al_finalizar: bool = False) -> None:
    raiz = tk.Tk()
    app = AplicacionGUI(raiz, ruta_json)
    if experimentos_csv:
        raiz.after(500, lambda: app.iniciar_experimentos(experimentos_csv, cerrar_al_finalizar))
    raiz.mainloop()
