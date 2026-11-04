"""Cifrado en reposo de archivos con datos reales (Excel de resultados,
documentos de estudiantes) que tienen que quedarse en disco.

AES-256-GCM: ademas de cifrar, autentica -- si el archivo se altera o la
clave es otra, descifrar falla (InvalidTag) en vez de devolver basura que
openpyxl o Docling intentarian leer. Formato del archivo .enc:
MAGIA (6 bytes) + nonce (12 bytes) + texto cifrado con su etiqueta.

La clave (ARCHIVOS_CLAVE en .env) es distinta de DB_ENCRYPTION_KEY a
proposito: una protege archivos sueltos, la otra columnas de PostgreSQL, y
filtrarse una no debe abrir la otra. Si se pierde, los archivos cifrados
con ella son irrecuperables: guardar una copia fuera de este equipo.
"""

import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from lectura_critica.config import ARCHIVOS

MAGIA = b"LCENC1"
EXTENSION = ".enc"
_LARGO_NONCE = 12


def generar_clave() -> str:
    return base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=256)).decode()


def _aesgcm(clave: str | None) -> AESGCM:
    clave = clave or ARCHIVOS.clave
    if not clave:
        raise RuntimeError("Falta ARCHIVOS_CLAVE en .env (generarla con: python scripts/cifrar_archivos.py generar-clave).")
    return AESGCM(base64.urlsafe_b64decode(clave))


def cifrar_bytes(datos: bytes, clave: str | None = None) -> bytes:
    nonce = os.urandom(_LARGO_NONCE)
    return MAGIA + nonce + _aesgcm(clave).encrypt(nonce, datos, MAGIA)


def descifrar_bytes(cifrado: bytes, clave: str | None = None) -> bytes:
    if not cifrado.startswith(MAGIA):
        raise ValueError("No es un archivo cifrado por este proyecto (falta la cabecera LCENC1).")
    nonce = cifrado[len(MAGIA) : len(MAGIA) + _LARGO_NONCE]
    return _aesgcm(clave).decrypt(nonce, cifrado[len(MAGIA) + _LARGO_NONCE :], MAGIA)


def cifrar_archivo(ruta: str | Path, clave: str | None = None, borrar_original: bool = True) -> Path:
    """Escribe <ruta>.enc y, solo si al descifrarlo se recupera exactamente
    el original, borra el archivo en claro. Nunca se borra un original sin
    haber comprobado que su version cifrada se puede abrir."""
    ruta = Path(ruta)
    original = ruta.read_bytes()
    destino = ruta.with_name(ruta.name + EXTENSION)
    destino.write_bytes(cifrar_bytes(original, clave))
    if descifrar_bytes(destino.read_bytes(), clave) != original:
        destino.unlink()
        raise RuntimeError(f"La verificacion del cifrado de {ruta.name} fallo; se conserva el original.")
    if borrar_original:
        ruta.unlink()
    return destino


def leer_archivo(ruta: str | Path, clave: str | None = None) -> bytes:
    """Contenido en claro, en memoria: descifra si la ruta termina en .enc,
    o lee tal cual si no. Asi quien consume el archivo no escribe nunca la
    version en claro a disco."""
    ruta = Path(ruta)
    datos = ruta.read_bytes()
    return descifrar_bytes(datos, clave) if ruta.suffix == EXTENSION else datos
