"""Muestra los tokens usados este mes con cada proveedor en la nube, frente
al limite de .env (llm/uso.py).

Uso, desde Desarrollo/ con el entorno agentesIA activo:

    python scripts/uso_nube.py
"""

from lectura_critica.config import NUBE
from lectura_critica.llm import PROVEEDORES_NUBE
from lectura_critica.llm.uso import resumen_del_mes


def main() -> None:
    resumen = resumen_del_mes()
    limite = NUBE.limite_tokens_mes
    print(f"Registro: {NUBE.registro_uso}")
    print(f"Límite por plan: {NUBE.limite_tokens_plan:,} tokens | límite mensual por proveedor: "
          f"{f'{limite:,} tokens' if limite else 'sin límite'}\n")
    print(f"{'proveedor':<10} {'llamadas':>9} {'entrada':>12} {'salida':>12} {'total':>12} {'del límite':>11}")
    for proveedor in PROVEEDORES_NUBE:
        p = resumen.get(proveedor, {})
        total = p.get("entrada", 0) + p.get("salida", 0)
        porcentaje = f"{100 * total / limite:.1f} %" if limite else "-"
        print(f"{proveedor:<10} {p.get('llamadas', 0):>9,} {p.get('entrada', 0):>12,} {p.get('salida', 0):>12,} "
              f"{total:>12,} {porcentaje:>11}")


if __name__ == "__main__":
    main()
