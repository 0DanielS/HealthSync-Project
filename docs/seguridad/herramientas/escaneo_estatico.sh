#!/usr/bin/env bash
# Análisis estático y de dependencias de HealthSync. Se ejecuta igual antes y después de remediar.
# Uso: docs/seguridad/herramientas/escaneo_estatico.sh docs/seguridad/escaneos/antes
set -u
SALIDA="${1:?Indique la carpeta de salida}"
RAIZ="$(git rev-parse --show-toplevel)"
cd "$RAIZ"
mkdir -p "$SALIDA"
SALIDA="$(cd "$SALIDA" && pwd)"

{
  echo "fecha_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "commit: $(git rev-parse HEAD)"
  echo "semgrep: $(semgrep --version 2>/dev/null | tail -1)"
  echo "bandit: $(bandit --version 2>/dev/null | head -1)"
  echo "pip-audit: $(pip-audit --version 2>/dev/null)"
  echo "trivy: $(trivy --version 2>/dev/null | head -1)"
  echo "gitleaks: $(gitleaks version 2>/dev/null)"
  echo "flawfinder: $(flawfinder --version 2>/dev/null)"
  echo "npm: $(npm --version 2>/dev/null)"
} > "$SALIDA/versiones.txt"

CODIGO=(backend frontend worker mock-api tests scripts database docker-compose.yml)
REGLAS=(p/python p/flask p/javascript p/dockerfile p/docker-compose p/nginx p/c p/security-audit p/secrets p/owasp-top-ten)
CONFIG=()
for regla in "${REGLAS[@]}"; do CONFIG+=(--config "$regla"); done

semgrep scan "${CONFIG[@]}" --metrics=off --quiet --json --output "$SALIDA/semgrep.json" "${CODIGO[@]}" || true
semgrep scan "${CONFIG[@]}" --metrics=off --quiet --text --output "$SALIDA/semgrep.txt" "${CODIGO[@]}" || true

bandit -r backend mock-api scripts -f json -o "$SALIDA/bandit.json" -q || true
bandit -r backend mock-api scripts -f txt -o "$SALIDA/bandit.txt" -q || true

for req in backend/requirements.txt mock-api/requirements.txt tests/requirements.txt; do
  nombre="pip-audit-$(dirname "$req" | tr '/' '-')"
  pip-audit -r "$req" --no-deps --disable-pip -f json -o "$SALIDA/$nombre.json" > "$SALIDA/$nombre.txt" 2>&1 || true
done

(cd frontend && npm audit --registry=https://registry.npmjs.org --json > "$SALIDA/npm-audit.json" 2> "$SALIDA/npm-audit.err") || true

trivy fs --quiet --scanners vuln,secret,misconfig --skip-dirs entregas --skip-dirs docs \
  --format json --output "$SALIDA/trivy-fs.json" . || true
trivy fs --quiet --scanners vuln,secret,misconfig --skip-dirs entregas --skip-dirs docs \
  --format table --output "$SALIDA/trivy-fs.txt" . || true

gitleaks detect --source . --no-banner --redact --report-format json \
  --report-path "$SALIDA/gitleaks.json" > "$SALIDA/gitleaks.txt" 2>&1 || true

flawfinder --minlevel=1 --columns --context worker/src > "$SALIDA/flawfinder.txt" 2>&1 || true

echo "Escaneo estático terminado: $SALIDA"
