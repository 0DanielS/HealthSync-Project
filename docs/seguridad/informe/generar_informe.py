#!/usr/bin/env python3
"""Genera informe.html a partir de la evidencia cruda de docs/seguridad/escaneos/{antes,despues}.

Toda cifra de las tablas de escaneo se calcula aquí desde los JSON guardados; el texto solo las cita.

    python3 docs/seguridad/informe/generar_informe.py
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --no-pdf-header-footer \
        --print-to-pdf=docs/seguridad/informe/Informe-Remediaciones-Grupo80.pdf docs/seguridad/informe/informe.html
"""
import collections
import html
import json
import math
import re
import subprocess
from pathlib import Path

from contenido import (
    BASE,
    CONCLUSIONES_MEJORAS,
    CUMPLIMIENTO_ISO,
    CUMPLIMIENTO_PCI,
    HALLAZGOS,
    INTEGRANTES,
    OPORTUNIDADES,
    PENDIENTES,
)

RAIZ = Path(__file__).resolve().parents[3]
ESCANEOS = RAIZ / "docs/seguridad/escaneos"
SEVERIDADES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
e = html.escape


def legible(texto: str) -> str:
    """Las respuestas JSON guardadas como evidencia traen las tildes escapadas (\\u00e1)."""
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), texto)


def cargar(fase: str, nombre: str):
    return json.loads((ESCANEOS / fase / nombre).read_text(encoding="utf-8"))


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, check=True).stdout


def cvss31(vector: str) -> float:
    """Puntaje base CVSS 3.1 a partir del vector (fórmula de la especificación de FIRST)."""
    m = dict(par.split(":") for par in vector.split("/"))
    cambia = m["S"] == "C"
    av = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}[m["AV"]]
    ac = {"L": 0.77, "H": 0.44}[m["AC"]]
    pr = {"N": 0.85, "L": 0.68 if cambia else 0.62, "H": 0.5 if cambia else 0.27}[m["PR"]]
    ui = {"N": 0.85, "R": 0.62}[m["UI"]]
    cia = {"H": 0.56, "L": 0.22, "N": 0.0}
    iss = 1 - (1 - cia[m["C"]]) * (1 - cia[m["I"]]) * (1 - cia[m["A"]])
    impacto = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 if cambia else 6.42 * iss
    if impacto <= 0:
        return 0.0
    explotabilidad = 8.22 * av * ac * pr * ui
    bruto = min(1.08 * (impacto + explotabilidad), 10) if cambia else min(impacto + explotabilidad, 10)
    return math.ceil(bruto * 10 - 1e-9) / 10


def nivel(puntaje: float) -> str:
    return "Crítico" if puntaje >= 9 else "Alto" if puntaje >= 7 else "Medio" if puntaje >= 4 else "Bajo"


def ref(ruta: str, aguja: str) -> str:
    """ruta:línea de la primera aparición de `aguja` en el árbol actual."""
    for n, linea in enumerate((RAIZ / ruta).read_text(encoding="utf-8").splitlines(), 1):
        if aguja in linea:
            return f"{ruta}:{n}"
    raise SystemExit(f"Ancla no encontrada: {ruta} :: {aguja}")


def fragmento_diff(ruta: str, ancla: str, antes: int = 3, despues: int = 13) -> str:
    """Trozo del diff línea base..HEAD de `ruta` alrededor de la línea que contiene `ancla`."""
    lineas = git("diff", "-U3", f"{BASE['etiqueta']}", "HEAD", "--", ruta).splitlines()
    cuerpo = [x for x in lineas if not x.startswith(("diff --git", "index ", "--- ", "+++ ", "new file", "old mode", "new mode", "deleted", "similarity", "rename"))]
    indice = next((i for i, x in enumerate(cuerpo) if ancla in x and x.startswith("+")), None)
    if indice is None:
        raise SystemExit(f"Ancla de diff no encontrada: {ruta} :: {ancla}")
    inicio = max(indice - antes, 0)
    trozo = [x for x in cuerpo[inicio : indice + despues] if not x.startswith("@@")]
    salida = []
    for x in trozo:
        clase = "mas" if x.startswith("+") else "menos" if x.startswith("-") else ""
        salida.append(f'<span class="{clase}">{e(x[:118])}</span>')
    return "\n".join(salida)


# ---------------------------------------------------------------- métricas desde la evidencia cruda
def metricas(fase: str) -> dict:
    m = {}
    semgrep = cargar(fase, "semgrep.json")
    m["semgrep"] = collections.Counter(r["extra"]["severity"] for r in semgrep["results"])
    m["semgrep_detalle"] = [(r["check_id"].split(".")[-1], r["path"], r["start"]["line"], r["extra"]["severity"]) for r in semgrep["results"]]
    bandit = cargar(fase, "bandit.json")
    m["bandit"] = collections.Counter(r["issue_severity"] for r in bandit["results"])
    m["bandit_detalle"] = [(r["test_id"], r["filename"], r["line_number"], r["issue_severity"]) for r in bandit["results"]]
    m["bandit_nosec"] = bandit["metrics"]["_totals"].get("skipped_tests", 0)
    m["pip_audit"] = sum(len(d["vulns"]) for n in ("backend", "mock-api", "tests") for d in cargar(fase, f"pip-audit-{n}.json")["dependencies"])
    m["npm"] = cargar(fase, "npm-audit.json")["metadata"]["vulnerabilities"]["total"]
    trivy = cargar(fase, "trivy-fs.json")
    m["trivy_vuln"], m["trivy_conf"] = collections.Counter(), collections.Counter()
    for r in trivy.get("Results", []):
        for v in r.get("Vulnerabilities") or []:
            m["trivy_vuln"][v["Severity"]] += 1
        for c in r.get("Misconfigurations") or []:
            m["trivy_conf"][c["Severity"]] += 1
    m["gitleaks"] = len(cargar(fase, "gitleaks.json"))
    flaw = (ESCANEOS / fase / "flawfinder.txt").read_text(encoding="utf-8")
    m["flawfinder"] = int(re.search(r"Hits = (\d+)", flaw).group(1))
    m["imagenes"], m["imagenes_parche"] = {}, {}
    for archivo in sorted((ESCANEOS / fase / "imagenes").glob("*.json")):
        total, parche = collections.Counter(), collections.Counter()
        for r in json.loads(archivo.read_text(encoding="utf-8")).get("Results", []):
            for v in r.get("Vulnerabilities") or []:
                total[v["Severity"]] += 1
                if v.get("FixedVersion"):
                    parche[v["Severity"]] += 1
        m["imagenes"][archivo.stem], m["imagenes_parche"][archivo.stem] = total, parche
    m["img_total"] = sum(m["imagenes"].values(), collections.Counter())
    m["img_parche"] = sum(m["imagenes_parche"].values(), collections.Counter())
    dast = cargar(fase, "dast-dirigido.json")
    m["dast"] = {r["id"]: r for r in dast["resultados"]}
    m["dast_fallas"], m["dast_ok"], m["dast_base"] = dast["fallas"], dast["correctos"], dast["base"]
    zap = cargar(fase, "zap/zap-reporte.json")
    m["zap"] = collections.Counter()
    m["zap_detalle"] = []
    for sitio in zap["site"]:
        for a in sitio["alerts"]:
            riesgo = a["riskdesc"].split(" ")[0]
            m["zap"][riesgo] += 1
            m["zap_detalle"].append((riesgo, a["alert"], int(a["count"]), a["pluginid"]))
    m["zap_version"] = zap["@version"]
    consola = (ESCANEOS / fase / "zap/zap-consola.txt").read_text(encoding="utf-8")
    m["zap_urls"] = int(re.search(r"found (\d+) URLs", consola).group(1))
    m["zap_activo"] = re.search(r"Job activeScan finished, time taken: ([\d:]+)", consola).group(1)
    m["zap_sesion"] = re.search(r"sesion_vigente_al_terminar: (\d+)", (ESCANEOS / fase / "zap/zap-control.txt").read_text()).group(1)
    pytest = (ESCANEOS / fase / "pytest.txt").read_text(encoding="utf-8")
    m["pytest"] = re.search(r"(\d+ passed[^\n]*)", pytest).group(1).strip()
    m["pytest_pasan"] = int(re.search(r"(\d+) passed", pytest).group(1))
    m["versiones"] = dict(l.split(": ", 1) for l in (ESCANEOS / fase / "versiones.txt").read_text().splitlines() if ": " in l)
    return m


A, D = metricas("antes"), metricas("despues")


def variacion(a: int, d: int) -> str:
    if a == 0:
        return "sin cambio" if d == 0 else f"+{d}"
    return f"−{round(100 * (a - d) / a)} %" if d <= a else f"+{round(100 * (d - a) / a)} %"


def insignia(texto: str) -> str:
    clase = {"Crítico": "critico", "Alto": "alto", "Medio": "medio", "Bajo": "bajo", "Cumple": "cumple", "Parcial": "parcial", "No cumple": "nocumple", "No aplica": "na", "Cerrado": "cumple", "Mitigado": "parcial"}.get(texto, "na")
    return f'<span class="insignia {clase}">{e(texto)}</span>'


def tabla(encabezados, filas, clases="") -> str:
    cabeza = "".join(f"<th>{h}</th>" for h in encabezados)
    cuerpo = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in fila) + "</tr>" for fila in filas)
    return f'<table class="{clases}"><thead><tr>{cabeza}</tr></thead><tbody>{cuerpo}</tbody></table>'


def barras(pares) -> str:
    """Barras antes/después; cada métrica se normaliza a su propio valor inicial."""
    alto, ancho, x0 = 30, 300, 250
    filas = []
    for i, (etiqueta, a, d) in enumerate(pares):
        y = 8 + i * alto
        largo_d = 0 if a == 0 else ancho * d / a
        filas.append(
            f'<text x="{x0 - 8}" y="{y + 13}" text-anchor="end" class="eje">{e(etiqueta)}</text>'
            f'<rect x="{x0}" y="{y}" width="{ancho}" height="9" rx="2" fill="#9aa5b1"/>'
            f'<text x="{x0 + ancho + 6}" y="{y + 8}" class="valor">{a}</text>'
            f'<rect x="{x0}" y="{y + 11}" width="{max(largo_d, 1.5)}" height="9" rx="2" fill="#0b6e4f"/>'
            f'<text x="{x0 + max(largo_d, 1.5) + 6}" y="{y + 19}" class="valor fuerte">{d}</text>'
        )
    total = 16 + len(pares) * alto
    leyenda = (
        f'<rect x="{x0}" y="{total}" width="10" height="9" rx="2" fill="#9aa5b1"/><text x="{x0 + 15}" y="{total + 8}" class="eje">Antes (línea base)</text>'
        f'<rect x="{x0 + 130}" y="{total}" width="10" height="9" rx="2" fill="#0b6e4f"/><text x="{x0 + 145}" y="{total + 8}" class="eje">Después (remediado)</text>'
    )
    return f'<svg viewBox="0 0 640 {total + 16}" class="grafico" role="img" aria-label="Comparación antes y después">{"".join(filas)}{leyenda}</svg>'


def puntaje(h: dict) -> tuple[str, str]:
    """(texto de puntaje, nivel). Los hallazgos de herramienta conservan la severidad de la herramienta."""
    if h.get("vector"):
        valor = cvss31(h["vector"])
        return f"{valor:.1f}", h.get("nivel") or nivel(valor)
    return h.get("puntaje_texto", "—"), h["nivel"]


def cumplimiento(filas, columna: int) -> dict:
    cuenta = collections.Counter(f[columna] for f in filas)
    aplicables = cuenta["Cumple"] + cuenta["Parcial"] + cuenta["No cumple"]
    return {
        **cuenta,
        "aplicables": aplicables,
        "estricto": round(100 * cuenta["Cumple"] / aplicables),
        "ponderado": round(100 * (cuenta["Cumple"] + 0.5 * cuenta["Parcial"]) / aplicables),
    }


# ---------------------------------------------------------------- secciones
commits = [l.split(" ", 2) for l in git("log", "--reverse", "--format=%h %ad %s", "--date=format:%Y-%m-%d", f"{BASE['etiqueta']}..HEAD").splitlines()]
fecha_commit = {h: f for h, f, _ in commits}
asunto_commit = {h: s for h, _, s in commits}
_n = [int(x) for x in re.findall(r"\d+", git("diff", "--shortstat", BASE["etiqueta"], "HEAD", "--", ".", ":!docs/seguridad/escaneos", ":!docs/seguridad/informe", ":!docs/seguridad/sbom"))]
cambio = f"{_n[0]} archivos modificados, {_n[1]} líneas añadidas y {_n[2]} eliminadas"

altos = [h for h in HALLAZGOS if puntaje(h)[1] in ("Crítico", "Alto")]
medios = [h for h in HALLAZGOS if puntaje(h)[1] == "Medio"]
bajos = [h for h in HALLAZGOS if puntaje(h)[1] == "Bajo"]
cerrados_altos = [h for h in altos if h["estado"] in ("Cerrado", "Mitigado")]
ch_antes = A["img_total"]["CRITICAL"] + A["img_total"]["HIGH"]
ch_despues = D["img_total"]["CRITICAL"] + D["img_total"]["HIGH"]
chp_antes = A["img_parche"]["CRITICAL"] + A["img_parche"]["HIGH"]
chp_despues = D["img_parche"]["CRITICAL"] + D["img_parche"]["HIGH"]
herr_altos_antes = A["semgrep"]["ERROR"] + A["trivy_conf"]["HIGH"] + A["trivy_conf"]["CRITICAL"] + ch_antes
herr_altos_despues = D["semgrep"]["ERROR"] + D["trivy_conf"]["HIGH"] + D["trivy_conf"]["CRITICAL"] + ch_despues
herr_corregibles_antes = A["semgrep"]["ERROR"] + A["trivy_conf"]["HIGH"] + chp_antes
herr_corregibles_despues = D["semgrep"]["ERROR"] + D["trivy_conf"]["HIGH"] + chp_despues
zap_ml_antes = A["zap"]["High"] + A["zap"]["Medium"] + A["zap"]["Low"]
zap_ml_despues = D["zap"]["High"] + D["zap"]["Medium"] + D["zap"]["Low"]
iso_a, iso_d = cumplimiento(CUMPLIMIENTO_ISO, 2), cumplimiento(CUMPLIMIENTO_ISO, 3)
pci_a, pci_d = cumplimiento(CUMPLIMIENTO_PCI, 2), cumplimiento(CUMPLIMIENTO_PCI, 3)
respuestas_zap = (ESCANEOS / "despues/zap/respuestas-backend.txt").read_text(encoding="utf-8").strip()

S = []  # secciones HTML

S.append(f"""
<section class="portada">
  <p class="curso">Seguridad en Software · Actividad 3</p>
  <h1>Informe de remediaciones, cumplimiento y escaneos</h1>
  <p class="sub">Aplicación HealthSync · Grupo 80</p>
  <table class="ficha">
    <tr><th>Integrantes</th><td>{'<br>'.join(e(i) for i in INTEGRANTES)}</td></tr>
    <tr><th>Repositorio</th><td>github.com/0DanielS/HealthSync-Project · rama <code>{e(BASE['rama'])}</code></td></tr>
    <tr><th>Línea base auditada</th><td>commit <code>{e(BASE['commit'])}</code> (etiqueta <code>{e(BASE['etiqueta'])}</code>, entrega de la fase 1)</td></tr>
    <tr><th>Versión remediada</th><td>commit <code>{e(D['versiones']['commit'][:7])}</code> (código escaneado). Después solo cambió el usuario del contenedor de Mailpit (<code>5d40d11</code>); la evidencia y este informe están en la punta de la rama</td></tr>
    <tr><th>Fecha</th><td>{e(BASE['fecha'])}</td></tr>
  </table>
  <div class="nota">
    <strong>Origen de los hallazgos.</strong> El grupo asignado para auditar esta aplicación en la fase 2 no entregó su informe.
    Por indicación de la docente, el grupo 80 ejecutó los escaneos sobre su propia aplicación y este informe documenta los
    hallazgos de esa auditoría propia, su remediación y el estado de cumplimiento resultante.
  </div>
</section>
""")

S.append(f"""
<h2>Resumen ejecutivo</h2>
<p>Se auditó la versión entregada de HealthSync (<code>{e(BASE['commit'])}</code>) con siete herramientas estáticas y dos dinámicas, se
registraron <strong>{len(HALLAZGOS)} hallazgos</strong> ({len(altos)} de severidad alta o crítica, {len(medios)} media y {len(bajos)} baja) y se
remediaron en {len([c for c in commits if c[2].startswith('fix')])} commits, con pruebas de regresión para cada control. Los mismos
escaneos, repetidos con los mismos scripts sobre la versión remediada, dan este resultado:</p>
<div class="cifras">
  <div><b>{len(cerrados_altos)} de {len(altos)}</b><span>hallazgos altos o críticos remediados o mitigados; {herr_corregibles_antes} → {herr_corregibles_despues} resultados altos y críticos corregibles</span></div>
  <div><b>{chp_antes} → {chp_despues}</b><span>CVE altos y críticos con parche disponible en las imágenes</span></div>
  <div><b>{A['dast_ok']} → {D['dast_ok']} de 16</b><span>controles efectivos en las pruebas dinámicas dirigidas</span></div>
  <div><b>{zap_ml_antes} → {zap_ml_despues}</b><span>alertas de riesgo medio y bajo en OWASP ZAP</span></div>
  <div><b>{iso_a['ponderado']} % → {iso_d['ponderado']} %</b><span>cumplimiento ISO/IEC 27001:2022 (Anexo A, {iso_d['aplicables']} controles)</span></div>
  <div><b>{pci_a['ponderado']} % → {pci_d['ponderado']} %</b><span>cumplimiento PCI DSS v4.0.1 ({pci_d['aplicables']} requisitos aplicables)</span></div>
</div>
<p>La suite de integración pasó de {A['pytest_pasan']} a {D['pytest_pasan']} pruebas, todas en verde. Lo que no se pudo cerrar se
declara en la sección 7: {D['img_total']['HIGH']} CVE altos de paquetes de Debian que aún no tienen parche del proveedor, la
ausencia de autenticación multifactor y de cifrado en reposo, y los controles que dependen de procesos de la organización.</p>
""")

# 1. Alcance y metodología
herramientas = [
    ("Semgrep " + A["versiones"]["semgrep"], "SAST", "Código Python, JavaScript, C, Dockerfile, Compose y nginx (10 paquetes de reglas del registro, entre ellos owasp-top-ten y secrets)"),
    (A["versiones"]["bandit"].replace("bandit ", "Bandit "), "SAST", "Código Python del backend, la API simulada y los scripts"),
    (A["versiones"]["pip-audit"].replace("pip-audit ", "pip-audit ") + " · npm audit", "SCA", "Dependencias de Python (3 archivos de requisitos) y de Node (113 paquetes)"),
    ("Trivy " + A["versiones"]["trivy"].replace("Version: ", ""), "SCA / configuración", "Repositorio (dependencias y Dockerfiles) y las 6 imágenes de contenedor"),
    ("gitleaks " + A["versiones"]["gitleaks"], "Secretos", "Historial completo de git"),
    ("flawfinder " + A["versiones"]["flawfinder"], "SAST", "Código C++ de los robots"),
    ("OWASP ZAP " + A["zap_version"], "DAST", "Araña y escaneo activo autenticado como paciente, por la red interna de Docker"),
    ("Pruebas dirigidas (16 controles)", "DAST", "Guion propio basado en OWASP WSTG: una petición real por control, con veredicto reproducible"),
    ("pytest (suite de integración)", "Regresión", "Pruebas de extremo a extremo contra la aplicación levantada"),
]
S.append(f"""
<h2>1. Alcance y metodología</h2>
<p><strong>Alcance.</strong> Todo lo que el repositorio construye y despliega: la SPA (Vue 3 servida por nginx), el backend (Flask y
gunicorn), la base de datos (MySQL 8.4), los dos robots en C++, la API externa simulada, las imágenes de contenedor y la
configuración de Docker Compose. La aplicación maneja datos de salud ficticios y un saldo de créditos transferible entre cuentas.</p>
<p><strong>Método.</strong> (1) Se etiquetó la versión entregada como <code>{e(BASE['etiqueta'])}</code> y se ejecutaron todos los escaneos
antes de tocar el código; la salida cruda quedó en <code>docs/seguridad/escaneos/antes/</code>. (2) Cada hallazgo se valoró con
CVSS 3.1, o con la severidad que reporta la herramienta cuando proviene de ella, y se clasificó con OWASP Top 10:2025 y CWE.
(3) Cada remediación se hizo en un commit propio y con una prueba automática que falla si el defecto vuelve. (4) Se repitieron
los mismos escaneos con los mismos scripts (<code>docs/seguridad/herramientas/</code>) y la salida quedó en
<code>docs/seguridad/escaneos/despues/</code>. Las tablas de este informe se calculan desde esos archivos con
<code>docs/seguridad/informe/generar_informe.py</code>.</p>
{tabla(["Herramienta", "Tipo", "Qué cubre"], [(e(a), e(b), e(c)) for a, b, c in herramientas], "compacta")}
<p class="pie">SAST: análisis estático. SCA: análisis de composición (dependencias). DAST: análisis dinámico sobre la aplicación en ejecución.</p>
<p><strong>Límites del método.</strong> Los autores auditaron su propia aplicación, lo que reduce la independencia frente a una
auditoría de terceros. Las herramientas automáticas no encuentran fallos de lógica de negocio; por eso se añadieron las pruebas
dirigidas. El entorno es un laboratorio local: los puertos solo se publican en <code>127.0.0.1</code>.</p>
""")

# 2. Análisis de vulnerabilidades
ORDEN = ("Crítico", "Alto", "Medio", "Bajo")
filas = []
for h in sorted(HALLAZGOS, key=lambda h: (ORDEN.index(puntaje(h)[1]), h["id"])):
    p, n = puntaje(h)
    filas.append((f"<b>{h['id']}</b>", e(h["titulo"]), insignia(n), p, e(h["owasp"]), e(h["cwe"]), e(h["origen"])))
S.append(f"""
<h2>2. Análisis de vulnerabilidades</h2>
<p>Los {len(HALLAZGOS)} hallazgos de la línea base, ordenados por severidad. La escala es la de CVSS 3.1 (anexo B): crítico 9.0–10,
alto 7.0–8.9, medio 4.0–6.9 y bajo 0.1–3.9. Cuando el hallazgo lo reporta una herramienta se conserva la severidad que ella asigna.</p>
{tabla(["ID", "Hallazgo", "Severidad", "CVSS", "OWASP Top 10:2025", "CWE", "Detectado por"], filas, "compacta hallazgos")}
<h3>Criterio de priorización</h3>
<p>La prioridad combina severidad, facilidad de explotación y costo del arreglo. <strong>P1</strong>: severidad alta o crítica, o
defecto que anula otros controles (una credencial pública vuelve inútil el control de acceso). <strong>P2</strong>: severidad media
con explotación directa por red. <strong>P3</strong>: severidad baja o endurecimiento. No se subió la severidad de ningún hallazgo
para engrosar el informe: las credenciales por defecto, por ejemplo, se valoran como altas y no críticas porque el despliegue
solo escucha en la máquina local.</p>
<h3>Falsos positivos descartados</h3>
<p>Tres resultados de la línea base se revisaron y no son vulnerabilidades: Semgrep
<code>python-logger-credential-disclosure</code> (el mensaje menciona la palabra «clave» pero no registra ningún secreto),
Bandit <code>B608</code> en <code>servicios/creditos.py</code> (la cadena solo interpola marcadores <code>%s</code>; los valores viajan
como parámetros) y Bandit <code>B311</code> en la API simulada (generador pseudoaleatorio para datos de prueba, sin uso
criptográfico). Bandit <code>B105</code> señalaba la constante con la clave pública de la plantilla, que se eliminó con V-01.</p>
""")

# 3. Plan de remediación
filas = []
for h in sorted(HALLAZGOS, key=lambda h: (h["prioridad"], h["id"])):
    cierre = max(fecha_commit[c] for c in h["commits"])
    filas.append((f"<b>{h['prioridad']}</b>", f"<b>{h['id']}</b> {e(h['titulo'])}", insignia(puntaje(h)[1]), e(h["responsable"]), e(h["fecha_plan"]), cierre, e(h["justificacion"])))
S.append(f"""
<h2>3. Plan de remediación</h2>
<p>El plan ordena los hallazgos por prioridad. Cada fila indica el responsable de implementar y el de revisar el cambio antes
de integrarlo a la rama principal, la fecha comprometida y la fecha real de cierre, tomada del commit.</p>
{tabla(["Prior.", "Hallazgo", "Severidad", "Responsables", "Fecha estimada", "Cierre", "Justificación de la prioridad"], filas, "compacta plan")}
<h3>Pendientes planificados</h3>
<p>Lo que queda fuera de esta entrega también tiene responsable y fecha estimada:</p>
{tabla(["Pendiente", "Riesgo", "Responsable", "Fecha estimada", "Por qué no entró"], [(e(a), insignia(b), e(c), e(d), e(f)) for a, b, c, d, f in PENDIENTES], "compacta")}
""")

# 4. Implementación
bloques = []
for h in sorted(HALLAZGOS, key=lambda h: h["id"]):
    p, n = puntaje(h)
    lista_commits = " · ".join(f"<code>{c}</code> ({fecha_commit[c]})" for c in h["commits"])
    archivos = ", ".join(f"<code>{e(ref(r, a))}</code>" for r, a in h["archivos"])
    pruebas = ", ".join(f"<code>{e(t)}</code>" for t in h["pruebas"]) or "—"
    evid = []
    for d in h.get("dast", []):
        evid.append(
            f"<tr><th>{d} antes</th><td><span class='estado falla'>{e(A['dast'][d]['estado'])}</span> {e(legible(A['dast'][d]['detalle'])[:230])}</td></tr>"
            f"<tr><th>{d} después</th><td><span class='estado ok'>{e(D['dast'][d]['estado'])}</span> {e(legible(D['dast'][d]['detalle'])[:230])}</td></tr>"
        )
    extra = "".join(f"<tr><th>{e(k)}</th><td>{v}</td></tr>" for k, v in h.get("verificacion", []))
    diff = fragmento_diff(*h["diff"])
    bloques.append(f"""
<div class="hallazgo">
  <h3>{h['id']} · {e(h['titulo'])} {insignia(n)} <span class="cvss">{p}{(' · ' + e(h['vector'])) if h.get('vector') else ''}</span></h3>
  <p><strong>Problema.</strong> {h['problema']}</p>
  <p><strong>Remediación.</strong> {h['remediacion']}</p>
  <table class="evidencia">
    <tr><th>Commits</th><td>{lista_commits}</td></tr>
    <tr><th>Código</th><td>{archivos}</td></tr>
    <tr><th>Pruebas</th><td>{pruebas}</td></tr>
    {''.join(evid)}{extra}
    <tr><th>Estado</th><td>{insignia(h['estado'])} {e(h.get('nota_estado', ''))}</td></tr>
  </table>
  <pre class="diff"><span class="ruta">git diff {e(BASE['etiqueta'])}..HEAD -- {e(h['diff'][0])}</span>
{diff}</pre>
</div>""")
lista = "".join(f"<tr><td><code>{h_}</code></td><td>{f}</td><td>{e(s)}</td></tr>" for h_, f, s in commits)
S.append(f"""
<h2>4. Implementación de las remediaciones</h2>
<p>Resumen del cambio entre la línea base y la versión remediada, sin contar la evidencia de escaneos: <strong>{e(cambio)}</strong>.
Cada hallazgo indica sus commits, el punto del código donde vive el control (<code>archivo:línea</code>), las pruebas que lo
protegen y la evidencia de antes y después. Los fragmentos de diff salen de <code>git diff {e(BASE['etiqueta'])}..HEAD</code>.</p>
{''.join(bloques)}
<h3>Historial de commits de la fase 3</h3>
<table class="compacta commits"><thead><tr><th>Commit</th><th>Fecha</th><th>Asunto</th></tr></thead><tbody>{lista}</tbody></table>
<p class="pie">Para ver un cambio completo: <code>git show &lt;commit&gt;</code>. Para todo el trabajo: <code>git diff {e(BASE['etiqueta'])}..{e(BASE['rama'])}</code>.</p>
""")

# 5. Escaneos
def fila_metrica(herr, tipo, metrica, a, d):
    return (e(herr), e(tipo), e(metrica), str(a), f"<b>{d}</b>", variacion(a, d))


comparacion = [
    fila_metrica("Semgrep", "SAST", "Hallazgos (ERROR + WARNING)", sum(A["semgrep"].values()), sum(D["semgrep"].values())),
    fila_metrica("Bandit", "SAST", "Hallazgos (todas las severidades)", sum(A["bandit"].values()), sum(D["bandit"].values())),
    fila_metrica("flawfinder", "SAST", "Avisos en el código C++", A["flawfinder"], D["flawfinder"]),
    fila_metrica("pip-audit", "SCA", "Dependencias Python vulnerables", A["pip_audit"], D["pip_audit"]),
    fila_metrica("npm audit", "SCA", "Dependencias Node vulnerables", A["npm"], D["npm"]),
    fila_metrica("Trivy (repositorio)", "Configuración", "Dockerfiles: fallos de severidad alta", A["trivy_conf"]["HIGH"], D["trivy_conf"]["HIGH"]),
    fila_metrica("Trivy (repositorio)", "Configuración", "Dockerfiles: fallos de severidad baja", A["trivy_conf"]["LOW"], D["trivy_conf"]["LOW"]),
    fila_metrica("Trivy (imágenes)", "SCA", "CVE críticos", A["img_total"]["CRITICAL"], D["img_total"]["CRITICAL"]),
    fila_metrica("Trivy (imágenes)", "SCA", "CVE altos", A["img_total"]["HIGH"], D["img_total"]["HIGH"]),
    fila_metrica("Trivy (imágenes)", "SCA", "CVE altos y críticos con parche disponible", chp_antes, chp_despues),
    fila_metrica("Trivy (imágenes)", "SCA", "CVE de todas las severidades", sum(A["img_total"].values()), sum(D["img_total"].values())),
    fila_metrica("gitleaks", "Secretos", "Secretos en el historial", A["gitleaks"], D["gitleaks"]),
    fila_metrica("OWASP ZAP", "DAST", "Alertas de riesgo medio", A["zap"]["Medium"], D["zap"]["Medium"]),
    fila_metrica("OWASP ZAP", "DAST", "Alertas de riesgo bajo", A["zap"]["Low"], D["zap"]["Low"]),
    fila_metrica("Pruebas dirigidas", "DAST", "Controles ausentes (de 16)", A["dast_fallas"], D["dast_fallas"]),
]
imagenes = []
for servicio in A["imagenes"]:
    a, d = A["imagenes"][servicio], D["imagenes"][servicio]
    pa, pd = A["imagenes_parche"][servicio], D["imagenes_parche"][servicio]
    imagenes.append((f"<code>{servicio}</code>", f"{a['CRITICAL']} / {a['HIGH']}", f"<b>{d['CRITICAL']} / {d['HIGH']}</b>", f"{pa['CRITICAL'] + pa['HIGH']}", f"<b>{pd['CRITICAL'] + pd['HIGH']}</b>", f"{sum(a.values())}", f"<b>{sum(d.values())}</b>"))
imagenes.append(("<b>Total</b>", f"{A['img_total']['CRITICAL']} / {A['img_total']['HIGH']}", f"<b>{D['img_total']['CRITICAL']} / {D['img_total']['HIGH']}</b>", str(chp_antes), f"<b>{chp_despues}</b>", str(sum(A["img_total"].values())), f"<b>{sum(D['img_total'].values())}</b>"))
dast = []
for ident in A["dast"]:
    a, d = A["dast"][ident], D["dast"][ident]
    dast.append((f"<b>{ident}</b>", e(a["titulo"]), f"<span class='estado {'ok' if a['estado'] == 'OK' else 'falla'}'>{a['estado']}</span>", f"<span class='estado {'ok' if d['estado'] == 'OK' else 'falla'}'>{d['estado']}</span>", e(legible(d["detalle"])[:150])))
zap_filas = []
nombres = sorted({(r, n, p) for r, n, _, p in A["zap_detalle"] + D["zap_detalle"]}, key=lambda x: ("High", "Medium", "Low", "Informational").index(x[0]))
for riesgo, nombre, plugin in nombres:
    a = next((c for r, n, c, p in A["zap_detalle"] if p == plugin), 0)
    d = next((c for r, n, c, p in D["zap_detalle"] if p == plugin), 0)
    zap_filas.append(({"Medium": "Medio", "Low": "Bajo", "Informational": "Informativo", "High": "Alto"}[riesgo], f"{e(nombre)} <span class='pie'>({plugin})</span>", str(a) if a else "—", f"<b>{d}</b>" if d else "<b>—</b>"))
S.append(f"""
<h2>5. Resultados de los escaneos automatizados</h2>
<p>Comparación entre la línea base (<code>{e(A['versiones']['commit'][:7])}</code>) y la versión remediada
(<code>{e(D['versiones']['commit'][:7])}</code>), con las mismas herramientas, versiones, reglas y scripts.</p>
{barras([
    ("SAST: Semgrep + Bandit", sum(A['semgrep'].values()) + sum(A['bandit'].values()), sum(D['semgrep'].values()) + sum(D['bandit'].values())),
    ("Configuración de Dockerfiles (Trivy)", sum(A['trivy_conf'].values()), sum(D['trivy_conf'].values())),
    ("CVE altos y críticos en imágenes", ch_antes, ch_despues),
    ("…de ellos, con parche disponible", chp_antes, chp_despues),
    ("Alertas ZAP (medio + bajo)", zap_ml_antes, zap_ml_despues),
    ("Controles ausentes (pruebas dirigidas)", A['dast_fallas'], D['dast_fallas']),
])}
{tabla(["Herramienta", "Tipo", "Métrica", "Antes", "Después", "Variación"], comparacion, "compacta numerica comparacion")}
<h3>5.1 Análisis estático y de composición</h3>
<p>Semgrep pasó de {sum(A['semgrep'].values())} hallazgos a {sum(D['semgrep'].values())}: el contenedor del backend sin usuario propio
(V-02) y el uso de la cabecera <code>Host</code> en nginx (dos resultados, V-06) se corrigieron en el código; el cuarto era un
falso positivo y desapareció al reescribir el mensaje. Bandit pasó de {sum(A['bandit'].values())} a {sum(D['bandit'].values())}. flawfinder conserva
{D['flawfinder']} avisos de nivel 3, todos por <code>getenv</code>: el robot necesita leer su configuración del entorno y ahora valida
lo que lee (rechaza un token vacío y un intervalo fuera de 1–3600 s); los avisos por <code>atoi</code> y <code>usleep</code> sí se eliminaron.</p>
<div class="nota"><strong>Qué se corrigió y qué se suprimió.</strong> No todo cero es una corrección, y se declara para que la tabla
no engañe. Se <em>suprimieron con justificación</em> dos avisos de Bandit con <code># nosec</code> (B608 y B311, los falsos positivos
de la sección 2; Bandit los cuenta como {D['bandit_nosec']} pruebas omitidas). gitleaks reportó 0 secretos en la línea base y, en la
primera pasada sobre la versión remediada, 16 falsos positivos <em>introducidos por el propio trabajo de remediación</em>: la
contraseña de las cuentas descartables de la suite (al alargarla para cumplir la nueva política superó el umbral de entropía) y
la huella pública de la llave GPG de CPython citada en los reportes de Trivy. Se declararon en <code>.gitleaks.toml</code> con
excepciones que exigen a la vez ruta y patrón; el resultado final es 0, pero la línea base no usó ese archivo.</div>
<h3>5.2 Imágenes de contenedor</h3>
{tabla(["Imagen", "Crít. / altos antes", "Crít. / altos después", "Con parche antes", "Con parche después", "Total antes", "Total después"], imagenes, "compacta numerica desde2")}
<p>Los {chp_antes} CVE altos y críticos que tenían parche se eliminaron todos: imágenes base actualizadas, parches del sistema al
construir, compilación del robot en dos etapas (la imagen final ya no lleva el compilador ni las cabeceras del núcleo) y
retiro de piezas sin uso (<code>pip</code>, <code>gosu</code>, MySQL Shell). Los {D['img_total']['HIGH']} altos que quedan están en paquetes de
Debian de las imágenes <code>python:3.13-slim</code> y <code>debian:trixie-slim</code> (util-linux, sqlite, ncurses, libcurl) y Trivy los
marca como <em>affected</em>: el proveedor aún no publica la corrección. Se aceptan como riesgo residual (sección 7).</p>
<h3>5.3 Análisis dinámico: pruebas dirigidas</h3>
{tabla(["ID", "Control probado", "Antes", "Después", "Evidencia en la versión remediada"], dast, "compacta dast")}
<p class="pie">Antes: {A['dast_fallas']} controles ausentes y {A['dast_ok']} efectivos contra <code>{e(A['dast_base'])}</code>. Después: {D['dast_fallas']} ausentes y {D['dast_ok']} efectivos contra <code>{e(D['dast_base'])}</code>.</p>
<h3>5.4 Análisis dinámico: OWASP ZAP</h3>
{tabla(["Riesgo", "Alerta (complemento)", "Instancias antes", "Instancias después"], zap_filas, "compacta numerica")}
<p><strong>Paridad de cobertura.</strong> Una caída de alertas solo vale si el escáner vio la misma aplicación. En ambas corridas ZAP
recorrió <strong>{A['zap_urls']} y {D['zap_urls']} URL</strong>, autenticado como el mismo paciente, y la sesión seguía vigente al terminar
(<code>/api/auth/yo</code> → {A['zap_sesion']} y {D['zap_sesion']}). El escaneo activo duró {A['zap_activo']} antes y {D['zap_activo']} después.</p>
<p><strong>Efecto de los nuevos límites sobre el escáner.</strong> En la versión remediada el freno de fuerza bruta y el tope de altas
también frenan a ZAP: parte de sus peticiones a <code>/api/auth/ingresar</code> y <code>/api/auth/registro</code> recibe 429, de modo que
esos dos formularios se ejercitaron menos que en la línea base. El resto de la API se escaneó con la sesión del paciente.
Respuestas del backend durante el escaneo:</p>
<pre class="salida">{e(respuestas_zap)}</pre>
<p>La alerta informativa nueva (<em>Re-examine Cache-control Directives</em>) corresponde a las páginas estáticas de la SPA, que no
llevan datos; las respuestas de <code>/api/</code> sí salen con <code>Cache-Control: no-store</code>.</p>
<h3>5.5 Pruebas de regresión</h3>
<p>Línea base: <code>{e(A['pytest'])}</code>. Versión remediada: <code>{e(D['pytest'])}</code>. La prueba omitida es la del tope de altas
por IP, que solo tiene sentido con los límites de producción; se ejecutó aparte con el perfil normal
(<code>despues/pytest-limites.txt</code>: 1 passed). Las {D['pytest_pasan'] + 1 - A['pytest_pasan']} pruebas nuevas cubren las remediaciones.</p>
""")

# 6. Cumplimiento
def tabla_cumplimiento(filas):
    return tabla(["Control", "Requisito (resumen)", "Antes", "Después", "Evidencia o brecha"], [(f"<b>{e(i)}</b>", e(t), insignia(a), insignia(d), ev) for i, t, a, d, ev in filas], "compacta cumplimiento")


def resumen_cumplimiento(nombre, a, d):
    return (e(nombre), str(d["aplicables"]), f"{a['Cumple']} / {a['Parcial']} / {a['No cumple']}", f"<b>{d['Cumple']} / {d['Parcial']} / {d['No cumple']}</b>", f"{a['estricto']} %", f"<b>{d['estricto']} %</b>", f"{a['ponderado']} %", f"<b>{d['ponderado']} %</b>")


S.append(f"""
<h2>6. Cumplimiento de estándares</h2>
<p>Se evaluó la aplicación contra dos marcos: <strong>ISO/IEC 27001:2022</strong> (controles tecnológicos y de acceso del Anexo A que
aplican a un producto de software) y <strong>PCI DSS v4.0.1</strong>. HealthSync no procesa tarjetas: PCI DSS se aplica por analogía,
tratando el saldo de créditos y las credenciales como el dato a proteger; los requisitos sobre almacenamiento del número de
tarjeta (requisito 3) y sobre terminales y proveedores no aplican y quedan fuera de la lista. Los requisitos de PCI DSS se
contrastaron con el texto del estándar (junio de 2024); los títulos de ISO son traducción propia.</p>
<p><strong>Cómo se calcula.</strong> Cada control se califica <em>Cumple</em> (hay evidencia verificable), <em>Parcial</em> (el control existe
pero le falta alcance) o <em>No cumple</em>, antes y después de las remediaciones. Se reportan dos porcentajes sobre los controles
aplicables: el <em>estricto</em> (solo los que cumplen) y el <em>ponderado</em> (los parciales valen la mitad).</p>
{tabla(["Marco", "Controles", "Antes (C / P / N)", "Después (C / P / N)", "Estricto antes", "Estricto después", "Ponderado antes", "Ponderado después"], [resumen_cumplimiento("ISO/IEC 27001:2022, Anexo A", iso_a, iso_d), resumen_cumplimiento("PCI DSS v4.0.1", pci_a, pci_d)], "compacta numerica")}
<h3>6.1 ISO/IEC 27001:2022, Anexo A</h3>
{tabla_cumplimiento(CUMPLIMIENTO_ISO)}
<h3>6.2 PCI DSS v4.0.1</h3>
{tabla_cumplimiento(CUMPLIMIENTO_PCI)}
<p class="pie">Este mapa es una autoevaluación técnica del producto, no una certificación: ambos marcos exigen además políticas,
roles y procesos de la organización que un proyecto de curso no tiene.</p>
""")

# 7. Conclusiones
S.append(f"""
<h2>7. Conclusiones</h2>
<h3>Mejoras logradas</h3>
<ul>{''.join(f'<li>{x}</li>' for x in CONCLUSIONES_MEJORAS(A, D, locals()))}</ul>
<h3>Vulnerabilidades y brechas pendientes</h3>
{tabla(["Pendiente", "Riesgo", "Responsable", "Fecha estimada", "Situación"], [(e(a), insignia(b), e(c), e(d), e(f)) for a, b, c, d, f in PENDIENTES], "compacta")}
<h3>Oportunidades de mejora</h3>
<ul>{''.join(f'<li>{x}</li>' for x in OPORTUNIDADES)}</ul>
<h3>Lecciones</h3>
<p>Tres cosas quedaron claras. Primera: las limitaciones que la fase 1 anotó como «conocidas» eran en su mayoría baratas de
cerrar; documentar un riesgo no lo reduce. Segunda: endurecer una defensa rompe supuestos en otros sitios, y solo una suite
de regresión lo muestra a tiempo: el freno de fuerza bruta bloqueó al profesional que consultaba si ya lo habían aprobado, y la
verificación de correo rompió 22 pruebas que fondeaban cuentas recién creadas. Tercera: un cero en un escáner no significa
nada sin decir cómo se llegó a él; por eso este informe separa lo corregido de lo suprimido y de lo aceptado.</p>
""")

# Anexos
S.append(f"""
<h2>Anexo A. Cómo reproducir la evidencia</h2>
<pre class="salida">git checkout {e(BASE['rama'])}
python3 scripts/configurar.py                 # genera .env con secretos aleatorios
docker compose up --build -d                  # aplicación en https://127.0.0.1:8443

bash docs/seguridad/herramientas/escaneo_estatico.sh  docs/seguridad/escaneos/despues
bash docs/seguridad/herramientas/escaneo_imagenes.sh  docs/seguridad/escaneos/despues
python3 docs/seguridad/herramientas/pruebas_dirigidas.py --base https://127.0.0.1:8443 \\
        --salida docs/seguridad/escaneos/despues/dast-dirigido
bash docs/seguridad/herramientas/escaneo_zap.sh docs/seguridad/escaneos/despues https://127.0.0.1:8443 https://web:8443

# Suite completa (perfil sin topes por IP, porque sale de una sola IP)
docker compose down -v &amp;&amp; python3 scripts/configurar.py --pruebas --forzar &amp;&amp; docker compose up --build -d
docker compose --profile pruebas run --rm pruebas pytest -q tests

# Línea base: git checkout {e(BASE['etiqueta'])} y los mismos guiones con http://127.0.0.1:8080</pre>
<p>Las pruebas dirigidas consumen el tope de altas por IP: entre dos corridas hay que recrear los volúmenes
(<code>docker compose down -v</code>). El inventario de componentes (SBOM, CycloneDX) está en <code>docs/seguridad/sbom/healthsync.cdx.json</code>.</p>
<h2>Anexo B. Escala de severidad</h2>
{tabla(["Nivel", "CVSS 3.1", "Criterio de atención"], [(insignia("Crítico"), "9.0 – 10.0", "Se corrige antes de cualquier otra cosa; bloquea la entrega."), (insignia("Alto"), "7.0 – 8.9", "Se corrige en esta fase (prioridad P1)."), (insignia("Medio"), "4.0 – 6.9", "Se corrige en esta fase si la explotación es directa por red (P2)."), (insignia("Bajo"), "0.1 – 3.9", "Endurecimiento; se corrige si el costo es bajo (P3).")], "compacta")}
<h2>Anexo C. Inventario de evidencia</h2>
{tabla(["Ruta en el repositorio", "Contenido"], [
    ("<code>docs/seguridad/escaneos/antes/</code>", "Salida cruda de todas las herramientas sobre la línea base"),
    ("<code>docs/seguridad/escaneos/despues/</code>", "La misma salida sobre la versión remediada"),
    ("<code>…/zap/zap-reporte.html</code> y <code>.json</code>", "Reporte de OWASP ZAP; <code>plan.yaml</code> es el plan de automatización usado"),
    ("<code>…/dast-dirigido.txt</code> y <code>.json</code>", "Veredicto y detalle de los 16 controles"),
    ("<code>…/imagenes/*.json</code>", "Reporte de Trivy por imagen"),
    ("<code>docs/seguridad/herramientas/</code>", "Guiones de escaneo (los mismos para antes y después)"),
    ("<code>docs/decisions/0002-seguridad-fase3.md</code>", "Decisiones de diseño de las remediaciones"),
    ("<code>tests/test_fase3_*.py</code>", "Pruebas de regresión de las remediaciones"),
], "compacta")}
""")

ESTILO = (Path(__file__).parent / "estilo.css").read_text(encoding="utf-8")
documento = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<title>Informe de remediaciones, cumplimiento y escaneos · HealthSync · Grupo 80</title>
<style>{ESTILO}</style></head><body>
{''.join(S)}
</body></html>"""
(Path(__file__).parent / "informe.html").write_text(documento, encoding="utf-8")
print("informe.html generado:", len(documento), "caracteres")
print(f"hallazgos={len(HALLAZGOS)} altos={len(altos)} cerrados_altos={len(cerrados_altos)} img C+H {ch_antes}->{ch_despues} con parche {chp_antes}->{chp_despues}")
print(f"herramientas C+H {herr_altos_antes}->{herr_altos_despues}; corregibles {herr_corregibles_antes}->{herr_corregibles_despues}")
print(f"ISO {iso_a} -> {iso_d}\nPCI {pci_a} -> {pci_d}")
