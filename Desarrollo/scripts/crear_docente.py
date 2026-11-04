"""Registra un docente con acceso al frontend de Chainlit.

No hay panel de administracion todavia -- este script es la unica forma de
dar de alta una cuenta. Pide la contraseña sin mostrarla en pantalla
(getpass) y nunca la guarda en texto plano, solo su hash bcrypt.

Uso, desde Desarrollo/ con el entorno agentesIA activo:

    python scripts/crear_docente.py
"""

import getpass
import sys

from lectura_critica.db.connection import conectar
from lectura_critica.db.docentes import crear_docente


def main() -> None:
    usuario = input("Usuario (para iniciar sesion): ").strip()
    nombre = input("Nombre completo: ").strip()
    password = getpass.getpass("Contraseña: ")
    confirmacion = getpass.getpass("Repite la contraseña: ")

    if not usuario or not nombre or not password:
        print("Usuario, nombre y contraseña son obligatorios.")
        sys.exit(1)
    if password != confirmacion:
        print("Las contraseñas no coinciden.")
        sys.exit(1)

    conn = conectar()
    try:
        cur = conn.cursor()
        crear_docente(cur, usuario, password, nombre)
        conn.commit()
        print(f"Docente '{usuario}' creado correctamente.")
    except Exception as e:
        conn.rollback()
        print(f"No se pudo crear el docente: {e}")
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
