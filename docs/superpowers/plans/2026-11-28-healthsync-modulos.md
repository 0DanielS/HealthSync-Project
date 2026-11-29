# HealthSync: plan de implementación de los módulos (fase 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar los cinco módulos de HealthSync sobre la plantilla, con las correcciones de seguridad de la opción A, de modo que la app arranque desde cero y cada módulo funcione de punta a punta.

**Architecture:** Un `Blueprint` Flask por módulo sobre los helpers SQL de `db.py`, con servicios compartidos en `backend/app/servicios/` (créditos, cuentas, archivos, wearables, alertas). Tablas nuevas en `database/init/02-modulos.sql`. Un binario C++ con dos modos (`validacion` cada 60 s, `alertas` cada 1 s) desplegado como dos servicios, con la lógica de decisión en funciones puras probadas. Vistas Vue nuevas por módulo.

**Tech Stack:** Python 3.13, Flask 3.1, mysql-connector-python, Werkzeug (hash y subida de archivos), MySQL 8.4, C++17 + libcurl, Vue 3.5 + vue-router 5 + Bootstrap 5.3, pytest + requests para las pruebas de integración, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-11-28-healthsync-modulos-design.md`. Las referencias "spec §N" y "S1–S18" apuntan a ese documento.

## Global Constraints

- No se elimina ninguna pieza del stack. `mock-api/` no se modifica.
- No se agregan dependencias al backend. Las pruebas tienen su propio `tests/requirements.txt` (`pytest`, `requests`).
- Identificadores de dominio en español, siguiendo la plantilla. Mensajes de commit en inglés con Conventional Commits.
- Todo SQL va parametrizado (`%s`). Nunca f-strings con datos de entrada. Los nombres de columna dinámicos solo salen de listas blancas fijas en el código.
- Toda ruta nueva usa `login_requerido` o `rol_requerido`. Todo id recibido se verifica contra la cuenta en sesión.
- Las respuestas JSON de error tienen la forma `{"error": "<mensaje>"}`. Nunca incluyen trazas, `password_hash` ni rutas de archivo.
- Créditos y puntos son `int`, con `CHECK (>= 0)` en la base de datos.
- Fechas en UTC. El backend acepta ISO 8601 con `Z` o con offset y guarda `DATETIME` naive en UTC.
- Contraseña de al menos 8 caracteres. Foto JPG o PNG de máximo 2 MB. Tarifa de 1 a 500 créditos, 20 por defecto. Transferencia de 1 a 10 000. Duración de franja: 30 minutos. Referido: +10 puntos. Canje: 100 puntos = 1 mes premium (30 días). Saldo semilla: 200 créditos por paciente (`paciente3`: 50).
- Comentarios y docstrings en español, breves, explicando el porqué.
- Flujo de ramas: `feat/*` → `develop` → `staging` → `main`. Las ramas de trabajo salen de `develop` y se integran a `develop`. Cada tarea termina con commit en `feat/healthsync-modulos`; nunca se hace commit directo en `develop`, `staging` ni `main`.
- El hook local bloquea comandos de terminal que contengan la cadena `.env`. Para los mensajes de commit que la mencionan se usa `git commit -F <archivo>`.

## Review Focus

1. **Dos reservas simultáneas de la misma franja o dos pagos que vacían el mismo saldo.** Exactamente una debe ganar y el saldo nunca queda negativo. Prueba con hilos en la Tarea 11 (`test_reserva_concurrente_una_sola_gana`) y en la Tarea 10 (`test_transferencias_concurrentes_no_dejan_saldo_negativo`).
2. **Montos mal formados** (`"-5"`, `"5.5"`, `"1e3"`, `true`, `null`) y transferencias a uno mismo o a una cuenta `pendiente`. Responden 400 o 404 sin mover saldo. Tarea 10 (`test_transferencia_montos_invalidos`).
3. **Archivo con extensión `.png` pero contenido de texto, o de más de 2 MB.** Responde 400 o 413 con JSON, no HTML. Tarea 6 (`test_registro_profesional_rechaza_archivo_falso`, `test_registro_profesional_rechaza_archivo_grande`).
4. **Hora enviada con offset distinto de UTC y franja en el pasado.** `2026-12-01T05:00:00-05:00` se guarda como `10:00` UTC y una franja con inicio pasado responde 400. Tarea 11 (`test_franja_normaliza_utc_y_rechaza_pasado`).
5. **Correo con mayúsculas o espacios.** Registrar `" Paciente.X@Test.TEST "` y luego ingresar con minúsculas funciona; registrar de nuevo en otra capitalización responde 409. Tarea 2 (`test_email_normalizado`).

---

## Mapa de archivos

| Archivo | Responsabilidad | Tarea |
|---|---|---|
| `tests/Dockerfile`, `tests/requirements.txt`, `tests/conftest.py` | Infraestructura de pruebas de integración | 1 |
| `docker-compose.yml`, `.dockerignore`, `frontend/nginx.conf` | Puertos en 127.0.0.1, servicio `pruebas`, volumen `archivos`, workers, bloqueo de `/api/internal` | 1, 8 |
| `backend/app/validacion.py` | Lectura y validación de campos de entrada | 2 |
| `backend/app/seguridad.py` | Decoradores, hash de contraseñas | 2 |
| `backend/app/rutas_auth.py` | Registro, ingreso, salida, `yo` | 2, 6 |
| `backend/app/__init__.py`, `config.py`, `rutas_generales.py`, `rutas_internas.py` | Errores, CORS, cookie, directorio, perfil, API externa, token interno | 3 |
| `frontend/src/**` | Vistas, router, sesión | 4, 13, 14, 15 |
| `database/init/02-modulos.sql` | Esquema de los módulos | 5 |
| `backend/app/servicios/{cuentas,archivos}.py`, `rutas_referidos.py` | Activación, referidos, imágenes | 6 |
| `backend/app/rutas_admin.py`, `rutas_internas.py` | Panel admin y endpoints del robot de validación | 7 |
| `worker/src/{logica.hpp,robot.cpp,test_logica.cpp}`, `worker/Makefile`, `worker/Dockerfile` | Robots C++ | 8 |
| `backend/app/servicios/wearables.py`, `rutas_wearables.py` | Wearables | 9 |
| `backend/app/servicios/creditos.py`, `rutas_creditos.py` | Saldos y transferencias | 10 |
| `backend/app/rutas_consultas.py` | Consultas virtuales | 11 |
| `backend/app/servicios/alertas.py`, `rutas_alertas.py` | Alertas | 12 |
| `backend/app/seed.py`, `casos/healthsync/caso.json` | Datos semilla | 16 |
| `README.md`, `ENTREGA.md`, `docs/decisions/0001-seguridad-fase1.md` | Documentación | 17 |

Las pruebas viven en `tests/test_<modulo>.py`.

**Comando de pruebas** (en todas las tareas): con la pila levantada (`docker compose up --build -d`),

```bash
docker compose --profile pruebas run --rm pruebas pytest -q tests/test_<archivo>.py
```

Antes de cada ejecución que dependa de código del backend se reconstruye con `docker compose up --build -d backend`. Si cambia el SQL, se ejecuta `docker compose down -v` y luego se levanta de nuevo.

---

### Task 1: Infraestructura de pruebas y endurecimiento de Compose

**Implementa:** `devops`

**Files:**
- Create: `tests/Dockerfile`, `tests/requirements.txt`, `tests/pytest.ini`, `tests/conftest.py`, `tests/test_infra.py`
- Modify: `docker-compose.yml`, `.dockerignore`, `frontend/nginx.conf`

**Interfaces:**
- Produces (fixtures y helpers de `tests/conftest.py`):
  - `API = os.environ.get("API_URL", "http://web/api")`: acceso público, a través de nginx.
  - `BACKEND = os.environ.get("BACKEND_URL", "http://backend:8000/api")`: acceso directo, solo para `/internal`.
  - `MAILPIT = "http://mailpit:8025/api/v1"`.
  - `def correo_unico(prefijo: str) -> str` devuelve `f"{prefijo}-{uuid4().hex[:8]}@pruebas.test"`.
  - `def sesion() -> requests.Session`.
  - `def ingresar(email: str, password: str) -> requests.Session` hace un assert de 200.
  - `def sesion_admin() -> requests.Session` usa `ADMIN_EMAIL` y `ADMIN_PASSWORD` del entorno.
  - `def interno(metodo: str, ruta: str, **kw) -> requests.Response` añade `X-Internal-Token: $WORKER_TOKEN`.
  - `def correos_para(email: str) -> list[dict]` consulta `GET {MAILPIT}/search?query=to:{email}` y devuelve `messages`.
  - `def esperar(condicion: Callable[[], bool], segundos: float) -> bool` hace polling cada 0.5 s.
  - `SEED_PASSWORD`: tomado del entorno.
- Servicio Compose `pruebas`: `build: ./tests`, `profiles: ["pruebas"]`, `env_file: .env`, `depends_on: web`, `volumes: ./tests:/tests`, `working_dir: /`.

- [ ] **Step 1:** Crear `tests/requirements.txt` con `pytest==8.4.2` y `requests==2.34.2`, `tests/Dockerfile` (`python:3.13-slim`, instala los requirements, `CMD ["pytest","-q","tests"]`) y `tests/pytest.ini`, que registra el marcador `lento: pruebas que esperan a los robots (hasta 75 s)`.
- [ ] **Step 2:** Crear `tests/conftest.py` con los helpers del bloque Interfaces y `tests/test_infra.py`:

```python
def test_salud():
    assert requests.get(f"{API}/salud").json() == {"estado": "ok"}

def test_internal_no_expuesto_por_nginx():
    r = requests.get(f"{API}/internal/pendientes", headers={"X-Internal-Token": os.environ["WORKER_TOKEN"]})
    assert r.status_code == 404

def test_internal_accesible_en_red_interna():
    assert interno("GET", "/internal/pendientes").status_code == 200
```

- [ ] **Step 3:** Ejecutar `docker compose --profile pruebas run --rm pruebas pytest -q tests/test_infra.py`. Se espera que falle `test_internal_no_expuesto_por_nginx`, porque hoy responde 200.
- [ ] **Step 4:** Endurecer:
  - `nginx.conf`: añadir `location /api/internal/ { return 404; }` antes de `/api/` (S17).
  - `docker-compose.yml`:
    - publicar los puertos como `"127.0.0.1:3306:3306"`, `"127.0.0.1:8025:8025"` y `"127.0.0.1:8080:80"` (S14);
    - añadir el servicio `pruebas`;
    - declarar el volumen `archivos` y montarlo como `archivos:/data` en `backend` y `seed`;
    - añadir `mock-api` a `depends_on` de `seed`.
  - `.dockerignore`: añadir `.env`, `.env.*`, `!.env.example`, `docs` y `tests` (S15).
- [ ] **Step 5:** `docker compose up --build -d`, y luego ejecutar la prueba. Se espera `3 passed`.
- [ ] **Step 6:** Commit `chore: add integration test harness and harden compose exposure`.

---

### Task 2: Validación de entrada y endurecimiento de autenticación

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/validacion.py`, `tests/test_auth.py`
- Modify: `backend/app/seguridad.py`, `backend/app/rutas_auth.py`, `backend/app/seed.py` (solo el hash)
- Create: `database/init/02-modulos.sql` (solo la columna `fecha_nacimiento`; la Tarea 5 lo completa)

**Interfaces:**
- Produces, en `validacion.py`. Todas llaman `abort(400, description=...)` con un mensaje que nombra el campo:
  - `texto(datos: dict, campo: str, *, max_len: int, obligatorio: bool = True, min_len: int = 0) -> str`: hace `strip`; si no es obligatorio y viene vacío, devuelve `""`.
  - `entero(datos: dict, campo: str, *, minimo: int, maximo: int) -> int`: acepta `int` (no `bool`) o una cadena que cumpla `^-?\d+$`.
  - `numero(datos: dict, campo: str, *, minimo: float, maximo: float) -> float`.
  - `booleano(datos: dict, campo: str, por_defecto: bool = False) -> bool`: acepta `True`/`False` o `"true"`/`"false"`/`"1"`/`"0"`.
  - `opcion(datos: dict, campo: str, opciones: Iterable[str]) -> str`.
  - `fecha(datos: dict, campo: str) -> date`: formato `AAAA-MM-DD`.
  - `fecha_hora_utc(datos: dict, campo: str) -> datetime`: ISO 8601 con `Z` u offset obligatorio; devuelve naive en UTC.
  - `email(datos: dict, campo: str = "email") -> str`: `strip().lower()`, debe contener `@`, máximo 254.
- Produces, en `seguridad.py`:
  - `hash_password(password: str) -> str`: `generate_password_hash`, por defecto de Werkzeug (scrypt).
  - `verificar_password(hash_guardado: str, password: str) -> bool`.
  - `datos_publicos(cuenta: dict) -> dict`: claves `id`, `nombre`, `email`, `rol`.
- `rutas_auth.registro` en esta tarea sigue siendo JSON o form. La parte multipart y profesional llega en la Tarea 6.

- [ ] **Step 1:** Escribir `tests/test_auth.py`:

```python
def test_login_sqli_no_entra():
    r = sesion().post(f"{API}/auth/ingresar", json={"email": "' OR '1'='1' -- ", "password": "x"})
    assert r.status_code == 401

def test_login_no_devuelve_hash():
    s = sesion(); s.post(f"{API}/auth/registro", json=datos_paciente(e := correo_unico("p")))
    r = s.post(f"{API}/auth/ingresar", json={"email": e, "password": "Segura123"})
    assert r.status_code == 200 and set(r.json()["usuario"]) == {"id", "nombre", "email", "rol"}

def test_registro_rol_admin_rechazado():
    assert sesion().post(f"{API}/auth/registro", json={**datos_paciente(correo_unico("a")), "rol": "admin"}).status_code == 400

def test_password_corta_rechazada():  # menos de 8 caracteres
    assert sesion().post(f"{API}/auth/registro", json={**datos_paciente(correo_unico("c")), "password": "1234567"}).status_code == 400

def test_fecha_nacimiento_futura_rechazada(): ...  # "2999-01-01" -> 400

def test_email_normalizado():
    sucio = " Paciente.X@Test.TEST "; e = sucio.strip().lower()
    # para que sea único, el test sustituye "Paciente.X" por un prefijo con uuid
    assert registrar(sucio).status_code == 201
    assert ingresar_status(e, "Segura123") == 200
    assert registrar(e.upper()).status_code == 409
```

  `datos_paciente(email)` es un helper local que devuelve `{nombre, email, password: "Segura123", rol: "paciente", fecha_nacimiento: "1990-05-10"}`.
- [ ] **Step 2:** Ejecutar `pytest -q tests/test_auth.py`. Se espera FAIL en sqli, hash, admin, longitud de contraseña y fecha.
- [ ] **Step 3:** Implementar `validacion.py` y las funciones nuevas de `seguridad.py`.
- [ ] **Step 4:** Cambiar `rutas_auth.py`:
  - el login busca por `email` con `%s` y usa `verificar_password` (S1, S2);
  - el registro valida `rol` contra los roles con `registro_publico` (S3), la contraseña con `min_len=8` y `fecha_nacimiento` no futura; guarda `fecha_nacimiento`;
  - las respuestas usan `datos_publicos` (S4);
  - `seed.crear_cuenta` usa `hash_password`.
  - `fecha_nacimiento` exige la columna de la Tarea 5. Por eso esta tarea añade de una vez a `database/init/02-modulos.sql` la sentencia `ALTER TABLE cuentas ADD COLUMN fecha_nacimiento DATE NULL;`. La Tarea 5 completa el archivo.
- [ ] **Step 5:** `docker compose down -v && docker compose up --build -d`, y luego ejecutar el test. Se espera `6 passed`.
- [ ] **Step 6:** Commit `fix: parameterize login, hash passwords with scrypt and whitelist roles`.

---

### Task 3: Endurecimiento de rutas generales, errores, CORS y cookie

**Implementa:** `coder-python`

**Files:**
- Modify: `backend/app/__init__.py`, `backend/app/config.py`, `backend/app/rutas_generales.py`, `backend/app/rutas_internas.py`, `.env.example`
- Create: `tests/test_generales.py`

**Interfaces:**
- `config.py`:
  - `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE="Lax"`, `PERMANENT_SESSION_LIFETIME=timedelta(hours=8)`;
  - `CORS_ORIGINS`: lista tomada de la variable `CORS_ORIGINS`, separada por comas, por defecto `http://127.0.0.1:5173`;
  - `UPLOAD_DIR=Path(os.environ.get("UPLOAD_DIR", "/data/tarjetas"))`;
  - `MAX_CONTENT_LENGTH=3 * 1024 * 1024`, que deja margen para el multipart de un archivo de 2 MB.
- `GET /api/directorio?q=` devuelve `{"resultados": [{id, nombre, especialidad}]}` con solo profesionales activos (S18). La consulta usa un LEFT JOIN a `perfiles_profesionales`, que existe desde la Tarea 5. Hasta entonces, la consulta solo filtra por `rol='profesional'` y devuelve `especialidad: None`; la Tarea 6 añade el JOIN.
- `GET /api/cuentas/<id>`: si no es la cuenta propia ni la del admin, responde 403. Devuelve `datos_publicos` más `fecha_nacimiento`.
- `PUT /api/cuentas/<id>`: solo la propia; único campo editable `nombre` (máximo 120).
- `GET /api/ejemplo/api-externa`: ignora `url` (S10).
- `rutas_internas.verificar_token` usa `hmac.compare_digest` (S13).

- [ ] **Step 1:** Escribir `tests/test_generales.py`:
  - `test_directorio_sqli_no_filtra`: `q="%' OR 1=1 -- "` devuelve una lista vacía y status 200.
  - `test_directorio_solo_profesionales`: ningún resultado tiene un id de paciente conocido.
  - `test_idor_get_cuenta_ajena`: 403.
  - `test_idor_put_cuenta_ajena`: 403.
  - `test_put_no_cambia_rol`: `{"nombre": "X", "rol": "admin"}` sobre la propia cuenta, luego `GET` muestra `rol == "paciente"`.
  - `test_nombre_largo_400`: `PUT /api/cuentas/<propia>` con `{"nombre": "x"*5000}` da 400 con JSON `error`. La forma de la respuesta 500 (S7) se verifica en la revisión de código, porque no hay un 500 provocable de forma limpia desde fuera.
  - `test_cors_origen_ajeno`: la cabecera `Origin: http://evil.test` no aparece en `Access-Control-Allow-Origin`.
  - `test_cookie_httponly`: la respuesta del login trae `Set-Cookie` con `HttpOnly` y `SameSite=Lax`.
  - `test_ssrf_parametro_url_ignorado`: con `url=http://backend:8000/api/internal/pendientes` la respuesta no contiene `"|"` ni `estado` 200 del interno; trae `fuente`.
- [ ] **Step 2:** Ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar los cambios del bloque Interfaces. El manejador de `Exception` hace `app.logger.exception(...)` y responde `{"error": "Error interno del servidor."}`, 500 (S7). Añadir `CORS_ORIGINS=http://127.0.0.1:5173` a `.env.example`.
- [ ] **Step 4:** Reconstruir el backend y ejecutar. Se espera PASS.
- [ ] **Step 5:** Commit `fix: close IDOR, SQLi, SSRF and harden session, CORS and error responses`.

---

### Task 4: Endurecimiento del frontend existente

**Implementa:** `coder-frontend`

**Files:**
- Modify: `frontend/src/sesion.js`, `frontend/src/router/index.js`, `frontend/src/App.vue`, `frontend/src/views/{DirectorioView,IngresarView,PanelView,RegistroView}.vue`

**Interfaces:**
- Produces, en `sesion.js`:
  - `sesion.usuario` (`{id, nombre, email, rol} | null`);
  - `async sesion.cargar(): Promise<void>` llama `GET /auth/yo`; con 401 deja `usuario = null`;
  - `sesion.iniciar(usuario)`, `async sesion.salir()`;
  - `sesion.activa(): boolean` devuelve `usuario !== null`.
- Se eliminan `localStorage` y la lectura de `document.cookie`.
- El router hace `await sesion.cargar()` una vez antes de la primera navegación protegida (bandera `cargada`) y respeta `meta.roles`.
- `DirectorioView` muestra `nombre` y `especialidad`.

- [ ] **Step 1:** Reemplazar cada `v-html` por interpolación `{{ }}` en `App.vue`, `DirectorioView`, `IngresarView`, `PanelView` y `RegistroView` (S11).
- [ ] **Step 2:** Reescribir `sesion.js` según el bloque Interfaces y ajustar `router/index.js`.
- [ ] **Step 3:** `PanelView.probarApiExterna` llama siempre `/ejemplo/api-externa` sin `url`.
- [ ] **Step 4:** Verificar:
  - `docker compose up --build -d web`, y luego `docker compose logs web` no muestra errores de construcción;
  - `grep -rn "v-html\|localStorage\|document.cookie" frontend/src` no devuelve resultados;
  - en el navegador (`http://localhost:8080`): registrar a un paciente llamado `<img src=x onerror=alert(1)>`, ingresar, y ver el nombre como texto literal en la barra y en el panel; recargar `/panel` mantiene la sesión.
- [ ] **Step 5:** Commit `fix: remove v-html sinks and rely on server session in the SPA`.

---

### Task 5: Esquema de los módulos

**Implementa:** `db-architect`

**Files:**
- Modify: `database/init/02-modulos.sql`, que se creó en la Tarea 2 con `fecha_nacimiento`.
- Test: verificación con el cliente MySQL del contenedor `db` (el contenedor de pruebas no trae cliente MySQL).

**Interfaces:**
- Produces: las tablas y columnas de spec §7, con exactamente esos nombres y tipos, más:
  - `citas.inicio_cita DATETIME NOT NULL`, `citas.fin_cita DATETIME NOT NULL`, `citas.franja_id` NULL UNIQUE;
  - `perfiles_profesionales.tarifa INT NOT NULL DEFAULT 20 CHECK (tarifa BETWEEN 1 AND 500)`;
  - `metricas.tipo ENUM('heart-rate','step-count','oxygen-saturation','sleep-duration')`;
  - `alertas.tipo` con el mismo ENUM;
  - claves foráneas con `ON DELETE CASCADE` desde las tablas hijas hacia `cuentas`, salvo `movimientos.contraparte_id` y `cuentas.referido_por`, que usan `ON DELETE SET NULL`.

- [ ] **Step 1:** Escribir el SQL completo.
- [ ] **Step 2:** Verificar con `docker compose down -v && docker compose up --build -d`, y luego:

```bash
docker compose exec db sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -u root app -e "SHOW TABLES; INSERT INTO cuentas (nombre,email,password_hash,rol,estado,saldo) VALUES (\"t\",\"t@t\",\"x\",\"paciente\",\"activo\",-1);"'
```

  Se espera: el listado incluye `alertas`, `alertas_disparadas`, `citas`, `cuentas`, `dispositivos`, `franjas`, `metricas`, `movimientos` y `perfiles_profesionales`, y el INSERT falla con `Check constraint ... is violated`.
- [ ] **Step 3:** Ejecutar `pytest -q tests` (toda la suite anterior). Se espera PASS, porque el esquema no rompe las tareas anteriores.
- [ ] **Step 4:** Commit `feat: add schema for HealthSync modules`.

---

### Task 6: Registro extendido, archivos, activación y referidos

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/servicios/__init__.py`, `backend/app/servicios/archivos.py`, `backend/app/servicios/cuentas.py`, `backend/app/rutas_referidos.py`, `tests/test_registro.py`, `tests/test_referidos.py`
- Modify: `backend/app/rutas_auth.py`, `backend/app/rutas_generales.py` (JOIN del directorio), `backend/app/__init__.py` (registrar blueprint)

**Interfaces:**
- Consumes: `validacion.*`, `seguridad.hash_password`, `correo.enviar`.
- Produces, en `servicios/archivos.py`:
  - `guardar_imagen(archivo: FileStorage) -> str`: lee los primeros 8 bytes. PNG si son `\x89PNG\r\n\x1a\n`, JPEG si empiezan por `\xff\xd8\xff`; si no, `abort(400)`. Si pesa más de 2 097 152 bytes, `abort(413)`. Guarda `<uuid4().hex>.<png|jpg>` en `UPLOAD_DIR` (creándolo con `mkdir(parents=True, exist_ok=True)`) y devuelve el nombre.
  - `ruta_imagen(nombre: str) -> Path`: valida `^[0-9a-f]{32}\.(png|jpg)$` (si no, `abort(404)`) y devuelve `UPLOAD_DIR / nombre`.
- Produces, en `servicios/cuentas.py`:
  - `generar_codigo_referido() -> str`: 8 caracteres de `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` con `secrets.choice`; reintenta si choca.
  - `activar_cuenta(id_cuenta: int, *, enviar_correo: bool = True) -> bool`: con `UPDATE ... WHERE id=%s AND estado='pendiente'` (o `activo` sin código, en el caso del paciente recién creado; ver el paso 4). Asigna el código y acredita +10 puntos al referidor si `referido_por` no es NULL y `referido_acreditado` es falso. Luego `confirmar()` y el correo "Cuenta activada". Devuelve `False` si no había nada que activar.
  - `codigo_referido_valido(codigo: str) -> int | None`: devuelve el id del referidor activo o `None`.
- `POST /api/auth/registro`:
  - acepta JSON (pacientes) o `multipart/form-data` (cualquier rol);
  - el profesional envía además `numero_tarjeta` (`^[A-Za-z0-9-]{4,20}$`), `especialidad` (máximo 80) y `foto_tarjeta` (opcional);
  - `codigo_referido` es opcional; si es inválido, 400.
- `GET /api/referidos` (activo) devuelve `{codigo, puntos, premium_hasta, referidos}`.
- `POST /api/referidos/canjear`: si hay menos de 100 puntos, 409. Devuelve `{puntos, premium_hasta}`.

- [ ] **Step 1:** Escribir `tests/test_registro.py`:
  - `test_registro_profesional_con_foto_queda_pendiente`: 201; el login responde 403.
  - `test_registro_profesional_rechaza_archivo_falso`: `("foto.png", b"hola", "image/png")` da 400 y JSON con `error`.
  - `test_registro_profesional_rechaza_archivo_grande`: PNG con cabecera válida y 3.5 MB de relleno da 413 y JSON con `error`.
  - `test_registro_profesional_tarjeta_invalida`: `numero_tarjeta="<script>"` da 400.
  - `test_paciente_activo_tiene_codigo`: tras el registro, `GET /referidos` trae un `codigo` de 8 caracteres.
  - `test_directorio_muestra_especialidad`: al aprobar a un profesional por SQL no se puede hasta la Tarea 7, así que esta prueba se marca `@pytest.mark.skip(reason="se activa en Task 7")` y la Tarea 7 quita el skip.
  - El helper `PNG_MINIMO` es un PNG válido de 1×1 en bytes, constante del conftest.
- [ ] **Step 2:** Escribir `tests/test_referidos.py`:
  - `test_referido_paciente_suma_10_puntos`: A se registra; B se registra con el código de A; los puntos de A pasan de 0 a 10.
  - `test_canje_sin_puntos_409`.
  - `test_codigo_referido_invalido_400`.
  - `test_canje_con_100_puntos`: registra 10 referidos de A, canjea, y comprueba `puntos == 0` y `premium_hasta == hoy (UTC) + 30 días`.
- [ ] **Step 3:** Ejecutar. Se espera FAIL.
- [ ] **Step 4:** Implementar. El paciente se inserta como `pendiente` y se llama `activar_cuenta(id, enviar_correo=False)` en la misma petición. Así todos los caminos de activación pasan por la misma función. Luego se envía el correo de registro.
- [ ] **Step 5:** Ejecutar. Se espera PASS.
- [ ] **Step 6:** Commit `feat: professional registration with card upload, activation and referrals`.

---

### Task 7: Panel de administración y endpoints del robot de validación

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/rutas_admin.py`, `tests/test_admin.py`
- Modify: `backend/app/rutas_internas.py`, `backend/app/__init__.py`, `tests/test_registro.py` (quitar el skip)

**Interfaces:**
- Consumes: `servicios.cuentas.activar_cuenta`, `servicios.archivos.ruta_imagen`.
- Produces, todo con `@rol_requerido("admin")`:
  - `GET /api/admin/solicitudes` devuelve `{"solicitudes": [{id, nombre, email, fecha_nacimiento, numero_tarjeta, especialidad, tiene_foto, creado_en}]}`;
  - `GET /api/admin/solicitudes/<id>/foto` devuelve `send_file(..., mimetype=image/png|jpeg)`, o 404;
  - `POST /api/admin/solicitudes/<id>/aprobar` devuelve 200 o 409 si no está `pendiente`;
  - `POST /api/admin/solicitudes/<id>/rechazar` con `{motivo}` (máximo 255) pasa el estado a `rechazado`, guarda `motivo_rechazo` y envía un correo con el motivo.
- Produces, internos:
  - `GET /api/internal/profesionales/pendientes` devuelve `text/plain`, una línea por cuenta: `id|tiene_foto(0/1)|numero_tarjeta|especialidad|fecha_nacimiento(AAAA-MM-DD o vacío)`. Se eliminan `|` y saltos de línea de los valores.
  - `POST /api/internal/profesionales/<id>/aprobar` devuelve `aprobado` (200) o `sin cambios` (409).
- Se elimina `GET /api/internal/pendientes` del ejemplo. `tests/test_infra.py` pasa a usar `/internal/profesionales/pendientes`.

- [ ] **Step 1:** Escribir `tests/test_admin.py`:
  - `test_paciente_no_accede_admin`: 403;
  - `test_admin_lista_y_ve_foto`: la foto devuelve `image/png` y los bytes son iguales a `PNG_MINIMO`;
  - `test_admin_aprueba_envia_correo_y_aparece_en_directorio`: tras aprobar, el login da 200, `correos_para(email)` contiene "activ" en el asunto y el directorio lo incluye con su especialidad;
  - `test_admin_rechaza_con_motivo`: el login da 403 y el correo contiene el motivo;
  - `test_aprobar_dos_veces_409`;
  - `test_interno_pendientes_formato`: la línea del profesional nuevo tiene 5 campos;
  - `test_interno_sin_token_401`.
- [ ] **Step 2:** Ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar. Quitar el skip de `test_directorio_muestra_especialidad`.
- [ ] **Step 4:** Ejecutar `test_admin.py`, `test_registro.py` y `test_infra.py`. Se espera PASS.
- [ ] **Step 5:** Commit `feat: admin approval panel and internal endpoints for validation robot`.

---

### Task 8: Robots C++ (validación y alertas)

**Implementa:** `general-purpose`. No hay especialista C++; revisa `security-reviewer`.

**Files:**
- Create: `worker/src/logica.hpp`, `worker/src/test_logica.cpp`
- Modify: `worker/src/robot.cpp`, `worker/Makefile`, `worker/Dockerfile`, `docker-compose.yml`, `.env.example`

**Interfaces:**
- Consumes:
  - los endpoints internos de la Tarea 7;
  - `GET /api/internal/alertas/evaluables` y `POST /api/internal/alertas/disparar` (Tarea 12). Hasta que existan, el modo `alertas` registra el 404 y sigue;
  - `POST /api/internal/wearables/sincronizar` (Tarea 9), con el mismo tratamiento.
- Produces, en `logica.hpp` (header-only, `inline`):
  - `std::vector<std::string> partir_linea(const std::string& linea, char sep = '|');`
  - `int edad_en(const std::string& fecha_iso, int anio, int mes, int dia);` devuelve -1 si la fecha no es `AAAA-MM-DD` válida (mes 1–12, día válido para el mes, año ≥ 1900).
  - `bool tarjeta_valida(const std::string& numero);` exige 4–20 caracteres de `[A-Za-z0-9-]`.
  - `bool profesional_completo(const std::vector<std::string>& campos, int anio, int mes, int dia);` recibe `campos = {id, tiene_foto, numero, especialidad, fecha}`; es verdadero si hay 5 campos, `tiene_foto == "1"`, `tarjeta_valida`, especialidad no vacía y `edad_en(...) >= 18`.
  - `bool alerta_cumple(const std::string& operador, double valor, double umbral);` evalúa `"mayor"` como `>` y `"menor"` como `<`; cualquier otro operador es `false`.
- `robot.cpp`:
  - `ROBOT_MODO=validacion|alertas` (por defecto `validacion`).
  - En `validacion`, cada ciclo: pendientes, luego `profesional_completo` con la fecha UTC actual, luego aprobar; después, sincronizar wearables.
  - En `alertas`, cada ciclo: evaluables, luego `alerta_cumple` sobre `{alerta_id, operador, umbral, metrica_id, valor}`, luego disparar con el cuerpo `alerta_id=<n>&metrica_id=<n>` (`application/x-www-form-urlencoded`).
  - Función `post(url, token, cuerpo, &codigo)` análoga a `get`.
  - Se eliminan `registrar_pendiente`, `strcpy`, `sprintf` y `system` (S12). El log se escribe con `std::cout`.
- `Makefile`:
  - `CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fPIE`, `LDFLAGS ?= -pie`;
  - nuevo objetivo `test` que compila y ejecuta `test_logica`.
- `Dockerfile`: `RUN make && make test`; usuario no root (`useradd --uid 10003 robot`, `USER robot`).
- `docker-compose.yml`: el servicio `worker` se reemplaza por:
  - `worker-validacion` con `ROBOT_MODO: validacion` y `WORKER_INTERVAL_SECONDS: ${WORKER_VALIDACION_SEGUNDOS:-60}`;
  - `worker-alertas` con `ROBOT_MODO: alertas` y `WORKER_INTERVAL_SECONDS: ${WORKER_ALERTAS_SEGUNDOS:-1}`.
- El bucle de espera admite un intervalo de 1 s: hoy duerme `intervalo*5` veces 200 ms, lo cual sirve.
- `.env.example`: se reemplaza `WORKER_INTERVAL_SECONDS` por las dos variables.

- [ ] **Step 1:** Escribir `test_logica.cpp` con `assert`:
  - `edad_en("2000-02-29", 2018, 2, 28) == 17`;
  - `edad_en("2000-02-29", 2018, 3, 1) == 18`;
  - `edad_en("2000-13-01", ...) == -1`;
  - `edad_en("abc", ...) == -1`;
  - `tarjeta_valida("TP-1234")`, `!tarjeta_valida("12")`, `!tarjeta_valida("<script>")`;
  - `profesional_completo({"7","1","TP-1234","Cardiología","1980-01-01"}, 2026,11,28)`;
  - con `"0"` en la foto, falso; con especialidad vacía, falso; con 4 campos, falso; con fecha de un menor, falso;
  - `alerta_cumple("mayor",121,120)`, `!alerta_cumple("mayor",120,120)`, `alerta_cumple("menor",85,90)`, `!alerta_cumple("igual",1,1)`;
  - `partir_linea("a||c").size() == 3`.
- [ ] **Step 2:** `docker build ./worker`. Se espera FAIL, porque `logica.hpp` no existe.
- [ ] **Step 3:** Implementar `logica.hpp`, reescribir `robot.cpp` y actualizar el Makefile, el Dockerfile y Compose.
- [ ] **Step 4:** `docker build ./worker`. Se espera que `make test` imprima `test_logica: OK` y la imagen se construya.
- [ ] **Step 5:** Verificación de punta a punta:
  - `docker compose up --build -d`;
  - registrar un profesional completo por la API (con `curl` o un test temporal);
  - en máximo 70 s, `docker compose logs worker-validacion` muestra `aprobado #<id>`, el login del profesional da 200 y Mailpit muestra el correo de activación.
  - Añadir a `tests/test_admin.py` `@pytest.mark.lento test_robot_aprueba_profesional_completo`, que espera hasta 75 s, y `test_robot_no_aprueba_sin_foto`, que comprueba tras 75 s que sigue `pendiente`.
- [ ] **Step 6:** Commit `feat: C++ validation and alert robots with tested decision logic`.

---

### Task 9: Wearables

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/servicios/wearables.py`, `backend/app/rutas_wearables.py`, `tests/test_wearables.py`
- Modify: `backend/app/rutas_internas.py`, `backend/app/__init__.py`

**Interfaces:**
- Consumes: `api_externa.get/url`, `ErrorApiExterna`.
- Produces, en `servicios/wearables.py`:
  - `TIPOS: tuple[str, ...] = ("heart-rate", "step-count", "oxygen-saturation", "sleep-duration")`;
  - `normalizar(tipo: str, punto: dict) -> tuple[str, float, str, datetime, str]` devuelve `(tipo, valor, unidad, medido_en_utc_naive, origen_id)`. El campo del cuerpo es `tipo.replace("-", "_")`, el valor sale de `["value"]`, la unidad de `["unit"]`, la fecha de `body.effective_time_frame.date_time` y el id de `header.id`;
  - `sincronizar_paciente(paciente_id: int, dias: int = 7) -> int` inserta con `INSERT IGNORE`, actualiza `dispositivos.ultima_sincronizacion` y devuelve cuántas filas nuevas insertó. No hace commit; el llamador confirma. Lanza `ErrorApiExterna`.
- Rutas, todas `@rol_requerido("paciente")`:
  - `GET /api/wearables/dispositivo` devuelve `{dispositivo: {...} | null}`;
  - `POST /api/wearables/dispositivo` con `{proveedor (máx. 60), identificador (máx. 80)}` reemplaza el dispositivo y sincroniza; devuelve `{dispositivo, importadas}`;
  - `DELETE /api/wearables/dispositivo`;
  - `POST /api/wearables/sincronizar` responde 409 sin dispositivo y 502 si falla la API externa;
  - `GET /api/wearables/metricas?tipo=<TIPOS>&dias=1..30` devuelve `{metricas: [{id, tipo, valor, unidad, medido_en}]}`, ordenadas de más reciente a más antigua, con un máximo de 1000;
  - `GET /api/wearables/resumen` devuelve `{resumen: {tipo: {valor, unidad, medido_en} | null}}`.
- Interno: `POST /api/internal/wearables/sincronizar` sincroniza a todos los pacientes activos con dispositivo y devuelve `ok <n>`. Si un paciente falla, se registra y continúa con el siguiente.

- [ ] **Step 1:** Escribir `tests/test_wearables.py`:
  - `test_vincular_importa_4_tipos`: `importadas > 0` y el resumen tiene las 4 claves no nulas;
  - `test_sincronizar_dos_veces_no_duplica`: la segunda vez `importadas == 0`;
  - `test_sincronizar_sin_dispositivo_409`;
  - `test_profesional_no_usa_wearables_403`;
  - `test_metricas_tipo_invalido_400`;
  - `test_metricas_solo_propias`: el paciente B no ve las del A, porque la ruta no recibe id; se comprueba que B tenga una lista vacía;
  - `test_interno_sincroniza`: `interno("POST","/internal/wearables/sincronizar")` da 200 y el texto empieza por `ok`.
- [ ] **Step 2:** Ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Ejecutar. Se espera PASS.
- [ ] **Step 5:** Commit `feat: wearable linking and Open mHealth metric import`.

---

### Task 10: Créditos y transferencias

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/servicios/creditos.py`, `backend/app/rutas_creditos.py`, `tests/test_creditos.py`
- Modify: `backend/app/__init__.py`, `backend/app/db.py`, `backend/app/seed.py`, `tests/conftest.py`

**Interfaces:**
- Produces, en `servicios/creditos.py`. Nada de esto hace commit; el llamador hace `confirmar()` o `conexion().rollback()`:
  - `class SaldoInsuficiente(Exception)`;
  - `TIPOS_MOVIMIENTO = ("semilla", "consulta", "reembolso", "transferencia_enviada", "transferencia_recibida")`;
  - `bloquear(ids: Iterable[int]) -> dict[int, int]` ejecuta `SELECT id, saldo FROM cuentas WHERE id IN (...) ORDER BY id FOR UPDATE` y devuelve `{id: saldo}`;
  - `mover(cuenta_id: int, monto: int, tipo: str, *, contraparte_id: int | None = None, cita_id: int | None = None) -> None` ejecuta `UPDATE cuentas SET saldo = saldo + %s WHERE id = %s AND saldo + %s >= 0`; si `rowcount == 0`, lanza `SaldoInsuficiente`; luego inserta el movimiento;
  - `transferir(origen_id: int, destino_id: int, monto: int) -> None`: `bloquear([origen, destino])` y dos `mover`.
- `db.ejecutar` devuelve `lastrowid`. Para `rowcount` se añade a `db.py` `ejecutar_filas(sql, parametros) -> int`, que devuelve `cursor.rowcount`.
- Rutas, con `@login_requerido` y cuenta activa:
  - `GET /api/creditos` devuelve `{saldo, movimientos: [{id, tipo, monto, contraparte (nombre o null), cita_id, creado_en}]}`, con los últimos 50;
  - `POST /api/creditos/transferir` con `{email_destino, monto}`:
    - monto entre 1 y 10 000 con `validacion.entero`;
    - destino inexistente o no activo: 404 "Destinatario no encontrado.";
    - destino igual al origen: 400;
    - saldo insuficiente: 409;
    - correcto: 200 `{saldo}`.

- [ ] **Step 1:** Escribir `tests/test_creditos.py`. No hay API para cargar saldo, y no se crea una ruta de prueba porque quedaría en el producto. En su lugar, esta tarea adelanta de la Tarea 16 la función `seed.sembrar_saldos`, que da 200 créditos a `paciente1` y `paciente2`. Las pruebas fondean cuentas nuevas con transferencias desde `paciente2` (helper `fondear(email, monto)` en `conftest.py`). Pruebas:
  - `test_transferencia_ok`: `paciente2` envía 5 a una cuenta nueva X; los saldos cambian -5 y +5 y cada uno tiene su movimiento;
  - `test_transferencia_montos_invalidos`: `-5`, `0`, `"5.5"`, `"1e3"`, `True`, `None` y `10001` dan 400, y el saldo no cambia;
  - `test_transferencia_a_si_mismo_400`;
  - `test_transferencia_a_pendiente_404`: con un profesional recién registrado;
  - `test_transferencia_saldo_insuficiente_409`: X, con 5, intenta enviar 6;
  - `test_transferencias_concurrentes_no_dejan_saldo_negativo`: X recibe 10 y lanza 5 hilos que envían 3 cada uno; exactamente 3 responden 200, 2 responden 409 y el saldo final es 1.
- [ ] **Step 2:** Ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar el servicio, las rutas, `db.ejecutar_filas` y `seed.sembrar_saldos`. Este último es idempotente: solo inserta `semilla` si la cuenta no tiene movimientos de ese tipo.
- [ ] **Step 4:** `docker compose down -v && docker compose up --build -d`, y luego ejecutar. Se espera PASS.
- [ ] **Step 5:** Commit `feat: atomic credit ledger and transfers`.

---

### Task 11: Consultas virtuales

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/rutas_consultas.py`, `tests/test_consultas.py`
- Modify: `backend/app/__init__.py`

**Interfaces:**
- Consumes: `servicios.creditos.{bloquear, mover, SaldoInsuficiente}`, `validacion.fecha_hora_utc`, `correo.enviar`, `servicios.wearables.TIPOS`.
- Produces, rutas (P = paciente, R = profesional):
  - R `PUT /api/consultas/tarifa` con `{tarifa}` (1–500);
  - R `GET /api/consultas/franjas` devuelve las franjas propias futuras;
  - R `POST /api/consultas/franjas` con `{inicio}`: debe ser futuro, con minuto 0 o 30 y segundos 0; `fin = inicio + 30 min`. Si choca, 409. Devuelve `{franja}`;
  - R `DELETE /api/consultas/franjas/<id>`: solo propias y libres; si no, 404 o 409;
  - P `GET /api/consultas/profesionales` devuelve `[{id, nombre, especialidad, tarifa, franjas: [{id, inicio, fin}]}]`, solo franjas libres y futuras;
  - P `POST /api/consultas/citas` con `{franja_id, consentimiento_metricas}`, en una transacción:
    1. `SELECT ... FROM franjas WHERE id=%s FOR UPDATE`;
    2. comprobar que la franja esté libre y sea futura (si no, 409) y que el profesional siga activo;
    3. `bloquear([paciente])`;
    4. `mover(paciente, -tarifa, "consulta", contraparte_id=profesional, cita_id=...)`. La cita se inserta antes para tener el id: INSERT de la cita, luego `mover`, luego UPDATE de la franja a `reservada`;
    5. `SaldoInsuficiente` hace rollback y responde 409.
    - Envía correos al paciente y al profesional. Devuelve 201 `{cita}`.
  - P `POST /api/consultas/citas/<id>/cancelar`: solo el paciente de la cita, estado `confirmada` y `inicio_cita > ahora`. Hace `mover(+costo, "reembolso")`, pone la franja `libre`, `franja_id = NULL` y `estado = 'cancelada'`.
  - P `PUT /api/consultas/citas/<id>/consentimiento` con `{consentimiento_metricas}`.
  - R `GET /api/consultas/citas/<id>/metricas?dias=1..30` (por defecto 7): 403 si no es su cita o si no hay consentimiento. Devuelve el mismo formato que `GET /api/wearables/metricas` y además el resumen.
  - R `PUT /api/consultas/citas/<id>/notas` con `{diagnostico (máx. 255), notas (máx. 5000), completar (bool)}`: solo si la cita está `confirmada`; si no, 409.
  - P/R `GET /api/consultas/citas` devuelve `[{id, inicio, fin, estado, costo, diagnostico, notas, consentimiento_metricas, contraparte: {id, nombre}}]`, ordenadas de más reciente a más antigua.
  - P/R `GET /api/consultas/citas/<id>`: el detalle, solo para los participantes; para cualquier otro, 404.
- Las fechas en JSON van como ISO con `Z`.

- [ ] **Step 1:** Escribir `tests/test_consultas.py`. La fixture `profesional_activo()` registra un profesional y lo aprueba con `sesion_admin()`; `paciente_con_saldo(n)` crea un paciente y le transfiere `n` desde `paciente2`. Pruebas:
  - `test_flujo_completo`: el profesional crea una franja (mañana a las 10:00Z) y fija la tarifa en 25; el paciente reserva con consentimiento; el saldo baja 25; el profesional ve las métricas (200), registra notas y completa; el historial de ambos muestra el diagnóstico y el costo 25.
  - `test_franja_normaliza_utc_y_rechaza_pasado`: con inicio `<mañana>T05:00:00-05:00`, la franja devuelta tiene `inicio` igual a `<mañana>T10:00:00Z`; con inicio ayer, 400; con minuto 15, 400.
  - `test_reserva_concurrente_una_sola_gana`: dos pacientes reservan la misma franja en hilos; una respuesta 201 y otra 409; el paciente perdedor conserva su saldo.
  - `test_reserva_saldo_insuficiente_409`: la franja sigue libre.
  - `test_metricas_sin_consentimiento_403` y `test_consentimiento_revocado_403`.
  - `test_profesional_ajeno_no_ve_metricas_403` y `test_paciente_ajeno_no_ve_cita_404`.
  - `test_cancelar_reembolsa_y_libera`: saldo restaurado; la franja vuelve a aparecer en `profesionales`; se puede reservar otra vez (201).
  - `test_notas_en_cita_cancelada_409`.
  - `test_paciente_no_crea_franjas_403`.
- [ ] **Step 2:** Ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Ejecutar. Se espera PASS.
- [ ] **Step 5:** Commit `feat: virtual consultations with atomic booking, consent and clinical notes`.

---

### Task 12: Alertas programadas

**Implementa:** `coder-python`

**Files:**
- Create: `backend/app/servicios/alertas.py`, `backend/app/rutas_alertas.py`, `tests/test_alertas.py`
- Modify: `backend/app/rutas_internas.py`, `backend/app/__init__.py`

**Interfaces:**
- Produces, en `servicios/alertas.py`:
  - `registrar_disparo(alerta_id: int, metrica_id: int) -> bool`:
    1. carga la alerta (activa, de un paciente activo) y la métrica;
    2. exige el mismo `paciente_id` y el mismo `tipo`, y verifica de nuevo la condición en Python. Si no se cumple, devuelve `False` sin insertar;
    3. `INSERT IGNORE INTO alertas_disparadas`. Si `rowcount == 1`, `confirmar()` y envía el correo al paciente, más al profesional si `notificar_profesional`;
    4. devuelve `True` solo si insertó.
- Rutas de paciente:
  - `GET /api/alertas` devuelve `{alertas: [...]}`;
  - `POST /api/alertas` con `{tipo, operador, umbral (0–100000), notificar_profesional, profesional_id?}`. Si `notificar_profesional` es verdadero, `profesional_id` es obligatorio y debe tener con el paciente una cita no cancelada; si no, 400. Devuelve 201;
  - `PUT /api/alertas/<id>` con `{activa}`;
  - `DELETE /api/alertas/<id>`: solo las propias; si no, 404;
  - `GET /api/alertas/disparos` devuelve las últimas 100 `[{id, alerta_id, tipo, operador, umbral, valor, medido_en, disparada_en}]`;
  - `GET /api/alertas/profesionales-vinculados` devuelve `[{id, nombre}]` de las citas no canceladas.
- Internos:
  - `GET /api/internal/alertas/evaluables` devuelve `text/plain`, `alerta_id|operador|umbral|metrica_id|valor`. Por cada alerta activa de un paciente activo va la métrica más reciente de su tipo; se usa una subconsulta con `MAX(medido_en)` y luego el `id` más alto en caso de empate. Las alertas sin métricas se omiten;
  - `POST /api/internal/alertas/disparar` (form) devuelve `disparada` (200), `ya registrada` (200) o `no cumple` (409).

- [ ] **Step 1:** Escribir `tests/test_alertas.py`:
  - `test_crear_y_listar_alerta`;
  - `test_tipo_u_operador_invalido_400`;
  - `test_notificar_profesional_sin_cita_400`;
  - `test_borrar_alerta_ajena_404`;
  - `test_disparo_interno_idempotente`: el paciente tiene un dispositivo y una alerta `heart-rate mayor 0`; se toma una línea de `evaluables` de esa alerta; el primer `disparar` responde `disparada`, el segundo `ya registrada`; hay exactamente 1 correo nuevo en Mailpit con la palabra "alerta";
  - `test_disparo_que_no_cumple_409`: alerta `mayor 100000` con una métrica válida responde 409 y no hay disparo;
  - `test_disparo_con_metrica_de_otro_paciente_409`;
  - `@pytest.mark.lento test_robot_alertas_dispara_solo`: alerta `mayor 0`; en máximo 10 s `GET /alertas/disparos` no está vacío. Cubre el C++ de punta a punta;
  - `test_profesional_vinculado_recibe_correo`: el paciente con una cita confirmada con R crea una alerta `mayor 0` con `notificar_profesional`; tras el disparo, R tiene un correo.
- [ ] **Step 2:** Ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Ejecutar `pytest -q tests/test_alertas.py`, y luego `docker compose logs worker-alertas --since 30s`, que muestra ciclos sin error 404. Se espera PASS.
- [ ] **Step 5:** Commit `feat: patient health alerts evaluated by the C++ monitor robot`.

---

### Task 13: Frontend de registro, administración y referidos

**Implementa:** `coder-frontend`

**Files:**
- Create: `frontend/src/views/AdminView.vue`
- Modify: `frontend/src/api.js`, `frontend/src/views/RegistroView.vue`, `frontend/src/views/DirectorioView.vue`, `frontend/src/router/index.js`, `frontend/src/App.vue`

**Interfaces:**
- `api.js`: `api(ruta, { metodo, cuerpo, formData })`. Con `formData` se envía `FormData` sin fijar `Content-Type`. Se exporta `async apiBlob(ruta): Promise<Blob>` para la foto.
- `RegistroView`:
  - campos `fecha_nacimiento` y `codigo_referido` (que se precarga desde `?ref=`);
  - si el rol es `profesional`, `numero_tarjeta`, `especialidad` y `foto_tarjeta` (`accept="image/png,image/jpeg"`), con validación de 2 MB en el cliente;
  - envía siempre `multipart`.
- `AdminView` (ruta `/admin`, `meta.roles: ["admin"]`): tabla de solicitudes; la foto se muestra con `URL.createObjectURL(apiBlob(...))`; botones Aprobar y Rechazar (este último con motivo).
- `App.vue`: enlaces por rol a Admin, Consultas, Wearables, Alertas y Créditos. Las vistas de las Tareas 14 y 15 se enlazan cuando existan.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** Verificar:
  - `docker compose up --build -d web` sin errores;
  - en el navegador:
    1. registrar un profesional con la foto `tests/fixtures/tarjeta.png` (crearla en esta tarea a partir de `PNG_MINIMO`);
    2. el admin la ve y aprueba;
    3. el profesional aparece en el directorio con su especialidad;
    4. un paciente con `?ref=<codigo>` se registra y el código queda precargado;
  - un paciente que navega a `/admin` es redirigido.
- [ ] **Step 3:** Commit `feat: registration, admin and referral screens`.

---

### Task 14: Frontend de wearables y alertas

**Implementa:** `coder-frontend`

**Files:**
- Create: `frontend/src/views/WearablesView.vue`, `frontend/src/views/AlertasView.vue`, `frontend/src/formato.js`
- Modify: `frontend/src/router/index.js`, `frontend/src/App.vue`

**Interfaces:**
- `formato.js`:
  - `fechaLocal(iso: string): string` usa `toLocaleString("es-CO")`;
  - `ETIQUETAS_METRICA = {"heart-rate": "Frecuencia cardíaca", "step-count": "Pasos", "oxygen-saturation": "Saturación de oxígeno", "sleep-duration": "Horas de sueño"}`.
- `WearablesView` (`/wearables`, paciente): formulario para vincular o desvincular, botón Sincronizar, tarjetas del resumen y una tabla de métricas con filtro por tipo y días. No usa librería de gráficos (YAGNI).
- `AlertasView` (`/alertas`, paciente): formulario (tipo, operador, umbral, casilla "Avisar a mi profesional" con un selector de `profesionales-vinculados`), lista con botones para activar, desactivar y borrar, y la tabla de disparos con refresco cada 10 s mientras la vista está montada.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** Verificar en el navegador como `paciente1`: vincular, ver el resumen con las 4 métricas, crear la alerta "Frecuencia cardíaca mayor que 100", ver un disparo en menos de 15 s y el correo en `http://localhost:8025`.
- [ ] **Step 3:** Commit `feat: wearable and alert screens`.

---

### Task 15: Frontend de consultas, cita y créditos

**Implementa:** `coder-frontend`

**Files:**
- Create: `frontend/src/views/ConsultasView.vue`, `frontend/src/views/CitaView.vue`, `frontend/src/views/CreditosView.vue`
- Modify: `frontend/src/router/index.js`, `frontend/src/App.vue`, `frontend/src/views/PanelView.vue`

**Interfaces:**
- `ConsultasView` (`/consultas`, paciente o profesional):
  - el paciente ve la lista de profesionales con sus franjas, reserva con la casilla de consentimiento (que explica qué datos se comparten) y luego ve su historial;
  - el profesional define su tarifa, crea franjas (`input type="datetime-local"` convertido con `new Date(valor).toISOString()`), las borra y ve su historial.
- `CitaView` (`/citas/:id`):
  - el detalle;
  - para el paciente: alternar el consentimiento y cancelar (si aplica);
  - para el profesional: métricas (si hay consentimiento) y formulario de diagnóstico y notas con "Guardar" y "Guardar y completar".
- `CreditosView` (`/creditos`, cualquier activo): saldo, formulario de transferencia (correo y monto), movimientos, bloque de referidos (código, enlace `/registro?ref=<codigo>`, puntos, premium hasta, botón Canjear deshabilitado con menos de 100 puntos).
- `PanelView`: conserva el perfil y la API externa, y añade accesos según el rol.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** Verificar en el navegador:
  1. `profesional1` crea una franja;
  2. `paciente1` reserva y su saldo baja;
  3. `profesional1` ve las métricas, registra notas y completa;
  4. los dos ven el historial;
  5. `paciente1` transfiere 10 a `paciente2`;
  6. `paciente2` ve el movimiento.
- [ ] **Step 3:** Commit `feat: consultation, appointment and credit screens`.

---

### Task 16: Datos semilla completos

**Implementa:** `coder-python`

**Files:**
- Modify: `backend/app/seed.py`, `casos/healthsync/caso.json`, `tests/test_semilla.py` (nuevo)

**Interfaces:**
- `caso.json`: cada cuenta de prueba admite `estado` (por defecto `activo`), `fecha_nacimiento`, `perfil` (`{numero_tarjeta, especialidad, tarifa, con_foto}`), `saldo` y `referido_por` (email). Cuentas:

| Email | Rol | Estado | Datos |
|---|---|---|---|
| `paciente1@healthsync.test` | paciente | activo | saldo 200 |
| `paciente2@healthsync.test` | paciente | activo | saldo 200 |
| `paciente3@healthsync.test` | paciente | activo | saldo 50, `referido_por` paciente1 |
| `profesional1@healthsync.test` | profesional | activo | Medicina general, tarifa 20, con foto |
| `profesional2@healthsync.test` | profesional | activo | Cardiología, tarifa 30, con foto |
| `profesional3@healthsync.test` | profesional | pendiente | Neumología, con foto, documentación completa (la aprueba el robot) |
| `profesional4@healthsync.test` | profesional | pendiente | Pediatría, sin foto (para el panel del admin) |

- `seed.py` se ejecuta en `create_app().app_context()`. Funciones idempotentes:
  - `sembrar_cuentas(caso)`: activa con `activar_cuenta(id, enviar_correo=False)`, lo que acredita el referido de `paciente3`;
  - `sembrar_saldos(caso)`, que viene de la Tarea 10;
  - `sembrar_franjas()`: para `profesional1` y `profesional2`, los próximos 5 días a las 14:00, 14:30, 15:00 y 15:30 UTC, con `INSERT IGNORE`;
  - `sembrar_wearables()`: dispositivo y sincronización de `paciente1` y `paciente2`; si el simulador falla, se registra y se continúa;
  - `sembrar_historial()`: una cita completada en el pasado entre `paciente1` y `profesional1`, con diagnóstico y notas ficticias y movimiento `consulta`; solo si no existe;
  - `sembrar_alertas()`: `paciente1` con "heart-rate mayor 120" y `notificar_profesional` hacia `profesional1`.
- La foto de la semilla es `PNG_MINIMO`, escrita con `servicios.archivos` (`guardar_bytes(datos: bytes, extension: str) -> str`, que se añade a `archivos.py`).

- [ ] **Step 1:** Escribir `tests/test_semilla.py`:
  - todas las cuentas de la tabla ingresan (excepto las `pendiente`, que dan 403) con `SEED_PASSWORD`;
  - `paciente1` tiene saldo 190 o más, resumen de wearables no vacío, al menos 1 cita completada y al menos 1 alerta;
  - `profesional1` tiene franjas futuras;
  - `paciente1` tiene 10 puntos o más (referido de `paciente3`);
  - el admin ve a `profesional4` en las solicitudes.
- [ ] **Step 2:** `docker compose down -v && docker compose up --build -d`, y ejecutar. Se espera FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `docker compose down -v && docker compose up --build -d`. `docker compose logs seed` termina sin error. Ejecutar de nuevo `docker compose up -d seed`: es idempotente y no duplica nada (comprobar que el conteo de franjas y citas no cambia).
- [ ] **Step 5:** Ejecutar `pytest -q tests/test_semilla.py`. Se espera PASS.
- [ ] **Step 6:** Commit `feat: complete HealthSync seed data`.

---

### Task 17: Documentación y verificación final desde cero

**Implementa:** `doc-updater`. Verifica `qa-guard`.

**Files:**
- Modify: `README.md`, `ENTREGA.md`
- Create: `docs/decisions/0001-seguridad-fase1.md`

**Interfaces:**
- `README.md`: arquitectura actualizada (dos workers, volumen `archivos`, servicio `pruebas`), módulos y dónde vive cada uno, cómo correr las pruebas (`docker compose --profile pruebas run --rm pruebas`, y `-m "not lento"` para la versión rápida) y problemas comunes.
- `ENTREGA.md`: grupo e integrantes (los completa el usuario), caso `healthsync`, versión (hash del commit), cuentas de la tabla de la Tarea 16, estado de cada módulo y limitaciones conocidas (lista de spec §6 "Quedan fuera").
- `0001-seguridad-fase1.md` (ADR): contexto, decisión (opción A), tabla S1–S18, alternativas descartadas (B y C) y consecuencias.

- [ ] **Step 1:** Escribir los tres documentos.
- [ ] **Step 2:** Verificación desde cero:

```bash
docker compose down -v
docker compose up --build -d
docker compose ps            # todos "running"/"healthy"; seed "exited (0)"
docker compose --profile pruebas run --rm pruebas pytest -q tests
```

  Se espera que todas las pruebas pasen, incluidas las marcadas `lento`.
- [ ] **Step 3:** `python scripts/empaquetar.py --grupo prueba-local`. El ZIP no contiene `.env` (verificar con `python -m zipfile -l entregas/prueba-local-*.zip`, filtrando con `grep -c "/\.env$"`, que debe dar 0). Luego borrar el ZIP de prueba.
- [ ] **Step 4:** Commit `docs: update README, delivery sheet and security decision record`.

---

## Después del plan (gates del pipeline)

1. Revisión de toda la rama con `code-reviewer` + `python-reviewer` + `typescript-reviewer` y `security-reviewer` en paralelo, con el modelo opus para la revisión final.
2. Corregir los hallazgos y volver a ejecutar la suite.
3. `superpowers:finishing-a-development-branch`: con la aprobación del usuario, `feat/healthsync-modulos` se integra a `develop`. Las promociones `develop` → `staging` → `main` se hacen después, cada una con confirmación explícita.
