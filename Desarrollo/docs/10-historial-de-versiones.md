# Historial de versiones

Este documento reúne, en un solo lugar, cómo evolucionó cada componente del
sistema desde su primera versión hasta la **versión final de este ciclo**
(17-oct-2026), con la fecha, qué cambió, por qué y qué se midió. Sirve para
que el documento de grado cite la evolución con precisión: cada cifra
remite a la sección de la documentación que la detalla y al commit de
`main` que la introdujo (`git show <commit>`).

**Cómo leerlo.** Las versiones antiguas no se borraron: se conservan en el
repositorio como evidencia (los prompts `plan_v1.txt` a `plan_v6.txt`, los
resultados en `evaluacion/resultados/` y `docs/resultados/`). La columna
«Estado» dice si una versión es la final de este ciclo, si es un
antecedente o si se descartó.

## 1. Vista general

| Fecha | Componente | Versión / cambio | Estado | Commit |
|---|---|---|---|---|
| 22-sep | Objetivo 1 | Migración Excel → PostgreSQL, ingesta de Drive (82 producciones), RAG de producciones en Qdrant | Final (el RAG de producciones dejó de usarse el 15-oct) | `57f5f6d` y anteriores |
| 22-23 sep | Objetivo 2 | Grafo de 3 nodos (leer, recuperar, generar) con el prompt `v1` | Antecedente | `4b774da` |
| 24-29 sep | Objetivo 3 | Frontend Chainlit: autenticación, historial, progreso, modo avanzado | Base de la final | `e73b82c` … `42ad91c` |
| 28-sep | Prompts | `v1`, `v2`, `v3`; bucle de verificación y corrección | Antecedentes | `059512e` |
| 05-oct | Prompts | `v4` y avisos deterministas | Antecedente | `4624939` |
| 05-oct | Nube | Conectores Claude, Gemini y ChatGPT, apagados por defecto | Final, apagados | `2b93059` |
| 05-oct | Aprendizaje | Aprendizaje continuo automático de textos de estudiantes | **Apagado el 17-oct** | `15a734c` |
| 05-oct | Seguridad | Historial cifrado, cierre de salidas de red | Final | `38fb67b` |
| 09-oct | Prompts | `v5` por defecto (referentes MEN e ICFES verificados) | Antecedente (por defecto hasta el 15-oct) | `37b4c60` |
| 09-oct | Chat | Refinamiento general del plan desde el chat | Antecedente (hoy solo en modo avanzado) | `d4d7771` |
| 13-oct | Despliegue | `docker-compose` seguro y traslado de datos al colegio | Final | `73d0c14` |
| 16-oct | Prompts | `v6`, plan extendido en un solo prompt | **Descartado** (evidencia) | `986c66e` |
| 16-oct | Generación | Cadena de agentes `v7` con RAG teórico, un solo nodo de generación | **Final** | `202d543` |
| 16-oct | Nube | `v7` en la nube con salida estructurada nativa y límite de tokens | Final, apagado en la interfaz | `1e0b187` |
| 16-oct | Interfaz | **Fase 1:** cola de documentos, trabajador aparte, hora estimada, entrega en el chat | **Final** | `a8bf97f` |
| 17-oct | Cola | Reintento de errores pasajeros conservando el documento | **Final** | `23db534` |
| 17-oct | Chat | **Fase 2:** G2, el chat entiende el pedido; aprobación del plan; diagnóstico ajustado por el docente | **Final** | `57fbd1d` |
| 17-oct | Grupo | **Fase 3:** G3, informe del grupo con plan de aula | **Final** | `dfd7b2b` |
| 17-oct | Generación | Detección del tipo de producción (ensayo o comentario) | **Final** | `9881943` |
| 17-oct | Aprendizaje | **Fase 4:** banco de actividades aprobadas; aprendizaje de textos apagado | **Final** | `d8723f2` |

## 2. Generación del plan: de `v1` a `v7`

| Versión | Qué es | Por qué cambió | Resultado medido | Estado |
|---|---|---|---|---|
| `v1` | Prompt original del objetivo 2, tres secciones | — | Línea base | Antecedente |
| `v2` | Reglas explícitas: cita literal, catálogo cerrado, anti-inyección, cuatro secciones | `v1` inventaba lecturas y citas | `qwen2.5:7b`: 91 % de citas verificables, 290 s (8-oct) | Antecedente |
| `v3` | `v2` sin fragmentos de otros estudiantes | Medir si los fragmentos aportan | Control experimental | Antecedente |
| `v4` | Rediseño a partir de las fallas observadas, con ejemplo | Fallas de `v2` | 100 % de citas, 189 s (8-oct); copiaba actividades del ejemplo | Antecedente |
| `v5` | Referentes oficiales del MEN e ICFES verificados, catálogo por estudiante | Referentes inventados y copias del ejemplo | 55/55 citas, 15/15 planes completos, 236 s (9-oct) | Antecedente (por defecto del 9 al 15-oct) |
| `v6` | Plan extendido en un solo prompt | Pedido de un plan más largo | 11/15 planes completos, 14 citas mal formadas, 3 427 s (13-14 oct) | **Descartado** |
| `v7` | Cadena de agentes: 6 agentes con modelo y pasos en código, cada etapa validada; RAG de referentes teóricos | El plan largo no cabía en un solo prompt confiable | 86/86 citas, 3 804 palabras, 1 709 s (15-16 oct, 30 planes) | **Final** |
| `v7` + correcciones 16-oct | Críticas al autor, texto muy corto, citas mal formadas, síntesis corta | Lectura de los 30 planes | 3/3 sin errores, 14/14 citas (16-oct) | Final |
| `v7` + tipo de producción (17-oct) | Detecta ensayo o comentario; evidencias observables por tipo; encabezados fuera | Los planes reales eran ensayos y quedaban incoherentes | Sin áreas literales ni encabezados citados en los 3 textos reales | **Final** |

Detalle: `06-evaluacion-prompts.md` (todas las comparaciones) y
`04-diseno-agentes.md`, §4.3 y §4.4.

## 3. Conversación sobre el plan

| Versión | Cómo entendía el pedido | Resultado | Estado |
|---|---|---|---|
| Refinamiento general (9-oct) | Reescribía el plan completo con un solo prompt | Lento y casi igual al anterior | Antecedente; hoy solo para el modo avanzado |
| Enrutador por patrones (15-16 oct) | 6 patrones de texto («semana N», «nivel»…); lo demás rehacía todo | 28 % de los pedidos bien interpretados (11/40) | Antecedente |
| G2 intérprete v1 (17-oct) | Modelo que clasifica en 12 operaciones, con salida JSON | 6/12 en la parte medida; confundía fortalezas con semanas | Antecedente |
| G2 intérprete v2 | Ejemplos resueltos, rótulos completos, validador «no habla de semanas» | 32/40 = 80 %, 49 s por pedido | Antecedente |
| G2 intérprete v3 | Pedidos dobles, fuera de alcance, quejas; el nivel lo lee el código | **36/40 = 90 %; validación con 15 pedidos nuevos: 13/15 = 87 %**; 28 s | **Final** |

Detalle: `06-evaluacion-prompts.md` («G2: el intérprete de los pedidos del
docente») y `04-diseno-agentes.md`, §4.5.

## 4. Interfaz y ejecución

| Versión | Qué hacía | Por qué cambió | Estado |
|---|---|---|---|
| Un documento por mensaje (24-sep a 16-oct) | El grafo corría dentro de la app; el docente esperaba con la pestaña abierta | Un curso de 30 estudiantes no era usable | Antecedente |
| Cola de documentos (16-oct) | Hasta 20 documentos por mensaje, trabajador aparte, hora estimada, entrega en el mismo chat aunque se cierre el navegador | — | **Final** |
| Reintentos (17-oct) | Un error pasajero devuelve el trabajo a la cola con su documento, hasta 3 intentos | Dos planes reales fallaron por un tiempo de espera con el equipo saturado | **Final** |

Prueba en el navegador (16-17 oct): entrega en vivo de un plan y entrega al
reabrir la conversación con el navegador cerrado, una sola vez. Detalle:
`05-frontend.md`, §5.1.

## 5. Informe del grupo

| Versión | Qué hace | Estado |
|---|---|---|
| G3 (17-oct) | Informe por grupo, varios grupos o grado: niveles, debilidades y fortalezas más frecuentes, subgrupos, alerta de diagnósticos incoherentes, síntesis sin cifras inventadas y plan de aula; por la cola | **Final** |

Primera prueba real: «informe 10A» con 3 planes, 13 minutos. Detectó la
incoherencia que llevó a la detección del tipo de producción. Detalle:
`04-diseno-agentes.md`, §4.6.

## 6. Aprendizaje del agente

| Versión | Qué aprendía | Estado |
|---|---|---|
| Aprendizaje continuo (5-oct) | Cada texto analizado entraba, anonimizado, a la base de ejemplos, sin aprobación del docente | **Apagado** (17-oct): desde el 15-oct la base ya no se usaba para generar planes |
| Banco de actividades aprobadas (17-oct) | Solo las actividades de los planes que el docente aprueba (y del plan de aula de un informe), compartidas por todos los docentes, como referencia sin copia | **Final** |

Detalle: `04-diseno-agentes.md`, §4.7.

## 7. Proveedores en la nube

| Versión | Qué cambió | Estado |
|---|---|---|
| Conectores (5-oct) | Claude, Gemini y ChatGPT detrás de la misma función que Ollama | Final |
| Salida estructurada nativa (16-oct) | La cadena `v7` también corre en la nube | Final |
| Límite de tokens (16-oct) | Por plan y por mes, contado con lo que cobra cada proveedor | Final |

En la interfaz siguen apagados (`LLM_NUBE_EN_FRONTEND=false`): los textos
son de menores de edad. La comparación de costo y beneficio con claves
reales está pendiente.

## 8. Pruebas automáticas a lo largo del ciclo

| Fecha | Pruebas que pasan | Qué se sumó |
|---|---|---|
| 15-oct | 92 | Base de `v7` |
| 16-oct | 108 | Salida estructurada en la nube |
| 16-oct | 121 | Límite de tokens |
| 16-oct | 139 | Cola de documentos (contra PostgreSQL real) |
| 17-oct | 152 | G2 |
| 17-oct | 165 | G3 |
| 17-oct | 171 | Tipo de producción |
| 17-oct | **176** | Banco de actividades (contra Qdrant real) |

## 9. Lo que queda abierto al cerrar el ciclo

- La lista de evidencias observables por tipo de producción
  (`base_teorica/evidencias_por_tipo.md`) es provisional: la debe validar
  un docente de lenguaje del colegio.
- E8 (validez de un enunciado) se sigue dando con facilidad como
  fortaleza, y el nivel puede salir inflado: por eso el docente lo
  confirma al aprobar.
- La evaluación pedagógica humana (rúbrica a ciegas) y la precisión del
  RAG de referentes (anexo A1.9) no se han medido.
- Hacen falta más producciones reales para medir: las de evaluación eran
  inventadas y no representaban las reales (ver `06-evaluacion-prompts.md`).
- El lector de borradores manuscritos sigue en su rama de prueba.
