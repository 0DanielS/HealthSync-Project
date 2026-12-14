"""Datos semilla. Se ejecuta en cada `docker compose up` (servicio "seed").

Crea el administrador (ADMIN_EMAIL / ADMIN_PASSWORD) y las cuentas de prueba de
casos/<caso>/caso.json (todas con SEED_PASSWORD), más perfiles, saldos, franjas,
wearables, un historial y una alerta para que el grupo auditor pruebe cada
módulo sin inventar datos.

Todas las funciones son idempotentes: cada una comprueba antes de insertar y
devuelve cuántas filas nuevas creó, así una segunda ejecución imprime ceros.
Los datos son ficticios (correos .test, tarjetas "TP-xxxx").
"""
import base64
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import mysql.connector

from . import create_app
from .api_externa import ErrorApiExterna
from .config import cargar_caso, parametros_db, secreto
from .db import confirmar, consultar, conexion, ejecutar, ejecutar_filas
from .seguridad import hash_password
from .servicios import archivos, creditos, cuentas, wearables

registro = logging.getLogger(__name__)

# PNG válido de 1x1 píxel: pasa la verificación de magic bytes del backend.
PNG_MINIMO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
FECHA_NACIMIENTO_DEFECTO = "1985-01-01"
HORAS_FRANJAS = ((14, 0), (14, 30), (15, 0), (15, 30))
DIAS_FRANJAS = 5


def conectar(intentos: int = 30) -> None:
    """Espera a que la base acepte conexiones (el healthcheck ya la espera, esto es red de seguridad)."""
    for intento in range(1, intentos + 1):
        try:
            mysql.connector.connect(**parametros_db()).close()
            return
        except mysql.connector.Error as error:
            print(f"[seed] Base de datos no disponible (intento {intento}): {error}", flush=True)
            time.sleep(2)
    raise SystemExit("[seed] No fue posible conectarse a la base de datos.")


def _id_por_email(email: str) -> int | None:
    fila = consultar("SELECT id FROM cuentas WHERE email = %s", (email.lower(),), uno=True)
    return fila["id"] if fila else None


def _ahora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def crear_cuenta_admin(nombre: str, email: str, password: str) -> bool:
    """El admin no pasa por activar_cuenta: nace activo (el backfill le asigna código de referido)."""
    if _id_por_email(email):
        return False
    ejecutar(
        "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, email_verificado_en) "
        "VALUES (%s, %s, %s, 'admin', 'activo', UTC_TIMESTAMP())",
        (nombre, email.lower(), hash_password(password)),
    )
    confirmar()
    return True


def sembrar_cuentas(caso: dict, password: str) -> tuple[int, int]:
    """Crea las cuentas como 'pendiente' y activa las de estado final 'activo' vía activar_cuenta.

    Se respeta el orden del JSON: el referidor se activa antes que su referido, así
    recibe los +10 puntos. Devuelve (creadas, activadas).
    """
    creadas = activadas = 0
    for cuenta in caso.get("cuentas_prueba", []):
        email = cuenta["email"].lower()
        id_cuenta = _id_por_email(email)
        if id_cuenta is None:
            referidor = _id_por_email(cuenta["referido_por"]) if cuenta.get("referido_por") else None
            id_cuenta = ejecutar(
                # Las cuentas de la semilla son ficticias (.test): nacen con el correo ya verificado.
                "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento, referido_por, "
                "email_verificado_en) VALUES (%s, %s, %s, %s, 'pendiente', %s, %s, UTC_TIMESTAMP())",
                (
                    cuenta["nombre"],
                    email,
                    hash_password(password),
                    cuenta["rol"],
                    cuenta.get("fecha_nacimiento", FECHA_NACIMIENTO_DEFECTO),
                    referidor,
                ),
            )
            confirmar()
            creadas += 1
        else:
            # Cuentas de volúmenes anteriores: solo se completa la fecha si falta.
            ejecutar_filas(
                "UPDATE cuentas SET fecha_nacimiento = %s WHERE id = %s AND fecha_nacimiento IS NULL",
                (cuenta.get("fecha_nacimiento", FECHA_NACIMIENTO_DEFECTO), id_cuenta),
            )
            confirmar()
        if cuenta.get("estado", "activo") == "activo":
            activadas += cuentas.activar_cuenta(id_cuenta, enviar_correo=False)
    return creadas, activadas


def rellenar_codigos_referido() -> int:
    """Cuentas activas creadas antes de existir los códigos de referido reciben uno."""
    pendientes = consultar("SELECT id FROM cuentas WHERE estado = 'activo' AND codigo_referido IS NULL")
    for fila in pendientes:
        ejecutar_filas(
            "UPDATE cuentas SET codigo_referido = %s WHERE id = %s AND codigo_referido IS NULL",
            (cuentas.generar_codigo_referido(), fila["id"]),
        )
        confirmar()
    return len(pendientes)


def sembrar_perfiles(caso: dict) -> int:
    """Inserta o completa perfiles profesionales sin pisar cambios hechos después (COALESCE)."""
    tocados = 0
    for cuenta in caso.get("cuentas_prueba", []):
        perfil = cuenta.get("perfil")
        id_cuenta = _id_por_email(cuenta["email"])
        if not perfil or id_cuenta is None:
            continue
        existente = consultar(
            "SELECT numero_tarjeta, especialidad, foto_tarjeta FROM perfiles_profesionales WHERE cuenta_id = %s",
            (id_cuenta,),
            uno=True,
        )
        foto = existente["foto_tarjeta"] if existente else None
        completo = existente and existente["numero_tarjeta"] and existente["especialidad"]
        if completo and (foto or not perfil.get("con_foto")):
            continue
        if perfil.get("con_foto") and not foto:
            foto = archivos.guardar_bytes(PNG_MINIMO, "png")
        # La tarifa solo se fija al crear: un cambio posterior del profesional no se revierte.
        ejecutar(
            "INSERT INTO perfiles_profesionales (cuenta_id, numero_tarjeta, especialidad, foto_tarjeta, tarifa) "
            "VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE "
            "numero_tarjeta = COALESCE(numero_tarjeta, VALUES(numero_tarjeta)), "
            "especialidad = COALESCE(especialidad, VALUES(especialidad)), "
            "foto_tarjeta = COALESCE(foto_tarjeta, VALUES(foto_tarjeta))",
            (id_cuenta, perfil["numero_tarjeta"], perfil["especialidad"], foto, perfil.get("tarifa", 20)),
        )
        confirmar()
        tocados += 1
    return tocados


def sembrar_saldos(caso: dict) -> int:
    """Da el saldo inicial a las cuentas con `saldo`, una sola vez.

    La marca de idempotencia es el movimiento `semilla`; saldo y movimiento van
    en la misma transacción.
    """
    sembradas = 0
    for cuenta in caso.get("cuentas_prueba", []):
        saldo = cuenta.get("saldo")
        id_cuenta = _id_por_email(cuenta["email"])
        if not saldo or id_cuenta is None:
            continue
        if consultar("SELECT 1 AS x FROM movimientos WHERE cuenta_id = %s AND tipo = 'semilla' LIMIT 1", (id_cuenta,), uno=True):
            continue
        try:
            creditos.mover(id_cuenta, saldo, "semilla")
            confirmar()
        except Exception:
            conexion().rollback()
            raise
        sembradas += 1
    return sembradas


def sembrar_franjas() -> int:
    """Franjas de 30 min en los próximos 5 días (desde mañana) para profesional1 y profesional2."""
    nuevas = 0
    manana = _ahora().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    for email in ("profesional1@healthsync.test", "profesional2@healthsync.test"):
        id_prof = _id_por_email(email)
        if id_prof is None:
            continue
        for dia in range(DIAS_FRANJAS):
            for hora, minuto in HORAS_FRANJAS:
                inicio = manana + timedelta(days=dia, hours=hora, minutes=minuto)
                if consultar(
                    "SELECT 1 AS x FROM franjas WHERE profesional_id = %s AND inicio = %s", (id_prof, inicio), uno=True
                ):
                    continue
                ejecutar(
                    "INSERT INTO franjas (profesional_id, inicio, fin) VALUES (%s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE id = id",
                    (id_prof, inicio, inicio + timedelta(minutes=30)),
                )
                nuevas += 1
        confirmar()
    return nuevas


def sembrar_wearables() -> int:
    """Vincula un dispositivo ficticio a paciente1 y paciente2 y sincroniza si aún no tienen métricas."""
    importadas = 0
    for n, email in enumerate(("paciente1@healthsync.test", "paciente2@healthsync.test"), start=1):
        id_pac = _id_por_email(email)
        if id_pac is None:
            continue
        if not consultar("SELECT 1 AS x FROM dispositivos WHERE paciente_id = %s", (id_pac,), uno=True):
            ejecutar(
                "INSERT INTO dispositivos (paciente_id, proveedor, identificador) VALUES (%s, 'FitBand', %s) "
                "ON DUPLICATE KEY UPDATE id = id",
                (id_pac, f"seed-{n}"),
            )
            confirmar()
        if consultar("SELECT 1 AS x FROM metricas WHERE paciente_id = %s LIMIT 1", (id_pac,), uno=True):
            continue
        try:
            importadas += wearables.sincronizar_paciente(id_pac)
            confirmar()
        except ErrorApiExterna as error:
            conexion().rollback()
            registro.warning("[seed] Sincronización de %s omitida: %s", email, error)
    return importadas


def sembrar_historial() -> int:
    """Una cita completada hace 3 días entre paciente1 y profesional1, con su cobro."""
    id_pac = _id_por_email("paciente1@healthsync.test")
    id_prof = _id_por_email("profesional1@healthsync.test")
    if id_pac is None or id_prof is None:
        return 0
    if consultar(
        "SELECT 1 AS x FROM citas WHERE paciente_id = %s AND profesional_id = %s AND estado = 'completada' LIMIT 1",
        (id_pac, id_prof),
        uno=True,
    ):
        return 0
    inicio = _ahora().replace(hour=15, minute=0, second=0, microsecond=0) - timedelta(days=3)
    costo = 20
    try:
        # Sin franja: la cita ya pasó y franja_id admite NULL.
        cita_id = ejecutar(
            "INSERT INTO citas (franja_id, paciente_id, profesional_id, inicio_cita, fin_cita, costo, estado, "
            "consentimiento_metricas, diagnostico, notas) VALUES (NULL, %s, %s, %s, %s, %s, 'completada', TRUE, %s, %s)",
            (
                id_pac,
                id_prof,
                inicio,
                inicio + timedelta(minutes=30),
                costo,
                "Control general sin hallazgos (dato ficticio)",
                "Paciente de ejemplo. Se recomienda actividad física regular y control en 6 meses.",
            ),
        )
        creditos.mover(id_pac, -costo, "consulta", contraparte_id=id_prof, cita_id=cita_id)
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return 1


def sembrar_alertas() -> int:
    """Alerta de ejemplo de paciente1: frecuencia cardíaca mayor a 120, avisando a profesional1."""
    id_pac = _id_por_email("paciente1@healthsync.test")
    id_prof = _id_por_email("profesional1@healthsync.test")
    if id_pac is None or id_prof is None:
        return 0
    if consultar(
        "SELECT 1 AS x FROM alertas WHERE paciente_id = %s AND tipo = 'heart-rate' AND operador = 'mayor' "
        "AND umbral = 120 AND notificar_profesional = TRUE AND profesional_id = %s LIMIT 1",
        (id_pac, id_prof),
        uno=True,
    ):
        return 0
    ejecutar(
        "INSERT INTO alertas (paciente_id, tipo, operador, umbral, notificar_profesional, profesional_id) "
        "VALUES (%s, 'heart-rate', 'mayor', 120, TRUE, %s)",
        (id_pac, id_prof),
    )
    confirmar()
    return 1


def main() -> int:
    caso = cargar_caso()
    # Sin valores por defecto: una cuenta sembrada con una clave pública sería una puerta abierta.
    seed_password = secreto("SEED_PASSWORD", minimo=12)
    admin_password = secreto("ADMIN_PASSWORD", minimo=12)
    conectar()

    app = create_app()
    with app.app_context():
        admin = crear_cuenta_admin(
            "Administrador",
            os.environ.get("ADMIN_EMAIL", "admin@plantilla.test"),
            admin_password,
        )
        creadas, activadas = sembrar_cuentas(caso, seed_password)
        codigos = rellenar_codigos_referido()
        print(
            f"[seed] Cuentas: {creadas + admin} nueva(s), {activadas} activada(s), {codigos} código(s) de referido rellenado(s).",
            flush=True,
        )
        print(f"[seed] Perfiles profesionales: {sembrar_perfiles(caso)} nuevo(s) o completado(s).", flush=True)
        print(f"[seed] Saldos: {sembrar_saldos(caso)} sembrado(s).", flush=True)
        print(f"[seed] Franjas: {sembrar_franjas()} nueva(s).", flush=True)
        print(f"[seed] Wearables: {sembrar_wearables()} métrica(s) importada(s).", flush=True)
        print(f"[seed] Historial: {sembrar_historial()} cita(s) completada(s) nueva(s).", flush=True)
        print(f"[seed] Alertas: {sembrar_alertas()} nueva(s).", flush=True)
        print(f"[seed] Caso '{caso['clave']}' listo.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
