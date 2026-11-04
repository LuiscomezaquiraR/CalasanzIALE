import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class DBConfig:
    host: str = os.getenv("DB_HOST", "localhost")
    port: int = int(os.getenv("DB_PORT", "5432"))
    database: str = os.getenv("DB_NAME", "lectura_critica_db")
    user: str = os.getenv("DB_USER", "lectura_critica_admin")
    password: str = os.getenv("DB_PASSWORD", "")
    encryption_key: str = os.getenv("DB_ENCRYPTION_KEY", "")


@dataclass(frozen=True)
class QdrantConfig:
    host: str = os.getenv("QDRANT_HOST", "localhost")
    port: int = int(os.getenv("QDRANT_PORT", "6333"))
    api_key: str = os.getenv("QDRANT_API_KEY", "")
    collection: str = os.getenv("QDRANT_COLLECTION", "producciones_textuales")


@dataclass(frozen=True)
class OllamaConfig:
    host: str = os.getenv("OLLAMA_HOST", "localhost")
    port: int = int(os.getenv("OLLAMA_PORT", "11434"))
    model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    # Ollama usa 4096 por defecto y, si el prompt no cabe, descarta el
    # INICIO (donde estan el rol y las reglas). El prompt v2 con marco,
    # catalogo y un ensayo largo se acerca a ese limite.
    num_ctx: int = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
    # Baja a proposito (el default de Ollama es 0.8): para salida con formato
    # fijo y citas literales conviene menos aleatoriedad.
    temperature: float = float(os.getenv("OLLAMA_TEMPERATURE", "0.3"))
    # Tope de tokens de SALIDA (num_predict). Sin esto Ollama no tiene limite
    # (-1: genera hasta que el modelo pare solo o se acabe el contexto) --
    # una generacion que empiece a repetirse o divague no tiene freno. Un
    # plan tipico ronda 800-1100 palabras (~1300-1800 tokens en espanol);
    # 2048 da margen sin permitir una respuesta indefinida.
    num_predict: int = int(os.getenv("OLLAMA_NUM_PREDICT", "2048"))


@dataclass(frozen=True)
class AuthConfig:
    # Clave de invitacion que debe conocer quien registra un docente desde
    # /registro-docente (frontend/app.py) -- sin esto, cualquiera que llegue
    # a esa URL podria crearse una cuenta con acceso a la herramienta. La
    # define el coordinador del colegio y se las comunica a los docentes,
    # no se guarda en la base de datos.
    clave_registro: str = os.getenv("REGISTRO_DOCENTES_CLAVE", "")


@dataclass(frozen=True)
class GoogleDriveConfig:
    credentials_file: str = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "")
    folder_id: str = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "")
    staging_dir: str = os.getenv("STAGING_PRODUCCIONES_DIR", "./_staging_producciones")


@dataclass(frozen=True)
class AprendizajeConfig:
    # Incorporar cada produccion analizada, anonimizada, a la base de ejemplos
    # (ver ingest/aprendizaje.py). APAGADO desde el 17-oct-2026 por decision
    # del proyecto: el agente solo aprende de lo que el docente aprueba (las
    # actividades de los planes aprobados, rag/actividades.py), y esa base de
    # textos de estudiantes ya no se usaba para generar planes desde el 15-oct.
    activo: bool = os.getenv("APRENDER_DE_PRODUCCIONES", "false").lower() == "true"


@dataclass(frozen=True)
class ArchivosConfig:
    # Clave AES-256 (base64) para cifrar en reposo archivos con datos reales
    # (ver lectura_critica/cifrado.py). Distinta de DB_ENCRYPTION_KEY a
    # proposito. Si se pierde, esos archivos son irrecuperables.
    clave: str = os.getenv("ARCHIVOS_CLAVE", "")
    # Documentos subidos que esperan en la cola (lectura_critica/cola.py),
    # siempre cifrados con la clave de arriba; se borran al procesarse.
    carpeta_cola: str = os.getenv("COLA_CARPETA", str(Path(__file__).resolve().parents[2] / "cola_documentos"))


@dataclass(frozen=True)
class NubeConfig:
    """Parametros comunes a los proveedores en la nube (claude, gemini,
    chatgpt). Los nombres de modelo van en .env y no en el codigo porque
    cada proveedor los cambia seguido."""

    # Tope de tokens de SALIDA. Un plan ronda 1300-1800 tokens; con 4096 hay
    # margen para el plan completo mas una ronda de revision sin cortarlo.
    max_tokens: int = int(os.getenv("LLM_NUBE_MAX_TOKENS", "4096"))
    # Igual que OLLAMA_TEMPERATURE: baja, para formato fijo y citas literales.
    # Claude no la usa (su API actual no expone temperature).
    temperatura: float = float(os.getenv("LLM_NUBE_TEMPERATURA", "0.3"))
    # Los textos de estudiantes son de menores de edad. Por defecto los
    # proveedores en la nube solo se usan desde scripts/comparar_modelos.py
    # con los casos inventados de evaluacion/casos/, y el frontend NO los
    # ofrece. Activarlo es una decision explicita, no un default.
    permitir_en_frontend: bool = os.getenv("LLM_NUBE_EN_FRONTEND", "false").lower() == "true"
    # Limites de tokens (entrada + salida) que cuenta llm/uso.py; 0 = sin limite.
    # Un plan v7 se estima en ~100 000 tokens (18 llamadas de ~3 000 de
    # entrada y hasta ~2 500 de salida con razonamiento); 300 000 deja margen
    # para los reintentos. 2 000 000 al mes son unos 20 planes por proveedor.
    limite_tokens_plan: int = int(os.getenv("LLM_NUBE_LIMITE_TOKENS_PLAN", "300000"))
    limite_tokens_mes: int = int(os.getenv("LLM_NUBE_LIMITE_TOKENS_MES", "2000000"))
    registro_uso: str = os.getenv(
        "LLM_NUBE_REGISTRO_USO", str(Path(__file__).resolve().parents[2] / "uso_nube.json")
    )


@dataclass(frozen=True)
class ClaudeConfig:
    api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    model: str = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")


@dataclass(frozen=True)
class GeminiConfig:
    api_key: str = os.getenv("GOOGLE_API_KEY", "")
    model: str = os.getenv("GEMINI_MODEL", "")


@dataclass(frozen=True)
class ChatGPTConfig:
    api_key: str = os.getenv("OPENAI_API_KEY", "")
    model: str = os.getenv("OPENAI_MODEL", "")


DB = DBConfig()
AUTH = AuthConfig()
QDRANT = QdrantConfig()
OLLAMA = OllamaConfig()
GOOGLE_DRIVE = GoogleDriveConfig()
ARCHIVOS = ArchivosConfig()
APRENDIZAJE = AprendizajeConfig()
NUBE = NubeConfig()
CLAUDE = ClaudeConfig()
GEMINI = GeminiConfig()
CHATGPT = ChatGPTConfig()

LLM_PROVEEDOR_DEFAULT = os.getenv("LLM_PROVEEDOR", "ollama")
