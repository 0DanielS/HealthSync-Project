"""Validación de entrada. Toda función rechaza con 400 y un mensaje que nombra el campo."""
import math
import re
from datetime import date, datetime, timezone
from typing import Iterable

from flask import abort, request

_ENTERO = re.compile(r"^-?\d+$")
_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Offset obligatorio: sin él la hora sería ambigua y no se puede pasar a UTC.
_CON_ZONA = re.compile(r"(Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)
# Caracteres de control: rompen cabeceras de correo (asunto, destinatario) y registros de log.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_CONTROL_SIN_SALTOS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Una sola dirección: sin separadores de destinatarios, comillas, paréntesis ni espacios.
_EMAIL = re.compile(r'^[^@\s,;<>"()\[\]\\]+@[^@\s,;<>"()\[\]\\]+\.[^@\s,;<>"()\[\]\\]+$')


def _rechazar(campo: str, motivo: str):
    abort(400, description=f"El campo '{campo}' {motivo}.")


def cuerpo() -> dict:
    """Cuerpo JSON como dict. Los formularios se rechazan: un <form> de otro sitio no puede enviar JSON."""
    if not request.is_json:
        abort(415, description="Se esperaba JSON.")
    datos = request.get_json(silent=True)
    # JSON mal formado o que no es un objeto (lista, número...): se rechaza en vez de ignorarlo.
    if not isinstance(datos, dict):
        abort(400, description="Cuerpo de la petición inválido.")
    return datos


def cuerpo_multipart() -> dict:
    """Solo para el registro, que sube una foto: acepta multipart además de JSON."""
    if request.is_json:
        return cuerpo()
    if request.mimetype != "multipart/form-data":
        abort(415, description="Se esperaba JSON o multipart.")
    return request.form.to_dict()


def texto(
    datos: dict, campo: str, *, max_len: int, obligatorio: bool = True, min_len: int = 0, multilinea: bool = False
) -> str:
    valor = datos.get(campo)
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        _rechazar(campo, "debe ser texto")
    # Con multilinea se permiten \n, \r y \t (notas clínicas); el resto de controles siempre se rechaza.
    if (_CONTROL_SIN_SALTOS if multilinea else _CONTROL).search(valor):
        _rechazar(campo, "no puede contener caracteres de control")
    valor = valor.strip()
    if not valor:
        if obligatorio:
            _rechazar(campo, "es obligatorio")
        return ""
    if len(valor) < min_len:
        _rechazar(campo, f"debe tener al menos {min_len} caracteres")
    if len(valor) > max_len:
        _rechazar(campo, f"no puede superar {max_len} caracteres")
    return valor


# Contraseñas que cumplen la longitud y la mezcla pero encabezan los diccionarios de ataque.
_CLAVES_COMUNES = frozenset(
    {
        "password1234",
        "password12345",
        "contrasena123",
        "contraseña123",
        "qwerty123456",
        "qwertyuiop123",
        "123456789abc",
        "abc123456789",
        "administrador1",
        "healthsync123",
        "healthsync2026",
        "1q2w3e4r5t6y",
    }
)
_MIN_CARACTERES_DISTINTOS = 5


def password(datos: dict, campo: str = "password", *, min_len: int = 12, max_len: int = 128) -> str:
    """Política de contraseñas nuevas: 12 caracteres o más, con letras y números, y no trivial.

    Nunca hace strip: el login compara el valor tal cual y los espacios cuentan como carácter.
    """
    valor = datos.get(campo)
    if not isinstance(valor, str):
        _rechazar(campo, "debe ser texto")
    if len(valor) < min_len:
        _rechazar(campo, f"debe tener al menos {min_len} caracteres")
    if len(valor) > max_len:
        _rechazar(campo, f"no puede superar {max_len} caracteres")
    if not any(c.isalpha() for c in valor) or not any(c.isdigit() for c in valor):
        _rechazar(campo, "debe combinar letras y números")
    if valor.lower() in _CLAVES_COMUNES or len(set(valor)) < _MIN_CARACTERES_DISTINTOS:
        _rechazar(campo, "es demasiado común o repetitiva")
    return valor


def entero(datos: dict, campo: str, *, minimo: int, maximo: int) -> int:
    valor = datos.get(campo)
    # bool es subclase de int: se excluye para que True no cuente como 1.
    if isinstance(valor, bool):
        _rechazar(campo, "debe ser un entero")
    if isinstance(valor, str) and _ENTERO.match(valor.strip()):
        valor = int(valor.strip())
    if not isinstance(valor, int):
        _rechazar(campo, "debe ser un entero")
    if not minimo <= valor <= maximo:
        _rechazar(campo, f"debe estar entre {minimo} y {maximo}")
    return valor


def numero(datos: dict, campo: str, *, minimo: float, maximo: float) -> float:
    valor = datos.get(campo)
    if isinstance(valor, bool):
        _rechazar(campo, "debe ser un número")
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        _rechazar(campo, "debe ser un número")
    # float("nan") e "inf" se convierten sin error y romperían las comparaciones.
    if not math.isfinite(valor):
        _rechazar(campo, "debe ser un número finito")
    if not minimo <= valor <= maximo:
        _rechazar(campo, f"debe estar entre {minimo} y {maximo}")
    return valor


def booleano(datos: dict, campo: str, por_defecto: bool = False) -> bool:
    valor = datos.get(campo)
    if valor is None or valor == "":
        return por_defecto
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str):
        texto_norm = valor.strip().lower()
        if texto_norm in ("true", "1"):
            return True
        if texto_norm in ("false", "0"):
            return False
    _rechazar(campo, "debe ser verdadero o falso")


def opcion(datos: dict, campo: str, opciones: Iterable[str]) -> str:
    permitidas = list(opciones)
    valor = datos.get(campo)
    if not isinstance(valor, str) or valor not in permitidas:
        _rechazar(campo, f"debe ser uno de: {', '.join(permitidas)}")
    return valor


def fecha(datos: dict, campo: str) -> date:
    valor = datos.get(campo)
    if not isinstance(valor, str) or not _FECHA.match(valor.strip()):
        _rechazar(campo, "debe tener formato AAAA-MM-DD")
    try:
        return date.fromisoformat(valor.strip())
    except ValueError:
        _rechazar(campo, "no es una fecha válida")


def fecha_hora_utc(datos: dict, campo: str) -> datetime:
    """ISO 8601 con Z u offset; se devuelve naive en UTC, como se guarda en la base."""
    valor = datos.get(campo)
    if not isinstance(valor, str) or not _CON_ZONA.search(valor.strip()):
        _rechazar(campo, "debe ser fecha y hora ISO 8601 con Z u offset")
    texto_iso = valor.strip()
    if texto_iso[-1] in "zZ":
        texto_iso = texto_iso[:-1] + "+00:00"
    try:
        momento = datetime.fromisoformat(texto_iso)
    except ValueError:
        _rechazar(campo, "no es una fecha y hora válida")
    if momento.tzinfo is None:
        _rechazar(campo, "debe incluir zona horaria")
    return momento.astimezone(timezone.utc).replace(tzinfo=None)


def email(datos: dict, campo: str = "email") -> str:
    valor = datos.get(campo)
    if not isinstance(valor, str):
        _rechazar(campo, "debe ser texto")
    valor = valor.strip().lower()
    if not _EMAIL.match(valor) or _CONTROL.search(valor):
        _rechazar(campo, "no es un correo válido")
    if len(valor) > 254:
        _rechazar(campo, "no puede superar 254 caracteres")
    return valor
