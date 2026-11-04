"""Paquete lectura_critica.

Al importarse fija, ANTES de que cualquier modulo cargue huggingface_hub o
LangChain, que el sistema no haga conexiones de red innecesarias (estas
librerias leen su configuracion al importarse, por eso no basta con
hacerlo en config.py, que se importa despues que sentence-transformers):

- Modelos (BGE-M3, Docling) solo desde la cache local: el sistema es local
  y no debe contactar servidores externos en el uso normal. Para instalar
  en un equipo nuevo y descargar los modelos la primera vez, poner
  PERMITIR_DESCARGA_MODELOS=true en .env, correr una vez y volver a false.
- Sin telemetria de HuggingFace.
- Sin trazas a LangSmith: LangGraph enviaria los prompts (con el texto del
  estudiante) a un servidor externo si alguien activara esas variables.
"""

import os

from dotenv import load_dotenv

load_dotenv()

if os.getenv("PERMITIR_DESCARGA_MODELOS", "false").lower() != "true":
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"
