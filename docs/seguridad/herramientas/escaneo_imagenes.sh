#!/usr/bin/env bash
# CVE conocidos en las imágenes de contenedor de la pila levantada (Trivy). Igual antes y después.
# Uso: docs/seguridad/herramientas/escaneo_imagenes.sh docs/seguridad/escaneos/antes
set -u
SALIDA="${1:?Indique la carpeta de salida}"
cd "$(git rev-parse --show-toplevel)"
mkdir -p "$SALIDA/imagenes"

for servicio in backend web worker-validacion mock-api db mailpit; do
  imagen="$(docker compose images --format json "$servicio" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["Repository"]+":"+d[0]["Tag"])')"
  echo "$servicio -> $imagen"
  trivy image --quiet --scanners vuln --format json --output "$SALIDA/imagenes/$servicio.json" "$imagen" || true
done
echo "Escaneo de imágenes terminado: $SALIDA/imagenes"
