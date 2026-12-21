# Práctica 04 · Simulación de distribución urbana mediante `multiprocessing`

Aplicación orientada a objetos que estima, por simulación Monte Carlo, el cumplimiento y el costo
de una operación de distribución urbana ficticia en Cuenca (2 vehículos, 12 restaurantes, salida
08:00, límite 12:00). La misma lógica de jornada se ejecuta en modo **secuencial** (referencia) y
**multiproceso** (`multiprocessing.Process` + dos `Queue` + `Event`, contexto `spawn`), con una
GUI en **Tkinter**.

> Repositorio: <https://github.com/Jellz01/Desarrollo-e-implementaci-n-de-aplicaciones-de-computo-paralelo-basado-en-procesos-e-hilos>  
> Commit evaluado: _pendiente — tras el push, ejecutar `git rev-parse HEAD` y pegar aquí el hash_.

## Estructura

```
caso_distribucion.json        Datos del caso (rutas, horarios, costos, rangos). Se lee siempre del archivo.
main.py                       Punto de entrada (GUI, experimentos o una ejecución por consola).
distribucion/
  config.py                   Carga y validación del JSON; CasoDistribucion, Ruta, Parada, ParametrosEjecucion.
  simulacion.py               SimuladorJornada (una jornada = ambos vehículos), Acumulador, lotes().
  resultados.py               ResultadoEjecucion, Indicadores (sección 5) y resumen de texto.
  ejecutor.py                 Interfaz común Ejecutor: iniciar() / avanzar() / cancelar().
  secuencial.py               EjecutorSecuencial: bloques cortos llamados desde el temporizador de Tk.
  multiproceso.py             CoordinadorMultiproceso: procesos, colas, evento, centinelas, join().
  trabajador.py               proceso_trabajador(): función de entrada de cada proceso (spawn).
  gui.py                      AplicacionGUI (Tkinter): entradas, controles, progreso, resultados, comparación.
  experimentos.py             Plan de las 18 corridas y registro CSV.
  entorno.py                  SO, CPU, núcleos, RAM, versiones (para documentar las mediciones).
tests/                        Pruebas automatizadas (unittest) de las validaciones obligatorias.
analisis.py                   Tabla resumen (promedio, mín., máx., rendimiento, S, E) y gráficas.
capturas_gui.py               Genera las capturas de la GUI (macOS).
docs/diagrama_clases.(py|png) Diagrama de clases.
docs/generar_informe.py       Convierte docs/informe.md en docs/informe.pdf.
resultados/                   CSV de las 18 ejecuciones, entorno, resumen, gráficas, capturas y salida de pruebas.
```

## Instalación (terminal)

Requiere **Python 3.12** con Tkinter (Tk 8.6). En macOS se usó el instalador de python.org
(el Python 3.9 de las Command Line Tools trae Tk 8.5, que se congela en macOS 26).

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # solo para gráficas e informe; la app usa la biblioteca estándar
```

## Ejecución

```bash
python main.py                                   # abre la GUI con caso_distribucion.json
python main.py --json otro_caso.json             # GUI con otro archivo
python main.py --consola --modo multiproceso --trabajadores 2 --dias 23 --lote 10
python main.py --consola --modo secuencial --dias 10000
```

En la GUI: editar días, semilla, trabajadores, lote, probabilidad y demora de incidente;
**Ejecutar secuencial**, **Ejecutar multiproceso** o **Cancelar**. La pestaña *Comparación de
tiempos* conserva todas las ejecuciones y calcula `S = Ts/Tp` y `E = S/p` contra el promedio
de las secuenciales completas con la misma configuración. *Procesos y mensajes* muestra PIDs,
lotes por trabajador, confirmaciones de salida y códigos de salida. Cerrar la ventana con
trabajadores activos cancela, envía centinelas, drena la cola y hace `join()` antes de salir.

## Pruebas

```bash
python -m unittest discover -s tests -t . -v
```

28 pruebas (salida guardada en `resultados/pruebas_salida.txt`):

| Validación del enunciado | Prueba |
|---|---|
| 1. Ruta pequeña controlada (entrega a las 12:00 y otra posterior; reloj, retraso, penalización) | `test_simulacion.PruebaManualControlada` (rangos con mín. = máx. y generador guionado) |
| 2. Secuencial vs multiproceso con 1 y 2 trabajadores (enteros exactos, medias con tolerancia 1e‑9) | `test_multiproceso.Equivalencia.test_secuencial_vs_multiproceso_1_y_2` |
| 3. 23 días con lotes de 10 → 23 jornadas y 276 entregas, sin duplicados ni faltantes | `test_multiproceso.Equivalencia.test_dias_no_divisibles_por_el_lote` |
| 4. Probabilidades 0 y 1, cancelación, entrada inválida, cierre con trabajadores activos, sin procesos vivos | `test_simulacion`, `test_multiproceso.CancelacionYErrores`, `test_config`, `test_gui` |

Las pruebas de GUI abren ventanas Tk reales y se omiten si no hay pantalla.

## Experimentos (18 ejecuciones)

```bash
python main.py --experimentos resultados/experimentos.csv --cerrar   # corre en la GUI, una por vez
python analisis.py resultados/experimentos.csv                       # tabla, equivalencia y gráficas
python capturas_gui.py                                               # capturas (requiere permiso de grabación de pantalla)
python docs/diagrama_clases.py && python docs/generar_informe.py     # diagrama e informe PDF
python docs/generar_informe.py --commit $(git rev-parse HEAD)         # informe con el hash final
```

Semilla 2026, lote 100, probabilidad 0,10, demora 20 min, JSON original; N = 10 000 y 100 000;
secuencial, multiproceso 1 y 2 trabajadores; 3 repeticiones. El tiempo se mide con
`time.perf_counter()` desde antes de crear trabajadores y despachar lotes hasta después de
consolidar y cerrar procesos y colas; excluye la carga del JSON, la escritura del CSV y las gráficas.
La medición corresponde a la aplicación con GUI: tic de Tk con `after(1 ms)`, bloques secuenciales de
hasta 50 ms por tic, refresco de progreso como máximo cada 100 ms (igual en todas las corridas).

Resultados en `resultados/`: `experimentos.csv`, `experimentos_entorno.json`, `resumen_tiempos.(csv|md)`,
`equivalencia.md`, `grafica_tiempos.png`, `grafica_aceleramiento.png`, `capturas/`.

## Diseño (resumen)

![Diagrama de clases](docs/diagrama_clases.png)

- **Configuración** (`config.py`): objetos inmutables validados; nada del caso está duplicado en la lógica.
- **Simulación** (`SimuladorJornada`, `Acumulador`): sin widgets, colas ni procesos; se reutiliza tal cual
  en ambos modos. Semilla por escenario `random.Random(semilla + id_dia)`; sorteos por parada en el orden
  viaje → `random()` → descarga.
- **Coordinación** (`Ejecutor` → `EjecutorSecuencial`, `CoordinadorMultiproceso`): misma interfaz no
  bloqueante; la GUI solo llama a `avanzar()` desde su temporizador.
- **Resultados** (`ResultadoEjecucion`, `Indicadores`): consolidación e indicadores, «sin datos» si no hay días.
- **Presentación** (`AplicacionGUI`): única que toca widgets; corre en el proceso principal.

El informe completo está en `docs/informe.pdf` (fuente: `docs/informe.md`).
