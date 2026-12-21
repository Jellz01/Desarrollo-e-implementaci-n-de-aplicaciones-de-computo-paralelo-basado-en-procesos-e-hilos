# Práctica 04 · Simulación de distribución urbana mediante multiprocessing

**Universidad Politécnica Salesiana — Carrera de Computación — Computación Paralela**

**Docente:** Ing. Gabriel Alejandro León Paredes, PhD.  **Grupo:** K

**Integrantes:** _[Integrante 1]_, _[Integrante 2]_

**Repositorio:** <https://github.com/Jellz01/Desarrollo-e-implementaci-n-de-aplicaciones-de-computo-paralelo-basado-en-procesos-e-hilos>

**Commit evaluado:** {{COMMIT}}

## 1. Descripción del modelo

Una distribuidora ficticia de Cuenca atiende 12 restaurantes con dos vehículos que salen del depósito a
las 08:00; cada uno visita seis clientes en un orden fijo y toda descarga debe terminar hasta las 12:00
(límite inclusivo). El problema es estimar el porcentaje de entregas puntuales, la frecuencia de jornadas
con las 12 entregas a tiempo, el costo promedio diario y si se alcanza la meta del 95 % de jornadas
completamente puntuales.

Un **día simulado** es un escenario independiente con identificador `id_dia ∈ [0, N−1]` y generador local
`random.Random(semilla_base + id_dia)`. Se recorre V1 y luego V2 (orden del JSON); el reloj de cada vehículo
arranca en 08:00 (480 min desde medianoche). En cada parada se sortea, en este orden:
`randint(viaje_min, viaje_max)`, `random()` (hay incidente si es menor que la probabilidad) y
`randint(10, 20)` para la descarga; los tres sorteos se hacen siempre, también con probabilidad 0 o 1.
El reloj suma viaje + 20 min si hubo incidente + descarga; la entrega es puntual si el reloj ≤ 720
(12:00) y el retraso es `max(0, hora_fin − 720)`. La ruta continúa aunque se supere el límite. El costo
diario es `60 × 2 + 15 × entregas tardías`. Rutas, horarios, costos y rangos se leen de
`caso_distribucion.json`; la GUI solo cambia días, semilla, trabajadores, lote, probabilidad y demora.

No se usa `sleep()`: la carga de CPU viene exclusivamente de calcular escenarios.

## 2. Diseño orientado a objetos

![Diagrama de clases](diagrama_clases.png)

| Responsabilidad | Clases | Decisión |
|---|---|---|
| Configuración | `CasoDistribucion`, `Ruta`, `Parada`, `ParametrosEjecucion`, `ConfiguracionCompleta`, `cargar_configuracion()` | Dataclasses inmutables y validadas al cargar (archivo ausente, JSON mal formado, campos faltantes, rangos inválidos, origen que no encadena con el cliente anterior, clientes repetidos). Los datos fijos del caso se separan de los parámetros que edita la GUI. |
| Simulación | `SimuladorJornada`, `Acumulador`, `AcumuladoRuta` | Sin dependencias de widgets, colas ni procesos. `acumular_dia()` es la única implementación de una jornada y la usan ambos modos. `Acumulador` guarda solo enteros (conteos, sumas de retrasos y costos) y se fusiona por lote; se serializa a `dict` para la cola. |
| Coordinación | `Ejecutor` (abstracta), `EjecutorSecuencial`, `CoordinadorMultiproceso`, `proceso_trabajador()` | Interfaz común no bloqueante `iniciar()/avanzar()/cancelar()`: la GUI los trata igual. El trabajador es una función de módulo porque con `spawn` el hijo importa el módulo y la invoca por nombre con argumentos serializables. |
| Resultados | `ResultadoEjecucion`, `Indicadores`, `IndicadoresRuta` | Estado (completada, cancelada, fallida), PIDs, códigos de salida, tiempo e indicadores de la sección 5; «sin datos» cuando no hay días. Solo las completas sirven para la meta y el aceleramiento. |
| Presentación | `AplicacionGUI`, `CorridaPlanificada`, `RegistroCSV` | Tkinter en el proceso principal; es la única que toca widgets. Las 18 mediciones las corre la propia GUI con el mismo temporizador. |

**Alternativa considerada.** Una clase `Vehiculo` con método `avanzar_parada()` y objetos `Entrega` por
parada. Se descartó para el bucle caliente: crea 12 objetos por día (1,2 millones para N = 100 000) y
encarece el cálculo sin aportar a la corrección; además invitaría a paralelizar por vehículo, que es una
granularidad demasiado fina. Se eligió un simulador que precalcula las rutas como tuplas y acumula enteros;
la trazabilidad por parada se conserva en `detallar_dia()`, que usa la misma secuencia de sorteos y sirve para
la validación manual. También se descartó que la GUI hablara directamente con las colas: el coordinador
encapsula todo el protocolo y puede probarse sin interfaz.

## 3. Flujo de procesos y mensajes

![Flujo de mensajes](flujo_mensajes.png)

* Se usa explícitamente `multiprocessing.get_context("spawn")`; procesos, ambas colas y el evento salen de
  ese contexto. `main.py` protege la entrada con `if __name__ == "__main__":`.
* El principal envía al crear cada proceso solo `caso.a_dict()` y `parametros.a_dict()`; por la cola de
  tareas viajan tuplas `("lote", id_lote, inicio, fin)`. Cada trabajador genera localmente sus jornadas.
* Despacho por **ventana deslizante** (32 lotes en vuelo por trabajador): `avanzar()` solo agrega los lotes
  que faltan para llenar la ventana, por lo que el envío nunca congela la GUI y al cancelar quedan pocas
  tareas por descartar. Un trabajador que termina un lote toma el siguiente disponible (balanceo dinámico:
  p. ej. T0 = 503 y T1 = 497 lotes de 1 000).
* La cola de resultados recibe `inicio`, `lote` (acumulador del lote), `error` (mensaje y traza) y `fin`.
  El principal la consulta con `get_nowait()` en cada tic de Tk; nunca usa `empty()` ni `qsize()`. El fin
  se decide contando lotes completos recibidos (`lotes_recibidos == lotes_totales`); un `id_lote` repetido
  es error de duplicado y, al cerrar, se verifica que no falte ningún lote y que la suma de días sea N.
* Cierre: un centinela `None` por trabajador; cada uno confirma con `fin` y sale con código 0. El principal
  espera las confirmaciones (o detecta la salida), hace `join()`, registra `exitcode`, cierra las colas y
  recién entonces detiene el cronómetro. `terminate()` solo existe como último recurso tras 20 s sin respuesta
  y nunca se usó en las pruebas.

## 4. Entorno

| Elemento | Valor |
|---|---|
| Sistema operativo | macOS 26.7.3 (arm64) |
| CPU | Apple M5 — 10 núcleos físicos / 10 lógicos (10 disponibles) |
| RAM | 16 GB |
| Python | CPython 3.12.10 (python.org) |
| Biblioteca gráfica | Tkinter, Tk 8.6.16 |
| Método de inicio | `spawn` |
| Otras | matplotlib 3.11.2 y markdown 3.10 (solo gráficas e informe) |

## 5. Validaciones

Todas se automatizaron con `unittest` (`python -m unittest discover -s tests -t . -v`): **28 pruebas, 28 OK**,
ejecutadas varias veces sin fallos intermitentes (`resultados/pruebas_salida.txt`).

1. **Ruta pequeña controlada.** Para fijar los valores sin alterar el generador se usó un caso con un vehículo y
   rangos degenerados (mín. = máx.): DEP→A viaje 200 + descarga 10 → **11:30**; A→B 20 + 10 → **12:00**
   (puntual, límite inclusivo, retraso 0); B→C 5 + 10 → **12:15** (tardía, retraso 15). Costo 60 + 15 = 75.
   Con probabilidad 1 (demora 20) los relojes son 11:50, 12:40 y 13:15 con retrasos 0, 40 y 75. Además, con un
   generador guionado sobre el JSON real se reproduce el ejemplo del enunciado (08:00 + 18 + 12 = **08:30**),
   una segunda parada con incidente (09:12), el reinicio de V2 a las 08:00 y el orden exacto de las 36 llamadas
   (viaje, `random()`, descarga por parada; V1 antes que V2).
2. **Equivalencia.** Con semilla 2026 y N = 10 000, los modos secuencial, multiproceso 1 y 2 trabajadores dan
   `Acumulador` idénticos (todos los conteos y sumas enteras, también por ruta). Las medias se comparan con
   `math.isclose(rel_tol=1e-9, abs_tol=1e-9)`. Lo mismo se verifica en las 18 corridas (`resultados/equivalencia.md`).
3. **Días no divisibles por el lote.** 23 días con lote 10 → lotes [0,10), [10,20), [20,23); 23 jornadas,
   **276 entregas**, 3 lotes recibidos, sin duplicados ni faltantes, en secuencial y con 1 y 2 trabajadores.
   También se probó 5 días con 4 trabajadores (más procesos que lotes).
4. **Casos límite y robustez.** Probabilidad 0: 0 incidentes; probabilidad 1: 12 × N incidentes y los mismos
   viajes y descargas que con 0 (los sorteos no cambian). Cancelación multiproceso a mitad de 2 000 000 días:
   estado «cancelada», solo jornadas completas (entregas = 12 × días), códigos de salida 0. Cancelación secuencial.
   Error en un lote (excepción): estado «fallida» con el mensaje del trabajador y código de salida 1. Caída
   abrupta (`os._exit(3)`): se detecta por `exitcode` = 3 y la ejecución no se muestra como completa. Entradas
   inválidas en la GUI (texto, días −5, probabilidad 1,5, trabajadores 0) y JSON ausente o mal formado.
   Cierre de la ventana con trabajadores activos: tras `al_cerrar()`, `multiprocessing.active_children()` está
   vacío y `os.kill(pid, 0)` confirma que ningún PID sigue vivo.

## 6. Experimentos y rendimiento

18 ejecuciones completas desde la GUI (`python main.py --experimentos resultados/experimentos.csv --cerrar`), una
configuración por vez, intercalando modos en cada repetición. Parámetros fijos: semilla 2026, lote 100,
probabilidad 0,10, demora 20 min y el JSON original. El cronómetro (`time.perf_counter()`) arranca antes de
crear trabajadores y despachar lotes y se detiene tras consolidar y cerrar procesos y colas; en secuencial
incluye la preparación, el cálculo por lotes y la consolidación equivalentes. Se excluyen la carga del JSON, el
CSV, las gráficas y la presentación. Criterio de GUI igual para todas: tic `after(1 ms)`, bloques secuenciales
de hasta 50 ms por tic y refresco del progreso como máximo cada 100 ms.

| N | Modo | t1 (s) | t2 (s) | t3 (s) | Promedio (s) | Mín (s) | Máx (s) | Rendimiento (días/s) | S = Ts/Tp | E = S/p |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 000 | Secuencial | 0,1392 | 0,1265 | 0,1326 | 0,1327 | 0,1265 | 0,1392 | 75 331 | — | — |
| 10 000 | Multiproceso 1 trab. | 0,2042 | 0,1930 | 0,1938 | 0,1970 | 0,1930 | 0,2042 | 50 763 | 0,674 | 0,674 |
| 10 000 | Multiproceso 2 trab. | 0,1358 | 0,1444 | 0,1361 | 0,1388 | 0,1358 | 0,1444 | 72 070 | 0,957 | 0,478 |
| 100 000 | Secuencial | 1,0173 | 1,0237 | 1,0270 | 1,0227 | 1,0173 | 1,0270 | 97 785 | — | — |
| 100 000 | Multiproceso 1 trab. | 1,2782 | 1,2733 | 1,2866 | 1,2793 | 1,2733 | 1,2866 | 78 165 | 0,799 | 0,799 |
| 100 000 | Multiproceso 2 trab. | 0,6970 | 0,7200 | 0,6973 | 0,7047 | 0,6970 | 0,7200 | 141 897 | 1,451 | 0,726 |

![Tiempos](../resultados/grafica_tiempos.png)

![Aceleramiento](../resultados/grafica_aceleramiento.png)

## 7. Indicadores empresariales

| Indicador | N = 10 000 | N = 100 000 |
|---|---|---|
| Entregas puntuales | 98,680 % | 98,670 % |
| Jornadas completamente puntuales | **85,000 %** | **84,838 %** |
| Retraso promedio por entrega | 0,149 min | 0,151 min |
| Costo promedio diario | USD 122,38 | USD 122,39 |
| V1: % puntuales / entregas tardías | 99,203 % / 478 | 99,181 % / 4 915 |
| V2: % puntuales / entregas tardías | 98,157 % / 1 106 | 98,160 % / 11 041 |
| Meta 95 % de jornadas puntuales | **No alcanza** | **No alcanza** |

## 8. Análisis

**1. ¿Se alcanza la meta?** No. Con N = 100 000 el 84,84 % de las jornadas tiene las 12 entregas a tiempo; un
intervalo aproximado del 95 % (±1,96·√(p(1−p)/N) ≈ ±0,22 puntos) queda en 84,6 %–85,1 %, muy por debajo del
95 %. Aunque el 98,67 % de las entregas individuales es puntual, basta una tardía para perder la jornada. **V2
concentra los incumplimientos**: 11 041 de 15 956 tardías (69 %) y algún retraso en el 10,9 % de los días,
frente al 4,8 % de V1 (ambas en el 0,6 %). Casi todas las tardías son la última parada de cada ruta (R12: 10 875;
R06: 4 844) y unas pocas la penúltima (R11: 166; R05: 71). V2 tiene un primer tramo más largo (20–30 min) y su
suma esperada de viajes es 115 min frente a 105 de V1. Sin incidentes (probabilidad 0) el 99,97 % de las jornadas
sería puntual, así que los incidentes de 20 min son la causa dominante. Limitaciones: tiempos didácticos
uniformes e independientes, como máximo un incidente por tramo con demora fija, sin tráfico correlacionado entre
tramos ni días, sin ventanas por cliente, sin retorno al depósito ni descansos; el resultado es una estimación
bajo esos supuestos y se evalúa un único plan.

**2. ¿Por qué paralelizar escenarios?** Cada **jornada** es independiente: su semilla depende solo de `id_dia`
y no comparte estado con otras, de modo que es la unidad natural de trabajo («embarrassingly parallel»). El
**vehículo** es parte de una jornada: paralelizar por vehículo produciría tareas de 6 paradas (microsegundos)
dominadas por la comunicación, y el número de vehículos no determina el de procesos. El **lote** agrupa 100
jornadas consecutivas para amortizar el costo de cada mensaje y permitir el balanceo. El **proceso** es el
trabajador del sistema operativo que ejecuta lotes; su cantidad es configurable e independiente del modelo.

**3. ¿Los modos generan los mismos resultados?** Sí. La semilla es `semilla_base + id_dia`, no el PID ni el
lote, y el orden de sorteos es fijo (V1 → V2, parada por parada, viaje → `random()` → descarga). Cada lote suma
enteros, y la suma entera es conmutativa y asociativa, así que el orden de llegada de los lotes no cambia el total.
Evidencia: las pruebas de equivalencia y las 18 corridas registran exactamente 1 184 044 entregas puntuales,
15 956 tardías, 84 838 jornadas puntuales, 181 315 min de retraso y USD 12 239 340 para N = 100 000 (y sus
equivalentes para 10 000) en todos los modos; las medias coinciden dentro de 1e‑9.

**4. Tiempo, rendimiento, aceleramiento y eficiencia.** Con N = 10 000 el cálculo útil es de ~0,1 s y el costo
fijo de crear procesos con `spawn` (cada hijo arranca un intérprete e importa el paquete, ~50 ms), serializar,
encolar y cerrar pesa mucho: 1 trabajador es más lento que el secuencial (S = 0,67) y 2 trabajadores apenas lo
igualan (S = 0,96, E = 0,48). Con N = 100 000 el costo fijo se amortiza: 2 trabajadores dan **S = 1,45** y un
rendimiento de 141 897 días/s frente a 97 785 del secuencial, con E = 0,73. El caso de 1 trabajador (S ≈ 0,80)
aísla la sobrecarga pura del diseño paralelo: arranque, consulta del `Event` entre jornadas (~10 % del cálculo,
porque usa un semáforo del sistema), *pickle* de los acumuladores y el sondeo de la cola desde la GUI. La
eficiencia no llega a 1 porque el principal (que también atiende la interfaz) consolida y despacha, y porque la
parte fija no se reduce con más procesos (ley de Amdahl). La variabilidad entre repeticiones es baja (máx.−mín.
≤ 3,3 % del promedio en N = 100 000). Las ejecuciones canceladas no se usaron para estas métricas.

**5. Cancelación, errores y cierre.** Cancelar detiene el despacho, activa el `Event` y envía un centinela por
trabajador. El trabajador consulta el evento entre jornadas: devuelve un lote parcial solo con días completos y
descarta los lotes que siga leyendo hasta su centinela. Nadie se bloquea indefinidamente: `get(timeout=0.1)`, y
si el evento está activo y el centinela no llega en 5 s, o el proceso padre murió, el trabajador sale igual. El
principal nunca hace `join()` antes de drenar resultados; espera las confirmaciones `fin` sondeando la cola y el
estado de los procesos y solo entonces hace `join()`. Un error se informa por mensaje con su traza y la
ejecución queda «fallida»; una salida inesperada se detecta con `is_alive()`/`exitcode` (y una salida con código 0
sin confirmación tras 1 s de gracia también es fallo). Al final se comprueba que no falten lotes ni días, por lo
que una ejecución incompleta nunca se muestra como «completada». Cerrar la ventana llama a `cerrar_bloqueante()`
(cancelar + drenar + `join()`) antes de destruir la GUI; las colas se cierran con `close()`/`join_thread()` (la de
tareas con `cancel_join_thread()`, pues sus restos ya no tienen lector).

**6. Responsabilidades de las clases.** Ver la sección 2: configuración, simulación, coordinación, resultados y
presentación están separadas, la jornada se programa una sola vez y la GUI solo depende de la interfaz `Ejecutor`.
Esto permitió probar el coordinador sin interfaz y la GUI con ejecuciones reales.

## 9. Capturas de la GUI

![Multiproceso completado](../resultados/capturas/02_multiproceso_completado.png)

![Cancelación](../resultados/capturas/04_multiproceso_cancelado.png)

![Comparación de tiempos](../resultados/capturas/05_comparacion_tiempos.png)

![Procesos y mensajes](../resultados/capturas/06_procesos_y_mensajes.png)

Más capturas (secuencial, en curso, entrada inválida) en `resultados/capturas/`.

## 10. Conclusiones

* El plan de distribución **no alcanza** la meta: ~84,8 % de jornadas completamente puntuales frente al 95 %
  requerido, aunque casi el 98,7 % de las entregas individuales sea puntual. El costo medio diario es de USD 122,39
  (USD 2,39 de penalizaciones). La ruta V2 y, en particular, su último cliente (R12) concentran los retrasos;
  acciones como reordenar o acortar V2, salir antes o reducir el impacto de incidentes serían las primeras
  candidatas a evaluar con el mismo simulador.
* La simulación por escenarios es naturalmente paralela y los modos producen resultados idénticos gracias a la
  semilla por día y a la acumulación entera por lote.
* El paralelismo por procesos solo compensa con carga suficiente: con 100 000 días y 2 trabajadores se obtuvo
  S = 1,45; con 10 000 días la creación de procesos con `spawn`, la serialización y la coordinación desde la GUI
  anulan la ganancia. No se asumió S > 1.

## 11. Recomendaciones

Validar con pocas jornadas antes de medir, mantener el lote suficientemente grande para amortizar la
comunicación, consultar las colas sin bloquear la interfaz y reservar tiempo para probar cancelación y cierre.

## 12. Contribución de cada integrante

| Integrante | Contribución |
|---|---|
| _[Integrante 1]_ | _[completar]_ |
| _[Integrante 2]_ | _[completar]_ |
