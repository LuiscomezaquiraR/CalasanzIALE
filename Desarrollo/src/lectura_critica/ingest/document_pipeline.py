import functools

import spacy
from docling.document_converter import DocumentConverter

# es_core_news_md usa el esquema de 4 etiquetas (PER/LOC/ORG/MISC), no el
# esquema en ingles (PERSON/GPE/DATE/...) que asumia el script original --
# con esas claves, "PERSON" nunca matcheaba "PER" y los nombres de personas
# no se anonimizaban. Verificado contra el modelo real antes de escribir esto.
MAPEO_ENTIDADES = {
    "PER": "[PERSONA]",
    "ORG": "[ORGANIZACION]",
    "LOC": "[LUGAR]",
    "MISC": "[OTRO]",
}


@functools.lru_cache(maxsize=1)
def _nlp():
    modelo = spacy.load("es_core_news_md")
    if "sentencizer" not in modelo.pipe_names:
        modelo.add_pipe("sentencizer")
    return modelo


@functools.lru_cache(maxsize=1)
def _extractor():
    return DocumentConverter()


def extraer_texto(ruta_archivo: str) -> str:
    resultado = _extractor().convert(ruta_archivo)
    texto = resultado.document.export_to_markdown()
    texto = "\n".join(linea.rstrip() for linea in texto.split("\n"))
    return "\n\n".join(parrafo for parrafo in texto.split("\n\n") if parrafo.strip())


def anonimizar(texto: str) -> tuple[str, dict]:
    doc = _nlp()(texto)
    entidades_encontradas: dict[str, list[str]] = {}
    texto_modificado = texto

    for ent in reversed(doc.ents):
        reemplazo = MAPEO_ENTIDADES.get(ent.label_)
        if reemplazo is None:
            continue
        entidades_encontradas.setdefault(ent.label_, []).append(ent.text)
        texto_modificado = texto_modificado[: ent.start_char] + reemplazo + texto_modificado[ent.end_char :]

    metadatos = {
        "entidades_anonimizadas": entidades_encontradas,
        "cantidad_entidades": len(doc.ents),
        "tipos_entidades": sorted({ent.label_ for ent in doc.ents}),
    }
    return texto_modificado, metadatos


def segmentar(texto: str) -> list[str]:
    doc = _nlp()(texto)
    return [oracion.text.strip() for oracion in doc.sents if oracion.text.strip()]
