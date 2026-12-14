#!/usr/bin/env python3
"""Genera el archivo .env con secretos aleatorios a partir de .env.example.

Uso (desde la raíz del proyecto):
    python3 scripts/configurar.py            # crea .env si no existe
    python3 scripts/configurar.py --forzar   # lo regenera (después: docker compose down -v)
    python3 scripts/configurar.py --pruebas  # sin tope de altas por IP, para la suite de pruebas

Ningún secreto tiene valor por defecto en el repositorio: cada instalación recibe los suyos.
Solo usa la biblioteca estándar de Python 3.
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _clave_de_cuenta() -> str:
    """Contraseña de 24 caracteres que cumple la política de la aplicación (letras y dígitos)."""
    while True:
        valor = secrets.token_urlsafe(18).replace("-", "x").replace("_", "y")
        if any(c.isdigit() for c in valor) and any(c.isalpha() for c in valor):
            return valor


TOPES_POR_IP_EN_PRUEBAS = {"LIMITE_REGISTROS_POR_HORA": 100000, "LOGIN_MAX_FALLOS_IP": 100000}

GENERADORES = {
    "SECRET_KEY": lambda: secrets.token_hex(32),
    "MYSQL_ROOT_PASSWORD": lambda: secrets.token_hex(24),
    "DB_PASSWORD": lambda: secrets.token_hex(24),
    "WORKER_TOKEN": lambda: secrets.token_hex(32),
    "ADMIN_PASSWORD": _clave_de_cuenta,
    "SEED_PASSWORD": _clave_de_cuenta,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--forzar", action="store_true", help="sobrescribe un .env existente")
    parser.add_argument(
        "--pruebas",
        action="store_true",
        help="sube los topes por IP: la suite registra cuentas y falla ingresos desde una sola IP",
    )
    args = parser.parse_args()

    destino = RAIZ / ".env"
    if destino.exists() and not args.forzar:
        print(".env ya existe; no se modifica. Use --forzar para regenerarlo.", file=sys.stderr)
        return 1

    lineas = []
    for linea in (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines():
        clave, separador, valor = linea.partition("=")
        if separador and clave in GENERADORES and not valor.strip():
            linea = f"{clave}={GENERADORES[clave]()}"
        elif args.pruebas and clave in TOPES_POR_IP_EN_PRUEBAS:
            linea = f"{clave}={TOPES_POR_IP_EN_PRUEBAS[clave]}"
        lineas.append(linea)

    destino.unlink(missing_ok=True)
    descriptor = os.open(destino, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
        archivo.write("\n".join(lineas) + "\n")

    print(f"Secretos generados en {destino} (permisos 600).")
    print("Las contraseñas del administrador y de las cuentas de prueba son ADMIN_PASSWORD y SEED_PASSWORD de ese archivo.")
    if args.pruebas:
        print("Perfil de pruebas: sin topes por IP (altas e ingresos fallidos). No lo use fuera de la suite automática.")
    if args.forzar:
        print("Los secretos cambiaron: recree los volúmenes con  docker compose down -v")
    return 0


if __name__ == "__main__":
    sys.exit(main())
