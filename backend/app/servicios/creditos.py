"""Libro de créditos: única fuente de verdad para mover saldo.

Nada aquí hace commit: el llamador decide entre `confirmar()` y `rollback()`,
así un reembolso o una transferencia son atómicos junto con su contexto.
"""
from typing import Iterable

from ..db import consultar, ejecutar, ejecutar_filas

TIPOS_MOVIMIENTO = ("semilla", "consulta", "reembolso", "transferencia_enviada", "transferencia_recibida")


class SaldoInsuficiente(Exception):
    """El saldo no alcanza para el débito pedido."""


def bloquear(ids: Iterable[int]) -> dict[int, int]:
    """Bloquea las cuentas (FOR UPDATE) siempre en orden de id para evitar deadlocks."""
    unicos = sorted(set(ids))
    if not unicos:
        return {}
    marcas = ", ".join(["%s"] * len(unicos))
    # Solo se interpolan marcadores %s; los ids viajan como parámetros.
    filas = consultar(
        f"SELECT id, saldo FROM cuentas WHERE id IN ({marcas}) ORDER BY id FOR UPDATE",  # nosec B608 - solo marcadores %s
        tuple(unicos),
    )
    return {fila["id"]: fila["saldo"] for fila in filas}


def mover(
    cuenta_id: int,
    monto: int,
    tipo: str,
    *,
    contraparte_id: int | None = None,
    cita_id: int | None = None,
) -> None:
    """Suma `monto` (con signo) al saldo y registra el movimiento."""
    if tipo not in TIPOS_MOVIMIENTO:
        raise ValueError(f"Tipo de movimiento inválido: {tipo}")
    # La condición en el UPDATE es la barrera final: nunca deja saldo negativo.
    filas = ejecutar_filas(
        "UPDATE cuentas SET saldo = saldo + %s WHERE id = %s AND saldo + %s >= 0",
        (monto, cuenta_id, monto),
    )
    if filas == 0:
        raise SaldoInsuficiente()
    ejecutar(
        "INSERT INTO movimientos (cuenta_id, tipo, monto, contraparte_id, cita_id) VALUES (%s, %s, %s, %s, %s)",
        (cuenta_id, tipo, monto, contraparte_id, cita_id),
    )


def transferir(origen_id: int, destino_id: int, monto: int) -> None:
    bloquear([origen_id, destino_id])
    mover(origen_id, -monto, "transferencia_enviada", contraparte_id=destino_id)
    mover(destino_id, monto, "transferencia_recibida", contraparte_id=origen_id)
