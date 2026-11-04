"""Cifra en reposo archivos con datos reales (AES-256-GCM, ver
lectura_critica/cifrado.py).

Uso, desde Desarrollo/ con el entorno agentesIA activo:

    python scripts/cifrar_archivos.py generar-clave
        Imprime una clave nueva para ARCHIVOS_CLAVE en .env. Guardar una
        copia FUERA de este equipo: sin ella los archivos no se recuperan.

    python scripts/cifrar_archivos.py cifrar <archivo> [<archivo> ...]
        Escribe <archivo>.enc y borra el original solo despues de comprobar
        que el .enc se descifra exactamente igual.

    python scripts/cifrar_archivos.py descifrar <archivo.enc> <destino>
        Solo para emergencias (abrir el Excel a mano, por ejemplo). El codigo
        del proyecto lee los .enc directamente en memoria y no necesita esto;
        borrar el destino en claro apenas se termine de usar.
"""

import sys
from pathlib import Path

from lectura_critica.cifrado import EXTENSION, cifrar_archivo, generar_clave, leer_archivo


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    comando, args = sys.argv[1], sys.argv[2:]

    if comando == "generar-clave":
        print(generar_clave())
    elif comando == "cifrar" and args:
        for ruta in map(Path, args):
            if ruta.suffix == EXTENSION:
                print(f"Omitido (ya cifrado): {ruta.name}")
                continue
            print(f"Cifrado: {cifrar_archivo(ruta).name}")
    elif comando == "descifrar" and len(args) == 2:
        destino = Path(args[1])
        if destino.exists():
            sys.exit(f"{destino} ya existe; no se sobrescribe.")
        destino.write_bytes(leer_archivo(args[0]))
        print(f"Descifrado en {destino}. Borralo cuando termines.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
