import bcrypt


def crear_docente(cur, usuario: str, password: str, nombre: str) -> int:
    hash_ = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    cur.execute(
        "INSERT INTO docentes (usuario, password_hash, nombre) VALUES (%s, %s, %s) RETURNING id_docente",
        (usuario, hash_, nombre),
    )
    return cur.fetchone()[0]


def verificar_credenciales(cur, usuario: str, password: str) -> dict | None:
    cur.execute(
        "SELECT password_hash, nombre FROM docentes WHERE usuario = %s AND activo = TRUE",
        (usuario,),
    )
    fila = cur.fetchone()
    if fila is None:
        return None
    password_hash, nombre = fila
    if not bcrypt.checkpw(password.encode(), password_hash.encode()):
        return None
    return {"usuario": usuario, "nombre": nombre}
