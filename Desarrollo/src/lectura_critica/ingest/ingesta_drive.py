import uuid
from pathlib import Path

from lectura_critica.config import GOOGLE_DRIVE
from lectura_critica.db.producciones import registrar_estudiante_y_evaluacion
from lectura_critica.ingest.drive_client import descargar_archivo, listar_archivos
from lectura_critica.ingest.procesar_produccion import procesar_produccion_textual


def generar_codigo() -> str:
    # Identificador propio para la produccion textual, independiente del
    # EST_XXX de las pruebas de opcion multiple: no hay forma segura de
    # cruzar el nombre real del archivo en Drive con el roster de la prueba
    # sin tocar datos de identidad, asi que se desacopla a proposito.
    # Publica (sin guion bajo) porque el frontend de Chainlit la reutiliza
    # para asignar codigo a documentos subidos en vivo por un docente.
    return f"PROD_{uuid.uuid4().hex[:8]}"


def _listar_archivos_recursivo(carpeta_id: str) -> list[dict]:
    """Baja por subcarpetas anidadas; la estructura no es simetrica entre
    cursos (10_B trae un nivel extra de carpeta)."""
    resultado = []
    for item in listar_archivos(carpeta_id):
        if item["mimeType"] == "application/vnd.google-apps.folder":
            resultado.extend(_listar_archivos_recursivo(item["id"]))
        else:
            resultado.append(item)
    return resultado


def ingerir_carpeta_curso(cur, conn, carpeta_id: str, curso: str, componente: str) -> dict:
    """Procesa todos los documentos de una carpeta (un curso completo).

    El nombre real del archivo en Drive se usa solo en memoria para
    determinar la extension; nunca se persiste en disco ni en la base de
    datos. calificacion_componente queda sin definir (pendiente de que un
    docente la asigne) -- por eso no aparecera en busquedas filtradas por
    calificacion minima hasta ese momento.

    Cada documento se comitea individualmente: si uno falla (un formato
    que Docling no puede leer, por ejemplo), se revierte solo ese
    documento y el resto del lote continua.
    """
    exitosos = []
    fallidos = []

    for archivo in _listar_archivos_recursivo(carpeta_id):
        extension = Path(archivo["name"]).suffix
        codigo = generar_codigo()

        try:
            id_evaluacion = registrar_estudiante_y_evaluacion(cur, codigo, curso)

            destino = Path(GOOGLE_DRIVE.staging_dir) / f"{codigo}{extension}"
            descargar_archivo(archivo["id"], destino)

            procesar_produccion_textual(
                cur,
                str(destino),
                id_evaluacion=id_evaluacion,
                id_estudiante_anonimizado=codigo,
                componente=componente,
                calificacion_componente=None,
                periodo_academico=1,
            )
            conn.commit()
            exitosos.append(codigo)
        except Exception as e:
            conn.rollback()
            fallidos.append({"codigo": codigo, "error": str(e)})

    return {"exitosos": exitosos, "fallidos": fallidos}
