"""Importación de métricas de wearables desde la API externa (estilo Open mHealth)."""
import logging
import math
from datetime import datetime, timedelta, timezone

from .. import api_externa
from ..api_externa import ErrorApiExterna
from ..db import conexion, consultar, ejecutar_filas

registro = logging.getLogger(__name__)

TIPOS: tuple[str, ...] = ("heart-rate", "step-count", "oxygen-saturation", "sleep-duration")


def _a_utc_naive(texto: str) -> datetime:
    """La API entrega offset (+00:00); la base guarda DATETIME naive en UTC."""
    if texto[-1:] in ("z", "Z"):
        texto = texto[:-1] + "+00:00"
    momento = datetime.fromisoformat(texto)
    if momento.tzinfo is None:
        raise ValueError("fecha sin zona horaria")
    try:
        return momento.astimezone(timezone.utc).replace(tzinfo=None)
    except OverflowError as error:  # fechas en el límite del rango de datetime
        raise ValueError("fecha fuera de rango") from error


def normalizar(tipo: str, punto: dict) -> tuple[str, float, str, datetime, str]:
    """Convierte un punto de la API en (tipo, valor, unidad, medido_en_utc_naive, origen_id).

    Lanza ValueError si al punto le falta algo esperado: el llamador lo descarta.
    """
    if tipo not in TIPOS:
        raise ValueError(f"tipo desconocido: {tipo}")
    try:
        medicion = punto["body"][tipo.replace("-", "_")]
        valor = float(medicion["value"])
        unidad = str(medicion["unit"])
        medido_en = _a_utc_naive(punto["body"]["effective_time_frame"]["date_time"])
        origen_id = str(punto["header"]["id"])
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"punto mal formado: {error!r}") from error
    # DECIMAL(8,2): se deja margen para que el redondeo no salga de rango.
    if not math.isfinite(valor) or abs(valor) >= 999_999.99:
        raise ValueError("valor fuera de rango")
    # Ventana razonable: INSERT no debe recibir fechas absurdas.
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    if not ahora - timedelta(days=365) <= medido_en <= ahora + timedelta(days=1):
        raise ValueError("fecha fuera de la ventana aceptada")
    if not unidad or len(unidad) > 20 or not origen_id or len(origen_id) > 64:
        raise ValueError("unidad o id inválidos")
    return tipo, valor, unidad, medido_en, origen_id


def _puntos(tipo: str, paciente_id: int, dias: int) -> list:
    respuesta = api_externa.get(
        api_externa.url("dataPoints"),
        params={"schema": tipo, "usuario": str(paciente_id), "dias": dias},
    )
    if respuesta.status_code != 200:
        raise ErrorApiExterna(f"La API externa respondió {respuesta.status_code}")
    try:
        datos = respuesta.json()
    except ValueError as error:
        raise ErrorApiExterna("La API externa devolvió JSON inválido") from error
    if not isinstance(datos, list):
        raise ErrorApiExterna("La API externa devolvió un formato inesperado")
    return datos


def sincronizar_paciente(paciente_id: int, dias: int = 7) -> int:
    """Inserta métricas nuevas (idempotente por origen_id). No hace commit; el llamador confirma.

    Primero se consulta y normaliza todo (sin tocar la base) y después se escribe en una ráfaga
    corta: así los bloqueos de fila no quedan abiertos durante las llamadas HTTP externas.
    """
    filas = []
    for tipo in TIPOS:
        for punto in _puntos(tipo, paciente_id, dias):
            try:
                filas.append(normalizar(tipo, punto))
            except ValueError as error:
                # Un punto malo no debe tumbar la sincronización completa.
                registro.warning("Punto descartado (paciente %s, %s): %s", paciente_id, tipo, error)
    nuevas = 0
    for fila in filas:
        # ON DUPLICATE KEY solo absorbe duplicados; INSERT IGNORE ocultaría también errores de datos.
        nuevas += _insertar(paciente_id, fila)
    ejecutar_filas(
        "UPDATE dispositivos SET ultima_sincronizacion = %s WHERE paciente_id = %s",
        (datetime.now(timezone.utc).replace(tzinfo=None), paciente_id),
    )
    return nuevas


def _insertar(paciente_id: int, fila: tuple) -> int:
    """1 si la fila es nueva, 0 si ya existía."""
    cursor = conexion().cursor()
    try:
        cursor.execute(
            "INSERT INTO metricas (paciente_id, tipo, valor, unidad, medido_en, origen_id) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE id = id",
            (paciente_id, *fila),
        )
        # lastrowid solo cambia con una inserción real (en duplicado queda en el id existente o 0).
        return 1 if cursor.rowcount == 1 and cursor.lastrowid else 0
    finally:
        cursor.close()


def pacientes_con_dispositivo() -> list[int]:
    filas = consultar(
        "SELECT d.paciente_id FROM dispositivos d JOIN cuentas c ON c.id = d.paciente_id "
        "WHERE c.rol = 'paciente' AND c.estado = 'activo' ORDER BY d.paciente_id"
    )
    return [f["paciente_id"] for f in filas]


MAX_METRICAS = 1000


def _iso(momento: datetime) -> str:
    """Los DATETIME se guardan naive en UTC: se serializan con Z."""
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def listar_metricas(paciente_id: int, tipo: str | None, dias: int) -> list[dict]:
    """Métricas del paciente en los últimos `dias`, más recientes primero (compartido con consultas)."""
    desde = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=dias)
    sql = "SELECT id, tipo, valor, unidad, medido_en FROM metricas WHERE paciente_id = %s AND medido_en >= %s"
    params: tuple = (paciente_id, desde)
    if tipo:
        sql += " AND tipo = %s"
        params += (tipo,)
    sql += " ORDER BY medido_en DESC, id DESC LIMIT %s"
    filas = consultar(sql, params + (MAX_METRICAS,))
    return [
        {
            "id": f["id"],
            "tipo": f["tipo"],
            "valor": float(f["valor"]),
            "unidad": f["unidad"],
            "medido_en": _iso(f["medido_en"]),
        }
        for f in filas
    ]


def resumen_metricas(paciente_id: int) -> dict:
    """Última lectura de cada tipo (None si no hay)."""
    salida = {}
    for tipo in TIPOS:
        f = consultar(
            "SELECT valor, unidad, medido_en FROM metricas WHERE paciente_id = %s AND tipo = %s "
            "ORDER BY medido_en DESC, id DESC LIMIT 1",
            (paciente_id, tipo),
            uno=True,
        )
        salida[tipo] = (
            {"valor": float(f["valor"]), "unidad": f["unidad"], "medido_en": _iso(f["medido_en"])} if f else None
        )
    return salida
