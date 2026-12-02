"""Guardado seguro de imágenes subidas (foto de la tarjeta profesional)."""
import re
from pathlib import Path
from uuid import uuid4

from flask import abort, current_app
from werkzeug.datastructures import FileStorage

MAX_BYTES = 2 * 1024 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_NOMBRE = re.compile(r"^[0-9a-f]{32}\.(png|jpg)$")


def guardar_imagen(archivo: FileStorage) -> str:
    """Valida por magic bytes (no por extensión ni Content-Type) y guarda con nombre UUID."""
    flujo = archivo.stream
    cabecera = flujo.read(8)
    if cabecera == _PNG:
        extension = "png"
    elif cabecera.startswith(_JPEG):
        extension = "jpg"
    else:
        abort(400, description="La foto debe ser una imagen JPG o PNG válida.")

    flujo.seek(0, 2)
    if flujo.tell() > MAX_BYTES:
        abort(413, description="La foto no puede superar 2 MB.")
    flujo.seek(0)

    directorio = Path(current_app.config["UPLOAD_DIR"])
    directorio.mkdir(parents=True, exist_ok=True)
    nombre = f"{uuid4().hex}.{extension}"
    archivo.save(directorio / nombre)
    return nombre


def guardar_bytes(datos: bytes, extension: str) -> str:
    """Guarda bytes ya en memoria (datos semilla). Valida los magic bytes igual que `guardar_imagen`."""
    if extension == "png" and datos.startswith(_PNG):
        pass
    elif extension == "jpg" and datos.startswith(_JPEG):
        pass
    else:
        raise ValueError("Los bytes no corresponden a una imagen PNG o JPG válida.")
    if len(datos) > MAX_BYTES:
        raise ValueError("La imagen no puede superar 2 MB.")
    directorio = Path(current_app.config["UPLOAD_DIR"])
    directorio.mkdir(parents=True, exist_ok=True)
    nombre = f"{uuid4().hex}.{extension}"
    (directorio / nombre).write_bytes(datos)
    return nombre


def ruta_imagen(nombre: str) -> Path:
    """El nombre viene de la base, pero se valida igual para impedir path traversal."""
    if not isinstance(nombre, str) or not _NOMBRE.match(nombre):
        abort(404, description="Archivo no encontrado.")
    return Path(current_app.config["UPLOAD_DIR"]) / nombre


def borrar_imagen(nombre: str) -> None:
    """Limpieza best-effort cuando el registro falla después de guardar la foto."""
    try:
        ruta_imagen(nombre).unlink(missing_ok=True)
    except OSError:
        current_app.logger.warning("No se pudo borrar el archivo huérfano %s", nombre)
