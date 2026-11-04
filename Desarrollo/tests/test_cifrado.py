import pytest
from cryptography.exceptions import InvalidTag

from lectura_critica.cifrado import cifrar_archivo, cifrar_bytes, descifrar_bytes, generar_clave, leer_archivo

CLAVE = generar_clave()


def test_ida_y_vuelta():
    datos = b"PK\x03\x04 contenido binario de un xlsx"
    cifrado = cifrar_bytes(datos, CLAVE)
    assert datos not in cifrado
    assert descifrar_bytes(cifrado, CLAVE) == datos


def test_mismo_contenido_produce_cifrados_distintos():
    # nonce aleatorio: cifrar dos veces lo mismo no debe delatar que es igual
    assert cifrar_bytes(b"igual", CLAVE) != cifrar_bytes(b"igual", CLAVE)


def test_clave_equivocada_falla_en_vez_de_devolver_basura():
    with pytest.raises(InvalidTag):
        descifrar_bytes(cifrar_bytes(b"secreto", CLAVE), generar_clave())


def test_archivo_alterado_falla():
    cifrado = bytearray(cifrar_bytes(b"secreto", CLAVE))
    cifrado[-1] ^= 1
    with pytest.raises(InvalidTag):
        descifrar_bytes(bytes(cifrado), CLAVE)


def test_cifrar_archivo_borra_el_original_y_se_lee_en_memoria(tmp_path):
    original = tmp_path / "items.xlsx"
    original.write_bytes(b"datos reales")
    destino = cifrar_archivo(original, CLAVE)
    assert destino.name == "items.xlsx.enc"
    assert not original.exists()
    assert leer_archivo(destino, CLAVE) == b"datos reales"


def test_leer_archivo_sin_cifrar_lo_devuelve_tal_cual(tmp_path):
    ruta = tmp_path / "plano.txt"
    ruta.write_bytes(b"abc")
    assert leer_archivo(ruta, CLAVE) == b"abc"


def test_sin_cabecera_no_se_intenta_descifrar():
    with pytest.raises(ValueError):
        descifrar_bytes(b"cualquier cosa", CLAVE)
