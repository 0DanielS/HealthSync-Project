# Diseño: módulos del caso HealthSync (fase 1)

- **Fecha:** 2026-11-28
- **Rama:** `feat/healthsync-modulos`
- **Entrega de la fase 1:** 2026-12-03
- **Fuentes:** `casos/healthsync/ENUNCIADO.md`, `Instrucciones_Actividades_Calificables.pdf`, rúbrica de la Actividad 1.

## 1. Intención

Construir sobre la plantilla del curso los cinco módulos del caso HealthSync para que la aplicación arranque desde cero con `docker compose up --build` y cada módulo funcione de punta a punta. La rúbrica de la fase 1 califica:

- **Funcionalidad completa (3.0):** todos los módulos implementados y funcionando sin errores.
- **Calidad y organización del código (2.0):** código modular, comentado, convenciones consistentes y README con instrucciones claras.

En la fase 2 otro grupo auditará esta aplicación. Por eso se adopta el nivel de seguridad "base razonable" (opción A, decisión del grupo): se corrigen las vulnerabilidades graves heredadas de la plantilla y los módulos nuevos se escriben con controles básicos desde el inicio.

## 2. Objetivos, no objetivos y anti-objetivos

**Objetivos**
1. Los cinco módulos del enunciado funcionan de punta a punta, incluidos los dos robots en C++, el envío de correo y el consumo de la API externa simulada.
2. Datos semilla suficientes para que el auditor pruebe todo sin inventar datos: al menos dos cuentas por rol, saldos, franjas, métricas, citas y alertas de ejemplo.
3. Corregir las vulnerabilidades graves heredadas (sección 6).
4. Código modular por módulo, comentado, con README y `ENTREGA.md` al día.

**No objetivos**
- Pasarela de pagos real: los créditos se cargan por semilla.
- Videollamada: "realizar la consulta" es abrir la cita, ver métricas y registrar notas.
- Beneficios reales del plan premium: es una marca con fecha de vencimiento.
- Endurecimiento completo: tokens CSRF, rate limiting, cabeceras de seguridad, MFA y cifrado en reposo quedan como limitaciones conocidas.

**Anti-objetivos (sería un fracaso aunque funcione)**
- Que un usuario pueda leer o modificar datos de otro cambiando un id (IDOR) en cualquier módulo nuevo.
- Que el saldo quede negativo o se cobre dos veces por condiciones de carrera.
- Que los robots C++ sean solo un disparador sin lógica: el enunciado marca esas funciones como [C++].
- Que la aplicación no arranque desde cero en la máquina del auditor.

## 3. Restricciones

- Se conservan todas las piezas: Vue 3 + Bootstrap 5 + nginx, Flask + gunicorn, MySQL 8.4, robot C++ con libcurl, Mailpit y el simulador `mock-api`.
- `mock-api` representa un tercero: no se modifica.
- Sin dependencias nuevas en el backend salvo necesidad clara; `werkzeug.security` ya cubre el hash de contraseñas.
- Solo datos ficticios. Las imágenes de tarjeta profesional de la semilla se generan en el propio código (PNG mínimo).
- Unidades de trabajo de menos de ~200 LOC.

## 4. Enfoques considerados

**A. Extender la plantilla (elegido).** Un `Blueprint` por módulo, SQL parametrizado con los helpers de `db.py`, una capa pequeña de servicios para la lógica compartida (créditos, correo, archivos), tablas nuevas en `database/init/02-modulos.sql` y vistas Vue nuevas. Un solo binario C++ con dos modos (`validacion` cada minuto y `alertas` cada segundo) desplegado como dos servicios. Mantiene las convenciones que el auditor ya conoce y es lo más rápido.

**B. Migrar a SQLAlchemy + Alembic.** Más robusto a largo plazo, pero reescribe la base de la plantilla, añade dependencias y no cabe en el tiempo. Descartado.

**C. Robots como simples disparadores** (el C++ llama a un endpoint y el backend decide todo). Es más simple, pero vacía el requisito [C++] del enunciado. Descartado: el C++ decide la aprobación (criterios de completitud) y la activación de alertas (comparación con el umbral); el backend solo ejecuta la acción y verifica integridad.

## 5. Diseño por módulo

Convenciones comunes:
- Toda ruta valida sesión y rol en el servidor con `login_requerido` y `rol_requerido`. La interfaz solo oculta opciones.
- Toda consulta que recibe un id comprueba que el recurso pertenezca a quien lo pide (o que sea admin).
- Las respuestas nunca incluyen `password_hash` ni rutas internas de archivos.
- Créditos y puntos son enteros no negativos.
- Fechas y horas se guardan y comparan en UTC. El navegador envía ISO 8601 con zona (`toISOString()`) y muestra en hora local.
- La semilla se ejecuta dentro de un contexto de la app Flask (`create_app().app_context()`) para reutilizar los mismos servicios que la API.

### 5.1 Registro y verificación (20%)

**Registro** (`POST /api/auth/registro`, multipart):
- Campos: `nombre`, `email`, `password` (mínimo 8 caracteres), `fecha_nacimiento` (fecha válida, no futura), `rol` y `codigo_referido` (opcional).
- Si el rol es `profesional`, también `numero_tarjeta`, `especialidad` y `foto_tarjeta`.
- `rol` debe existir en `caso.json` con `registro_publico: true`; si no, responde 400.
- `paciente` queda `activo` y `profesional` queda `pendiente`.
- **Foto de la tarjeta:** JPG o PNG verificado por sus *magic bytes* (no por la extensión), máximo 2 MB. Se guarda con un nombre UUID en el volumen `archivos` (`/data/tarjetas`), fuera del directorio web.
- Un profesional puede registrarse sin foto. El robot no lo aprobará y el admin puede rechazarlo.

**Panel de administración** (rol `admin`):
- `GET /api/admin/solicitudes`: profesionales `pendiente` con sus datos de perfil.
- `GET /api/admin/solicitudes/<id>/foto`: sirve la imagen con `send_file`, solo para admin.
- `POST /api/admin/solicitudes/<id>/aprobar` y `.../rechazar` (con `motivo`): solo si la cuenta sigue `pendiente`. Ambas envían correo.
- Al aprobar, la cuenta queda `activa` y visible en el directorio.

**Activación** (función común `activar_cuenta()` usada por admin, robot y registro de pacientes):
- Pasa el estado a `activo`.
- Genera el `codigo_referido`: 8 caracteres alfanuméricos con `secrets`, único.
- Acredita el referido si aplica y envía el correo de activación (salvo al paciente, que recibe el de registro).

**Referidos:**
- Al registrarse con un código válido de un usuario activo se guarda `referido_por`.
- Cuando el referido queda activo, el referidor recibe **10 puntos** una sola vez (marca `referido_acreditado`).
- `POST /api/referidos/canjear`: 100 puntos dan 1 mes premium. Extiende `premium_hasta` desde hoy o desde la fecha vigente si aún no vence. Se ejecuta en una transacción con `SELECT ... FOR UPDATE`.
- `GET /api/referidos`: código, puntos, `premium_hasta` y número de referidos.

**Robot de validación (C++, cada minuto):**
1. `GET /api/internal/profesionales/pendientes` devuelve líneas `id|tiene_foto|numero_tarjeta|especialidad|fecha_nacimiento`.
2. El C++ aplica los criterios de completitud:
   - `tiene_foto == 1`;
   - `numero_tarjeta` de 4 a 20 caracteres alfanuméricos o guion;
   - `especialidad` no vacía;
   - fecha `AAAA-MM-DD` válida con edad mínima de 18 años.
3. Por cada aprobado llama `POST /api/internal/profesionales/<id>/aprobar`. El backend solo actúa si la cuenta sigue `pendiente`, ejecuta `activar_cuenta()` y envía el correo.
4. Los rechazos solo se registran en el log: el robot no rechaza.

### 5.2 Wearables (10%)

- `POST /api/wearables/dispositivo` (paciente): vincula un dispositivo con `proveedor` e `identificador`. Hay uno por paciente; volver a vincular lo reemplaza. Al vincular se sincroniza de inmediato.
- `DELETE /api/wearables/dispositivo`: desvincula. Las métricas ya importadas se conservan.
- `POST /api/wearables/sincronizar` (paciente): importa del simulador `heart-rate`, `step-count`, `oxygen-saturation` y `sleep-duration` de los últimos 7 días (`dias=7`). Normaliza a `(tipo, valor, unidad, medido_en, origen_id)` con `INSERT IGNORE` sobre la clave única `(paciente_id, origen_id)`.
- `GET /api/wearables/metricas?tipo=&dias=`: métricas propias del paciente.
- `GET /api/wearables/resumen`: última lectura por tipo (perfil de salud).
- Lo llama el robot de cada minuto (`POST /api/internal/wearables/sincronizar`): sincroniza a todos los pacientes activos con dispositivo.
- El parámetro `usuario` que se envía al simulador es el id del paciente.

### 5.3 Consultas virtuales (30%)

**Profesional:**
- `PUT /api/consultas/tarifa`: tarifa en créditos, de 1 a 500, por defecto 20.
- `POST /api/consultas/franjas`: crea franjas con `inicio` futuro y duración de 30 minutos.
- `DELETE /api/consultas/franjas/<id>`: borra solo franjas propias y libres.

**Paciente:**
- `GET /api/consultas/profesionales`: profesionales activos con especialidad, tarifa y franjas libres futuras.
- `POST /api/consultas/citas` con `franja_id` y `consentimiento_metricas` (bool). En una sola transacción:
  1. bloquea la franja y la cuenta (`FOR UPDATE`);
  2. verifica que la franja esté libre y sea futura, y que el saldo alcance la tarifa;
  3. descuenta el saldo, marca la franja `reservada`, crea la cita `confirmada` con el costo congelado y registra el movimiento `consulta`.
- Si cualquier paso falla, `rollback`.
- Envía un correo de confirmación al paciente y al profesional.

**Durante y después de la cita:**
- `PUT /api/consultas/citas/<id>/consentimiento` (solo el paciente de la cita): otorga o revoca el consentimiento.
- `GET /api/consultas/citas/<id>/metricas` (solo el profesional de la cita): devuelve las métricas de los últimos 7 días si `consentimiento_metricas` es verdadero; si no, 403.
- `PUT /api/consultas/citas/<id>/notas` (solo el profesional, cita `confirmada`): `diagnostico` (máximo 255 caracteres) y `notas` (máximo 5000). Con `completar: true` pasa a `completada`.
- `POST /api/consultas/citas/<id>/cancelar` (solo el paciente, antes de `inicio`, cita `confirmada`): reembolso total, movimiento `reembolso` y franja `libre` de nuevo.

**Historial:**
- `GET /api/consultas/citas`: citas propias del usuario (paciente o profesional) con fecha, contraparte, diagnóstico, notas, costo y estado.

### 5.4 Alertas programadas (30%)

**Reglas del paciente** (`/api/alertas`):
- Operaciones: crear, listar, activar/desactivar y borrar.
- Campos:
  - `tipo`: una de las 4 métricas;
  - `operador`: `mayor` o `menor`;
  - `umbral`: número positivo;
  - `notificar_profesional` (bool) y `profesional_id`.
- `profesional_id` debe ser un profesional con quien el paciente tenga o haya tenido una cita no cancelada. Si no, 400.
- `GET /api/alertas/disparos`: historial de disparos del paciente.

**Robot de monitoreo (C++, cada segundo):**
1. `GET /api/internal/alertas/evaluables` devuelve, por cada regla activa de un paciente activo, la última lectura de ese tipo: `alerta_id|operador|umbral|metrica_id|valor`.
2. El C++ compara (`valor > umbral` o `valor < umbral`). Si se cumple, llama `POST /api/internal/alertas/disparar` con `alerta_id` y `metrica_id`.
3. El backend comprueba que la métrica pertenezca al mismo paciente y del mismo tipo, y que la condición se cumpla. Así un token de robot filtrado no permite enviar correos arbitrarios.
4. Luego hace `INSERT IGNORE` en `alertas_disparadas` con la clave única `(alerta_id, metrica_id)`. Solo si la fila es nueva envía el correo al paciente y, si `notificar_profesional`, al profesional vinculado.
5. Resultado: la misma lectura nunca dispara dos veces la misma regla.

### 5.5 Transferencias de crédito (10%)

- `GET /api/creditos`: saldo y últimos 50 movimientos propios.
- `POST /api/creditos/transferir` con `email_destino` y `monto` (entero de 1 a 10 000).
  - El destino debe ser una cuenta `activa` distinta del origen.
  - En una transacción se bloquean las dos cuentas en orden de id (`FOR UPDATE`, evita deadlocks), se verifica el saldo y se registran los movimientos `transferencia_enviada` y `transferencia_recibida`.
- La lógica de saldo vive en un solo servicio, `servicios/creditos.py`, que usan consultas y transferencias.

## 6. Correcciones de seguridad sobre la plantilla (opción A)

| # | Problema heredado | Corrección |
|---|---|---|
| S1 | SQLi en `/auth/ingresar` y `/directorio` | SQL parametrizado; el `LIKE` usa un parámetro con `%` concatenado en Python. |
| S2 | Contraseñas con MD5 sin sal | `werkzeug.security.generate_password_hash` / `check_password_hash` en el registro, el login y la semilla. |
| S3 | Registro con cualquier `rol` (incluido `admin`) | Lista blanca: solo roles con `registro_publico: true`. |
| S4 | La respuesta del login devuelve la fila completa (`password_hash`) | Se devuelven solo `id`, `nombre`, `email` y `rol`. |
| S5 | IDOR en `GET/PUT /cuentas/<id>` | Solo la cuenta propia (o admin para GET). |
| S6 | Mass assignment en `PUT /cuentas/<id>` | Lista blanca de campos editables: `nombre`. |
| S7 | El error 500 devuelve excepción y traza | Mensaje genérico; la traza queda solo en el log. |
| S8 | CORS refleja cualquier origen con credenciales | Lista blanca desde `CORS_ORIGINS` (por defecto `http://127.0.0.1:5173`, el servidor de Vite). |
| S9 | Cookie de sesión sin `HttpOnly` y de 30 días | `HttpOnly`, `SameSite=Lax`, 8 horas. El frontend comprueba la sesión con `/api/auth/yo`. |
| S10 | SSRF por `?url=` en `/ejemplo/api-externa` | Se elimina el parámetro; solo se consultan rutas fijas de la API configurada. |
| S11 | XSS por `v-html` en 5 vistas | Interpolación de texto `{{ }}`. |
| S12 | Robot C++: `strcpy` en `char[64]` y `system()` con datos de usuarios | Se elimina `registrar_pendiente`; el log usa `std::cout`. Compilación con `-O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fPIE -pie`. |
| S13 | Comparación del token interno con `!=` | `hmac.compare_digest`. |
| S14 | MySQL, Mailpit y la web expuestos en todas las interfaces | Se publican solo en `127.0.0.1`. |
| S15 | `.dockerignore` no excluye `.env` y el backend hace `COPY . .` | Se excluyen `.env`, `docs` y `entregas` de la imagen. |
| S16 | Subida de archivos (nueva) | Magic bytes, límite de 2 MB (`MAX_CONTENT_LENGTH`), nombre UUID, almacenamiento fuera del web root y descarga solo para admin. |
| S17 | nginx publica `/api/internal/*` hacia el exterior, protegido solo por el token | nginx responde 404 en `/api/internal/`; los robots siguen llamando al backend por la red interna de Docker. |
| S18 | El directorio público lista todas las cuentas activas, incluidos los pacientes | El directorio muestra solo profesionales activos (nombre y especialidad). |

Quedan fuera y se documentarán en `ENTREGA.md` como limitaciones conocidas: tokens CSRF (mitigado en parte por `SameSite=Lax` y JSON), rate limiting del login, cabeceras de seguridad (CSP, HSTS), bloqueo por intentos fallidos y cifrado en reposo de datos clínicos.

## 7. Modelo de datos (`database/init/02-modulos.sql`)

- **`cuentas`** (columnas nuevas): `fecha_nacimiento DATE NULL`, `codigo_referido VARCHAR(12) UNIQUE NULL`, `referido_por BIGINT UNSIGNED NULL` (FK `cuentas`), `referido_acreditado BOOLEAN DEFAULT FALSE`, `puntos INT NOT NULL DEFAULT 0`, `premium_hasta DATE NULL`, `saldo INT NOT NULL DEFAULT 0`, con `CHECK (puntos >= 0)` y `CHECK (saldo >= 0)`. Se usan enteros con signo más CHECK, y no `UNSIGNED`, porque `saldo + monto` con un monto negativo sobre una columna sin signo produce un error de rango en MySQL en lugar de una comparación limpia.
- **`perfiles_profesionales`**: `cuenta_id` PK/FK, `numero_tarjeta`, `especialidad`, `foto_tarjeta` (nombre UUID o NULL), `tarifa INT UNSIGNED DEFAULT 20`, `motivo_rechazo`.
- **`dispositivos`**: `id`, `paciente_id` UNIQUE FK, `proveedor`, `identificador`, `vinculado_en`, `ultima_sincronizacion`.
- **`metricas`**: `id`, `paciente_id` FK, `tipo` ENUM de 4 valores, `valor DECIMAL(8,2)`, `unidad`, `medido_en DATETIME`, `origen_id VARCHAR(64)`. Clave única `(paciente_id, origen_id)` e índice `(paciente_id, tipo, medido_en)`.
- **`franjas`**: `id`, `profesional_id` FK, `inicio DATETIME`, `fin DATETIME`, `estado` ENUM(`libre`, `reservada`). Clave única `(profesional_id, inicio)`.
- **`citas`**: `id`, `franja_id` UNIQUE FK NULL, `paciente_id`, `profesional_id`, `inicio_cita`, `fin_cita`, `costo`, `estado` ENUM(`confirmada`, `completada`, `cancelada`), `consentimiento_metricas BOOLEAN`, `diagnostico VARCHAR(255)`, `notas TEXT`, `creado_en`, `actualizado_en`.
  - La cita copia `inicio_cita` y `fin_cita` de la franja. Al cancelar, la franja vuelve a `libre` y `citas.franja_id` pasa a NULL, para que la franja pueda reservarse de nuevo sin chocar con el UNIQUE y el historial conserve la fecha.
- **`alertas`**: `id`, `paciente_id`, `tipo`, `operador` ENUM(`mayor`, `menor`), `umbral DECIMAL(8,2)`, `notificar_profesional BOOLEAN`, `profesional_id NULL`, `activa BOOLEAN`, `creado_en`.
- **`alertas_disparadas`**: `id`, `alerta_id` FK, `metrica_id` FK, `disparada_en`. Clave única `(alerta_id, metrica_id)`.
- **`movimientos`**: `id`, `cuenta_id` FK, `tipo` ENUM(`semilla`, `consulta`, `reembolso`, `transferencia_enviada`, `transferencia_recibida`), `monto INT` (con signo), `contraparte_id NULL`, `cita_id NULL`, `creado_en`.

## 8. Organización del código

**Backend** (`backend/app/`):
- `rutas_auth.py`: registro multipart, login y salida.
- `rutas_generales.py`: salud, configuración, directorio y perfil.
- `rutas_admin.py`, `rutas_referidos.py`, `rutas_wearables.py`, `rutas_consultas.py`, `rutas_alertas.py`, `rutas_creditos.py`.
- `rutas_internas.py`: endpoints de los robots.
- `seguridad.py`: además de los decoradores, `hash_password` y `verificar_password`.
- `servicios/cuentas.py`: `activar_cuenta` y referidos.
- `servicios/creditos.py`: débito, crédito y transferencia atómicos.
- `servicios/archivos.py`: validación y guardado de imágenes.
- `servicios/wearables.py`: cliente y normalización del simulador.
- `servicios/alertas.py`: verificación y notificación de disparos.
- `validacion.py`: helpers para leer y validar campos de entrada (fechas, enteros en rango, texto con longitud máxima) con errores 400 uniformes.

**Worker** (`worker/`):
- `src/logica.hpp`: funciones puras (`profesional_completo`, `edad_desde`, `alerta_cumple`, `partir_linea`).
- `src/robot.cpp`: HTTP y bucle; el modo sale de `ROBOT_MODO=validacion|alertas`.
- `src/test_logica.cpp`: pruebas de la lógica pura; `make test` corre en el `Dockerfile`, así que una regresión rompe la construcción.
- `docker-compose.yml` define `worker-validacion` (60 s) y `worker-alertas` (1 s).

**Frontend** (`frontend/src/`):
- Vistas: `AdminView`, `WearablesView`, `ConsultasView` (adapta su contenido al rol), `CitaView`, `AlertasView`, `CreditosView` (saldo, transferencias, referidos y premium). Se amplían `RegistroView` y `DirectorioView` (especialidad).
- `sesion.js` consulta `/api/auth/yo`.
- El router añade `meta.roles`. El backend sigue siendo la autoridad.

**Semilla** (`seed.py` + `caso.json`):
- Admin.
- 3 pacientes:
  - `paciente1`: 200 créditos, dispositivo vinculado, alerta de frecuencia cardíaca mayor que 120 y una cita completada con notas;
  - `paciente2`: 200 créditos;
  - `paciente3`: 50 créditos, referido por `paciente1`.
- 3 profesionales:
  - `profesional1` y `profesional2`: activos, con franjas libres los próximos 5 días y tarifas de 20 y 30;
  - `profesional3`: `pendiente` con documentación completa, para que el robot lo apruebe en el primer minuto.
- Un profesional extra `pendiente` sin foto, para probar el panel del admin.
- Los métodos de la semilla son idempotentes: si un dato ya existe no se duplica.

## 9. Pruebas y verificación

- **Backend:** pruebas de integración con `pytest` + `requests` contra la pila levantada (`tests/`). Se ejecutan con el servicio `pruebas` (perfil de Compose `pruebas`): `docker compose --profile pruebas run --rm pruebas`. Cada prueba crea sus propias cuentas con correos únicos para no depender del orden. Cubren los flujos de los cinco módulos y una prueba negativa por cada corrección S1–S11.
- **C++:** `make test` en la construcción de la imagen.
- **Frontend:** `npm run build` sin errores y recorrido manual de cada flujo en el navegador.
- **Arranque desde cero:** `docker compose down -v && docker compose up --build` y verificar que los robots aprueban a `profesional3` y disparan alertas.
- Decisión: la cobertura no se mide en porcentaje porque las pruebas se ejecutan contra el servicio vía HTTP. La meta es al menos un caso feliz y un caso negativo por endpoint nuevo.

## 10. Lo que queda a criterio del implementador

- Textos de los correos y de la interfaz.
- Diseño visual de las vistas, dentro de Bootstrap 5.
- Nombres de funciones internas, respetando las convenciones de la plantilla (español en identificadores de dominio, como ya hace la plantilla).
