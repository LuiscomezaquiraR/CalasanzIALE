"""Indexa en Qdrant las fichas de base_teorica/referentes_teoricos.md
(coleccion `referentes_teoricos`, usada por el plan extendido v7).

Correrlo cada vez que se agreguen o corrijan fichas. Rehace la coleccion
completa, asi que es seguro repetirlo.

Uso, desde Desarrollo/ con Qdrant corriendo:
    python scripts/indexar_referentes.py
"""

from lectura_critica.rag.referentes import COLECCION, buscar, indexar

if __name__ == "__main__":
    total = indexar()
    print(f"{total} fichas indexadas en la colección '{COLECCION}'.")
    prueba = buscar("El estudiante opina sin dar razones que apoyen su conclusión")
    print("Prueba de búsqueda (opina sin razones):", [f"{f['id']} {f['titulo']}" for f in prueba])
