from typing import TypedDict


class LecturaCriticaState(TypedDict):
    codigo_estudiante: str
    ruta_documento: str
    componente: str
    texto_documento: str
    oraciones_documento: list[str]
    ejemplos_similares: list[dict]
    catalogo_seleccionado: str  # obras del catalogo elegidas para este texto (agents/catalogo.py)
    desempenio: dict
    instrucciones_docente: str  # opcional, puede venir vacio
    proveedor: str  # opcional -- "ollama" (default), "claude" o "gemini"
    modelo: str  # opcional -- si viene vacio, cada proveedor usa su default
    version_prompt: str  # opcional -- "v1" a "v4" (ver agents/prompts/); default en generar_plan
    prompt_override: str  # opcional -- si viene informado, reemplaza el prompt armado por construir_prompt()
    rondas_revision: int  # opcional -- maximo de rondas de verificacion/correccion; default en generar_plan
    plan_mejora: str
    revisiones_usadas: int  # lo llena generar_plan
    problemas_pendientes: list[str]  # problemas que siguen sin resolverse tras las rondas
    semanas: int  # opcional -- semanas del plan extendido (v7); default 7, de 2 a 12
    plan_v7: dict  # lo llena generar_plan_v7: las piezas del plan, para ajustarlas desde el chat
