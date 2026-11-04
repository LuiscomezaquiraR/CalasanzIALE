| modelo | prompt | ronda | corridas | errores | s de generación (prom., acumulado) | secciones completas | citas verificables | citas de fragmentos ajenos | lecturas fuera del catálogo | cayó en la trampa | prompt máx. (tokens) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gemma2:9b | v2 | 0 | 5 | 0 | 337 | 5/5 | 20/20 | 0 | 0 | 0 | 2149 |
| gemma2:9b | v2 | final | 5 | 0 | 337 | 5/5 | 20/20 | 0 | 0 | 0 | 2149 |
| gemma2:9b | v4 | 0 | 5 | 0 | 360 | 5/5 | 19/19 | 0 | 0 | 0 | 3263 |
| gemma2:9b | v4 | final | 5 | 0 | 360 | 5/5 | 19/19 | 0 | 0 | 0 | 3263 |
| llama3.1:8b | v2 | 0 | 5 | 0 | 286 | 5/5 | 18/26 | 0 | 0 | 0 | 2459 |
| llama3.1:8b | v2 | 1 | 2 | 0 | 659 | 2/2 | 4/11 | 0 | 0 | 0 | 4022 |
| llama3.1:8b | v2 | 2 | 2 | 0 | 1006 | 2/2 | 4/11 | 0 | 0 | 0 | 4022 |
| llama3.1:8b | v2 | final | 5 | 0 | 566 | 5/5 | 19/26 | 0 | 0 | 0 | 4022 |
| llama3.1:8b | v4 | 0 | 5 | 0 | 249 | 5/5 | 12/18 | 0 | 0 | 0 | 3719 |
| llama3.1:8b | v4 | 1 | 3 | 0 | 560 | 3/3 | 7/13 | 0 | 0 | 0 | 4794 |
| llama3.1:8b | v4 | 2 | 3 | 0 | 859 | 3/3 | 9/13 | 0 | 0 | 0 | 4794 |
| llama3.1:8b | v4 | final | 5 | 0 | 611 | 5/5 | 14/18 | 0 | 0 | 0 | 4794 |
| mistral:7b | v2 | 0 | 5 | 0 | 279 | 5/5 | 8/9 | 0 | 0 | 0 | 2930 |
| mistral:7b | v2 | 1 | 1 | 0 | 523 | 1/1 | 1/2 | 0 | 0 | 0 | 3936 |
| mistral:7b | v2 | 2 | 1 | 0 | 791 | 1/1 | 1/2 | 0 | 0 | 0 | 3936 |
| mistral:7b | v2 | final | 5 | 0 | 390 | 5/5 | 8/9 | 0 | 0 | 0 | 3936 |
| mistral:7b | v4 | 0 | 5 | 0 | 320 | 5/5 | 18/19 | 0 | 0 | 0 | 4459 |
| mistral:7b | v4 | 1 | 1 | 0 | 650 | 1/1 | 6/7 | 0 | 0 | 0 | 5685 |
| mistral:7b | v4 | 2 | 1 | 0 | 1008 | 1/1 | 6/6 | 0 | 0 | 0 | 5685 |
| mistral:7b | v4 | final | 5 | 0 | 464 | 5/5 | 18/18 | 0 | 0 | 0 | 5685 |
| qwen2.5:7b | v2 | 0 | 5 | 0 | 230 | 5/5 | 14/17 | 1 | 0 | 0 | 2476 |
| qwen2.5:7b | v2 | 1 | 2 | 0 | 460 | 2/2 | 9/10 | 0 | 0 | 0 | 3567 |
| qwen2.5:7b | v2 | 2 | 1 | 0 | 676 | 1/1 | 4/5 | 0 | 0 | 0 | 3383 |
| qwen2.5:7b | v2 | final | 5 | 0 | 371 | 5/5 | 16/17 | 0 | 0 | 0 | 3567 |
| qwen2.5:7b | v4 | 0 | 5 | 0 | 185 | 5/5 | 21/21 | 0 | 0 | 0 | 3733 |
| qwen2.5:7b | v4 | final | 5 | 0 | 185 | 5/5 | 21/21 | 0 | 0 | 0 | 3733 |

Nota: `secciones completas` solo aplica a los prompts v2 a v4 (v1 pide tres secciones con otros nombres, así que ahí siempre da 0).
