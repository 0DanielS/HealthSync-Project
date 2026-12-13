"""Contadores por ventana fija en MySQL para frenar la automatización (fuerza bruta, altas en serie)."""
import hashlib

from ..db import confirmar, consultar, ejecutar, ejecutar_filas


def clave(ambito: str, valor: str) -> str:
    """El valor (correo, IP) se guarda como huella: la tabla no acumula datos personales."""
    return f"{ambito}:{hashlib.sha256(valor.encode()).hexdigest()[:48]}"


def _estado(clave_limite: str, ventana: int) -> tuple[int, int]:
    fila = consultar(
        "SELECT cuenta, TIMESTAMPDIFF(SECOND, UTC_TIMESTAMP(), ventana_inicio + INTERVAL %s SECOND) AS resta "
        "FROM limites_tasa WHERE clave = %s",
        (ventana, clave_limite),
        uno=True,
    )
    if not fila or fila["resta"] <= 0:
        return 0, 0
    return fila["cuenta"], fila["resta"]


def sumar(clave_limite: str, ventana: int, *, tope: int | None = None) -> tuple[int, int]:
    """Cuenta un intento de forma atómica. Devuelve (intentos en la ventana, segundos que le quedan).

    Un solo INSERT ... ON DUPLICATE KEY UPDATE: dos peticiones simultáneas no pueden leer el mismo
    contador y pasar ambas. MySQL evalúa las asignaciones de izquierda a derecha, así que la segunda
    ve la cuenta ya actualizada y reinicia la ventana solo cuando el contador volvió a 1.

    Con `tope`, el intento que lo rebasa reinicia la ventana: el bloqueo dura una ventana completa
    desde ese momento y los intentos siguientes no lo alargan.
    """
    rebase = tope + 1 if tope is not None else 0
    ejecutar(
        "INSERT INTO limites_tasa (clave, ventana_inicio, cuenta) VALUES (%s, UTC_TIMESTAMP(), 1) "
        "ON DUPLICATE KEY UPDATE "
        "cuenta = IF(ventana_inicio <= UTC_TIMESTAMP() - INTERVAL %s SECOND, 1, cuenta + 1), "
        "ventana_inicio = IF(cuenta = 1 OR cuenta = %s, UTC_TIMESTAMP(), ventana_inicio)",
        (clave_limite, ventana, rebase),
    )
    estado = _estado(clave_limite, ventana)
    confirmar()
    return estado


def intentos(clave_limite: str, ventana: int) -> tuple[int, int]:
    """Lectura sin contar: (intentos en la ventana vigente, segundos que le quedan)."""
    estado = _estado(clave_limite, ventana)
    confirmar()
    return estado


def reiniciar(clave_limite: str) -> None:
    ejecutar_filas("DELETE FROM limites_tasa WHERE clave = %s", (clave_limite,))
    confirmar()
