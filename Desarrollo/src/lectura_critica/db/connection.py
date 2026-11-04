import psycopg2

from lectura_critica.config import DB


def conectar():
    return psycopg2.connect(
        host=DB.host,
        port=DB.port,
        dbname=DB.database,
        user=DB.user,
        password=DB.password,
    )
