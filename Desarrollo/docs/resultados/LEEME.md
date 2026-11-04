# Resultados de las evaluaciones (respaldo de la tesis)

Resúmenes y datos tabulados de cada campaña de evaluación. Todas usaron
los 5 casos inventados de `evaluacion/casos/` o los bancos de pedidos de
`evaluacion/pedidos_docente*.jsonl`: no hay textos de estudiantes reales.
Las salidas completas de cada corrida (los planes generados y los
registros) se quedan en `evaluacion/resultados/`, fuera de git. Los
scripts que las producen están en `scripts/`.

| Archivo o carpeta | Qué mide | Cifras clave |
|---|---|---|
| `consolidado_v1_v7.csv` / `.xlsx` | Todas las corridas de todas las campañas, una fila por plan (columnas en `diccionario_consolidado.md`) | Fuente de las gráficas G01–G04 |
| `v1_vs_v2_20260928/` | Línea base frente a reglas explícitas (qwen2.5:7b) | — |
| `comparacion_20261008/` | 4 modelos gratuitos × prompts v2 y v4 × 5 casos | qwen2.5:7b con v4: 21/21 citas (100 %), 185 s |
| `repeticiones_20261008/` | Tres repeticiones de v2 y v4 (qwen2.5:7b y gemma2:9b) | v4 pasa a ser el prompt por defecto |
| `v4_vs_v5_20261009/` | v4 frente a v5 (referentes MEN) | v5 pasa a ser el prompt por defecto |
| `v5_vs_v6_20261013/` | Plan extenso en un solo prompt (v6) | v6 descartada |
| `v5_vs_v7_20261015/` | Versión anterior frente a la cadena de agentes (5 casos × 3) | v5: 54/54 citas, 484 palabras, 214 s · v7: 86/86 citas, 3 804 palabras, 1 709 s |
| `v7_verificacion_20261016/` | Verificación de v7 tras sus correcciones (casos 01, 04 y 05) | — |
| `interprete_g2_20261017/` | Intérprete de pedidos del docente (G2) frente al enrutador por patrones | v2: 32/40 · v3: 36/40 (90 %) en ajuste y 13/15 (87 %) en validación · patrones: 11/40 y 4/15 |

Archivos del intérprete:
- `interprete_20261017_1247_*`: G2 v2, banco de ajuste.
- `interprete_pedidos_docente_20261017_1322_*`: G2 v3, banco de ajuste.
- `interprete_pedidos_docente_validacion_20261017_1344_*`: G2 v3, banco de validación de 15 pedidos nuevos.
