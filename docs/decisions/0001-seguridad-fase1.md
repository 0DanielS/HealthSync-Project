# ADR 0001: Nivel de seguridad de la fase 1 ("base razonable")

- **Estado:** Aceptado
- **Fecha:** 2026-11-28
- **Rama:** `feat/healthsync-modulos`

## Contexto

La plantilla del curso trae, a propósito, vulnerabilidades graves (inyección SQL, contraseñas con MD5, registro con cualquier rol, IDOR, XSS, SSRF, CORS abierto, entre otras). En la fase 1 el grupo construye los cinco módulos del caso HealthSync sobre esa plantilla; en la fase 2 otro grupo audita la aplicación. Había que decidir cuánto endurecer antes de entregar.

Criterios que pesaron en la decisión:

- La rúbrica de la fase 1 premia funcionalidad completa (3.0) y calidad y organización del código (2.0).
- Entregar una aplicación con las vulnerabilidades heredadas intactas haría que la auditoría se centrara en defectos de la plantilla y no en las decisiones del grupo.
- El tiempo hasta la entrega (2026-12-03) es corto y las unidades de trabajo deben ser pequeñas.
- La aplicación maneja datos de salud ficticios (métricas, diagnósticos, notas), así que los fallos de control de acceso son especialmente graves.

### Contexto de diseño

La aplicación usa un `Blueprint` de Flask por módulo (`backend/app/rutas_*.py`), una capa pequeña de servicios compartidos (`backend/app/servicios/`: cuentas, créditos, archivos, wearables, alertas), tablas nuevas en `database/init/02-modulos.sql` y un solo binario C++ con dos modos (`validacion` y `alertas`) desplegado como dos servicios. Las rutas validan sesión y rol en el servidor y las consultas comprueban que el recurso pertenezca a quien lo pide. Los saldos son enteros no negativos (`CHECK`) y las operaciones sobre créditos y reservas usan transacciones con `SELECT ... FOR UPDATE`. Fechas y horas se guardan en UTC.

## Decisión

Se adopta la **opción A: extender la plantilla con una base de seguridad razonable**. Se corrigen las 18 vulnerabilidades o debilidades de la tabla siguiente y los módulos nuevos se escriben con controles básicos desde el inicio (validación de entrada en el servidor, SQL parametrizado, comprobación de pertenencia del recurso en cada ruta, transacciones con `SELECT ... FOR UPDATE` para saldos y reservas, respuestas sin `password_hash` ni rutas internas).

Lo que no se endurece (CSRF con tokens, rate limiting, cabeceras de seguridad, cifrado en reposo) se documenta como limitación conocida en `ENTREGA.md`.

### Correcciones aplicadas

La columna "Verificación" nombra el archivo de `tests/` que cubre la corrección. Donde no hay prueba automática se indica cómo se comprueba.

| # | Problema heredado | Corrección | Verificación |
|---|---|---|---|
| S1 | SQLi en `/auth/ingresar` y `/directorio` | SQL parametrizado; el `LIKE` usa un parámetro con `%` concatenado en Python. | `tests/test_auth.py::test_login_sqli_no_entra`, `tests/test_generales.py::test_directorio_sqli_no_filtra` |
| S2 | Contraseñas con MD5 sin sal | `werkzeug.security.generate_password_hash` / `check_password_hash` en el registro, el login y la semilla. | `tests/test_auth.py::test_cuenta_semilla_ingresa_con_hash_nuevo` |
| S3 | Registro con cualquier `rol` (incluido `admin`) | Lista blanca: solo roles con `registro_publico: true`. | `tests/test_auth.py::test_registro_rol_admin_rechazado` |
| S4 | La respuesta del login devuelve la fila completa (`password_hash`) | Se devuelven solo `id`, `nombre`, `email` y `rol`. | `tests/test_auth.py::test_login_no_devuelve_hash` |
| S5 | IDOR en `GET/PUT /cuentas/<id>` | Solo la cuenta propia (o admin para GET). | `tests/test_generales.py::test_idor_get_cuenta_ajena`, `test_idor_put_cuenta_ajena` |
| S6 | Mass assignment en `PUT /cuentas/<id>` | Lista blanca de campos editables: `nombre`. | `tests/test_generales.py::test_put_no_cambia_rol` |
| S7 | El error 500 devuelve excepción y traza | Mensaje genérico; la traza queda solo en el log. | Sin prueba automática (no hay un endpoint que fuerce un 500 de forma segura). Se comprueba en `backend/app/__init__.py` (manejador de errores). |
| S8 | CORS refleja cualquier origen con credenciales | Lista blanca desde `CORS_ORIGINS` (vacía por defecto; solo el servidor de Vite, `http://127.0.0.1:5173`, la necesita). | `tests/test_generales.py::test_cors_origen_ajeno` |
| S9 | Cookie de sesión sin `HttpOnly` y de 30 días | `HttpOnly`, `SameSite=Lax`, 8 horas. El frontend comprueba la sesión con `/api/auth/yo`. | `tests/test_generales.py::test_cookie_httponly` |
| S10 | SSRF por `?url=` en `/ejemplo/api-externa` | Se elimina el parámetro; solo se consultan rutas fijas de la API configurada. | `tests/test_generales.py::test_ssrf_parametro_url_ignorado` |
| S11 | XSS por `v-html` en 5 vistas | Interpolación de texto `{{ }}`. | Sin prueba automática (no hay pruebas de frontend). Se comprueba con `grep v-html frontend/src` y con `npm run build`. |
| S12 | Robot C++: `strcpy` en `char[64]` y `system()` con datos de usuarios | Se elimina `registrar_pendiente`; el log usa `std::cout`. Compilación con `-O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fPIE -pie`. | `make test` en la construcción de `worker/Dockerfile` (`worker/src/test_logica.cpp`); `tests/test_admin.py::test_robot_aprueba_profesional_completo` (marcada `lento`). |
| S13 | Comparación del token interno con `!=` | `hmac.compare_digest`. | `tests/test_admin.py::test_interno_sin_token_401` |
| S14 | MySQL, Mailpit y la web expuestos en todas las interfaces | Se publican solo en `127.0.0.1` (`docker-compose.yml`). | Sin prueba automática; se comprueba con `docker compose ps`. |
| S15 | `.dockerignore` no excluye `.env` y el backend hace `COPY . .` | Se excluyen `.env` (y `.env.*` salvo el ejemplo), `docs`, `tests`, `entregas` y `.superpowers` de la imagen. | Sin prueba automática; se comprueba leyendo `.dockerignore`. |
| S16 | Subida de archivos (nueva) | Magic bytes, límite de 2 MB por archivo (`MAX_BYTES` en `servicios/archivos.py`) y de 3 MB por petición (`MAX_CONTENT_LENGTH`), nombre UUID, almacenamiento fuera del web root y descarga solo para admin. | `tests/test_registro.py::test_registro_profesional_rechaza_archivo_falso`, `test_registro_profesional_rechaza_archivo_grande`; `tests/test_admin.py::test_paciente_no_accede_admin`, `test_admin_lista_y_ve_foto` |
| S17 | nginx publica `/api/internal/*` hacia el exterior, protegido solo por el token | nginx responde 404 en `/api/internal/`; los robots siguen llamando al backend por la red interna de Docker. | `tests/test_infra.py::test_internal_no_expuesto_por_nginx`, `test_internal_accesible_en_red_interna` |
| S18 | El directorio público lista todas las cuentas activas, incluidos los pacientes | El directorio muestra solo profesionales activos (nombre y especialidad). | `tests/test_generales.py::test_directorio_solo_profesionales`, `tests/test_registro.py::test_directorio_muestra_especialidad` |

### Controles añadidos tras la revisión final

| # | Hallazgo | Control | Verificación |
|---|---|---|---|
| F1 | `SECRET_KEY` pública (`plantilla-secreta`) en un repositorio público: cualquiera falsificaba una sesión de admin | `config.cargar_secret_key()` usa `SECRET_KEY` solo si tiene 32+ caracteres y no es el valor público; si no, genera una clave aleatoria y la guarda (modo 0600, `O_EXCL`) en el volumen `archivos`, con aviso en el log. No se aborta el arranque: la app levanta con el archivo de variables de ejemplo. | `tests/test_seguridad_sesion.py::test_cookie_firmada_con_clave_publica_no_autentica` |
| F2 | CSRF: toda ruta aceptaba formularios | `validacion.cuerpo()` solo admite JSON (415 si no); `POST /auth/registro` usa `cuerpo_multipart()`. `before_request` rechaza con 403 las escrituras con `Sec-Fetch-Site` distinto de `same-origin`/`none` o con `Origin` ajeno (salvo `/api/internal/` y orígenes de `CORS_ORIGINS`). nginx conserva el puerto en `Host` para esa comparación. | `test_formulario_urlencoded_rechazado_415`, `test_origen_ajeno_403`, `test_sec_fetch_site_cross_site_403`, `test_origen_propio_y_sin_cabeceras_pasan` |
| F3 | Saturación por alertas | Máximo 20 alertas por paciente (409). | `test_tope_de_20_alertas_por_paciente` |
| F4 | Correo con varios destinatarios o CRLF; controles en nombres | `validacion.email()` exige una sola dirección; `validacion.texto()` rechaza caracteres de control (`multilinea=True` solo en `notas`); `correo.enviar()` captura `ValueError`. | `test_email_estricto_400`, `test_nombre_con_caracteres_de_control_400`, `tests/test_consultas.py::test_notas_parciales_conservan_lo_guardado` |
| F5 | Cierre de sesión por GET | `/auth/salir` solo `POST`. | `test_salir_solo_post` |
| F6 | Sesión viva tras suspender la cuenta | `cuenta_activa_requerida()` también en `PUT /cuentas/<id>`, `PUT`/`DELETE /alertas/<id>` y los `POST`/`DELETE` de wearables. | Sin prueba automática (la API no permite suspender una cuenta activa); se comprueba leyendo las rutas. |
| F7 | Franjas a fecha arbitraria (500 por desbordamiento) | `inicio` máximo a 90 días. | `test_franja_horizonte_90_dias` |
| F8 | Filtración de información | El 502 de la API externa es genérico y `/api/config` ya no devuelve la URL de la API externa. | `test_ejemplo_api_externa_no_filtra_detalle`, `test_config_no_expone_api_externa` |
| F9 | Enumeración de cuentas por tiempos en el login | Se verifica la contraseña contra un hash de relleno cuando la cuenta no existe. | Sin prueba automática (un test de tiempos sería inestable); comprobación por lectura de `rutas_auth.py`. |
| F10 | Token interno vacío aceptaba un encabezado vacío | `verificar_token` responde 401 si `WORKER_TOKEN` está vacío. | Sin prueba automática (la pila de pruebas siempre define el token). |
| F11 | Origen de desarrollo confiado en la configuración entregada | `CORS_ORIGINS` vacío por defecto. | `tests/test_generales.py::test_cors_origen_ajeno` |

Controles de los módulos nuevos (no heredados) que también tienen prueba: IDOR y roles en `tests/test_consultas.py`, `tests/test_wearables.py`, `tests/test_alertas.py` y `tests/test_creditos.py`; reservas y transferencias concurrentes sin saldo negativo ni doble cobro en `tests/test_consultas.py` y `tests/test_creditos.py`.

## Alternativas descartadas

**Opción B: migrar a SQLAlchemy + Alembic.** Daría más robustez a largo plazo (consultas parametrizadas por construcción, migraciones versionadas), pero obliga a reescribir la base de la plantilla, añade dependencias y no cabe en el plazo. Con SQL parametrizado y los helpers de `db.py` se obtiene la misma protección contra inyección con mucho menos cambio.

**Opción C: robots C++ como simples disparadores.** El C++ llamaría a un endpoint y el backend decidiría todo. Es más simple, pero el enunciado marca la aprobación de profesionales y el monitoreo de alertas como funciones [C++] y vaciaría ese requisito. Se descartó: el C++ decide la aprobación (criterios de completitud) y la activación de alertas (comparación con el umbral); el backend solo ejecuta la acción y verifica la integridad (misma cuenta, mismo tipo de métrica, condición cumplida), de modo que un token de robot filtrado no permite acciones arbitrarias.

(La alternativa de dejar las vulnerabilidades de la plantilla intactas también se consideró y se rechazó por el motivo expuesto en el contexto.)

## Consecuencias

**Positivas**

- La auditoría de la fase 2 puede centrarse en la lógica de los módulos y no en fallos triviales heredados.
- Código y convenciones de la plantilla conservados; un `Blueprint` por módulo y servicios compartidos para créditos, correo y archivos.
- Las correcciones S1–S10 y S13–S18 tienen prueba de regresión automática salvo las indicadas arriba.

**Limitaciones aceptadas (documentadas en `ENTREGA.md`)**

- **CSRF:** no hay tokens. Se mitiga con `SameSite=Lax`, con que las rutas que cambian estado exigen JSON (solo el registro acepta multipart) y con la comprobación de `Origin` / `Sec-Fetch-Site` (F2). Depende de que el navegador envíe esas cabeceras.
- **Login:** sin rate limiting ni bloqueo por intentos fallidos, lo que permite fuerza bruta.
- **Cabeceras de seguridad:** no se envían CSP ni HSTS.
- **Datos clínicos:** sin cifrado en reposo en MySQL.
- **Sin MFA.**
- **Correo sin límite por intervalo** (F3 solo limita el número de alertas por paciente): saturación posible del robot y del buzón.
- **Granjas de referidos** con cuentas desechables.
- **Sesión sin estado:** una cookie robada vale hasta su vencimiento (8 h).
- **Backend como root y la aplicación conectada a MySQL como `root`.**
- **Aprobación automática solo por completitud** de los datos, según el enunciado del caso.
- Endurecimiento adicional de contenedores y robots no aplicado.
- La cobertura no se mide en porcentaje: las pruebas corren contra el servicio vía HTTP. La meta es un caso feliz y uno negativo por endpoint nuevo.
- No hay pruebas unitarias de frontend; S11 se verifica por inspección del código y por la compilación.
