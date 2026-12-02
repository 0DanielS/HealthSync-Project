"""Consultas virtuales: franjas, reserva atómica con cobro, consentimiento, notas e historial."""
import logging
from datetime import datetime, timedelta, timezone

import mysql.connector
from flask import Blueprint, abort, jsonify, request, session

from . import validacion
from .correo import enviar
from .db import conexion, confirmar, consultar, ejecutar, ejecutar_filas
from .seguridad import cuenta_activa_requerida, login_requerido, rol_requerido
from .servicios import creditos
from .servicios.wearables import TIPOS, listar_metricas, resumen_metricas

registro = logging.getLogger(__name__)
bp = Blueprint("consultas", __name__, url_prefix="/api/consultas")

DURACION = timedelta(minutes=30)
MAX_DIAGNOSTICO = 255
MAX_NOTAS = 5000
# Las franjas se publican con poca antelación; el tope además evita fechas fuera del rango de datetime.
HORIZONTE_FRANJAS = timedelta(days=90)

_SELECT_CITA = (
    "SELECT ci.id, ci.franja_id, ci.paciente_id, ci.profesional_id, ci.inicio_cita, ci.fin_cita, ci.costo, "
    "ci.estado, ci.consentimiento_metricas, ci.diagnostico, ci.notas, "
    "pa.nombre AS nombre_paciente, pr.nombre AS nombre_profesional "
    "FROM citas ci JOIN cuentas pa ON pa.id = ci.paciente_id JOIN cuentas pr ON pr.id = ci.profesional_id "
)


def _ahora() -> datetime:
    """Los DATETIME de la base son naive en UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(momento: datetime | None) -> str | None:
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ") if momento else None


def _cita_json(f: dict, yo: int) -> dict:
    """Cita vista por `yo`: la contraparte es la otra persona."""
    es_paciente = f["paciente_id"] == yo
    return {
        "id": f["id"],
        "inicio": _iso(f["inicio_cita"]),
        "fin": _iso(f["fin_cita"]),
        "estado": f["estado"],
        "costo": f["costo"],
        "diagnostico": f["diagnostico"],
        "notas": f["notas"],
        "consentimiento_metricas": bool(f["consentimiento_metricas"]),
        "contraparte": {
            "id": f["profesional_id"] if es_paciente else f["paciente_id"],
            "nombre": f["nombre_profesional"] if es_paciente else f["nombre_paciente"],
        },
    }


def _obtener_cita(cita_id: int, bloquear: bool = False) -> dict | None:
    sufijo = " FOR UPDATE OF ci" if bloquear else ""
    return consultar(_SELECT_CITA + "WHERE ci.id = %s" + sufijo, (cita_id,), uno=True)


# ------------------------------------------------------------ Profesional
@bp.put("/tarifa")
@rol_requerido("profesional")
def fijar_tarifa():
    cuenta_activa_requerida()
    tarifa = validacion.entero(validacion.cuerpo(), "tarifa", minimo=1, maximo=500)
    # Se bloquea cuentas antes que perfiles, igual que reservar, para evitar un ciclo S/X entre ambas.
    consultar("SELECT id FROM cuentas WHERE id = %s FOR UPDATE", (session["id_cuenta"],), uno=True)
    # Upsert: un UPDATE devolvería 0 filas si la tarifa no cambia.
    ejecutar(
        "INSERT INTO perfiles_profesionales (cuenta_id, tarifa) VALUES (%s, %s) "
        "ON DUPLICATE KEY UPDATE tarifa = VALUES(tarifa)",
        (session["id_cuenta"], tarifa),
    )
    confirmar()
    return jsonify(tarifa=tarifa)


@bp.get("/franjas")
@rol_requerido("profesional")
def mis_franjas():
    cuenta_activa_requerida()
    filas = consultar(
        "SELECT id, inicio, fin, estado FROM franjas WHERE profesional_id = %s AND inicio > %s ORDER BY inicio",
        (session["id_cuenta"], _ahora()),
    )
    return jsonify(
        franjas=[{"id": f["id"], "inicio": _iso(f["inicio"]), "fin": _iso(f["fin"]), "estado": f["estado"]} for f in filas]
    )


@bp.post("/franjas")
@rol_requerido("profesional")
def crear_franja():
    cuenta_activa_requerida()
    inicio = validacion.fecha_hora_utc(validacion.cuerpo(), "inicio")
    if inicio.minute not in (0, 30) or inicio.second or inicio.microsecond:
        abort(400, description="El campo 'inicio' debe caer en minuto 0 o 30 y sin segundos.")
    if inicio <= _ahora():
        abort(400, description="El campo 'inicio' debe estar en el futuro.")
    if inicio > _ahora() + HORIZONTE_FRANJAS:
        abort(400, description="El campo 'inicio' no puede superar los 90 días a futuro.")
    fin = inicio + DURACION
    try:
        id_franja = ejecutar(
            "INSERT INTO franjas (profesional_id, inicio, fin) VALUES (%s, %s, %s)",
            (session["id_cuenta"], inicio, fin),
        )
        confirmar()
    except mysql.connector.IntegrityError:
        # UNIQUE (profesional_id, inicio): la franja ya existe.
        conexion().rollback()
        return jsonify(error="Ya existe una franja con ese inicio."), 409
    except Exception:
        conexion().rollback()
        raise
    return jsonify(franja={"id": id_franja, "inicio": _iso(inicio), "fin": _iso(fin), "estado": "libre"}), 201


@bp.delete("/franjas/<int:id_franja>")
@rol_requerido("profesional")
def borrar_franja(id_franja: int):
    cuenta_activa_requerida()
    try:
        franja = consultar(
            "SELECT id, estado FROM franjas WHERE id = %s AND profesional_id = %s FOR UPDATE",
            (id_franja, session["id_cuenta"]),
            uno=True,
        )
        if not franja:
            abort(404, description="Franja no encontrada.")
        if franja["estado"] != "libre":
            abort(409, description="La franja está reservada.")
        ejecutar_filas("DELETE FROM franjas WHERE id = %s", (id_franja,))
        confirmar()
    except Exception:
        # También cubre los abort(): se libera el bloqueo antes de responder.
        conexion().rollback()
        raise
    return "", 204


# --------------------------------------------------------------- Paciente
@bp.get("/profesionales")
@rol_requerido("paciente")
def profesionales():
    cuenta_activa_requerida()
    profs = consultar(
        "SELECT c.id, c.nombre, p.especialidad, COALESCE(p.tarifa, 20) AS tarifa FROM cuentas c "
        "LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.rol = 'profesional' AND c.estado = 'activo' ORDER BY c.nombre, c.id"
    )
    libres = consultar(
        "SELECT f.id, f.profesional_id, f.inicio, f.fin FROM franjas f "
        "JOIN cuentas c ON c.id = f.profesional_id AND c.estado = 'activo' "
        "WHERE f.estado = 'libre' AND f.inicio > %s ORDER BY f.inicio",
        (_ahora(),),
    )
    por_prof: dict[int, list[dict]] = {}
    for f in libres:
        por_prof.setdefault(f["profesional_id"], []).append(
            {"id": f["id"], "inicio": _iso(f["inicio"]), "fin": _iso(f["fin"])}
        )
    return jsonify(
        profesionales=[
            {
                "id": p["id"],
                "nombre": p["nombre"],
                "especialidad": p["especialidad"],
                "tarifa": p["tarifa"],
                "franjas": por_prof.get(p["id"], []),
            }
            for p in profs
        ]
    )


@bp.post("/citas")
@rol_requerido("paciente")
def reservar():
    cuenta = cuenta_activa_requerida()
    datos = validacion.cuerpo()
    franja_id = validacion.entero(datos, "franja_id", minimo=1, maximo=2**63 - 1)
    consentimiento_inicial = validacion.booleano(datos, "consentimiento_metricas")
    paciente_id = cuenta["id"]
    try:
        # Orden de bloqueos: franja -> cuenta del paciente (el mismo que usa cancelar).
        franja = consultar(
            "SELECT id, profesional_id, inicio, fin, estado FROM franjas WHERE id = %s FOR UPDATE",
            (franja_id,),
            uno=True,
        )
        if not franja:
            abort(404, description="Franja no encontrada.")
        if franja["estado"] != "libre" or franja["inicio"] <= _ahora():
            abort(409, description="La franja ya no está disponible.")
        # Se bloquean paciente y profesional en orden de id: el INSERT de la cita y del movimiento
        # toma bloqueos FK sobre la cuenta del profesional y chocaría con una transferencia concurrente.
        creditos.bloquear([paciente_id, franja["profesional_id"]])
        # Lectura con bloqueo (FOR SHARE = lectura actual): una SELECT normal usaría el snapshot de la
        # transacción y podría cobrar una tarifa vieja o ignorar una suspensión. Orden global: cuentas -> perfiles.
        prof = consultar(
            "SELECT c.nombre, c.email, c.estado, COALESCE(p.tarifa, 20) AS tarifa FROM cuentas c "
            "LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id WHERE c.id = %s FOR SHARE",
            (franja["profesional_id"],),
            uno=True,
        )
        if not prof or prof["estado"] != "activo":
            abort(409, description="El profesional no está disponible.")
        tarifa = prof["tarifa"]  # se congela en la cita; cambios posteriores de tarifa no la afectan
        cita_id = ejecutar(
            "INSERT INTO citas (franja_id, paciente_id, profesional_id, inicio_cita, fin_cita, costo, estado, "
            "consentimiento_metricas) VALUES (%s, %s, %s, %s, %s, %s, 'confirmada', %s)",
            (
                franja_id,
                paciente_id,
                franja["profesional_id"],
                franja["inicio"],
                franja["fin"],
                tarifa,
                consentimiento_inicial,
            ),
        )
        creditos.mover(paciente_id, -tarifa, "consulta", contraparte_id=franja["profesional_id"], cita_id=cita_id)
        ejecutar("UPDATE franjas SET estado = 'reservada' WHERE id = %s", (franja_id,))
        confirmar()
    except creditos.SaldoInsuficiente:
        conexion().rollback()
        return jsonify(error="Saldo insuficiente."), 409
    except Exception:
        conexion().rollback()
        raise

    cita = _cita_json(_obtener_cita(cita_id), paciente_id)
    fecha = _iso(franja["inicio"])
    # Los correos salen después del commit: una falla de SMTP no deshace la reserva (enviar() no lanza).
    enviar(
        cuenta["email"],
        "Cita confirmada",
        f"Su consulta con {prof['nombre']} quedó confirmada para {fecha}. Costo: {tarifa} créditos.",
    )
    enviar(prof["email"], "Nueva cita", f"{cuenta['nombre']} reservó una consulta con usted para {fecha}.")
    return jsonify(cita=cita), 201


@bp.post("/citas/<int:cita_id>/cancelar")
@rol_requerido("paciente")
def cancelar(cita_id: int):
    yo = cuenta_activa_requerida()["id"]
    try:
        previa = consultar("SELECT franja_id FROM citas WHERE id = %s", (cita_id,), uno=True)
        # Mismo orden que reservar (franja primero): evita un deadlock con una reserva simultánea.
        if previa and previa["franja_id"]:
            consultar("SELECT id FROM franjas WHERE id = %s FOR UPDATE", (previa["franja_id"],), uno=True)
        cita = _obtener_cita(cita_id, bloquear=True)
        if not cita:
            abort(404, description="Cita no encontrada.")
        if cita["paciente_id"] != yo:
            abort(403, description="No es su cita.")
        if cita["estado"] != "confirmada":
            abort(409, description="Solo se cancelan citas confirmadas.")
        if cita["inicio_cita"] <= _ahora():
            abort(409, description="La cita ya comenzó.")
        creditos.bloquear([yo, cita["profesional_id"]])  # orden de id, igual que reservar
        if cita["costo"] > 0:  # mover() trata 0 filas afectadas como saldo insuficiente
            creditos.mover(yo, cita["costo"], "reembolso", contraparte_id=cita["profesional_id"], cita_id=cita_id)
        # franja_id = NULL libera el UNIQUE de citas.franja_id para que la franja se reserve de nuevo.
        ejecutar("UPDATE citas SET estado = 'cancelada', franja_id = NULL WHERE id = %s", (cita_id,))
        if cita["franja_id"]:
            ejecutar("UPDATE franjas SET estado = 'libre' WHERE id = %s", (cita["franja_id"],))
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return jsonify(cita=_cita_json(_obtener_cita(cita_id), yo))


@bp.put("/citas/<int:cita_id>/consentimiento")
@rol_requerido("paciente")
def consentimiento(cita_id: int):
    yo = cuenta_activa_requerida()["id"]
    valor = validacion.booleano(validacion.cuerpo(), "consentimiento_metricas")
    cita = _obtener_cita(cita_id)
    if not cita:
        abort(404, description="Cita no encontrada.")
    if cita["paciente_id"] != yo:
        abort(403, description="No es su cita.")
    if cita["estado"] == "cancelada":
        abort(409, description="La cita está cancelada.")
    ejecutar("UPDATE citas SET consentimiento_metricas = %s WHERE id = %s", (valor, cita_id))
    confirmar()
    return jsonify(cita=_cita_json(_obtener_cita(cita_id), yo))


# ------------------------------------------------------------ Profesional
@bp.get("/citas/<int:cita_id>/metricas")
@rol_requerido("profesional")
def metricas_paciente(cita_id: int):
    yo = cuenta_activa_requerida()["id"]
    cita = _obtener_cita(cita_id)
    if not cita:
        abort(404, description="Cita no encontrada.")
    if cita["profesional_id"] != yo:
        abort(403, description="No es su cita.")
    # El consentimiento se lee fresco en cada petición: revocarlo corta el acceso de inmediato.
    if cita["estado"] == "cancelada" or not cita["consentimiento_metricas"]:
        abort(403, description="El paciente no dio su consentimiento.")
    tipo = validacion.opcion(request.args, "tipo", TIPOS) if "tipo" in request.args else None
    dias = validacion.entero(request.args, "dias", minimo=1, maximo=30) if "dias" in request.args else 7
    paciente = cita["paciente_id"]
    return jsonify(metricas=listar_metricas(paciente, tipo, dias), resumen=resumen_metricas(paciente))


@bp.put("/citas/<int:cita_id>/notas")
@rol_requerido("profesional")
def notas(cita_id: int):
    yo = cuenta_activa_requerida()["id"]
    datos = validacion.cuerpo()
    # Solo se actualizan los campos presentes: un {"completar": true} no debe borrar lo ya guardado.
    diagnostico = (
        validacion.texto(datos, "diagnostico", max_len=MAX_DIAGNOSTICO, obligatorio=False)
        if "diagnostico" in datos
        else None
    )
    texto_notas = (
        validacion.texto(datos, "notas", max_len=MAX_NOTAS, obligatorio=False, multilinea=True)
        if "notas" in datos
        else None
    )
    completar = validacion.booleano(datos, "completar")
    try:
        cita = _obtener_cita(cita_id, bloquear=True)
        if not cita:
            abort(404, description="Cita no encontrada.")
        if cita["profesional_id"] != yo:
            abort(403, description="No es su cita.")
        if cita["estado"] != "confirmada":
            abort(409, description="Solo se editan notas de citas confirmadas.")
        # No se puede cerrar una consulta que no ha empezado: bloquearía la cancelación y el reembolso.
        if completar and cita["inicio_cita"] > _ahora():
            abort(409, description="La cita aún no ha comenzado.")
        if "diagnostico" in datos:
            cita["diagnostico"] = diagnostico or None
        if "notas" in datos:
            cita["notas"] = texto_notas or None
        ejecutar(
            "UPDATE citas SET diagnostico = %s, notas = %s, estado = %s WHERE id = %s",
            (cita["diagnostico"], cita["notas"], "completada" if completar else "confirmada", cita_id),
        )
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return jsonify(cita=_cita_json(_obtener_cita(cita_id), yo))


# --------------------------------------------------------------- Historial
@bp.get("/citas")
@login_requerido
def historial():
    cuenta = cuenta_activa_requerida()
    if cuenta["rol"] not in ("paciente", "profesional"):
        abort(403)
    # La columna sale de dos valores fijos, nunca de la entrada.
    campo = "paciente_id" if cuenta["rol"] == "paciente" else "profesional_id"
    filas = consultar(
        _SELECT_CITA + f"WHERE ci.{campo} = %s ORDER BY ci.inicio_cita DESC, ci.id DESC LIMIT 200",
        (cuenta["id"],),
    )
    return jsonify(citas=[_cita_json(f, cuenta["id"]) for f in filas])


@bp.get("/citas/<int:cita_id>")
@login_requerido
def detalle(cita_id: int):
    yo = cuenta_activa_requerida()["id"]
    cita = _obtener_cita(cita_id)
    # 404 (no 403) para ajenos: no se revela que la cita existe.
    if not cita or yo not in (cita["paciente_id"], cita["profesional_id"]):
        abort(404, description="Cita no encontrada.")
    return jsonify(cita=_cita_json(cita, yo))
