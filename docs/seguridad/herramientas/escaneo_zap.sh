#!/usr/bin/env bash
# Escaneo dinámico con OWASP ZAP (Automation Framework): araña, escaneo pasivo y activo autenticado
# como paciente1. La sesión se abre fuera de ZAP y se inyecta como cabecera Cookie en cada petición.
# Uso: docs/seguridad/herramientas/escaneo_zap.sh docs/seguridad/escaneos/antes http://127.0.0.1:8080 http://web
#   $2 = URL pública (para abrir la sesión desde el anfitrión)
#   $3 = URL de la aplicación vista desde la red de Compose (la que escanea ZAP)
set -euo pipefail
SALIDA="${1:?carpeta de salida}"
PUBLICA="${2:?URL pública}"
INTERNA="${3:?URL interna}"
cd "$(git rev-parse --show-toplevel)"
mkdir -p "$SALIDA/zap"
DESTINO="$(cd "$SALIDA/zap" && pwd)"
chmod 777 "$DESTINO"

clave="$(grep -E '^SEED_PASSWORD=' .env | cut -d= -f2-)"
tarro="$(mktemp)"
curl -sk -c "$tarro" -H 'Content-Type: application/json' \
  -d "{\"email\":\"paciente1@healthsync.test\",\"password\":\"$clave\"}" "$PUBLICA/api/auth/ingresar" > /dev/null
cookie="$(awk '$6=="sesion"{print $7}' "$tarro")"
id_cuenta="$(curl -sk -b "sesion=$cookie" "$PUBLICA/api/auth/yo" | python3 -c 'import json,sys; print(json.load(sys.stdin)["usuario"]["id"])')"
rm -f "$tarro"
[ -n "$cookie" ] || { echo "No se pudo abrir la sesión de paciente1"; exit 1; }

peticion() {  # método ruta [cuerpo JSON]
  printf '      - url: "%s%s"\n        method: "%s"\n' "$INTERNA" "$2" "$1"
  if [ "$#" -ge 3 ]; then
    printf '        headers:\n          - "Content-Type: application/json"\n        data: %s\n' "'$3'"
  fi
}

{
cat <<YAML
env:
  contexts:
    - name: healthsync
      urls: ["$INTERNA"]
      includePaths: ["$INTERNA.*"]
      excludePaths: ["$INTERNA/api/auth/salir.*", "$INTERNA/api/wearables/dispositivo.*"]
  parameters:
    failOnError: false
    failOnWarning: false
    progressToStdout: true
jobs:
  - type: passiveScan-config
    parameters:
      maxAlertsPerRule: 10
      scanOnlyInScope: true
  - type: replacer
    parameters:
      deleteAllRules: true
    rules:
      - description: "Sesión de paciente1 inyectada"
        url: "$INTERNA.*"
        matchType: req_header
        matchString: Cookie
        matchRegex: false
        replacementString: "sesion=$cookie"
  - type: requestor
    requests:
YAML
for ruta in / /ingresar /registro /directorio /api/salud /api/config "/api/directorio?q=Uno" /api/auth/yo \
  "/api/cuentas/$id_cuenta" /api/ejemplo/api-externa /api/creditos /api/referidos /api/wearables/metricas \
  "/api/wearables/metricas?tipo=heart-rate&dias=7" /api/wearables/resumen /api/alertas /api/alertas/disparos \
  /api/alertas/profesionales-vinculados /api/consultas/profesionales /api/consultas/franjas /api/consultas/citas \
  /api/consultas/citas/1 /api/consultas/citas/1/metricas /api/admin/solicitudes /api/admin/solicitudes/1/foto; do
  peticion GET "$ruta"
done
peticion POST /api/auth/ingresar '{"email":"nadie@healthsync.test","password":"incorrecta"}'
peticion POST /api/auth/registro '{"nombre":"Zap Uno","email":"zap-uno@zap.test","password":"Clave-Segura-2026!","rol":"paciente","fecha_nacimiento":"1990-05-10","codigo_referido":""}'
peticion PUT "/api/cuentas/$id_cuenta" '{"nombre":"Paciente Uno"}'
peticion POST /api/alertas '{"tipo":"heart-rate","operador":"mayor","umbral":150,"notificar_profesional":false}'
peticion PUT /api/alertas/1 '{"activa":true}'
peticion POST /api/creditos/transferir '{"email_destino":"paciente2@healthsync.test","monto":1}'
peticion POST /api/consultas/citas '{"franja_id":1,"consentimiento_metricas":false}'
peticion PUT /api/consultas/citas/1/consentimiento '{"consentimiento_metricas":true}'
peticion POST /api/consultas/citas/1/cancelar '{}'
peticion POST /api/referidos/canjear '{}'
peticion POST /api/wearables/sincronizar '{}'
cat <<YAML
  - type: spider
    parameters:
      context: healthsync
      url: "$INTERNA"
      maxDuration: 2
  - type: passiveScan-wait
    parameters:
      maxDuration: 5
  - type: activeScan
    parameters:
      context: healthsync
      maxScanDurationInMins: 15
  - type: passiveScan-wait
    parameters:
      maxDuration: 5
  - type: report
    parameters:
      template: traditional-json
      reportDir: /zap/wrk
      reportFile: zap-reporte.json
  - type: report
    parameters:
      template: traditional-html
      reportDir: /zap/wrk
      reportFile: zap-reporte.html
YAML
} > "$DESTINO/plan.yaml"

red="$(docker compose ps -q web | xargs docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}')"
docker run --rm --network "$red" -v "$DESTINO:/zap/wrk:rw" zaproxy/zap-stable:latest \
  zap.sh -cmd -autorun /zap/wrk/plan.yaml > "$DESTINO/zap-consola.txt" 2>&1 || true

# El valor de la cookie no se conserva en la evidencia.
for archivo in plan.yaml zap-consola.txt; do
  sed -i.bak "s/sesion=$cookie/sesion=<omitida>/g" "$DESTINO/$archivo" && rm -f "$DESTINO/$archivo.bak"
done
{
  echo "version_zap: $(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["@version"])' "$DESTINO/zap-reporte.json")"
  echo "sesion_vigente_al_terminar: $(curl -sk -o /dev/null -w '%{http_code}' -b "sesion=$cookie" "$PUBLICA/api/auth/yo")"
} > "$DESTINO/zap-control.txt"
cat "$DESTINO/zap-control.txt"
