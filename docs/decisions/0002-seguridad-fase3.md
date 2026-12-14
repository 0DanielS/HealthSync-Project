# ADR 0002: Remediaciones de la fase 3

- **Estado:** Aceptado
- **Fecha:** 2026-12-13
- **Rama:** `seguridad/fase3-remediaciones`

## Contexto

El grupo que debía auditar esta aplicación en la fase 2 no entregó su informe. Por indicación de la docente, el grupo 80 ejecutó los escaneos sobre su propia aplicación y remedió lo que encontró. La línea base es el commit `f9b1f42` (etiqueta `fase3-base`); los hallazgos, el plan, la evidencia y el cumplimiento están en `docs/seguridad/informe/`.

## Decisiones

| Tema | Decisión | Por qué |
|---|---|---|
| Secretos | El repositorio no trae ninguno. `scripts/configurar.py` los genera y la aplicación no arranca con un secreto ausente, corto o con un valor público conocido. | Un valor por defecto "solo para laboratorio" termina en producción. Fallar al arrancar es más barato que detectar la fuga después. |
| Base de datos | El backend usa una cuenta con `SELECT`, `INSERT`, `UPDATE` y `DELETE` sobre su base; root queda para la administración. El contenedor corre como `mysql`. | Una inyección o un fallo del backend ya no puede borrar el esquema ni leer otras bases. |
| Sesiones | La cookie firmada lleva un identificador cuya huella SHA-256 vive en la tabla `sesiones`; salir la borra. Caducan a las 8 h o tras 15 minutos sin uso. | Con cookies sin estado, cerrar sesión no invalidaba una cookie robada. La tabla guarda la huella y no el identificador, así que leerla no permite suplantar a nadie. |
| Fuerza bruta | Contadores en MySQL con un `INSERT ... ON DUPLICATE KEY UPDATE` atómico: 5 intentos por cuenta, el sexto bloquea 30 minutos; 50 fallos por IP en 30 minutos. El bloqueo responde igual para correos que no existen. | Sin dependencia nueva (Redis) y correcto con varios procesos de gunicorn. Se acepta que un tercero pueda bloquear una cuenta ajena durante 30 minutos. |
| Registro | Toda cuenta nace pendiente y se activa al abrir un enlace de un solo uso (token en el fragmento de la URL, huella en la base). Los puntos de referido se acreditan al confirmar. La respuesta es la misma exista o no el correo. Tope de 10 altas por IP y hora. | Cierra las granjas de referidos y la enumeración de cuentas con un solo mecanismo. |
| Transporte | nginx termina TLS 1.2/1.3 en 8443 con un certificado del volumen `certificados` (autofirmado si no hay otro); 8080 solo redirige. HSTS en el servidor por IP, no en `localhost`. Cookie `Secure`. | HSTS sobre `localhost` afectaría a todos los puertos de desarrollo del equipo; sobre una IP no rige. |
| Cabeceras | CSP sin `unsafe-inline` (se quitaron los estilos en línea de la SPA), `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`; `server_tokens off`. | Una CSP estricta es la segunda barrera frente a XSS; Vue ya escapa la salida. |
| Contenedores | Todos los servicios corren sin root, con `HEALTHCHECK`, imágenes parchadas al construir y sin herramientas de compilación en la imagen final del robot. | Reduce lo que gana un atacante que logra ejecutar código dentro de un contenedor. |
| Límites en pruebas | `scripts/configurar.py --pruebas` relaja solo los topes por IP. El tope por cuenta sigue activo y tiene pruebas propias. | La suite registra cientos de cuentas desde una sola IP; desactivar el control entero habría dejado la defensa sin probar. |

## Consecuencias

- Levantar la aplicación exige un paso previo (`python3 scripts/configurar.py`) y aceptar el certificado autofirmado en el navegador.
- Regenerar el `.env` obliga a recrear los volúmenes (`docker compose down -v`).
- Las cuentas nuevas necesitan abrir el enlace que llega a Mailpit antes de ingresar.
- Queda fuera de alcance, y se reporta como pendiente: MFA, cambio y recuperación de contraseña, cifrado en reposo, TLS entre contenedores, límite de correos de alerta y los CVE sin parche del proveedor.
