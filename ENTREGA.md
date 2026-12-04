# Ficha de entrega

> El grupo auditor usará esta ficha para levantar y probar la aplicación.

## Datos del grupo

- **Grupo:** grupo80
- **Integrantes:** Nestor Alejandro Rodriguez, Carlos Daniel Sandoval
- **Caso:** healthsync
- **Versión entregada:** commit `0e3ef44` (`0e3ef448ba08ccb0955742e555cd33f04589e8f7`), rama `main`. El código entregado es idéntico a ese commit; el único cambio posterior es esta línea de la ficha.
- **Fecha:** 2026-12-03

## Cómo levantar la aplicación

Siga `GUIA_AUDITOR.md` y el `README.md`. Resumen, desde la raíz del proyecto:

```bash
cp .env.example .env              # Windows PowerShell: Copy-Item .env.example .env
# primer plano (con logs, bloquea la terminal): docker compose up --build
docker compose up --build -d
docker compose ps
```

`CASO=healthsync` ya viene en `.env.example`. Pasos adicionales: ninguno.

- Aplicación: http://localhost:8080
- Correos (Mailpit): http://localhost:8025

La primera construcción tarda varios minutos. Cuando `db`, `backend` y `mailpit` estén `healthy` y el servicio `seed` haya terminado con código 0, la aplicación está lista. Los puertos 8080, 8025 y 3306 se publican solo en `127.0.0.1`.

Los robots en C++ corren como dos servicios: `worker-validacion` (cada 60 s) y `worker-alertas` (cada 1 s). Puede ver su actividad con `docker compose logs -f worker-validacion` y `docker compose logs -f worker-alertas`.

### Ejecutar las pruebas automáticas

Recomendado, para partir de datos limpios (las pruebas crean datos):

```bash
docker compose down -v
docker compose up --build -d
docker compose --profile pruebas run --rm pruebas pytest -q tests
```

La suite completa tiene 120 pruebas y tarda unos 2,5 minutos porque incluye las que esperan a los robots. La versión rápida omite esas últimas: `docker compose --profile pruebas run --rm pruebas pytest -q tests -m "not lento"`. Las pruebas unitarias del robot C++ corren durante la construcción de la imagen del worker (`make test`).

## Cuentas de prueba

Todas usan la contraseña `SEED_PASSWORD` del `.env` (por defecto `prueba123`), salvo el administrador, que usa `ADMIN_PASSWORD` (por defecto `admin123`). Son valores solo para laboratorio local; no los reutilice. La semilla es idempotente: reiniciar la pila no duplica datos.

| Rol | Correo | Datos semilla asociados |
|---|---|---|
| admin | valor de `ADMIN_EMAIL` (por defecto `admin@plantilla.test`) | Panel de administración: aprueba o rechaza profesionales pendientes. |
| paciente | `paciente1@healthsync.test` (Paciente Uno) | 180 créditos (200 iniciales menos 20 de una consulta completada de ejemplo). Dispositivo FitBand vinculado con métricas de 7 días. Alerta "frecuencia cardíaca mayor que 120" que avisa a Profesional Uno. 10 puntos por haber referido a Paciente Tres. Historial con 1 cita completada con Profesional Uno (con diagnóstico y notas). |
| paciente | `paciente2@healthsync.test` (Paciente Dos) | 200 créditos. Dispositivo vinculado con métricas. |
| paciente | `paciente3@healthsync.test` (Paciente Tres) | 50 créditos. Referido por Paciente Uno. |
| profesional | `profesional1@healthsync.test` (Profesional Uno) | Activo. Medicina general, tarifa 20 créditos, con foto de tarjeta. Franjas libres los próximos 5 días de 14:00 a 15:30 UTC. |
| profesional | `profesional2@healthsync.test` (Profesional Dos) | Activo. Cardiología, tarifa 30 créditos, con foto. Franjas libres los próximos 5 días. |
| profesional | `profesional3@healthsync.test` (Profesional Tres) | Pendiente con documentación completa (Neumología). El robot de validación lo aprueba en unos 60 s y le envía un correo de activación (ver Mailpit). |
| profesional | `profesional4@healthsync.test` (Profesional Cuatro) | Pendiente sin foto de tarjeta (Pediatría). El robot no lo aprueba: sirve para probar a mano la aprobación o el rechazo desde el panel del admin. |
| infraestructura | `banco@healthsync.test` | Cuenta de fondeo de las pruebas automáticas (100000 créditos). **No forma parte del caso de negocio**: es infraestructura de pruebas y puede ignorarse al auditar la lógica de negocio. |

Mientras `profesional3` y `profesional4` están pendientes no aparecen en el directorio ni pueden iniciar su operación.

### Recorrido sugerido para el auditor

1. Entre como `paciente1`: Wearables (métricas), Alertas (la regla de frecuencia cardíaca), Consultas (historial y reserva), Créditos (saldo, transferencias, referidos).
2. Entre como admin: Solicitudes pendientes (`profesional4`).
3. Revise Mailpit tras reservar una cita, transferir, aprobar a un profesional o cuando se dispare una alerta.
4. Regístrese como paciente o profesional (con foto JPG o PNG de hasta 2 MB) para probar el registro público.

## Estado de los módulos

| Módulo | Estado | Observaciones |
|---|---|---|
| Registro y verificación | completo | Registro con rol y fecha de nacimiento, foto de tarjeta validada por magic bytes, panel de admin (aprobar o rechazar con motivo), referidos (10 puntos), canje de 100 puntos por 1 mes premium y bot de validación en C++. El premium es solo una marca con fecha de vencimiento. |
| Wearables | completo | Vinculación de un dispositivo por paciente, importación de 4 métricas de los últimos 7 días desde el simulador, sincronización manual y automática (robot de validación, cada 60 s). |
| Consultas virtuales | completo | Directorio con tarifa y franjas, reserva atómica con cobro en créditos, consentimiento revocable para compartir métricas, notas y diagnóstico, cancelación con reembolso total, historial. "Realizar la consulta" significa abrir la cita, ver métricas y registrar notas (sin video). |
| Alertas programadas | completo | Reglas por paciente, robot en C++ cada segundo, notificación por correo al paciente y opcionalmente a un profesional con cita previa; una lectura no dispara dos veces la misma regla. |
| Transferencias | completo | Saldo, movimientos y transferencias atómicas entre cuentas activas, sin saldo negativo ni doble cobro ante concurrencia. |

## Limitaciones conocidas

Seguridad (decisión documentada en `docs/decisions/0001-seguridad-fase1.md`; se corrigieron las vulnerabilidades graves heredadas de la plantilla, pero esto queda abierto a propósito):

- **Sin tokens CSRF.** Se mitiga con la cookie `SameSite=Lax`, con que todas las rutas que cambian estado exigen cuerpo JSON (solo `POST /auth/registro` acepta además multipart, por la foto; un formulario urlencoded recibe 415) y con una comprobación de `Origin` / `Sec-Fetch-Site` que rechaza con 403 las escrituras de otro origen. No es un token anti-CSRF: depende de que el navegador envíe esas cabeceras.
- **Sin rate limiting ni bloqueo por intentos fallidos** en el inicio de sesión (fuerza bruta posible).
- **Sin cabeceras de seguridad** (CSP, HSTS).
- **Sin cifrado en reposo** de los datos clínicos en MySQL.
- Sin autenticación multifactor.

Riesgos aceptados en la fase 1 (conocidos y fuera de alcance):

- **Correo sin límite por intervalo.** Cada paciente tiene un tope de 20 alertas, pero no hay límite de correos por unidad de tiempo: una alerta puede enviar un correo por cada lectura que la cumpla (saturación del robot y del buzón).
- **Granjas de referidos.** Cuentas desechables pueden registrarse con un mismo código para acumular puntos (+10 por referido).
- **Sesión sin estado.** La cookie firmada vale hasta que vence (8 h); no hay lista de revocación, así que una cookie robada sigue siendo válida aunque el usuario salga.
- **Backend como root y MySQL como root.** El contenedor del backend corre como root y la aplicación se conecta a MySQL con la cuenta `root`.
- **Aprobación automática solo por completitud**, como pide el enunciado del caso: el robot no verifica que la tarjeta profesional sea auténtica.
- **Endurecimiento extra de contenedores y robots** (usuario sin privilegios, sistema de archivos de solo lectura, límites de recursos) no aplicado.

Controles añadidos en la ronda final de revisión: clave de sesión generada (nunca la pública del repositorio), exigencia de JSON y comprobación de origen, validación estricta de correo y de caracteres de control, tope de 20 alertas por paciente, salida solo por `POST`, hash de relleno en el login (sin enumeración por tiempos), token interno que falla cerrado, `CORS_ORIGINS` vacío por defecto y horizonte de 90 días para las franjas.

Funcionales:

- **No hay pasarela de pagos.** Los créditos solo se obtienen por la semilla o por transferencias entre usuarios.
- **El plan premium es solo una marca** con fecha de vencimiento; no otorga beneficios.
- **Sin videollamada.** "Realizar la consulta" es abrir la cita, ver las métricas (con consentimiento) y registrar notas y diagnóstico.
- **La sincronización automática de wearables es serial** sobre todos los pacientes con dispositivo; con muchos dispositivos un ciclo de 60 s podría tardar más que el intervalo. La llamada del robot caduca a los 15 s (`CURLOPT_TIMEOUT`, el log dice "respondió 0") aunque el backend siga y termine el trabajo.
- **La tarifa vigente del profesional no se muestra en la interfaz**: el formulario de tarifa parte de 20 (el valor por defecto) aunque la tarifa guardada sea otra.
- **No hay pruebas unitarias de frontend**; se verifica con `npm run build` y recorrido manual. Las pruebas de backend son de integración contra la pila levantada, y no se mide cobertura en porcentaje.
- Las pruebas automáticas crean datos y consumen créditos del banco de pruebas; conviene recrear el volumen antes de una corrida completa.
