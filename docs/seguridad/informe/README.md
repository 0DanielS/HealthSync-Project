# Informe de la fase 3

- `Informe-Remediaciones-Grupo80.pdf`: el entregable.
- `contenido.py`: hallazgos, plan (responsables y fechas), mapa de cumplimiento y conclusiones.
- `generar_informe.py`: calcula las tablas de escaneo desde `docs/seguridad/escaneos/{antes,despues}` y arma `informe.html`.
- `estilo.css`: estilos de impresión.

Para regenerar el PDF después de editar `contenido.py`:

```bash
python3 docs/seguridad/informe/generar_informe.py
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --no-pdf-header-footer \
  --print-to-pdf=docs/seguridad/informe/Informe-Remediaciones-Grupo80.pdf docs/seguridad/informe/informe.html
```
