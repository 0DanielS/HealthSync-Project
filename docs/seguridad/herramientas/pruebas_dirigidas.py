#!/usr/bin/env python3
"""Pruebas dinámicas dirigidas contra HealthSync en ejecución (solo instancia local).

Se ejecuta igual antes y después de remediar:
    python3 docs/seguridad/herramientas/pruebas_dirigidas.py --base http://127.0.0.1:8080 \
        --salida docs/seguridad/escaneos/antes/dast-dirigido

Cada prueba imprime [FALLA] si el control falta, [OK] si resiste y [INFO] si solo informa.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

RAIZ = Path(__file__).resolve().parents[3]
CLAVE_FUERTE = "Clave-Segura-2026!"
CREDENCIALES_PUBLICAS = [
    ("admin@plantilla.test", "admin123"),
    ("paciente1@healthsync.test", "prueba123"),
    ("profesional1@healthsync.test", "prueba123"),
]
T = 15
resultados = []


def leer_env() -> dict:
    valores = {}
    for linea in (RAIZ / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in linea and not linea.lstrip().startswith("#"):
            clave, _, valor = linea.partition("=")
            valores[clave.strip()] = valor.strip()
    return valores


def registrar(estado: str, ident: str, titulo: str, detalle: str) -> None:
    resultados.append({"id": ident, "estado": estado, "titulo": titulo, "detalle": detalle})
    print(f"[{estado}] {ident} {titulo}: {detalle}", flush=True)


def compose(*args: str) -> str:
    proceso = subprocess.run(
        ["docker", "compose", "exec", "-T", *args], cwd=RAIZ, capture_output=True, text=True, timeout=60
    )
    return (proceso.stdout + proceso.stderr).strip()


class Cliente:
    def __init__(self, base: str, mailpit: str):
        self.base = base.rstrip("/")
        self.api = self.base + "/api"
        self.mailpit = mailpit.rstrip("/")

    def sesion(self) -> requests.Session:
        s = requests.Session()
        s.verify = False
        return s

    def correo(self, prefijo: str) -> str:
        return f"{prefijo}-{uuid4().hex[:10]}@dast.test"

    def alta_paciente(self, email: str, password: str = CLAVE_FUERTE, **extra) -> requests.Response:
        cuerpo = {
            "nombre": "Prueba DAST",
            "email": email,
            "password": password,
            "rol": "paciente",
            "fecha_nacimiento": "1990-05-10",
            **extra,
        }
        return self.sesion().post(f"{self.api}/auth/registro", json=cuerpo, timeout=T)

    def ingresar(self, email: str, password: str) -> tuple[requests.Session, requests.Response]:
        s = self.sesion()
        return s, s.post(f"{self.api}/auth/ingresar", json={"email": email, "password": password}, timeout=T)

    def verificar_por_correo(self, email: str) -> bool:
        """Simula al dueño legítimo del buzón: toma el enlace de verificación que llegó a Mailpit."""
        for _ in range(10):
            r = requests.get(f"{self.mailpit}/api/v1/search", params={"query": f"to:{email}"}, timeout=T)
            for mensaje in r.json().get("messages", []):
                texto = requests.get(f"{self.mailpit}/api/v1/message/{mensaje['ID']}", timeout=T).json().get("Text", "")
                hallado = re.search(r"token=([A-Za-z0-9_\-]+)", texto)
                if hallado:
                    v = self.sesion().post(f"{self.api}/auth/verificar", json={"token": hallado.group(1)}, timeout=T)
                    return v.status_code == 200
            time.sleep(0.5)
        return False

    def cuenta_legitima(self, prefijo: str) -> tuple[str, requests.Session, bool]:
        """Cuenta de paciente con sesión abierta; devuelve además si hubo que verificar el correo."""
        email = self.correo(prefijo)
        self.alta_paciente(email)
        s, r = self.ingresar(email, CLAVE_FUERTE)
        verifico = False
        if r.status_code != 200:
            verifico = self.verificar_por_correo(email)
            s, r = self.ingresar(email, CLAVE_FUERTE)
        if r.status_code != 200:
            raise RuntimeError(f"No se pudo preparar una cuenta de prueba: {r.status_code} {r.text[:120]}")
        return email, s, verifico


def d01_cabeceras(c: Cliente):
    r = c.sesion().get(c.base + "/", timeout=T)
    esperadas = [
        "Content-Security-Policy",
        "X-Frame-Options",
        "X-Content-Type-Options",
        "Referrer-Policy",
        "Permissions-Policy",
    ]
    ausentes = [h for h in esperadas if h not in r.headers]
    servidor = r.headers.get("Server", "")
    con_version = bool(re.search(r"\d", servidor))
    estado = "FALLA" if ausentes or con_version else "OK"
    registrar(estado, "D-01", "Cabeceras de seguridad en la SPA", f"ausentes={ausentes}; Server='{servidor}'")


def d02_transporte(c: Cliente):
    if c.base.startswith("https://"):
        r = c.sesion().get(c.base + "/", timeout=T)
        hsts = r.headers.get("Strict-Transport-Security")
        registrar("OK" if hsts else "FALLA", "D-02", "Transporte cifrado", f"HTTPS activo; HSTS='{hsts}'")
        return
    r = c.sesion().get(c.base + "/", timeout=T, allow_redirects=False)
    destino = r.headers.get("Location", "")
    if r.status_code in (301, 308) and destino.startswith("https://"):
        registrar("OK", "D-02", "Transporte cifrado", f"HTTP redirige a {destino}")
    else:
        registrar("FALLA", "D-02", "Transporte cifrado", f"la aplicación responde {r.status_code} por HTTP en claro, sin redirección ni HSTS")


def d03_cookie(c: Cliente, s_cookie: str):
    atributos = [a.strip().lower() for a in s_cookie.split(";")[1:]]
    faltan = [a for a in ("secure", "httponly") if a not in atributos]
    if not any(a.startswith("samesite=") for a in atributos):
        faltan.append("samesite")
    registrar("FALLA" if faltan else "OK", "D-03", "Atributos de la cookie de sesión", f"faltan={faltan}; atributos={atributos}")


def d04_credenciales_publicas(c: Cliente):
    aceptadas = []
    for email, clave in CREDENCIALES_PUBLICAS:
        _, r = c.ingresar(email, clave)
        if r.status_code == 200:
            aceptadas.append(f"{email}/{clave} (rol={r.json()['usuario']['rol']})")
    registrar(
        "FALLA" if aceptadas else "OK",
        "D-04",
        "Credenciales por defecto publicadas en el repositorio",
        f"aceptadas={aceptadas}" if aceptadas else "ninguna credencial publicada abre sesión",
    )


def d05_sesion_tras_salir(c: Cliente):
    _, s, _ = c.cuenta_legitima("sesion")
    copia = c.sesion()
    copia.cookies.update(s.cookies.get_dict())
    antes = copia.get(f"{c.api}/auth/yo", timeout=T).status_code
    s.post(f"{c.api}/auth/salir", timeout=T)
    yo = copia.get(f"{c.api}/auth/yo", timeout=T).status_code
    creditos = copia.get(f"{c.api}/creditos", timeout=T).status_code
    registrar(
        "FALLA" if yo == 200 else "OK",
        "D-05",
        "Revocación de la sesión al cerrar sesión",
        f"cookie copiada: antes de salir /auth/yo={antes}; después /auth/yo={yo}, /creditos={creditos}",
    )


def d06_usuario_bd():
    codigo = (
        "from app import create_app\n"
        "from app.db import consultar\n"
        "a = create_app()\n"
        "with a.app_context():\n"
        "    print(consultar('SELECT CURRENT_USER() AS u', uno=True)['u'])\n"
        "    for f in consultar('SHOW GRANTS'):\n"
        "        print(list(f.values())[0])\n"
    )
    salida = compose("backend", "python", "-c", codigo)
    lineas = [x for x in salida.splitlines() if "@" in x or "GRANT" in x]
    usuario = lineas[0] if lineas else "?"
    permisos = " | ".join(x[:150] for x in lineas[1:])
    peligrosos = [p for p in ("ALL PRIVILEGES", "DROP", "SHUTDOWN", "FILE", "SUPER", "CREATE USER") if p in permisos]
    registrar(
        "FALLA" if usuario.startswith("root@") or peligrosos else "OK",
        "D-06",
        "Cuenta de base de datos del backend",
        f"usuario={usuario}; privilegios peligrosos={peligrosos}; grants={permisos[:300]}",
    )


def d07_usuario_contenedores():
    detalle = {}
    for servicio in ("backend", "web", "mock-api", "worker-alertas"):
        salida = compose(servicio, "sh", "-c", "grep -m1 '^Uid:' /proc/1/status")
        campos = salida.split()
        detalle[servicio] = campos[1] if len(campos) > 1 and campos[1].isdigit() else salida[:40]
    como_root = [s for s, uid in detalle.items() if uid == "0"]
    registrar("FALLA" if como_root else "OK", "D-07", "Usuario del proceso principal de cada contenedor", f"uid={detalle}; como root={como_root}")


def d08_politica_contrasenas(c: Cliente):
    aceptadas = []
    for clave in ("12345678", "password", "aaaaaaaa"):
        r = c.alta_paciente(c.correo("clave"), password=clave)
        if r.status_code == 201:
            aceptadas.append(clave)
    registrar("FALLA" if aceptadas else "OK", "D-08", "Política de contraseñas en el registro", f"contraseñas triviales aceptadas={aceptadas}")


def d09_verificacion_correo(c: Cliente):
    email = c.correo("inventado")
    alta = c.alta_paciente(email).status_code
    _, r = c.ingresar(email, CLAVE_FUERTE)
    registrar(
        "FALLA" if r.status_code == 200 else "OK",
        "D-09",
        "Verificación del correo antes de activar la cuenta",
        f"alta con correo inventado={alta}; ingreso sin verificar={r.status_code}",
    )


def d10_granja_referidos(c: Cliente):
    _, s, _ = c.cuenta_legitima("referidor")
    resumen = s.get(f"{c.api}/referidos", timeout=T).json()
    codigos = [c.alta_paciente(c.correo("titere"), codigo_referido=resumen["codigo"]).status_code for _ in range(10)]
    puntos = s.get(f"{c.api}/referidos", timeout=T).json()["puntos"]
    canje = s.post(f"{c.api}/referidos/canjear", timeout=T)
    conteo = {codigo: codigos.count(codigo) for codigo in sorted(set(codigos))}
    registrar(
        "FALLA" if canje.status_code == 200 else "OK",
        "D-10",
        "Granja de referidos con cuentas títere sin verificar",
        f"10 altas con el código -> {conteo}; puntos={puntos}; canje premium={canje.status_code}",
    )


def d11_limite_registros(c: Cliente):
    codigos = [c.alta_paciente(c.correo("serie")).status_code for _ in range(25)]
    conteo = {codigo: codigos.count(codigo) for codigo in sorted(set(codigos))}
    registrar("OK" if 429 in codigos else "FALLA", "D-11", "Límite de registros automatizados por origen", f"25 altas seguidas -> {conteo}")


def d12_enumeracion_registro(c: Cliente):
    email = c.correo("enum")
    primera = c.alta_paciente(email)
    segunda = c.alta_paciente(email)
    distingue = primera.status_code != segunda.status_code
    registrar(
        "FALLA" if distingue else "OK",
        "D-12",
        "Enumeración de cuentas en el registro",
        f"correo nuevo={primera.status_code}; correo ya registrado={segunda.status_code} {segunda.text.strip()[:70]}",
    )


def d13_control_acceso(c: Cliente):
    _, s, _ = c.cuenta_legitima("idor")
    yo = s.get(f"{c.api}/auth/yo", timeout=T).json()["usuario"]["id"]
    ajeno = 1 if yo != 1 else 2
    estados = {
        "GET cuenta ajena": s.get(f"{c.api}/cuentas/{ajeno}", timeout=T).status_code,
        "PUT cuenta ajena": s.put(f"{c.api}/cuentas/{ajeno}", json={"nombre": "x"}, timeout=T).status_code,
        "panel admin": s.get(f"{c.api}/admin/solicitudes", timeout=T).status_code,
        "interno por nginx": s.get(f"{c.api}/internal/alertas/evaluables", timeout=T).status_code,
    }
    abiertos = [k for k, v in estados.items() if v == 200]
    registrar("FALLA" if abiertos else "OK", "D-13", "Control de acceso (IDOR, panel y rutas internas)", f"{estados}")


def d14_csrf(c: Cliente):
    _, s, _ = c.cuenta_legitima("csrf")
    cuerpo = {"email_destino": "paciente2@healthsync.test", "monto": 1}
    ajeno = s.post(f"{c.api}/creditos/transferir", json=cuerpo, headers={"Origin": "https://sitio-ajeno.test"}, timeout=T)
    formulario = s.post(f"{c.api}/creditos/transferir", data=cuerpo, timeout=T)
    ok = ajeno.status_code == 403 and formulario.status_code == 415
    registrar("OK" if ok else "FALLA", "D-14", "Defensa CSRF (origen y tipo de contenido)", f"Origin ajeno={ajeno.status_code}; formulario urlencoded={formulario.status_code}")


def d15_token_interno():
    codigo = (
        "import urllib.request, urllib.error\n"
        "p = urllib.request.Request('http://127.0.0.1:8000/api/internal/profesionales/pendientes',"
        " headers={'X-Internal-Token': 'worker-token'})\n"
        "try:\n"
        "    print(urllib.request.urlopen(p, timeout=5).status)\n"
        "except urllib.error.HTTPError as e:\n"
        "    print(e.code)\n"
    )
    salida = compose("backend", "python", "-c", codigo).splitlines()[-1]
    registrar(
        "FALLA" if salida == "200" else "OK",
        "D-15",
        "Token interno de los robots con el valor público 'worker-token'",
        f"respuesta de /api/internal con el token público={salida}",
    )


def d16_fuerza_bruta(c: Cliente):
    email, s, _ = c.cuenta_legitima("bruta")
    s.post(f"{c.api}/auth/salir", timeout=T)
    inicio = time.monotonic()
    codigos = []
    for i in range(30):
        _, r = c.ingresar(email, f"incorrecta-{i}")
        codigos.append(r.status_code)
    duracion = time.monotonic() - inicio
    _, final = c.ingresar(email, CLAVE_FUERTE)
    conteo = {codigo: codigos.count(codigo) for codigo in sorted(set(codigos))}
    frenado = any(codigo in (423, 429) for codigo in codigos)
    registrar(
        "OK" if frenado else "FALLA",
        "D-16",
        "Protección contra fuerza bruta en el inicio de sesión",
        f"30 intentos fallidos en {duracion:.1f}s -> {conteo}; clave correcta inmediatamente después={final.status_code}",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--mailpit", default="http://127.0.0.1:8025")
    parser.add_argument("--salida", required=True)
    args = parser.parse_args()
    c = Cliente(args.base, args.mailpit)
    env = leer_env()

    print(f"== Pruebas dirigidas HealthSync contra {c.base} ==")
    d01_cabeceras(c)
    d02_transporte(c)
    s_admin, r_admin = c.ingresar(env.get("ADMIN_EMAIL", ""), env.get("ADMIN_PASSWORD", ""))
    if r_admin.status_code != 200:
        print(f"No se pudo abrir sesión de administrador con el .env: {r_admin.status_code}", file=sys.stderr)
        return 2
    d03_cookie(c, r_admin.headers.get("Set-Cookie", ""))
    d04_credenciales_publicas(c)
    d05_sesion_tras_salir(c)
    d06_usuario_bd()
    d07_usuario_contenedores()
    d13_control_acceso(c)
    d14_csrf(c)
    d15_token_interno()
    d08_politica_contrasenas(c)
    d09_verificacion_correo(c)
    d12_enumeracion_registro(c)
    d16_fuerza_bruta(c)
    d10_granja_referidos(c)
    d11_limite_registros(c)

    fallas = sum(1 for r in resultados if r["estado"] == "FALLA")
    correctos = sum(1 for r in resultados if r["estado"] == "OK")
    resumen = f"Resumen: {fallas} controles ausentes, {correctos} controles efectivos, {len(resultados)} pruebas"
    print(resumen)
    lineas = [f"== Pruebas dirigidas HealthSync contra {c.base} =="]
    lineas += [f"[{r['estado']}] {r['id']} {r['titulo']}: {r['detalle']}" for r in resultados]
    Path(args.salida + ".txt").write_text("\n".join([*lineas, resumen]) + "\n", encoding="utf-8")
    Path(args.salida + ".json").write_text(
        json.dumps({"base": c.base, "fallas": fallas, "correctos": correctos, "resultados": resultados}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
