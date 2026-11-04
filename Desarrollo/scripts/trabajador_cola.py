"""Trabajador de la cola de documentos: genera los planes de los documentos
que los docentes suben, de a uno, aunque el navegador o la app esten
cerrados (ver lectura_critica/cola.py y lectura_critica/trabajador.py).

En el colegio lo arranca scripts/iniciar_sistema.ps1. A mano, desde
Desarrollo/ con el entorno agentesIA activo y PostgreSQL, Qdrant y Ollama
corriendo:

    python scripts/trabajador_cola.py

Si ya hay uno corriendo, este se cierra solo.
"""

import logging

from lectura_critica.agents.graph import construir_grafo
from lectura_critica.db.connection import conectar
from lectura_critica.trabajador import ejecutar

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ejecutar(conectar, construir_grafo)
