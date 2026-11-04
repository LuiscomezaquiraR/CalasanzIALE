from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from lectura_critica.config import GOOGLE_DRIVE

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


def _cliente():
    credenciales = service_account.Credentials.from_service_account_file(
        GOOGLE_DRIVE.credentials_file, scopes=SCOPES
    )
    return build("drive", "v3", credentials=credenciales)


def listar_archivos(carpeta_id: str | None = None) -> list[dict]:
    carpeta_id = carpeta_id or GOOGLE_DRIVE.folder_id
    servicio = _cliente()
    query = f"'{carpeta_id}' in parents and trashed = false"
    resultado = servicio.files().list(q=query, fields="files(id, name, mimeType)").execute()
    return resultado.get("files", [])


def descargar_archivo(file_id: str, destino: Path) -> Path:
    servicio = _cliente()
    request = servicio.files().get_media(fileId=file_id)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "wb") as f:
        downloader = MediaIoBaseDownload(f, request)
        listo = False
        while not listo:
            _, listo = downloader.next_chunk()
    return destino
