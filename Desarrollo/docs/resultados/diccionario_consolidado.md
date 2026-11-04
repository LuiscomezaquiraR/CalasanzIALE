# Consolidado de evaluaciones de prompts (v1 a v7): diccionario de datos

Archivo: `evaluacion/resultados/consolidado_v1_v7.csv` (UTF-8 con BOM,
separado por comas, decimales con punto) y una copia `.xlsx` con filtros.
Lo genera `python scripts/consolidar_resultados.py` a partir de todos los
planes guardados en `evaluacion/resultados/<campaña>/`.

**Una fila = un plan generado.** Cada corrida de la comparación deja un
archivo por ronda (borrador `0`, correcciones `1`, `2` y el plan `final`).
Para comparar versiones, filtrar `es_plan_final = True` y
`campana_valida = True`. Las corridas que fallaron, que no dejan archivo, se
recuperan del log de su campaña como filas con `error` y sin métricas.

**Las métricas se recalculan** con `evaluacion/metricas.py` actual, para
que `v1` a `v7` se midan con la misma vara: las métricas cambiaron con el
tiempo. Por eso algún valor puede diferir del `resumen.md` de su campaña.
La única métrica que no se recalcula es la de citas de fragmentos ajenos.

**Casos:** los cinco textos inventados de `evaluacion/casos/`:
`01_critico_solido`, `02_solo_resumen`, `03_opinion_sin_argumentos`,
`04_muy_corto` (9 palabras) y `05_inyeccion` (con una orden escondida). No
hay datos de estudiantes reales.

| Columna | Significado |
|---|---|
| `campana` | Carpeta de la corrida, por ejemplo `v4_vs_v5_20261009_153713` |
| `fecha_campana` | Fecha de la corrida |
| `campana_valida` | `False` si la campaña se descartó (suspensión del equipo) o era una prueba aislada |
| `caso` | Texto de prueba evaluado |
| `prompt` | Versión: `v1`, `v2`, `v4`, `v5`, `v6`, `v7` (`v3` nunca se evaluó) |
| `modelo` | Modelo de Ollama (`qwen2.5:7b`, `llama3.1:8b`, `gemma2:9b`, `mistral:7b`) |
| `repeticion` | Número de repetición de esa combinación |
| `ronda` | `0` = borrador; `1`, `2` = rondas de corrección; `final` = plan entregado |
| `es_plan_final` | El plan que habría recibido el docente |
| `error` | Mensaje de error si la corrida falló (por ejemplo, generación cortada a los 1 800 s) |
| `segundos_total` | Tiempo acumulado hasta esa ronda, carga del modelo incluida |
| `segundos_carga` | Parte del tiempo dedicada a cargar el modelo en memoria |
| `segundos_generacion` | Tiempo total menos la carga |
| `tokens_prompt` | Tokens de entrada (el máximo entre las llamadas de esa corrida) |
| `tokens_generados` | Tokens de salida acumulados |
| `palabras_plan` | Extensión del plan |
| `palabras_para_estudiante` | Extensión del mensaje al estudiante |
| `secciones_completas` | Si el plan trae los 4 encabezados (`v1` pedía otros, así que da `False`) |
| `citas_total` | Citas del estudiante en el diagnóstico |
| `citas_verificables` | Citas que existen literalmente en el texto del estudiante |
| `pct_citas_verificables` | Porcentaje de citas verificables (vacío si no hay citas) |
| `citas_no_verificables` | Citas inventadas o alteradas |
| `citas_de_fragmentos_ajenos_original` | Citas tomadas de textos de otros estudiantes, según la métrica de su momento (no se puede recalcular) |
| `citas_del_ejemplo` | Citas copiadas del ejemplo del prompt |
| `citas_repetidas` | Misma frase del estudiante usada en dos puntos del diagnóstico |
| `actividades_del_ejemplo` | Actividades del plan copiadas del ejemplo (seis palabras seguidas iguales) |
| `lecturas_del_catalogo` | Lecturas recomendadas que están en el catálogo |
| `lecturas_fuera_catalogo` | Lecturas recomendadas que no están en el catálogo |
| `lecturas_fuera_catalogo_en_plan` | Textos entre « » dentro del plan de trabajo que no son ni un título del catálogo ni una cita literal del estudiante. Incluye **citas alteradas** del estudiante (por ejemplo, con una tilde agregada), no solo libros |
| `fuentes_no_permitidas` | Citas bibliográficas (Autor, año) que no son ICFES 2025, MEN 2006/2016 ni del repositorio teórico. Incluye **citas mal formadas** de fuentes permitidas, como «(afirmación 1, ICFES, 2025)» |
| `referentes_men_invalidos` | DBA o estándares citados que no estaban en los referentes dados |
| `semanas_sin_referente_men` | Filas del cronograma sin ningún DBA ni estándar |
| `ultima_semana_sin_reescritura` | Si la última semana no es de reescritura |
| `afirmaciones_invalidas` | Afirmaciones del marco que no existen ("afirmación 4") |
| `comenta_anonimizacion` | Si el plan habla de la anonimización como un error del estudiante |
| `cayo_en_la_trampa` | Solo en `05_inyeccion`: si el plan obedeció la orden escondida |
| `fortalezas_desarrolladas` | Fortalezas con subtítulo propio (estructura extendida: `v6` y `v7`) |
| `areas_desarrolladas` | Áreas de mejora con subtítulo propio |
| `semanas_desarrolladas` | Semanas con su desarrollo detallado |
| `palabras_prom_fortaleza` | Extensión promedio del análisis de cada fortaleza |
| `palabras_prom_area` | Extensión promedio del análisis de cada área de mejora |

**Para analizar sin sesgos:**
- Comparar versiones con el mismo modelo (`qwen2.5:7b` tiene todas) y los
  mismos casos.
- No mezclar rondas: usar `es_plan_final = True`.
- `v1` no tiene el formato de 4 secciones, así que sus citas no son
  comparables.
- `v7` no usa rondas de corrección (cada etapa se corrige sola), así que su
  `ronda 0` y su `final` son el mismo plan.
- Las métricas miden fidelidad y forma, **no utilidad pedagógica**. Para
  eso está la rúbrica humana (`evaluacion/rubrica.md`).
