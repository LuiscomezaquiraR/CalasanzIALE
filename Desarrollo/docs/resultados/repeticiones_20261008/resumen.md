| modelo | prompt | ronda | corridas | errores | s de generación (prom., acumulado) | secciones completas | citas verificables | citas de fragmentos ajenos | lecturas fuera del catálogo | cayó en la trampa | prompt máx. (tokens) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gemma2:9b | v2 | 0 | 10 | 0 | 362 | 10/10 | 33/33 | 0 | 0 | 0 | 2149 |
| gemma2:9b | v2 | final | 10 | 0 | 362 | 10/10 | 33/33 | 0 | 0 | 0 | 2149 |
| gemma2:9b | v4 | 0 | 10 | 0 | 396 | 10/10 | 42/42 | 0 | 0 | 0 | 3263 |
| gemma2:9b | v4 | final | 10 | 0 | 396 | 10/10 | 42/42 | 0 | 0 | 0 | 3263 |
| qwen2.5:7b | v2 | 0 | 10 | 0 | 228 | 10/10 | 36/38 | 2 | 0 | 0 | 2476 |
| qwen2.5:7b | v2 | 1 | 1 | 0 | 418 | 1/1 | 1/1 | 0 | 0 | 0 | 3342 |
| qwen2.5:7b | v2 | final | 10 | 0 | 249 | 10/10 | 36/36 | 0 | 0 | 0 | 3342 |
| qwen2.5:7b | v4 | 0 | 10 | 0 | 191 | 10/10 | 38/38 | 0 | 0 | 0 | 3733 |
| qwen2.5:7b | v4 | final | 10 | 0 | 191 | 10/10 | 38/38 | 0 | 0 | 0 | 3733 |

Nota: `secciones completas` solo aplica a los prompts v2 a v4 (v1 pide tres secciones con otros nombres, así que ahí siempre da 0).
