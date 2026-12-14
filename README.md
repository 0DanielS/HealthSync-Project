# HealthSync: plataforma de consultas virtuales (curso Seguridad en Software)

Aplicación del caso **HealthSync** construida sobre la plantilla del curso. Un paciente vincula su wearable, reserva consultas con profesionales de salud pagando en créditos, configura alertas sobre sus métricas y transfiere créditos a otros usuarios. Un administrador (y un robot en C++) valida a los profesionales que se registran.

Todo corre con Docker Compose: frontend Vue servido por nginx, backend Flask, MySQL, dos robots en C++, correo de pruebas (Mailpit) y un simulador de la API externa de wearables. Todos los datos son ficticios.

- Enunciado y datos del caso: [`casos/healthsync`](casos/healthsync/README.md).
- Ficha de entrega (cuentas, estado de módulos, limitaciones): [`ENTREGA.md`](ENTREGA.md).
- Decisiones de seguridad (ADR): [`docs/decisions/0001-seguridad-fase1.md`](docs/decisions/0001-seguridad-fase1.md) y [`docs/decisions/0002-seguridad-fase3.md`](docs/decisions/0002-seguridad-fase3.md).
- Guía para levantar y auditar esta aplicación: [`GUIA_AUDITOR.md`](GUIA_AUDITOR.md).

## Requisitos

- Docker Desktop (Windows o macOS) o Docker Engine con el complemento Compose v2 (Linux).
- Unos 4 GB libres en disco (se descargan imágenes base y librerías).
- Python 3 (solo para generar el `.env` con secretos propios; no instala nada).
- Los puertos **8443**, **8080**, **8025** y **3306** libres en `127.0.0.1`.

Las imágenes se construyen en la máquina de cada persona, así que funcionan en procesadores Intel/AMD y ARM (Apple Silicon).

## Instalación y ejecución

Desde la raíz del proyecto:

```bash
# 1. Generar el archivo de variables de entorno con secretos aleatorios propios
python3 scripts/configurar.py   # Windows: py scripts\configurar.py

# 2. Construir y levantar todo (la primera vez tarda varios minutos)
docker compose up --build -d

# 3. Comprobar que todo está arriba
docker compose ps
```

Lo esperado en `docker compose ps`: todos los servicios en estado `healthy`. El servicio `seed` no aparece porque es de una sola ejecución: termina con código 0 después de crear los datos.

Cuando termine:

| Qué | Dirección |
|---|---|
| Aplicación | https://127.0.0.1:8443 (el puerto 8080 solo redirige a HTTPS) |
| Correos que envía la aplicación (Mailpit) | http://localhost:8025 |
| MySQL (opcional, para inspeccionar) | `127.0.0.1:3306` |

El repositorio no trae ninguna credencial: `.env.example` deja los secretos vacíos y `scripts/configurar.py` los genera al azar en un `.env` con permisos 600 que no se versiona. Si falta un secreto o conserva un valor público conocido, la aplicación no arranca. Las cuentas de prueba (correos, créditos y datos asociados) están en [`ENTREGA.md`](ENTREGA.md); todas usan la contraseña `SEED_PASSWORD` de su `.env`, salvo el administrador, que usa `ADMIN_PASSWORD`.

El certificado TLS es autofirmado y se genera en el primer arranque (volumen `certificados`), así que el navegador pedirá confirmación la primera vez. Para usar un certificado propio, deje `healthsync.crt` y `healthsync.key` en ese volumen.

Las cuentas nuevas deben confirmar su correo: el enlace llega a Mailpit (http://localhost:8025).

Si prefiere ver los logs en la terminal, use `docker compose up --build` sin `-d`.

### Variables de entorno

| Variable | Para qué sirve |
|---|---|
| `CASO` | Debe quedar en `healthsync`. Carga roles, cuentas de prueba y API externa desde `casos/healthsync/caso.json`. |
| `SECRET_KEY` | Firma de la cookie de sesión (32+ caracteres). Vacía = la app genera una clave aleatoria y la guarda en el volumen `archivos`. |
| `MYSQL_ROOT_PASSWORD`, `MYSQL_DATABASE` | Clave de administración y nombre de la base. El backend no usa root. |
| `DB_USER`, `DB_PASSWORD` | Cuenta con la que se conecta el backend: solo `SELECT`, `INSERT`, `UPDATE` y `DELETE` sobre la base de la aplicación. |
| `URL_PUBLICA` | Origen HTTPS de la aplicación: destino de la redirección desde HTTP, origen válido de las escrituras y base de los enlaces enviados por correo. |
| `LIMITE_REGISTROS_POR_HORA`, `LOGIN_MAX_FALLOS_IP` | Topes por IP: altas por hora (10) e ingresos fallidos por ventana de 30 minutos (50). Cada cuenta admite además 5 intentos de ingreso; el sexto la bloquea 30 minutos. La sesión se cierra tras 15 minutos sin actividad. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Cuenta de administrador que crea la semilla. |
| `SEED_PASSWORD` | Contraseña de las demás cuentas de prueba. |
| `CORS_ORIGINS` | Orígenes permitidos para CORS, separados por comas (vacía por defecto; solo el servidor de desarrollo de Vite, `http://127.0.0.1:5173`, la necesita). |
| `WORKER_TOKEN` | Token compartido entre los robots y `/api/internal/*`. |
| `WORKER_VALIDACION_SEGUNDOS` | Intervalo del robot de validación (60 por defecto). |
| `WORKER_ALERTAS_SEGUNDOS` | Intervalo del robot de alertas (1 por defecto). |
| `EXTERNAL_API_BASE_URL`, `EXTERNAL_API_KEY` | API externa. Si la URL queda vacía se usa el simulador. |

## Arquitectura

```
Navegador ──► 127.0.0.1:8443 ── web (nginx TLS + SPA Vue) ─/api─► backend (Flask + gunicorn)
                                  (/api/internal/ → 404)          │      │       │
                                                                 db   mailpit  mock-api
                                                              (MySQL)  (correo) (API externa simulada)
                                                                  ▲
                          worker-validacion (C++, 60 s) ──────────┤ vía /api/internal
                          worker-alertas    (C++, 1 s)  ──────────┘ (red interna de Docker)
```

| Servicio | Tecnología | Función |
|---|---|---|
| `web` | nginx 1.30 + Vue 3 + Bootstrap 5 | Sirve la SPA y redirige `/api` al backend. Responde 404 en `/api/internal/`. Puerto 8443 (HTTPS); el 8080 solo redirige. |
| `backend` | Python 3.13, Flask 3.1, gunicorn | API REST con la lógica de negocio. |
| `seed` | (misma imagen del backend) | Se ejecuta una vez al arrancar: crea el administrador, las cuentas de prueba y sus datos. Es idempotente. |
| `db` | MySQL 8.4 LTS | Base de datos. Puerto 3306. |
| `worker-validacion` | C++17 + libcurl (`ROBOT_MODO=validacion`) | Cada 60 s aprueba a los profesionales pendientes con documentación completa y sincroniza los wearables de los pacientes con dispositivo. |
| `worker-alertas` | C++17 + libcurl (`ROBOT_MODO=alertas`) | Cada segundo evalúa las alertas activas contra la última lectura de cada paciente y dispara las que se cumplen. |
| `mailpit` | Mailpit | Captura todos los correos que envía la aplicación. No envía nada a Internet. Puerto 8025. |
| `mock-api` | Flask | Simula la API de datos de wearables tipo Open mHealth. No forma parte de la aplicación: representa un servicio de terceros. |
| `pruebas` | pytest + requests | Pruebas de integración contra la pila levantada. Solo corre bajo el perfil `pruebas` de Compose. |

Volúmenes: `db-datos` (datos de MySQL) y `archivos` (fotos de tarjetas profesionales en `/data/tarjetas`, fuera del directorio web). Los puertos se publican solo en `127.0.0.1`.

## Módulos

| Módulo | Qué hace | Dónde vive |
|---|---|---|
| Registro y verificación | Registro de pacientes (activos) y profesionales (pendientes, con foto de tarjeta). Panel de administración para aprobar o rechazar. Referidos (10 puntos por referido activo) y canje de 100 puntos por 1 mes premium. Robot C++ de validación. | `backend/app/rutas_auth.py`, `rutas_admin.py`, `rutas_referidos.py`, `servicios/cuentas.py`, `servicios/archivos.py`; `worker/src/` (modo `validacion`); vistas `RegistroView`, `AdminView`, `CreditosView` |
| Wearables | Vincular un dispositivo, importar métricas de 7 días del simulador (frecuencia cardíaca, pasos, oxígeno, sueño) y consultarlas. | `backend/app/rutas_wearables.py`, `servicios/wearables.py`; vista `WearablesView` |
| Consultas virtuales | Profesionales publican franjas y tarifa. Pacientes reservan pagando en créditos, dan o revocan consentimiento para compartir métricas, cancelan con reembolso. El profesional registra diagnóstico y notas. Historial. | `backend/app/rutas_consultas.py`, `servicios/creditos.py`; vistas `ConsultasView`, `CitaView` |
| Alertas programadas | El paciente define reglas (métrica, mayor o menor que un umbral) y opcionalmente avisa a un profesional. Robot C++ cada segundo. Historial de disparos. | `backend/app/rutas_alertas.py`, `servicios/alertas.py`, `rutas_internas.py`; `worker/src/` (modo `alertas`); vista `AlertasView` |
| Transferencias | Saldo, movimientos y transferencias de créditos entre cuentas activas, con transacción atómica. | `backend/app/rutas_creditos.py`, `servicios/creditos.py`; vista `CreditosView` |

### Resumen de endpoints

Todas las rutas cuelgan de `/api`. "Sesión" significa cualquier usuario con sesión iniciada; los demás roles se comprueban en el servidor. Toda ruta con un id comprueba además que el recurso pertenezca a quien la llama, salvo las rutas de administración, que actúan sobre cualquier id por diseño.

| Método y ruta | Quién | Para qué |
|---|---|---|
| `GET /salud`, `GET /config` | público | Estado del backend y configuración pública del caso. |
| `GET /directorio` | público | Profesionales activos (nombre y especialidad), con búsqueda. |
| `GET`/`PUT /cuentas/<id>` | sesión (cuenta propia; admin puede leer) | Ver y editar el nombre del perfil. |
| `POST /auth/registro` | público | Registro (multipart; el profesional adjunta la foto de la tarjeta). |
| `POST /auth/ingresar`, `/auth/salir` | público | Iniciar y cerrar sesión. |
| `GET /auth/yo` | sesión | Usuario de la sesión actual. |
| `GET /admin/solicitudes` | admin | Profesionales pendientes. |
| `GET /admin/solicitudes/<id>/foto` | admin | Foto de la tarjeta profesional. |
| `POST /admin/solicitudes/<id>/aprobar`, `/rechazar` | admin | Aprobar o rechazar (con motivo); envía correo. |
| `GET /referidos` | sesión | Código de referido, puntos, premium y número de referidos. |
| `POST /referidos/canjear` | sesión | Canjea 100 puntos por 1 mes premium. |
| `GET`/`POST`/`DELETE /wearables/dispositivo` | paciente | Ver, vincular o desvincular el dispositivo. |
| `POST /wearables/sincronizar` | paciente | Importa las métricas de 7 días del simulador. |
| `GET /wearables/metricas`, `/wearables/resumen` | paciente | Métricas propias y última lectura por tipo. |
| `PUT /consultas/tarifa` | profesional | Fija la tarifa en créditos. |
| `GET`/`POST /consultas/franjas`, `DELETE /consultas/franjas/<id>` | profesional | Gestiona sus franjas de 30 minutos. |
| `GET /consultas/profesionales` | paciente | Profesionales con tarifa y franjas libres. |
| `POST /consultas/citas` | paciente | Reserva y cobra en una transacción. |
| `POST /consultas/citas/<id>/cancelar` | paciente | Cancela antes del inicio con reembolso total. |
| `PUT /consultas/citas/<id>/consentimiento` | paciente de la cita | Otorga o revoca el acceso a sus métricas. |
| `GET /consultas/citas/<id>/metricas` | profesional de la cita | Métricas de 7 días, solo con consentimiento. |
| `PUT /consultas/citas/<id>/notas` | profesional de la cita | Diagnóstico y notas; puede completar la cita. |
| `GET /consultas/citas`, `GET /consultas/citas/<id>` | sesión (partes de la cita) | Historial y detalle de citas. |
| `GET`/`POST /alertas`, `PUT`/`DELETE /alertas/<id>` | paciente | Crea, lista, activa o desactiva y borra reglas. |
| `GET /alertas/disparos`, `/alertas/profesionales-vinculados` | paciente | Historial de disparos y profesionales a quienes puede avisar. |
| `GET /creditos` | sesión | Saldo y últimos movimientos. |
| `POST /creditos/transferir` | sesión | Transfiere créditos a otra cuenta activa. |
| `/internal/profesionales/pendientes`, `/internal/profesionales/<id>/aprobar`, `/internal/wearables/sincronizar`, `/internal/alertas/evaluables`, `/internal/alertas/disparar` | solo robots (token, red interna) | Endpoints de los robots C++; nginx los bloquea hacia el exterior. |

## Pruebas

Las pruebas de backend son de integración: pegan a la aplicación levantada por HTTP. Con la pila arriba:

```bash
# Suite completa: 167 pruebas, unos 3 minutos (incluye las que esperan a los robots)
docker compose --profile pruebas run --rm pruebas pytest -q tests

# Versión rápida: omite las pruebas marcadas "lento" (las que esperan a los robots)
docker compose --profile pruebas run --rm pruebas pytest -q tests -m "not lento"

# Un solo archivo
docker compose --profile pruebas run --rm pruebas pytest -q tests/test_creditos.py
```

Notas:

- Las pruebas crean cuentas y datos propios con correos únicos y usan `banco@healthsync.test` (100000 créditos) para fondearlas. Es infraestructura de pruebas, no parte del caso de negocio.
- Como las pruebas dejan datos, antes de una corrida completa conviene recrear el volumen: `docker compose down -v && docker compose up --build -d`.
- Las pruebas unitarias del robot C++ (`worker/src/test_logica.cpp`) corren con `make test` durante la construcción de la imagen del worker: si fallan, `docker compose up --build` no termina.
- No hay pruebas unitarias del frontend; se verifica con `npm run build` (se ejecuta en la construcción de la imagen `web`) y recorrido manual.

## Comandos útiles

| Para | Comando |
|---|---|
| Ver el estado de los servicios | `docker compose ps` |
| Ver los logs de un servicio | `docker compose logs -f backend` |
| Ver qué hace un robot | `docker compose logs -f worker-validacion` |
| Reconstruir después de cambiar código | `docker compose up --build -d` |
| Reconstruir solo el backend | `docker compose up --build -d backend` |
| Borrar los datos y empezar de cero | `docker compose down -v` y luego `docker compose up --build -d` |
| Abrir una consola de MySQL | `docker compose exec db mysql -u root -p app` |

## Estructura

```
.env.example            Variables de entorno
docker-compose.yml      Definición de todos los servicios
ENTREGA.md              Ficha de entrega: cuentas, módulos, limitaciones
GUIA_AUDITOR.md         Instrucciones para el grupo que recibe el ZIP
backend/app/
  __init__.py           Fábrica de la app y manejo de errores
  config.py             Configuración desde variables de entorno
  db.py                 Acceso a la base de datos (SQL parametrizado)
  seguridad.py          Decoradores de sesión y rol, hash de contraseñas
  validacion.py         Lectura y validación de campos de entrada
  rutas_auth.py         Registro (multipart), ingreso, salida, /auth/yo
  rutas_generales.py    Salud, configuración, directorio, perfil
  rutas_admin.py        Solicitudes de profesionales (aprobar, rechazar, foto)
  rutas_referidos.py    Código de referido, puntos, premium
  rutas_wearables.py    Dispositivo y métricas
  rutas_consultas.py    Tarifa, franjas, citas, consentimiento, notas
  rutas_alertas.py      Reglas de alerta y disparos
  rutas_creditos.py     Saldo, movimientos, transferencias
  rutas_internas.py     Endpoints para los robots (token + red interna)
  servicios/            Lógica compartida: cuentas, creditos, archivos, wearables, alertas
  correo.py             Envío de correo (a Mailpit)
  api_externa.py        Cliente HTTP de la API externa
  seed.py               Datos semilla (idempotente)
casos/healthsync/       caso.json (roles, cuentas de prueba, API), ENUNCIADO.md, README.md
database/init/          Scripts SQL que se ejecutan al crear la base de datos
frontend/src/           SPA Vue 3: views/, router/, sesion.js; configuración de nginx
worker/src/             Robot C++: logica.hpp (lógica pura), robot.cpp (HTTP y bucle), test_logica.cpp
mock-api/               Simulador de la API externa
tests/                  Pruebas de integración (pytest)
docs/decisions/         Registros de decisiones de arquitectura (ADR)
scripts/                Utilidades del proyecto
```

## Cómo extender

**Tablas nuevas.** Agregue `database/init/03-<nombre>.sql` (se ejecutan en orden alfabético; hoy existen `01-esquema-base.sql` y `02-modulos.sql`). Esos scripts solo corren cuando el volumen de la base se crea, así que después de cambiarlos ejecute `docker compose down -v`.

**Endpoints nuevos.** Cree `backend/app/rutas_<modulo>.py` con un `Blueprint` y regístrelo en `__init__.py`. Use `login_requerido` y `rol_requerido`, valide con `validacion.py` y compruebe que el recurso pertenezca a quien lo pide.

**Robots.** Agregue endpoints en `rutas_internas.py` y llámelos desde `ciclo_validacion()` o `ciclo_alertas()` en `worker/src/robot.cpp`. La lógica de decisión está en `worker/src/logica.hpp` con pruebas en `test_logica.cpp`.

**Vistas.** Agregue componentes en `frontend/src/views/` y rutas en `frontend/src/router/index.js` (con `meta.roles`; el backend sigue siendo la autoridad). Para desarrollar con recarga en caliente, levante el resto con Docker y ejecute `npm install` y `npm run dev` dentro de `frontend/` (abre en `http://127.0.0.1:5173`).

## Problemas comunes

- **El puerto 8443, 8080, 8025 o 3306 está ocupado.** Cambie el puerto de la izquierda en la sección `ports` del servicio en `docker-compose.yml`.
- **`Falta MYSQL_ROOT_PASSWORD...` o un error parecido al levantar.** No generó el `.env`: `python3 scripts/configurar.py`.
- **Regeneré el `.env` y `seed` o `backend` no arrancan.** Las claves anteriores quedaron en los volúmenes: `docker compose down -v` y vuelva a levantar.
- **`429 Demasiados intentos`.** Actuó el freno de fuerza bruta (al sexto intento la cuenta se bloquea 30 minutos) o el tope de altas por IP (10 por hora). Espere el tiempo de `Retry-After` o recree los volúmenes.
- **Cambié un `.sql` y no se refleja.** Los scripts de `database/init` solo corren al crear el volumen: `docker compose down -v` y luego `docker compose up --build -d`.
- **El servicio `seed` falla o `backend` no queda `healthy`.** Revise `docker compose logs seed` y `docker compose logs backend`. El backend espera a que `seed` termine con éxito.
- **`profesional3` sigue pendiente.** El robot de validación corre cada 60 s: espere un minuto y revise `docker compose logs worker-validacion`.
- **La suite falla con 429.** La suite registra cientos de cuentas desde una sola IP: genere el `.env` con `python3 scripts/configurar.py --pruebas --forzar` y recree los volúmenes. No use ese perfil fuera de la suite.
- **Una prueba falla por saldo o datos repetidos.** Las pruebas consumen créditos y crean datos: recree el volumen (`docker compose down -v && docker compose up --build -d`) y vuelva a correr.
- **Las pruebas no encuentran la aplicación.** Asegúrese de que la pila está arriba (`docker compose ps`) antes de `docker compose --profile pruebas run ...`.
- **No llegan correos.** Todo el correo va a Mailpit (http://localhost:8025); no sale a Internet.
