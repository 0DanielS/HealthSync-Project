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
    PLAN,
    RESPONSABLES,
    SEMANAS_PLAN,
)

RAIZ = Path(__file__).resolve().parents[3]
REPO = "https://github.com/0DanielS/HealthSync-Project"
ESCANEOS = RAIZ / "docs/seguridad/escaneos"
SEVERIDADES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
e = html.escape


def legible(texto: str) -> str:
    """Las respuestas JSON guardadas como evidencia traen las tildes escapadas (\\u00e1).

    El guion de pruebas guarda solo el principio de cada respuesta: si quedó a medias, se marca el corte.
    """
    texto = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), texto)
    return texto + " […]" if texto.count("{") > texto.count("}") else texto


def recortar(texto: str, largo: int) -> str:
    """Corta en límite de palabra y marca el corte."""
    if len(texto) <= largo:
        return texto
    return texto[:largo].rsplit(" ", 1)[0].rstrip(",;:") + " […]"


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


def fragmento_diff(ruta: str, ancla: str, antes: int = 0, despues: int = 14) -> str:
    """Trozo del diff línea base..HEAD de `ruta` desde la línea añadida que contiene `ancla`.

    No cruza fronteras de bloque (@@): unir dos bloques haría leer como contiguas líneas que no lo son.
    """
    lineas = git("diff", "-U3", f"{BASE['etiqueta']}", "HEAD", "--", ruta).splitlines()
    cuerpo = [x for x in lineas if not x.startswith(("diff --git", "index ", "--- ", "+++ ", "new file", "old mode", "new mode", "deleted", "similarity", "rename"))]
    indice = next((i for i, x in enumerate(cuerpo) if ancla in x and x.startswith("+")), None)
    if indice is None:
        raise SystemExit(f"Ancla de diff no encontrada: {ruta} :: {ancla}")
    inicio = indice
    while inicio > 0 and indice - inicio < antes and not cuerpo[inicio - 1].startswith("@@"):
        inicio -= 1
    fin = indice
    while fin + 1 < len(cuerpo) and fin - indice < despues and not cuerpo[fin + 1].startswith("@@"):
        fin += 1
    salida = []
    for x in cuerpo[inicio : fin + 1]:
        clase = "mas" if x.startswith("+") else "menos" if x.startswith("-") else ""
        salida.append(f'<span class="{clase}">{e(x)}</span>')
    while salida and re.fullmatch(r'<span class="[a-z]*">[+ ]?\s*</span>', salida[-1]):
        salida.pop()
    if fin + 1 < len(cuerpo):
        salida.append('<span class="ruta">[…]</span>')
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
    graves = [
        (v["VulnerabilityID"], v.get("Status", ""), v.get("PkgName", ""))
        for archivo in sorted((ESCANEOS / fase / "imagenes").glob("*.json"))
        for r in json.loads(archivo.read_text(encoding="utf-8")).get("Results", [])
        for v in r.get("Vulnerabilities") or []
        if v["Severity"] in ("CRITICAL", "HIGH")
    ]
    m["cve_unicos"] = len({g[0] for g in graves})
    m["estado_graves"] = collections.Counter(g[1] for g in graves)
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
    omitidas = re.search(r"(\d+) skipped", pytest)
    m["pytest_omitidas"] = int(omitidas.group(1)) if omitidas else 0
    m["pytest_total"] = m["pytest_pasan"] + m["pytest_omitidas"]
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
commits = [l.split(" ", 4) for l in git("log", "--reverse", "--format=%h %H %ad %s", "--date=format:%Y-%m-%d %H:%M", f"{BASE['etiqueta']}..HEAD").splitlines()]
fecha_commit = {h: f for h, _, f, _, _ in commits}
hash_largo = {h: largo for h, largo, _, _, _ in commits}
_n = [int(x) for x in re.findall(r"\d+", git("diff", "--shortstat", BASE["etiqueta"], "HEAD", "--", ".", ":!docs/seguridad/escaneos", ":!docs/seguridad/informe", ":!docs/seguridad/sbom"))]
cambio = f"{_n[0]} archivos modificados, {_n[1]} líneas añadidas y {_n[2]} eliminadas"


def enlace(h: str) -> str:
    return f'<a href="{REPO}/commit/{hash_largo[h]}"><code>{h}</code></a>'


def celda_pruebas(texto: str) -> str:
    """Las rutas de pruebas van como código; las descripciones, como texto."""
    return f"<code>{e(texto)}</code>" if texto.startswith(("tests/", "worker/", "…::")) else e(texto)


altos = [h for h in HALLAZGOS if puntaje(h)[1] in ("Crítico", "Alto")]
medios = [h for h in HALLAZGOS if puntaje(h)[1] == "Medio"]
bajos = [h for h in HALLAZGOS if puntaje(h)[1] == "Bajo"]
cerrados = [h for h in HALLAZGOS if h["estado"] == "Cerrado"]
ch_antes = A["img_total"]["CRITICAL"] + A["img_total"]["HIGH"]
ch_despues = D["img_total"]["CRITICAL"] + D["img_total"]["HIGH"]
chp_antes = A["img_parche"]["CRITICAL"] + A["img_parche"]["HIGH"]
chp_despues = D["img_parche"]["CRITICAL"] + D["img_parche"]["HIGH"]
cve_unicos_antes, cve_unicos_despues = A["cve_unicos"], D["cve_unicos"]
zap_ml_antes = A["zap"]["High"] + A["zap"]["Medium"] + A["zap"]["Low"]
zap_ml_despues = D["zap"]["High"] + D["zap"]["Medium"] + D["zap"]["Low"]
iso_a, iso_d = cumplimiento(CUMPLIMIENTO_ISO, 2), cumplimiento(CUMPLIMIENTO_ISO, 3)
pci_a, pci_d = cumplimiento(CUMPLIMIENTO_PCI, 2), cumplimiento(CUMPLIMIENTO_PCI, 3)
pruebas_despues = D["pytest_total"]
respuestas_zap = (ESCANEOS / "despues/zap/respuestas-backend.txt").read_text(encoding="utf-8").strip()
commits_fix = [c for c in commits if c[4].startswith("fix")]
escaneado = D["versiones"]["commit"][:7]

S = []  # secciones HTML

S.append(f"""
<section class="portada">
  <p class="curso">Seguridad en Software · Actividad 3</p>
  <h1>Informe de remediaciones, cumplimiento y escaneos</h1>
  <p class="sub">Aplicación HealthSync · Grupo 80</p>
  <table class="ficha">
    <tr><th>Integrantes</th><td>{'<br>'.join(e(i) for i in INTEGRANTES)}</td></tr>
    <tr><th>Repositorio</th><td><a href="{REPO}">github.com/0DanielS/HealthSync-Project</a> · rama <code>{e(BASE['rama'])}</code></td></tr>
    <tr><th>Línea base auditada</th><td>commit <code>{e(BASE['commit'])}</code> (etiqueta <code>{e(BASE['etiqueta'])}</code>; el mismo código de la entrega de la fase 1)</td></tr>
    <tr><th>Versión remediada</th><td>commit <code>{e(escaneado)}</code>, que es la versión que se escaneó. Los commits posteriores no cambian
    el código de la aplicación: asignan un usuario sin privilegios al contenedor de Mailpit, ajustan dos guiones de escaneo y la
    documentación, y añaden la evidencia y este informe.</td></tr>
    <tr><th>Fecha</th><td>{e(BASE['fecha'])}</td></tr>
  </table>
  <div class="nota">
    <strong>Origen de los hallazgos.</strong> El grupo asignado para auditar esta aplicación en la fase 2 no entregó su informe.
    Por indicación de la docente, el grupo 80 ejecutó los escaneos sobre su propia aplicación y este informe documenta los
    hallazgos de esa auditoría propia, su remediación y el estado de cumplimiento resultante. Las secciones 2 y 5 hacen las
    veces del informe técnico de auditoría, y el resumen ejecutivo, las del informe ejecutivo.
  </div>
</section>
""")

S.append(f"""
<h2>Contenido</h2>
{tabla(["Sección", "Qué responde del enunciado"], [
    ('<a href="#resumen">Resumen ejecutivo</a>', "Resultado en seis cifras"),
    ('<a href="#s1">1. Alcance y metodología</a>', "Herramientas usadas (estáticas y dinámicas) y límites del método"),
    ('<a href="#s2">2. Análisis de vulnerabilidades</a>', "Identificación, clasificación y priorización de los hallazgos"),
    ('<a href="#s3">3. Plan de remediación</a>', "Acción correctiva, prioridad, responsables, fecha estimada y justificación de cada hallazgo"),
    ('<a href="#s4">4. Implementación de las remediaciones</a>', "Porcentaje de hallazgos críticos y altos corregidos; commits y diff de cada corrección"),
    ('<a href="#s5">5. Resultados de los escaneos automatizados</a>', "Comparación antes y después con análisis estático y dinámico; corregidas, pendientes y hallazgos adicionales (5.6)"),
    ('<a href="#s6">6. Cumplimiento de estándares</a>', "ISO/IEC 27001 y PCI DSS: lista de chequeo, evidencia y porcentaje de cumplimiento"),
    ('<a href="#s7">7. Conclusiones</a>', "Mejoras logradas, vulnerabilidades pendientes y oportunidades de mejora"),
    ('<a href="#anexos">Anexos A–D y referencias</a>', "Cómo reproducir la evidencia, escala de severidad, inventario de evidencia y extractos de la salida de las herramientas"),
], "compacta")}
""")

S.append(f"""
<h2 id="resumen">Resumen ejecutivo</h2>
<p>Se auditó la versión entregada de HealthSync (<code>{e(BASE['commit'])}</code>) con siete herramientas estáticas y dos dinámicas, se
registraron <strong>{len(HALLAZGOS)} hallazgos</strong> ({len(altos)} de severidad alta o crítica, {len(medios)} media y {len(bajos)} baja) y se
remediaron en {len(commits_fix)} commits; cada hallazgo tiene una verificación repetible. Los mismos escaneos, repetidos sobre la
versión remediada, dan este resultado:</p>
<div class="cifras">
  <div><b>{len(altos)} de {len(altos)}</b><span>hallazgos altos o críticos tratados: {len([h for h in altos if h['estado'] == 'Cerrado'])} cerrados y {len([h for h in altos if h['estado'] == 'Mitigado'])} mitigado (corregido todo lo que tenía parche)</span></div>
  <div><b>{chp_antes} → {chp_despues}</b><span>detecciones altas y críticas con parche disponible en las imágenes</span></div>
  <div><b>{A['dast_ok']} → {D['dast_ok']} de 16</b><span>controles efectivos en las pruebas dinámicas dirigidas</span></div>
  <div><b>{zap_ml_antes} → {zap_ml_despues}</b><span>alertas de riesgo medio y bajo en OWASP ZAP</span></div>
  <div><b>{iso_a['ponderado']} % → {iso_d['ponderado']} %</b><span>cumplimiento ponderado de ISO/IEC 27001:2022 ({iso_d['aplicables']} controles evaluados; estricto: {iso_a['estricto']} % → {iso_d['estricto']} %)</span></div>
  <div><b>{pci_a['ponderado']} % → {pci_d['ponderado']} %</b><span>cumplimiento ponderado de PCI DSS v4.0.1 ({pci_d['aplicables']} requisitos evaluados; estricto: {pci_a['estricto']} % → {pci_d['estricto']} %)</span></div>
</div>
<p>La suite de integración pasó de {A['pytest_total']} a {pruebas_despues} pruebas: {D['pytest_pasan']} pasan y {D['pytest_omitidas']} se omite en
el perfil de pruebas (se ejecutó aparte y pasa). Lo que no se pudo cerrar se declara en la sección 7: {ch_despues} detecciones altas
({cve_unicos_despues} CVE distintos) en paquetes de Debian que aún no tienen parche del proveedor, la ausencia de autenticación
multifactor y de cifrado en reposo, y los controles que dependen de procesos de la organización.</p>
""")

# 1. Alcance y metodología
herramientas = [
    ("Semgrep " + A["versiones"]["semgrep"], "SAST", "Código Python, JavaScript y C++, Dockerfiles, Compose y nginx (10 paquetes de reglas del registro, entre ellos owasp-top-ten y secrets)"),
    (A["versiones"]["bandit"].replace("bandit ", "Bandit "), "SAST", "Código Python del backend, la API simulada y los guiones"),
    (A["versiones"]["pip-audit"] + " · npm audit", "SCA", "Dependencias de Python (3 archivos de requisitos) y de Node (113 paquetes)"),
    ("Trivy " + A["versiones"]["trivy"].replace("Version: ", ""), "SCA / configuración", "Repositorio (dependencias y Dockerfiles) y las 6 imágenes de los servicios"),
    ("gitleaks " + A["versiones"]["gitleaks"], "Secretos", "Historial completo de git"),
    ("flawfinder " + A["versiones"]["flawfinder"], "SAST", "Código C++ de los robots"),
    ("OWASP ZAP " + A["zap_version"], "DAST", "Araña y escaneo activo autenticado como paciente, por la red interna de Docker"),
    ("Pruebas dirigidas (16 controles)", "DAST", "Guion propio basado en OWASP WSTG: peticiones reales por cada control, con veredicto reproducible"),
    ("pytest (suite de integración)", "Regresión", "Pruebas de extremo a extremo contra la aplicación levantada"),
]
S.append(f"""
<h2 id="s1">1. Alcance y metodología</h2>
<p><strong>Alcance.</strong> Todo lo que el repositorio construye y despliega: la SPA (Vue 3 servida por nginx), el backend (Flask y
gunicorn), la base de datos (MySQL 8.4), los dos robots en C++, la API externa simulada, las imágenes de contenedor y la
configuración de Docker Compose. La aplicación maneja datos de salud ficticios y un saldo de créditos transferible entre cuentas.</p>
<p><strong>Método.</strong> (1) Se etiquetó la versión entregada como <code>{e(BASE['etiqueta'])}</code> y todos los escaneos de línea base
se ejecutaron sobre ese commit; la salida cruda quedó en <code>docs/seguridad/escaneos/antes/</code>. Los escaneos estáticos se
corrieron antes de cualquier cambio. Los dinámicos se corrieron contra una instancia construida desde esa misma versión
antes de cualquier cambio (HTTP, puerto 8080); su evidencia se guardó cuando ya había commits de corrección, que no afectan a los
contenedores en ejecución, y por eso aparece más abajo en el historial. (2) Cada hallazgo se valoró con CVSS 3.1, o con la severidad de la herramienta cuando es
la única valoración disponible, y se clasificó con OWASP Top 10:2025 y CWE. (3) Cada hallazgo se corrigió en commits identificados
y con una verificación repetible: una prueba de la suite, una prueba dirigida o un escáner. (4) Se repitieron los mismos escaneos
con los mismos guiones (<code>docs/seguridad/herramientas/</code>) y la salida quedó en <code>docs/seguridad/escaneos/despues/</code>.
Las tablas de este informe se calculan desde esos archivos con <code>docs/seguridad/informe/generar_informe.py</code>.</p>
{tabla(["Herramienta", "Tipo", "Qué cubre"], [(e(a), e(b), e(c)) for a, b, c in herramientas], "compacta")}
<p class="pie">SAST: análisis estático. SCA: análisis de composición (dependencias). DAST: análisis dinámico sobre la aplicación en ejecución.</p>
<p><strong>Límites del método.</strong> Los autores auditaron su propia aplicación, lo que reduce la independencia frente a una
auditoría de terceros. Las herramientas automáticas no encuentran fallos de lógica de negocio; por eso se añadieron las pruebas
dirigidas. El entorno es un laboratorio local: los puertos solo se publican en <code>127.0.0.1</code>.</p>
<p><strong>Lo que los escaneos no cubren</strong> (igual antes y después): Trivy sobre el repositorio omite <code>docs/</code> y
<code>entregas/</code>; Semgrep y Bandit no analizan <code>tests/</code>; pip-audit revisa las dependencias declaradas, no las
transitivas (<code>--no-deps</code>); la imagen de pruebas no se escanea porque no se despliega; ZAP excluye el cierre de sesión y
el alta de dispositivos para no invalidar su propia sesión, y se usó la imagen <code>zap-stable</code> sin fijar versión (la
ejecutada fue la {e(A['zap_version'])} en ambas corridas).</p>
""")

# 2. Análisis de vulnerabilidades
ORDEN = ("Crítico", "Alto", "Medio", "Bajo")
filas = []
for h in sorted(HALLAZGOS, key=lambda h: (ORDEN.index(puntaje(h)[1]), h["id"])):
    p, n = puntaje(h)
    filas.append((f"<b>{h['id']}</b>", e(h["titulo"]), insignia(n), p, PLAN[h["id"]][1], f"{e(h['owasp'])}<br><span class='pie'>{e(h['cwe'])}</span>", e(h["origen"])))
S.append(f"""
<h2 id="s2">2. Análisis de vulnerabilidades</h2>
<p>Los {len(HALLAZGOS)} hallazgos de la línea base, ordenados por severidad. La escala es la de CVSS 3.1 (anexo B): crítico 9.0–10,
alto 7.0–8.9, medio 4.0–6.9 y bajo 0.1–3.9. V-03 y V-14 son resultados agregados de Trivy y conservan la severidad que asigna la
herramienta; los demás se valoran con su vector CVSS, aunque un escáner también los reporte. El vector, el problema y sus
implicaciones están en la ficha de cada hallazgo (sección 4).</p>
{tabla(["ID", "Hallazgo", "Severidad", "CVSS", "Impacto", "OWASP Top 10:2025 y CWE", "Detectado por"], filas, "compacta hallazgos")}
<h3>Criterio de priorización</h3>
<p>La prioridad combina severidad, facilidad de explotación y costo del arreglo. <strong>P1</strong>: severidad alta o crítica, o
defecto que anula otros controles (una credencial pública vuelve inútil el control de acceso). <strong>P2</strong>: severidad media
con explotación directa por red. <strong>P3</strong>: severidad baja, endurecimiento, o defecto que exige interacción de la
víctima o solo afecta al entorno de pruebas.</p>
<h3>Falsos positivos descartados</h3>
<p>Cuatro resultados de la línea base se revisaron y no son vulnerabilidades: Semgrep
<code>python-logger-credential-disclosure</code> (el mensaje menciona la palabra «clave» pero no registra ningún secreto),
Bandit <code>B608</code> en <code>servicios/creditos.py</code> (la cadena solo interpola marcadores <code>%s</code>; los valores viajan
como parámetros), Bandit <code>B311</code> en la API simulada (generador pseudoaleatorio para datos de prueba, sin uso
criptográfico) y Bandit <code>B105</code> (señalaba la constante con la clave pública de la plantilla, que el código usa
precisamente para rechazarla; el literal se conserva dentro de <code>VALORES_PUBLICOS</code>).</p>
""")

# 3. Plan de remediación
filas = []
for h in sorted(HALLAZGOS, key=lambda h: (h["prioridad"], ORDEN.index(puntaje(h)[1]), h["id"])):
    semana, fecha = SEMANAS_PLAN[h["prioridad"]]
    filas.append((
        f"<b>{h['prioridad']}</b>",
        f"<b>{h['id']}</b> {e(h['titulo'])}<br>{insignia(puntaje(h)[1])}",
        PLAN[h["id"]][0],
        e(RESPONSABLES),
        f"{e(semana)}<br>{e(fecha)}",
        e(h["justificacion"]),
        insignia(h["estado"]),
    ))
S.append(f"""
<h2 id="s3">3. Plan de remediación</h2>
<p>El plan ordena los hallazgos por prioridad e indica, para cada uno, la acción correctiva, los responsables, la fecha estimada
y la justificación. Los dos integrantes responden por todas las acciones. El calendario estimado asigna una semana a cada bloque
de prioridad y una cuarta a la verificación:</p>
{tabla(["Etapa", "Fecha estimada", "Qué se hace"], [
    (f"<b>{SEMANAS_PLAN['P1'][0]}</b>", SEMANAS_PLAN['P1'][1], "Hallazgos P1: los tres de severidad alta o crítica"),
    (f"<b>{SEMANAS_PLAN['P2'][0]}</b>", SEMANAS_PLAN['P2'][1], "Hallazgos P2: severidad media con explotación directa por red"),
    (f"<b>{SEMANAS_PLAN['P3'][0]}</b>", SEMANAS_PLAN['P3'][1], "Hallazgos P3: endurecimiento y severidad baja"),
    (f"<b>{SEMANAS_PLAN['Verificación'][0]}</b>", SEMANAS_PLAN['Verificación'][1], "Repetición de los escaneos, lista de chequeo de cumplimiento e informe"),
], "compacta calendario")}
{tabla(["Prior.", "Hallazgo", "Acción correctiva", "Responsables", "Fecha estimada", "Justificación", "Estado"], filas, "compacta plan")}
<p><strong>Ejecución real.</strong> El trabajo se adelantó al calendario: las correcciones, la repetición de los escaneos y este
informe se completaron en una sola jornada, el {e(BASE['fecha'])} (fechas y horas de los commits en la sección 4). Dentro de esa
jornada el orden de los commits no siguió de forma estricta la prioridad: los primeros fueron cambios pequeños e independientes
(V-11, V-02 y V-13). Como todos los hallazgos se trataron el mismo día, el orden no dejó ningún hallazgo prioritario expuesto por
más tiempo. Lo que queda fuera de esta entrega no tiene fecha comprometida y se presenta como siguientes pasos en la sección 7.</p>
""")

# 4. Implementación
bloques = []
for h in sorted(HALLAZGOS, key=lambda h: h["id"]):
    p, n = puntaje(h)
    lista_commits = " · ".join(f"{enlace(c)} ({fecha_commit[c]})" for c in h["commits"])
    archivos = ", ".join(f"<code>{e(ref(r, a))}</code>" for r, a in h["archivos"])
    pruebas = ", ".join(celda_pruebas(t) for t in h["pruebas"]) or "—"
    evid = []
    for d in h.get("dast", []):
        evid.append(
            f"<tr><th>{d} antes</th><td><span class='estado falla'>{e(A['dast'][d]['estado'])}</span> {e(recortar(legible(A['dast'][d]['detalle']), 260))}</td></tr>"
            f"<tr><th>{d} después</th><td><span class='estado ok'>{e(D['dast'][d]['estado'])}</span> {e(recortar(legible(D['dast'][d]['detalle']), 260))}</td></tr>"
        )
    extra = "".join(f"<tr><th>{e(k)}</th><td>{v}</td></tr>" for k, v in h.get("verificacion", []))
    trozos = h["diff"] if isinstance(h["diff"], list) else [h["diff"]]
    diff = "\n".join(fragmento_diff(*t) for t in trozos)
    ruta_diff = trozos[0][0]
    valoracion = f"<p><strong>Valoración.</strong> {h['valoracion']}</p>" if h.get("valoracion") else ""
    bloques.append(f"""
<div class="hallazgo">
  <div class="ficha-hallazgo">
  <h3>{h['id']} · {e(h['titulo'])} {insignia(n)} <span class="cvss">{p}{(' · ' + e(h['vector'])) if h.get('vector') else ''}</span></h3>
  <p><strong>Problema.</strong> {h['problema']}</p>
  {valoracion}
  <p><strong>Remediación.</strong> {h['remediacion']}</p>
  <table class="evidencia">
    <tr><th>Commits</th><td>{lista_commits}</td></tr>
    <tr><th>Código</th><td>{archivos}</td></tr>
    <tr><th>Verificación</th><td>{pruebas}</td></tr>
    {''.join(evid)}{extra}
    <tr><th>Estado</th><td>{insignia(h['estado'])} {e(h.get('nota_estado', ''))}</td></tr>
  </table>
  </div>
  <pre class="diff"><span class="ruta">Fragmento de: git diff {e(BASE['etiqueta'])}..HEAD -- {e(ruta_diff)}</span>
{diff}</pre>
</div>""")
lista = "".join(f"<tr><td>{enlace(c[0])}</td><td>{c[2]} {c[3]}</td><td>{e(c[4])}</td></tr>" for c in commits)
graves = []
for h in altos:
    graves.append((f"<b>{h['id']}</b> {e(h['titulo'])}", insignia(puntaje(h)[1]), insignia(h["estado"]), " · ".join(enlace(c) for c in h["commits"]), e(h.get("nota_estado") or "La prueba que lo detectó ya no lo reproduce.")))
S.append(f"""
<h2 id="s4">4. Implementación de las remediaciones</h2>
<div class="nota"><strong>Hallazgos críticos y altos: {len(altos)} identificados, {len(altos)} tratados ({round(100 * len(altos) / len(altos))} %).</strong>
La unidad de cuenta es el hallazgo. V-01 y V-02 están cerrados. V-03 agrupa las vulnerabilidades de las imágenes: se corrigieron
las {A['img_total']['CRITICAL']} detecciones críticas y las {chp_antes} altas y críticas que tenían parche ({chp_antes} de {chp_antes}); las {ch_despues} que
quedan no tienen corrección publicada por el proveedor y se aceptan como riesgo residual. De los {len(medios) + len(bajos)} hallazgos medios y
bajos se cerraron los {len([h for h in medios + bajos if h['estado'] == 'Cerrado'])}.</div>
{tabla(["Hallazgo crítico o alto", "Severidad", "Estado", "Commits", "Resultado"], graves, "compacta")}
<p class="pie"><strong>Cerrado</strong>: la prueba que detectó el defecto ya no lo reproduce. <strong>Mitigado</strong>: se corrigió todo
lo que tenía corrección y queda un riesgo residual declarado.</p>
<p>Resumen del cambio entre la línea base y la punta de la rama, sin contar la evidencia de escaneos: <strong>{e(cambio)}</strong>.
Cada ficha indica los commits (enlazados al repositorio), el punto del código donde vive el control (<code>archivo:línea</code>),
la verificación y la evidencia de antes y después. Cada diff es un fragmento de <code>git diff {e(BASE['etiqueta'])}..HEAD</code>;
<code>[…]</code> marca dónde continúa.</p>
{''.join(bloques)}
<h3>Historial de commits de la fase 3</h3>
<table class="compacta commits"><thead><tr><th>Commit</th><th>Fecha y hora</th><th>Asunto</th></tr></thead><tbody>{lista}</tbody></table>
<p class="pie">Varios commits agrupan dos hallazgos que comparten archivos (V-01 con V-07, V-02 con V-14, V-08 con V-12), y V-02,
V-03, V-04 y V-05 se completaron en más de un commit. Para ver un cambio completo: <code>git show &lt;commit&gt;</code>. Para todo el
trabajo: <code>git diff {e(BASE['etiqueta'])}..{e(BASE['rama'])}</code>.</p>
""")

# 5. Escaneos
def fila_metrica(herr, tipo, metrica, a, d):
    return (e(herr), e(tipo), e(metrica), str(a), f"<b>{d}</b>", variacion(a, d))


comparacion = [
    fila_metrica("Semgrep", "SAST", "Hallazgos (ERROR + WARNING)", sum(A["semgrep"].values()), sum(D["semgrep"].values())),
    fila_metrica("Bandit", "SAST", "Hallazgos (todas las severidades) ¹", sum(A["bandit"].values()), sum(D["bandit"].values())),
    fila_metrica("flawfinder", "SAST", "Avisos en el código C++", A["flawfinder"], D["flawfinder"]),
    fila_metrica("pip-audit", "SCA", "Dependencias Python vulnerables", A["pip_audit"], D["pip_audit"]),
    fila_metrica("npm audit", "SCA", "Dependencias Node vulnerables", A["npm"], D["npm"]),
    fila_metrica("Trivy (repositorio)", "Configuración", "Dockerfiles: fallos de severidad alta", A["trivy_conf"]["HIGH"], D["trivy_conf"]["HIGH"]),
    fila_metrica("Trivy (repositorio)", "Configuración", "Dockerfiles: fallos de severidad baja", A["trivy_conf"]["LOW"], D["trivy_conf"]["LOW"]),
    fila_metrica("Trivy (imágenes)", "SCA", "Detecciones críticas", A["img_total"]["CRITICAL"], D["img_total"]["CRITICAL"]),
    fila_metrica("Trivy (imágenes)", "SCA", "Detecciones altas", A["img_total"]["HIGH"], D["img_total"]["HIGH"]),
    fila_metrica("Trivy (imágenes)", "SCA", "Detecciones altas y críticas con parche disponible", chp_antes, chp_despues),
    fila_metrica("Trivy (imágenes)", "SCA", "CVE distintos de severidad alta o crítica", cve_unicos_antes, cve_unicos_despues),
    fila_metrica("Trivy (imágenes)", "SCA", "Detecciones de todas las severidades", sum(A["img_total"].values()), sum(D["img_total"].values())),
    fila_metrica("gitleaks", "Secretos", "Secretos en el historial ²", A["gitleaks"], D["gitleaks"]),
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
for ident in sorted(A["dast"]):
    a, d = A["dast"][ident], D["dast"][ident]
    dast.append((f"<b>{ident}</b>", e(a["titulo"]), f"<span class='estado {'ok' if a['estado'] == 'OK' else 'falla'}'>{a['estado']}</span>", f"<span class='estado {'ok' if d['estado'] == 'OK' else 'falla'}'>{d['estado']}</span>", e(recortar(legible(d["detalle"]), 170))))
zap_filas = []
nombres = sorted({(r, n, p) for r, n, _, p in A["zap_detalle"] + D["zap_detalle"]}, key=lambda x: ("High", "Medium", "Low", "Informational").index(x[0]))
for riesgo, nombre, plugin in nombres:
    a = next((c for r, n, c, p in A["zap_detalle"] if p == plugin), 0)
    d = next((c for r, n, c, p in D["zap_detalle"] if p == plugin), 0)
    zap_filas.append(({"Medium": "Medio", "Low": "Bajo", "Informational": "Informativo", "High": "Alto"}[riesgo], f"{e(nombre)} <span class='pie'>({plugin})</span>", str(a) if a else "—", f"<b>{d}</b>" if d else "<b>—</b>"))
S.append(f"""
<h2 id="s5">5. Resultados de los escaneos automatizados</h2>
<p>Comparación entre la línea base (<code>{e(A['versiones']['commit'][:7])}</code>) y la versión remediada
(<code>{e(escaneado)}</code>), con las mismas herramientas, versiones, reglas y guiones. Las diferencias de configuración entre las
dos corridas se declaran en 5.1 y 5.4.</p>
{barras([
    ("SAST: Semgrep + Bandit", sum(A['semgrep'].values()) + sum(A['bandit'].values()), sum(D['semgrep'].values()) + sum(D['bandit'].values())),
    ("Configuración de Dockerfiles (Trivy)", sum(A['trivy_conf'].values()), sum(D['trivy_conf'].values())),
    ("Detecciones altas y críticas en imágenes", ch_antes, ch_despues),
    ("…de ellas, con parche disponible", chp_antes, chp_despues),
    ("Alertas ZAP (medio + bajo)", zap_ml_antes, zap_ml_despues),
    ("Controles ausentes (pruebas dirigidas)", A['dast_fallas'], D['dast_fallas']),
])}
<p class="pie">Figura 1. Resultados antes y después. Cada fila está normalizada a su propio valor de línea base, por eso todas las barras grises miden lo mismo.</p>
{tabla(["Herramienta", "Tipo", "Métrica", "Antes", "Después", "Variación"], comparacion, "compacta numerica comparacion")}
<p class="pie">¹ Ninguno de los tres avisos de Bandit era una vulnerabilidad: dos se suprimieron con justificación y uno dejó de
detectarse (5.1). ² gitleaks busca cadenas con forma de secreto: en la línea base no detectó las credenciales por defecto, que son
palabras comunes; ese defecto lo prueban D-04 y D-15, no gitleaks.</p>
<h3>5.1 Análisis estático y de composición</h3>
<p>Semgrep pasó de {sum(A['semgrep'].values())} hallazgos a {sum(D['semgrep'].values())}: el contenedor del backend sin usuario propio
(V-02) y el uso de la cabecera <code>Host</code> en nginx (dos resultados, V-06) se corrigieron en el código; el cuarto era un
falso positivo y desapareció al reescribir el mensaje. flawfinder conserva {D['flawfinder']} avisos de nivel 3, todos por
<code>getenv</code>: el robot necesita leer su configuración del entorno y ahora valida lo que lee (rechaza un token vacío y un
intervalo fuera de 1–3600 s); los avisos por <code>atoi</code> y <code>usleep</code> sí se eliminaron.</p>
<div class="nota"><strong>Qué se corrigió y qué se suprimió.</strong> No todo cero es una corrección, y se declara para que la tabla
no engañe.
<ul>
<li><strong>Bandit ({sum(A['bandit'].values())} → {sum(D['bandit'].values())}).</strong> Los tres avisos eran falsos positivos (sección 2) y ninguno se
«corrigió»: B608 y B311 se suprimieron con <code># nosec</code> (Bandit los cuenta como {D['bandit_nosec']} pruebas omitidas) y B105 dejó de
detectarse porque la constante pasó a ser un conjunto de valores prohibidos; el literal sigue en el código a propósito.</li>
<li><strong>Trivy, HEALTHCHECK.</strong> La imagen de pruebas declara <code>HEALTHCHECK NONE</code>: apaga el aviso DS-0026 sin añadir una
comprobación, porque esa imagen no es un servicio.</li>
<li><strong>gitleaks.</strong> Reportó 0 secretos en la línea base y, en la primera pasada sobre la versión remediada, 16 falsos
positivos <em>introducidos por el propio trabajo de remediación</em>: la contraseña de las cuentas descartables de la suite (al
alargarla para cumplir la nueva política superó el umbral de entropía) y la huella pública de la llave GPG de CPython citada en
los reportes de Trivy. Se declararon en <code>.gitleaks.toml</code> con excepciones que exigen a la vez ruta y patrón; el
resultado final es 0, pero la línea base no usó ese archivo. El escaneo guardado cubre el historial hasta <code>{e(escaneado)}</code>.</li>
</ul>
No hay más supresiones: el repositorio no tiene <code>.trivyignore</code>, <code>nosemgrep</code> ni exclusiones de flawfinder.</div>
<h3>5.2 Imágenes de contenedor</h3>
{tabla(["Imagen", "Crít. / altas antes", "Crít. / altas después", "Con parche antes", "Con parche después", "Total antes", "Total después"], imagenes, "compacta numerica desde2")}
<p>Trivy cuenta detecciones: un mismo CVE aparece una vez por cada paquete binario e imagen que lo contiene (<code>backend</code> y
<code>mock-api</code> comparten imagen base, por eso sus filas coinciden). Las {ch_antes} detecciones altas y críticas de la línea
base son {cve_unicos_antes} CVE distintos; las {ch_despues} que quedan son {cve_unicos_despues}.</p>
<p>Las {chp_antes} detecciones altas y críticas que tenían parche se eliminaron todas: imágenes base actualizadas, parches del sistema al
construir, compilación del robot en dos etapas (la imagen final ya no lleva el compilador ni las cabeceras del núcleo) y
retiro de piezas sin uso (<code>pip</code>, <code>gosu</code>, MySQL Shell). Las {D['img_total']['HIGH']} altas que quedan están en paquetes de
Debian de las imágenes <code>python:3.13-slim</code> y <code>debian:trixie-slim</code> (util-linux, sqlite, ncurses, systemd, acl, perl
y libcurl). Trivy marca {D['estado_graves']['affected']} como <em>affected</em> y {D['estado_graves']['fix_deferred']} como <em>fix_deferred</em>: el proveedor aún no publica
la corrección. Se aceptan como riesgo residual (sección 7).</p>
<h3>5.3 Análisis dinámico: pruebas dirigidas</h3>
{tabla(["ID", "Control probado", "Antes", "Después", "Evidencia en la versión remediada"], dast, "compacta dast")}
<p class="pie">Antes: {A['dast_fallas']} controles ausentes y {A['dast_ok']} efectivos contra <code>{e(A['dast_base'])}</code>. Después: {D['dast_fallas']} ausentes y {D['dast_ok']} efectivos contra <code>{e(D['dast_base'])}</code>.
D-07 comprueba cuatro servicios; los siete están en <code>despues/usuarios-contenedores.txt</code>. Las pruebas comparten el tope de 10 altas
por IP y hora: D-10 se ejecuta cuando quedan dos altas disponibles (2 aceptadas y 8 rechazadas) y D-11, con el tope ya agotado, recibe 25
rechazos de 25.</p>
<h3>5.4 Análisis dinámico: OWASP ZAP</h3>
{tabla(["Riesgo", "Alerta (complemento)", "Instancias antes", "Instancias después"], zap_filas, "compacta numerica")}
<p><strong>Cobertura comparable.</strong> Una caída de alertas solo vale si el escáner vio la misma aplicación. En cada corrida ZAP
recorrió <strong>{D['zap_urls']} URL</strong> (antes: {A['zap_urls']}), autenticado como el mismo paciente, y la sesión seguía vigente al terminar
(<code>/api/auth/yo</code> → {A['zap_sesion']} y {D['zap_sesion']}). La línea base se escaneó por HTTP en el puerto 8080 y la versión remediada
por HTTPS en el 8443.</p>
<p><strong>Lo que la comparación no garantiza.</strong> El escaneo activo duró {A['zap_activo']} antes y {D['zap_activo']} después. En la
versión remediada el freno de fuerza bruta y el tope de altas también frenan a ZAP: parte de sus peticiones a
<code>/api/auth/ingresar</code> y <code>/api/auth/registro</code> recibe 429, de modo que esos dos formularios se ejercitaron menos que
en la línea base. El resto de la API se escaneó con la sesión del paciente. Respuestas del backend durante el escaneo de la
versión remediada (de la línea base no se guardó esta distribución):</p>
<pre class="salida">{e(respuestas_zap)}</pre>
<p>La alerta informativa nueva (<em>Re-examine Cache-control Directives</em>) tiene cinco instancias: tres son páginas de la SPA, que
no llevan datos, y dos son respuestas de <code>/api/</code> que ya salen con <code>Cache-Control: no-store</code> y que ZAP marca
igualmente para revisión.</p>
<h3>5.5 Pruebas de regresión</h3>
<p>Línea base: <code>{e(A['pytest'])}</code>. Versión remediada: <code>{e(D['pytest'])}</code>. La prueba omitida es la del tope de altas
por IP, que solo tiene sentido con los límites de producción; se ejecutó aparte con el perfil normal
(<code>despues/pytest-limites.txt</code>: 1 passed). Las {pruebas_despues - A['pytest_total']} pruebas nuevas cubren las remediaciones de
autenticación, sesión, transporte y registro; las de contenedores, imágenes y dependencias se verifican con los escáneres y las
pruebas dirigidas.</p>
<h3>5.6 Corregidas, pendientes y hallazgos adicionales</h3>
<ul>
<li><strong>Corregidas.</strong> {len(cerrados)} de los {len(HALLAZGOS)} hallazgos están cerrados y V-03 está mitigado. Por herramienta: Semgrep
{sum(A['semgrep'].values())} → {sum(D['semgrep'].values())}, fallos de configuración de Trivy {sum(A['trivy_conf'].values())} → {sum(D['trivy_conf'].values())}, dependencias
vulnerables {A['pip_audit']} → {D['pip_audit']}, detecciones con parche {chp_antes} → {chp_despues}, alertas de ZAP {zap_ml_antes} → {zap_ml_despues} y controles
dinámicos ausentes {A['dast_fallas']} → {D['dast_fallas']}.</li>
<li><strong>Pendientes.</strong> {ch_despues} detecciones altas sin parche del proveedor ({cve_unicos_despues} CVE distintos), {D['flawfinder']} avisos de
flawfinder por <code>getenv</code> que se aceptan, y las brechas de la sección 7 que ningún escáner mide (MFA, cifrado en reposo,
operación).</li>
<li><strong>Hallazgos adicionales.</strong> Repetir los escaneos sobre el trabajo en curso encontró cinco cosas que la línea base no
tenía o no mostraba, todas resueltas antes del cierre: (1) Trivy señaló el nuevo Dockerfile de la base de datos por no declarar
usuario ni comprobación de salud ({enlace('487bda6')}); (2) la imagen de la base de datos conservaba detecciones críticas y altas con
parche dentro de <code>gosu</code> y MySQL Shell, que se retiraron ({enlace('27e649b')}); (3) los 16 falsos positivos de gitleaks descritos
en 5.1; (4) la revisión contra PCI DSS mostró que el bloqueo era de 15 minutos y la inactividad de 30, y se ajustaron a 30 y 15
({enlace('fc045e9')}); (5) la revisión final encontró que Mailpit, imagen de terceros, corría como root ({enlace('5d40d11')}, verificado
aparte de los escaneos). ZAP añadió una alerta informativa (5.4). Ningún hallazgo nuevo de riesgo medio o superior quedó abierto.</li>
</ul>
""")

# 6. Cumplimiento
def tabla_cumplimiento(filas):
    return tabla(["Control", "Requisito (resumen)", "Antes", "Después", "Evidencia y brecha"], [(f"<b>{e(i)}</b>", e(t), insignia(a), insignia(d), ev) for i, t, a, d, ev in filas], "compacta cumplimiento")


def resumen_cumplimiento(nombre, a, d):
    return (e(nombre), str(d["aplicables"]), f"{a['Cumple']} / {a['Parcial']} / {a['No cumple']}", f"<b>{d['Cumple']} / {d['Parcial']} / {d['No cumple']}</b>", f"{a['ponderado']} %", f"<b>{d['ponderado']} %</b>", f"{a['estricto']} %", f"<b>{d['estricto']} %</b>")


S.append(f"""
<h2 id="s6">6. Cumplimiento de estándares</h2>
<p><strong>Marcos y pertinencia.</strong> Se evaluó la aplicación contra dos marcos. <strong>ISO/IEC 27001:2022</strong> es pertinente
porque HealthSync guarda datos de salud y el Anexo A es el catálogo de controles de seguridad de la información de referencia.
<strong>PCI DSS v4.0.1</strong> es pertinente porque la aplicación mueve un saldo de créditos entre cuentas; HealthSync no procesa
tarjetas, así que PCI DSS se aplica por analogía, tratando el saldo y las credenciales como el dato a proteger.</p>
<p><strong>Selección de controles.</strong> No se evalúan los marcos completos sino los controles que un producto de software puede
cumplir o incumplir por sí mismo. De los 93 controles del Anexo A se evalúan {iso_d['aplicables']}: los de acceso e identidad (A.5.15 a
A.5.18), privacidad (A.5.34) y los tecnológicos (A.8) relacionados con autenticación, configuración, redes, criptografía,
desarrollo y pruebas; quedan fuera los organizacionales, de personas y físicos. De PCI DSS se evalúan {pci_d['aplicables']} requisitos de
los grupos 1, 2, 4, 6, 7, 8, 10 y 11; quedan fuera los del dato de tarjeta (3), antimalware (5), seguridad física (9) y políticas
(12). Los requisitos de PCI DSS se contrastaron con el texto del estándar (junio de 2024); los títulos de ISO son traducción propia.</p>
<p><strong>Cómo se calcula.</strong> Cada control se califica <em>Cumple</em> (hay evidencia verificable), <em>Parcial</em> (el control existe
pero le falta alcance) o <em>No cumple</em>, antes y después de las remediaciones. <strong>El porcentaje de cumplimiento que se reporta
es el ponderado</strong> (los parciales valen la mitad); el <em>estricto</em> (solo los que cumplen) se muestra como cota inferior.</p>
{tabla(["Marco", "Controles evaluados", "Antes (C / P / N)", "Después (C / P / N)", "Ponderado antes", "Ponderado después", "Estricto antes", "Estricto después"], [resumen_cumplimiento("ISO/IEC 27001:2022, Anexo A", iso_a, iso_d), resumen_cumplimiento("PCI DSS v4.0.1", pci_a, pci_d)], "compacta numerica")}
<h3>6.1 ISO/IEC 27001:2022, Anexo A</h3>
{tabla_cumplimiento(CUMPLIMIENTO_ISO)}
<h3>6.2 PCI DSS v4.0.1</h3>
{tabla_cumplimiento(CUMPLIMIENTO_PCI)}
<p class="pie">Este mapa es una autoevaluación técnica del producto, no una certificación: ambos marcos exigen además políticas,
roles y procesos de la organización que un proyecto de curso no tiene.</p>
""")

# 7. Conclusiones
S.append(f"""
<h2 id="s7">7. Conclusiones</h2>
<h3>Mejoras logradas</h3>
<ul>{''.join(f'<li>{x}</li>' for x in CONCLUSIONES_MEJORAS(A, D, locals()))}</ul>
<h3>Vulnerabilidades y brechas pendientes</h3>
<p>Lo que queda abierto no tiene fecha comprometida: se deja como siguientes pasos recomendados, ordenados por riesgo.</p>
{tabla(["Pendiente", "Riesgo", "Situación", "Siguiente paso recomendado"], [(e(a), insignia(b), c, d) for a, b, c, d in PENDIENTES], "compacta")}
<h3>Oportunidades de mejora</h3>
<ul>{''.join(f'<li>{x}</li>' for x in OPORTUNIDADES)}</ul>
<h3>Lecciones</h3>
<p>Tres cosas quedaron claras. Primera: las limitaciones que la fase 1 anotó como «conocidas» eran en su mayoría baratas de
cerrar; documentar un riesgo no lo reduce. Segunda: endurecer una defensa rompe supuestos en otros sitios, y solo una suite
de regresión lo muestra a tiempo: el freno de fuerza bruta bloqueó al profesional que consultaba si ya lo habían aprobado, y la
verificación de correo hizo fallar las pruebas que cargaban saldo en cuentas recién creadas. Tercera: un cero en un escáner no
significa nada sin decir cómo se llegó a él; por eso este informe separa lo corregido de lo suprimido y de lo aceptado.</p>
""")

# Anexos
def lineas(fase: str, nombre: str, patron: str, contexto: int = 0) -> str:
    """Líneas de un archivo de evidencia que casan con `patron`, sin códigos de color."""
    texto = re.sub(r"\x1b\[[0-9;]*m", "", (ESCANEOS / fase / nombre).read_text(encoding="utf-8", errors="replace")).splitlines()
    if not texto:
        return "(archivo vacío: la herramienta no escribe salida de texto cuando no hay hallazgos)"
    salida = []
    for i, linea in enumerate(texto):
        if re.search(patron, linea):
            salida.extend(x.strip() for x in texto[i : i + 1 + contexto] if x.strip())
    return "\n".join(salida)


def extracto(nombre: str, patron: str, contexto: int = 0) -> str:
    return f"# antes/{nombre}\n{lineas('antes', nombre, patron, contexto)}\n# despues/{nombre}\n{lineas('despues', nombre, patron, contexto)}"


x_bandit = extracto('bandit.txt', r'Total issues \(by severity\)|No issues identified', 4)
x_flaw = extracto('flawfinder.txt', r'^Hits = |^Hits@level = ')
x_pip = extracto('pip-audit-tests.txt', r'vulnerabilit')
x_gitleaks = extracto('gitleaks.txt', r'commits scanned|leaks? found')
x_zap = extracto('zap/zap-consola.txt', r'Job spider found|Job activeScan finished')
x_dast = extracto('dast-dirigido.txt', r'^Resumen:')
x_pytest = extracto('pytest.txt', r'\d+ passed')
S.append(f"""
<h2 id="anexos">Anexo A. Cómo reproducir la evidencia</h2>
<pre class="salida">git checkout {e(BASE['rama'])}
python3 scripts/configurar.py                 # genera .env con secretos aleatorios
docker compose up --build -d                  # aplicación en https://127.0.0.1:8443

bash docs/seguridad/herramientas/escaneo_estatico.sh  docs/seguridad/escaneos/despues
bash docs/seguridad/herramientas/escaneo_imagenes.sh  docs/seguridad/escaneos/despues
python3 docs/seguridad/herramientas/pruebas_dirigidas.py --base https://127.0.0.1:8443 \\
        --salida docs/seguridad/escaneos/despues/dast-dirigido
bash docs/seguridad/herramientas/escaneo_zap.sh docs/seguridad/escaneos/despues \\
        https://127.0.0.1:8443 https://web:8443

# Suite completa (perfil sin topes por IP, porque sale de una sola IP)
docker compose down -v
python3 scripts/configurar.py --pruebas --forzar
docker compose up --build -d
docker compose --profile pruebas run --rm pruebas pytest -q tests</pre>
<p>Las pruebas dirigidas consumen el tope de altas por IP: entre dos corridas hay que recrear los volúmenes
(<code>docker&nbsp;compose&nbsp;down&nbsp;-v</code>). Para repetir la línea base, los guiones de esta rama se pueden ejecutar contra una copia de
trabajo de la etiqueta (<code>git worktree add ../base {e(BASE['etiqueta'])}</code>), que se levanta en <code>http://127.0.0.1:8080</code>; la
etiqueta no contiene los guiones. Tres archivos de evidencia se generaron con comandos sueltos y no con un guion:
<code>despues/zap/respuestas-backend.txt</code> (registro de accesos de gunicorn durante el escaneo), <code>despues/sesion-inactividad.txt</code>
y <code>despues/usuarios-contenedores.txt</code>.</p>
<h2>Anexo B. Escala de severidad</h2>
{tabla(["Nivel", "CVSS 3.1", "Criterio de atención"], [(insignia("Crítico"), "9.0 – 10.0", "Prioridad P1. Se corrige en esta fase todo lo que tenga corrección disponible."), (insignia("Alto"), "7.0 – 8.9", "Prioridad P1. Se corrige en esta fase todo lo que tenga corrección disponible."), (insignia("Medio"), "4.0 – 6.9", "Se corrige en esta fase; P2 si la explotación es directa por red."), (insignia("Bajo"), "0.1 – 3.9", "Endurecimiento; se corrige si el costo es bajo (P3).")], "compacta")}
<h2>Anexo C. Inventario de evidencia</h2>
{tabla(["Ruta en el repositorio", "Contenido"], [
    ("<code>docs/seguridad/escaneos/antes/</code>", "Salida cruda de todas las herramientas sobre la línea base"),
    ("<code>docs/seguridad/escaneos/despues/</code>", "La misma salida sobre la versión remediada"),
    ("<code>…/zap/zap-reporte.html</code> y <code>.json</code>", "Reporte de OWASP ZAP; <code>plan.yaml</code> es el plan de automatización usado"),
    ("<code>…/dast-dirigido.txt</code> y <code>.json</code>", "Veredicto y detalle de los 16 controles"),
    ("<code>…/imagenes/*.json</code>", "Reporte de Trivy por imagen"),
    ("<code>…/despues/pytest.txt</code> y <code>pytest-limites.txt</code>", "Suite de integración y la prueba del tope de altas"),
    ("<code>…/despues/sesion-inactividad.txt</code>", "Caducidad de la sesión por inactividad (V-05, PCI DSS 8.2.8)"),
    ("<code>…/despues/usuarios-contenedores.txt</code>", "Usuario y estado de salud de los siete servicios (V-02, V-14)"),
    ("<code>docs/seguridad/herramientas/</code>", "Guiones de escaneo (los mismos para antes y después)"),
    ("<code>docs/seguridad/sbom/healthsync.cdx.json</code>", "Inventario de componentes (CycloneDX)"),
    ("<code>.gitleaks.toml</code>", "Falsos positivos de gitleaks declarados (5.1)"),
    ("<code>docs/decisions/0001-seguridad-fase1.md</code> y <code>0002-seguridad-fase3.md</code>", "Decisiones de diseño de seguridad"),
    ("<code>tests/test_fase3_*.py</code>", "Pruebas de regresión de las remediaciones"),
    ("<code>docs/seguridad/informe/</code>", "Generador de este informe (<code>generar_informe.py</code>, <code>contenido.py</code>)"),
], "compacta")}
<h2>Anexo D. Extractos de la salida de las herramientas</h2>
<p>Líneas copiadas sin editar de los archivos de evidencia; el resto de cada salida está en las rutas del anexo C.</p>
<pre class="salida"><span class="ruta">Bandit: totales por severidad</span>
{e(x_bandit)}

<span class="ruta">flawfinder</span>
{e(x_flaw)}

<span class="ruta">pip-audit sobre tests/requirements.txt</span>
{e(x_pip)}

<span class="ruta">gitleaks</span>
{e(x_gitleaks)}

<span class="ruta">OWASP ZAP: plan de automatización</span>
{e(x_zap)}

<span class="ruta">Pruebas dirigidas</span>
{e(x_dast)}

<span class="ruta">pytest</span>
{e(x_pytest)}</pre>
<h2>Referencias</h2>
<ul class="referencias">
<li>FIRST. <em>Common Vulnerability Scoring System v3.1: Specification Document</em>. first.org/cvss/v3.1/specification-document</li>
<li>International Organization for Standardization. <em>ISO/IEC 27001:2022, Information security, cybersecurity and privacy protection — Information security management systems — Requirements</em>.</li>
<li>OWASP Foundation. <em>OWASP Top 10:2025</em>. owasp.org/Top10</li>
<li>OWASP Foundation. <em>Web Security Testing Guide (WSTG)</em>. owasp.org/www-project-web-security-testing-guide</li>
<li>PCI Security Standards Council. <em>Payment Card Industry Data Security Standard: Requirements and Testing Procedures, v4.0.1</em>, junio de 2024.</li>
<li>MITRE. <em>Common Weakness Enumeration (CWE)</em>. cwe.mitre.org</li>
</ul>
""")

ESTILO = (Path(__file__).parent / "estilo.css").read_text(encoding="utf-8")
documento = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<title>Informe de remediaciones, cumplimiento y escaneos · HealthSync · Grupo 80</title>
<meta name="author" content="{e(' y '.join(INTEGRANTES))}">
<style>{ESTILO}</style></head><body>
{''.join(S)}
</body></html>"""
(Path(__file__).parent / "informe.html").write_text(documento, encoding="utf-8")
print("informe.html generado:", len(documento), "caracteres")
print(f"hallazgos={len(HALLAZGOS)} altos={len(altos)} medios={len(medios)} bajos={len(bajos)} cerrados={len(cerrados)}")
print(f"img C+H {ch_antes}->{ch_despues} con parche {chp_antes}->{chp_despues}; CVE únicos {cve_unicos_antes}->{cve_unicos_despues}; pruebas {A['pytest_total']}->{pruebas_despues}")
print(f"ISO {iso_a} -> {iso_d}\nPCI {pci_a} -> {pci_d}")
