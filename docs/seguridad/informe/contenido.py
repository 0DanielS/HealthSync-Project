"""Contenido editable del informe: hallazgos, plan, cumplimiento y conclusiones.

Las cifras de escaneo NO van aquí: generar_informe.py las calcula desde la evidencia cruda.
Responsables y calendario del plan: RESPONSABLES y SEMANAS_PLAN. Acción correctiva e impacto: PLAN.
"""

INTEGRANTES = ["Nestor Alejandro Rodriguez", "Carlos Daniel Sandoval"]
BASE = {
    "commit": "f9b1f42",
    "etiqueta": "fase3-base",
    "rama": "seguridad/fase3-remediaciones",
    "fecha": "13 de diciembre de 2026",
}

RESPONSABLES = "N. Rodriguez y C. Sandoval"
# Calendario estimado del plan: una semana por bloque de prioridad y una cuarta de verificación.
SEMANAS_PLAN = {
    "P1": ("Semana 1", "2026-12-20"),
    "P2": ("Semana 2", "2026-12-27"),
    "P3": ("Semana 3", "2027-01-03"),
    "Verificación": ("Semana 4", "2027-01-10"),
}

HALLAZGOS = [
    {
        "id": "V-01",
        "titulo": "Credenciales por defecto publicadas en el repositorio",
        "vector": "AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:L/A:N",
        "cwe": "CWE-1392, CWE-798",
        "owasp": "A07 Fallas de autenticación",
        "origen": "Pruebas dirigidas D-04 y D-15",
        "problema": "<code>.env.example</code> traía <code>ADMIN_PASSWORD=admin123</code>, <code>SEED_PASSWORD=prueba123</code>, "
        "<code>MYSQL_ROOT_PASSWORD=root</code> y <code>WORKER_TOKEN=worker-token</code>, y la guía indicaba copiarlo tal cual. "
        "Cualquiera que leyera el repositorio entraba como administrador, y el token de los robots abría <code>/api/internal</code>.",
        "remediacion": "El repositorio ya no contiene secretos: <code>.env.example</code> los deja vacíos y <code>scripts/configurar.py</code> "
        "los genera al azar en un <code>.env</code> con permisos 600. La aplicación falla al arrancar si la contraseña de la base, el "
        "token de los robots o las contraseñas del administrador y de las cuentas de prueba faltan, son cortas o coinciden con un "
        "valor público conocido (<code>secreto()</code>), y Compose exige esas variables con <code>${VAR:?}</code>. La única "
        "excepción es <code>SECRET_KEY</code>: si falta o es débil no se aborta, se genera una aleatoria que se conserva en un volumen.",
        "valoracion": "Da sesión de administrador y de las cuentas de prueba sin explotar nada (C:H). La integridad se valora "
        "limitada (I:L) porque el administrador solo aprueba o rechaza profesionales, y ni MySQL ni <code>/api/internal</code> se "
        "alcanzan desde fuera del anfitrión; por eso el hallazgo es alto y no crítico.",
        "commits": ["3417d94"],
        "archivos": [("backend/app/config.py", "def secreto("), ("backend/app/config.py", "VALORES_PUBLICOS ="), ("docker-compose.yml", "MYSQL_ROOT_PASSWORD: ${MYSQL_ROOT_PASSWORD:?")],
        "pruebas": ["pruebas dirigidas D-04 y D-15"],
        "dast": ["D-04", "D-15"],
        "diff": ("backend/app/config.py", "def secreto(", 0, 10),
        "prioridad": "P1",
        "justificacion": "Anula el control de acceso: da sesión de administrador sin explotar nada. Cambiar las claves no basta si la plantilla puede volver a publicarlas; por eso el arranque las rechaza.",
        "estado": "Cerrado",
    },
    {
        "id": "V-02",
        "titulo": "Contenedores ejecutándose como root",
        "vector": "AV:L/AC:H/PR:L/UI:N/S:C/C:H/I:H/A:H",
        "cwe": "CWE-250",
        "owasp": "A02 Configuración de seguridad",
        "origen": "Trivy DS-0002 (HIGH), Semgrep missing-user, D-07",
        "problema": "Los Dockerfiles del backend, la web y las pruebas no declaraban usuario: el proceso principal corría con uid 0. "
        "Un fallo de ejecución de código en el backend habría dado root dentro del contenedor y una vía más corta hacia el anfitrión.",
        "remediacion": "Cada imagen crea y usa un usuario propio sin privilegios (backend 10001, API simulada 10002, robots 10003, "
        "pruebas 10004; nginx corre como <code>nginx</code> en puertos altos y MySQL como <code>mysql</code>). Mailpit, imagen de "
        "terceros que traía root, recibe un uid sin privilegios desde Compose.",
        "commits": ["7056d04", "487bda6", "5d40d11"],
        "archivos": [("backend/Dockerfile", "USER app"), ("frontend/Dockerfile", "USER nginx"), ("worker/Dockerfile", "USER robot"), ("database/Dockerfile", "USER mysql"), ("docker-compose.yml", 'user: "10005:10005"')],
        "pruebas": ["prueba dirigida D-07 (4 servicios)", "Trivy (0 fallos de configuración)"],
        "verificacion": [("Los 7 servicios", "ninguno corre con uid 0: backend 10001, db 999, mailpit 10005, mock-api 10002, web 101, robots 10003 (<code>despues/usuarios-contenedores.txt</code>)")],
        "dast": ["D-07"],
        "diff": ("backend/Dockerfile", "USER app"),
        "prioridad": "P1",
        "justificacion": "Severidad alta por herramienta y arreglo de pocas líneas por imagen; acota el daño de cualquier ejecución de código.",
        "estado": "Cerrado",
    },
    {
        "id": "V-03",
        "titulo": "Imágenes de contenedor con CVE críticos y altos",
        "nivel": "Crítico",
        "puntaje_texto": "9.0+ (Trivy)",
        "cwe": "CWE-1395",
        "owasp": "A03 Fallas en la cadena de suministro",
        "origen": "Trivy sobre las 6 imágenes",
        "problema": "Las seis imágenes sumaban 295 detecciones de severidad crítica (3) o alta (292), que corresponden a 111 CVE "
        "distintos repetidos por paquete e imagen; 112 detecciones ya tenían parche. Los críticos estaban en la "
        "imagen de MySQL (biblioteca estándar de Go dentro de <code>gosu</code>, <code>certifi</code> de MySQL Shell) y en el robot, "
        "cuya imagen final arrastraba el compilador y las cabeceras del núcleo.",
        "remediacion": "Parches del sistema al construir (<code>apt-get upgrade</code>, <code>apk upgrade</code>, <code>microdnf update</code>), "
        "Mailpit actualizado a v1.35.1, compilación del robot en dos etapas, y retiro de lo que no se usa: <code>pip</code> y "
        "<code>setuptools</code> tras instalar, <code>gosu</code> y MySQL Shell en la base de datos.",
        "commits": ["640facd", "27e649b"],
        "archivos": [("database/Dockerfile", "microdnf remove -y mysql-shell"), ("worker/Dockerfile", "FROM debian:trixie-slim AS construccion"), ("backend/Dockerfile", "pip uninstall -y setuptools wheel pip"), ("docker-compose.yml", "axllent/mailpit:v1.35.1")],
        "pruebas": ["Trivy sobre las imágenes (sección 5.2)"],
        "verificacion": [("Trivy antes", "3 críticas y 292 altas (111 CVE distintos); 112 con parche disponible"), ("Trivy después", "0 críticas y 142 altas (13 CVE distintos); <b>0 con parche disponible</b>")],
        "diff": ("database/Dockerfile", "microdnf update -y", 0, 4),
        "prioridad": "P1",
        "justificacion": "Único hallazgo crítico; 112 de las 295 detecciones ya tenían parche y otras desaparecen al retirar lo que no se usa.",
        "estado": "Mitigado",
        "nota_estado": "Corregido todo lo corregible: 0 críticas y 0 detecciones con parche pendiente. Quedan 142 altas sin parche del proveedor, aceptadas como riesgo residual con seguimiento (sección 7).",
    },
    {
        "id": "V-04",
        "titulo": "Inicio de sesión sin freno a la fuerza bruta",
        "vector": "AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N",
        "cwe": "CWE-307",
        "owasp": "A07 Fallas de autenticación",
        "origen": "Prueba dirigida D-16",
        "problema": "El backend aceptaba intentos de ingreso sin límite: 30 contraseñas erradas seguidas recibían 401 y la correcta "
        "entraba a continuación. Con la política de 8 caracteres de entonces, adivinar contraseñas era cuestión de tiempo.",
        "remediacion": "Contadores en MySQL con una sola sentencia atómica (<code>INSERT … ON DUPLICATE KEY UPDATE</code>): cinco intentos "
        "por cuenta; el sexto la bloquea 30 minutos y responde 429 con <code>Retry-After</code>. Hay además un tope de 50 fallos por IP. "
        "El bloqueo es idéntico para correos que no existen, y la clave de cada contador es la huella SHA-256 del correo o de la IP, no el dato en claro.",
        "commits": ["e890fdb", "a68a12a", "fc045e9"],
        "archivos": [("backend/app/servicios/limites.py", "def sumar("), ("backend/app/rutas_auth.py", "limites.sumar(clave_cuenta"), ("backend/app/config.py", '"LOGIN_MAX_INTENTOS"')],
        "pruebas": ["tests/test_fase3_fuerza_bruta.py (4 pruebas)"],
        "dast": ["D-16"],
        "diff": ("backend/app/servicios/limites.py", "def sumar(", 0, 20),
        "prioridad": "P2",
        "justificacion": "Explotable por red sin autenticación; facilita adivinar contraseñas. El contador vive en MySQL para que valga con varios procesos del servidor.",
        "estado": "Cerrado",
    },
    {
        "id": "V-05",
        "titulo": "La sesión no se podía revocar",
        "vector": "AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:L/A:N",
        "cwe": "CWE-613",
        "owasp": "A07 Fallas de autenticación",
        "origen": "Prueba dirigida D-05",
        "problema": "La sesión era una cookie firmada sin estado en el servidor. «Salir» solo la borraba del navegador: una copia de la "
        "cookie seguía autenticando durante 8 horas.",
        "remediacion": "La cookie lleva un identificador aleatorio cuya huella SHA-256 se guarda en la tabla <code>sesiones</code>. Cada "
        "petición la valida; salir borra la fila. La sesión vence a las 8 horas o tras 15 minutos sin actividad.",
        "commits": ["68122e3", "fc045e9"],
        "archivos": [("backend/app/servicios/sesiones.py", "def vigente("), ("backend/app/seguridad.py", "def usuario_actual("), ("database/init/04-seguridad.sql", "CREATE TABLE sesiones")],
        "pruebas": ["tests/test_fase3_sesiones.py (3 pruebas)"],
        "dast": ["D-05"],
        "verificacion": [("Inactividad", "vigente a los 14 minutos sin uso y caducada a los 16 (<code>despues/sesion-inactividad.txt</code>)")],
        "diff": ("backend/app/servicios/sesiones.py", "def vigente(", 0, 17),
        "prioridad": "P2",
        "justificacion": "Una cookie robada sobrevivía al cierre de sesión; solo un registro en el servidor permite revocarla.",
        "estado": "Cerrado",
    },
    {
        "id": "V-06",
        "titulo": "Tráfico HTTP sin cifrar y cookie sin atributo Secure",
        "vector": "AV:N/AC:H/PR:N/UI:N/S:U/C:H/I:N/A:N",
        "cwe": "CWE-319, CWE-614",
        "owasp": "A04 Fallas criptográficas",
        "origen": "D-02, D-03, ZAP «HTTP Only Site», Semgrep request-host-used",
        "problema": "La aplicación solo se servía por HTTP: contraseñas, cookie de sesión y datos de salud viajaban en claro. La cookie no "
        "llevaba <code>Secure</code>, y nginx reenviaba al backend la cabecera <code>Host</code> que mandara el cliente.",
        "remediacion": "nginx termina TLS 1.2/1.3 en el puerto 8443; el 8080 solo redirige (308). Se añade HSTS (salvo cuando se entra por el nombre <code>localhost</code>), la cookie sale con "
        "<code>Secure</code>, el backend valida el origen de las escrituras contra <code>URL_PUBLICA</code> en lugar de confiar en "
        "<code>Host</code>, y la IP del cliente llega por <code>X-Forwarded-For</code> sobrescrito por nginx.",
        "commits": ["70a1578"],
        "archivos": [("frontend/nginx.sitio.conf.template", "return 308"), ("frontend/nginx.sitio.conf.template", "Strict-Transport-Security"), ("backend/app/config.py", '"SESSION_COOKIE_SECURE"'), ("backend/app/__init__.py", 'app.config["URL_PUBLICA"]')],
        "pruebas": ["tests/test_fase3_transporte.py (4 pruebas)"],
        "dast": ["D-02", "D-03"],
        "diff": ("frontend/nginx.sitio.conf.template", "return 308", 0, 12),
        "prioridad": "P2",
        "justificacion": "Expone credenciales y datos de salud a cualquiera en la ruta de red; cifrar en el borde lo resuelve sin tocar la lógica.",
        "estado": "Cerrado",
        "nota_estado": "El tráfico entre el navegador y la aplicación ya va cifrado. El certificado es autofirmado y el tráfico interno entre contenedores sigue en claro: ambos quedan como pendientes (sección 7).",
    },
    {
        "id": "V-07",
        "titulo": "El backend se conectaba a MySQL como root",
        "vector": "AV:N/AC:L/PR:L/UI:N/S:U/C:L/I:L/A:L",
        "cwe": "CWE-250, CWE-272",
        "owasp": "A02 Configuración de seguridad",
        "origen": "Prueba dirigida D-06",
        "problema": "La aplicación usaba la cuenta <code>root@%</code> con <code>DROP</code>, <code>FILE</code>, <code>SUPER</code> y "
        "<code>SHUTDOWN</code>. Una inyección en el backend habría tenido a su alcance la administración completa del servidor de base de datos.",
        "valoracion": "No es explotable por sí solo: amplifica otro fallo. El vector describe lo que ganaría un usuario autenticado que "
        "encontrara una inyección, y por eso queda en medio.",
        "remediacion": "Un guion de inicialización crea una cuenta de aplicación con <code>SELECT</code>, <code>INSERT</code>, "
        "<code>UPDATE</code> y <code>DELETE</code> solo sobre la base de HealthSync. El backend exige esa cuenta y una contraseña de 16 "
        "caracteres o más; root queda para la administración.",
        "commits": ["3417d94"],
        "archivos": [("database/init/03-usuario-app.sh", "GRANT SELECT, INSERT, UPDATE, DELETE"), ("backend/app/config.py", "def parametros_db(")],
        "pruebas": ["prueba dirigida D-06", "suite completa con la cuenta restringida"],
        "dast": ["D-06"],
        "diff": ("database/init/03-usuario-app.sh", "GRANT SELECT"),
        "prioridad": "P2",
        "justificacion": "Multiplica el impacto de cualquier otro fallo del backend; el mínimo privilegio lo acota.",
        "estado": "Cerrado",
    },
    {
        "id": "V-08",
        "titulo": "Registro sin verificación de correo ni límite de altas",
        "vector": "AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:L/A:N",
        "cwe": "CWE-799, CWE-841",
        "owasp": "A06 Diseño inseguro",
        "origen": "Pruebas dirigidas D-09, D-10 y D-11",
        "problema": "Una cuenta nueva quedaba activa con cualquier correo inventado y no había tope de altas. Un guion registró 10 "
        "cuentas títere con el código de referido de un paciente, que acumuló 100 puntos y los canjeó por un mes de plan premium.",
        "remediacion": "Toda cuenta nace pendiente y se activa al abrir un enlace de un solo uso que llega al correo (el token viaja "
        "en el fragmento de la URL y en la base solo queda su huella; vence en 24 horas). Los puntos se acreditan al confirmar. Hay un "
        "tope de 10 altas por IP y hora, y un profesional sin correo confirmado no llega al robot ni puede ser aprobado.",
        "commits": ["a68a12a"],
        "archivos": [("backend/app/servicios/cuentas.py", "def verificar_correo("), ("backend/app/rutas_auth.py", 'limites.clave("registro-ip"'), ("backend/app/servicios/cuentas.py", "email_verificado_en IS NOT NULL"), ("frontend/src/views/VerificarView.vue", "/auth/verificar")],
        "pruebas": ["tests/test_fase3_registro.py (7 pruebas)", "tests/test_referidos.py::test_registro_sin_confirmar_no_acredita_puntos"],
        "dast": ["D-09", "D-10", "D-11"],
        "diff": ("backend/app/servicios/cuentas.py", "def verificar_correo("),
        "prioridad": "P2",
        "justificacion": "Abuso de la lógica de negocio con ganancia directa (plan premium gratis); confirmar el correo encarece cada cuenta títere.",
        "estado": "Cerrado",
    },
    {
        "id": "V-11",
        "titulo": "Dependencia vulnerable: pytest 8.4.2 (CVE-2025-71176)",
        "vector": "AV:L/AC:L/PR:N/UI:N/S:C/C:L/I:L/A:L",
        "cwe": "CWE-379",
        "owasp": "A03 Fallas en la cadena de suministro",
        "origen": "pip-audit, Trivy",
        "problema": "La imagen de pruebas instalaba una versión de pytest que crea su directorio temporal de forma insegura. No llega a "
        "producción, pero corre en las máquinas del equipo.",
        "remediacion": "Actualización a pytest 9.0.3, la versión corregida.",
        "commits": ["f885b75"],
        "archivos": [("tests/requirements.txt", "pytest==")],
        "pruebas": ["pip-audit y Trivy (0 dependencias vulnerables)"],
        "verificacion": [("pip-audit antes", "1 vulnerabilidad en <code>tests/requirements.txt</code>"), ("pip-audit después", "0 vulnerabilidades en los tres archivos de requisitos")],
        "diff": ("tests/requirements.txt", "pytest=="),
        "prioridad": "P3",
        "justificacion": "Severidad media pero solo afecta al entorno de pruebas; arreglo de una línea.",
        "estado": "Cerrado",
    },
    {
        "id": "V-09",
        "titulo": "Política de contraseñas débil",
        "vector": "AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:N/A:N",
        "cwe": "CWE-521",
        "owasp": "A07 Fallas de autenticación",
        "origen": "Prueba dirigida D-08",
        "problema": "El registro aceptaba <code>12345678</code>, <code>password</code> y <code>aaaaaaaa</code>: solo se exigían 8 caracteres.",
        "remediacion": "Mínimo de 12 caracteres con letras y números, rechazo de una lista de contraseñas comunes y de las que tienen "
        "menos de cinco caracteres distintos. El formulario de registro explica la regla.",
        "commits": ["27e9154"],
        "archivos": [("backend/app/validacion.py", "def password("), ("frontend/src/views/RegistroView.vue", "12 caracteres")],
        "pruebas": ["tests/test_auth.py::test_politica_de_password_rechaza_claves_triviales", "tests/test_auth.py::test_password_corta_rechazada"],
        "dast": ["D-08"],
        "diff": [("backend/app/validacion.py", "def password(", 0, 1), ("backend/app/validacion.py", "debe combinar letras", 2, 4)],
        "prioridad": "P3",
        "justificacion": "Por sí sola es baja; se atiende junto con V-04 porque se refuerzan.",
        "estado": "Cerrado",
    },
    {
        "id": "V-10",
        "titulo": "Cabeceras de seguridad ausentes y versión del servidor expuesta",
        "vector": "AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:L/A:N",
        "cwe": "CWE-693, CWE-1021, CWE-200",
        "owasp": "A02 Configuración de seguridad",
        "origen": "ZAP (4 alertas), prueba dirigida D-01",
        "valoracion": "ZAP califica dos de las cuatro alertas como de riesgo medio; el vector CVSS, que exige interacción de la víctima, da el mismo nivel.",
        "problema": "Las respuestas no llevaban Content-Security-Policy, X-Frame-Options, X-Content-Type-Options, Referrer-Policy ni "
        "Permissions-Policy, y la cabecera <code>Server</code> publicaba <code>nginx/1.30.9</code>.",
        "remediacion": "CSP estricta sin <code>unsafe-inline</code> (para eso se quitaron los estilos en línea de la SPA), "
        "<code>frame-ancestors 'none'</code>, las demás cabeceras de endurecimiento, <code>server_tokens off</code> y "
        "<code>Cache-Control: no-store</code> en toda la API.",
        "commits": ["0a0eabd"],
        "archivos": [("frontend/nginx.aplicacion.conf", "Content-Security-Policy"), ("frontend/nginx.principal.conf", "server_tokens off"), ("backend/app/__init__.py", '"no-store"')],
        "pruebas": ["tests/test_infra.py::test_cabeceras_de_seguridad_en_spa_y_api", "tests/test_infra.py::test_api_no_se_guarda_en_cache"],
        "dast": ["D-01"],
        "verificacion": [("ZAP antes", "CSP no definida, sin protección contra clickjacking, sin X-Content-Type-Options, versión del servidor (5 instancias cada una)"), ("ZAP después", "ninguna de las cuatro alertas")],
        "diff": ("frontend/nginx.aplicacion.conf", "Content-Security-Policy", 0, 6),
        "prioridad": "P3",
        "justificacion": "Defensa en profundidad frente a XSS y clickjacking; exige interacción de la víctima y el arreglo es solo configuración.",
        "estado": "Cerrado",
    },
    {
        "id": "V-12",
        "titulo": "El registro revelaba qué correos tienen cuenta",
        "vector": "AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N",
        "cwe": "CWE-204",
        "owasp": "A07 Fallas de autenticación",
        "origen": "Prueba dirigida D-12",
        "problema": "Registrar un correo existente devolvía 409 «El correo ya está registrado»: bastaba probar correos para saber quién "
        "es usuario de una aplicación de salud.",
        "remediacion": "El registro responde siempre lo mismo (201 y «revise su correo»). Si el correo ya tenía cuenta confirmada, su "
        "titular recibe un aviso; si estaba sin confirmar, el registro nuevo la reemplaza. El hash de la contraseña se calcula en ambos casos para que el tiempo de respuesta no los distinga.",
        "commits": ["a68a12a"],
        "archivos": [("backend/app/rutas_auth.py", '"Intento de registro con su correo"'), ("backend/app/rutas_auth.py", "MENSAJE_REGISTRO =")],
        "pruebas": ["tests/test_fase3_registro.py::test_registro_no_revela_si_el_correo_ya_existe", "…::test_registro_sin_confirmar_se_reemplaza_por_el_nuevo"],
        "dast": ["D-12"],
        "diff": ("backend/app/rutas_auth.py", '"Intento de registro con su correo"', 8, 9),
        "prioridad": "P2",
        "justificacion": "Explotación directa por red sin autenticación; se resuelve con el mismo mecanismo de V-08.",
        "estado": "Cerrado",
    },
    {
        "id": "V-13",
        "titulo": "Robot C++: token por defecto en el binario y entrada sin validar",
        "vector": "AV:A/AC:H/PR:L/UI:N/S:U/C:L/I:L/A:N",
        "cwe": "CWE-1188, CWE-20",
        "owasp": "A02 Configuración de seguridad",
        "origen": "flawfinder (atoi, usleep), revisión de código",
        "problema": "Si faltaba <code>WORKER_TOKEN</code>, el robot usaba el literal <code>worker-token</code> compilado en el binario. El "
        "intervalo se leía con <code>atoi</code>, que no distingue un número de un texto cualquiera.",
        "remediacion": "El robot termina con error si no recibe el token, valida el intervalo con <code>strtol</code> y rango 1–3600, y "
        "escribe un latido que usa el <code>HEALTHCHECK</code>. <code>usleep</code> se reemplazó por <code>nanosleep</code>.",
        "commits": ["ba466d9"],
        "archivos": [("worker/src/robot.cpp", "Falta WORKER_TOKEN"), ("worker/src/logica.hpp", "inline int intervalo_valido(")],
        "pruebas": ["worker/src/test_logica.cpp (corre al construir la imagen)"],
        "verificacion": [("flawfinder antes", "6 avisos: 4 getenv, 1 atoi, 1 usleep"), ("flawfinder después", "4 avisos, todos getenv (lectura de configuración, ahora validada)")],
        "diff": ("worker/src/logica.hpp", "inline int intervalo_valido("),
        "prioridad": "P3",
        "justificacion": "Requiere acceso a la red interna; cierra el último valor por defecto de V-01.",
        "estado": "Cerrado",
    },
    {
        "id": "V-14",
        "titulo": "Imágenes sin comprobación de salud (HEALTHCHECK)",
        "nivel": "Bajo",
        "puntaje_texto": "— (Trivy LOW)",
        "cwe": "—",
        "owasp": "A02 Configuración de seguridad",
        "origen": "Trivy DS-0026 (5 Dockerfiles)",
        "problema": "Cinco Dockerfiles no declaraban <code>HEALTHCHECK</code>: un servicio colgado seguía figurando como activo y los "
        "que dependen de él arrancaban antes de tiempo.",
        "remediacion": "Cada imagen de servicio declara su comprobación (HTTP en backend, web y API simulada; archivo de latido en los "
        "robots; <code>mysqladmin ping</code> en la base). La imagen de pruebas no es un servicio: declara <code>HEALTHCHECK NONE</code>, "
        "que apaga el aviso sin añadir una comprobación.",
        "commits": ["7056d04", "640facd", "487bda6"],
        "archivos": [("backend/Dockerfile", "HEALTHCHECK"), ("worker/Dockerfile", "HEALTHCHECK"), ("mock-api/Dockerfile", "HEALTHCHECK")],
        "pruebas": ["Trivy (0 fallos de configuración)"],
        "verificacion": [("Trivy antes", "DS-0026 en los 5 Dockerfiles de la línea base"), ("Trivy después", "0 fallos de configuración en 6 Dockerfiles (el de la base de datos se creó en esta fase)"), ("En ejecución", "los 7 servicios en estado <i>healthy</i> (<code>despues/usuarios-contenedores.txt</code>)")],
        "diff": ("mock-api/Dockerfile", "HEALTHCHECK"),
        "prioridad": "P3",
        "justificacion": "Disponibilidad; se hace en el mismo cambio que V-02.",
        "estado": "Cerrado",
    },
]

# (pendiente, riesgo, situación, siguiente paso recomendado). Sin fecha ni responsable: son recomendaciones.
PENDIENTES = [
    ("142 detecciones altas (13 CVE distintos) en paquetes de Debian sin parche del proveedor: util-linux, sqlite, ncurses, systemd, acl, perl y libcurl", "Alto",
     "No hay versión corregida que instalar: Trivy las marca como <i>affected</i> (139) o <i>fix_deferred</i> (3). Están en utilidades del sistema que la aplicación no invoca.",
     "Repetir <code>escaneo_imagenes.sh</code> en cada reconstrucción y migrar backend y robots a imágenes mínimas."),
    ("Sin autenticación multifactor (PCI DSS 8.4.2)", "Medio",
     "Exige una función nueva con su flujo de alta y recuperación; excede esta fase.",
     "Segundo factor TOTP, primero para el administrador."),
    ("Sin cambio ni recuperación de contraseña (PCI DSS 8.3.7 y 8.3.9)", "Medio",
     "Hoy una contraseña comprometida solo se resuelve desde la base de datos.",
     "Cambio de contraseña autenticado y recuperación con enlace de un solo uso, reutilizando el mecanismo de V-08."),
    ("Datos clínicos sin cifrado en reposo", "Medio",
     "Requiere gestión de llaves fuera del contenedor.",
     "Cifrado del volumen de MySQL como primer paso; cifrado por columna para las métricas después."),
    ("Certificado TLS autofirmado y tráfico interno sin cifrar", "Medio",
     "El laboratorio no tiene dominio público; nginx habla con el backend, y este con MySQL, en claro por la red interna.",
     "Certificado de una autoridad reconocida y TLS hacia MySQL al desplegar fuera del laboratorio."),
    ("Sin cortafuegos de aplicación web (PCI DSS 6.4.2)", "Medio",
     "Depende de infraestructura que el laboratorio no monta.",
     "ModSecurity con las reglas de OWASP delante de nginx."),
    ("Sin monitoreo, alertas ni copias de seguridad (ISO A.8.13 y A.8.16)", "Medio",
     "Controles de operación fuera del alcance de un laboratorio local.",
     "Registros centralizados con retención, alerta ante bloqueos repetidos y copia diaria de la base con prueba de restauración."),
    ("Los escaneos no corren de forma automática", "Medio",
     "Los guiones existen pero dependen de que alguien los ejecute; no hay integración continua.",
     "Ejecutarlos en cada cambio y bloquear la fusión ante hallazgos altos."),
    ("Correos de alerta sin límite por intervalo", "Bajo",
     "Riesgo aceptado en la fase 1; puede saturar el buzón del propio paciente.",
     "Agrupar las alertas en un resumen por intervalo."),
    ("El bloqueo por intentos permite bloquear a propósito a un usuario conocido", "Bajo",
     "Costo aceptado del freno de fuerza bruta.",
     "Desbloqueo por correo o segundo factor."),
    ("Sin tokens CSRF", "Bajo",
     "Mitigado con <code>SameSite=Lax</code>, comprobación del origen y cuerpo JSON obligatorio (D-14 efectivo antes y después).",
     "Token por sesión si se añaden formularios clásicos."),
    ("Contenedores sin sistema de archivos de solo lectura, límites de recursos ni perfil seccomp", "Bajo",
     "Endurecimiento adicional que no se aplicó.",
     "Añadir <code>read_only</code>, límites y <code>cap_drop</code> en Compose."),
]

# (control, requisito resumido, antes, después, evidencia o brecha en HTML)
CUMPLIMIENTO_ISO = [
    ("A.5.15", "Control de acceso", "Cumple", "Cumple", "Rol y propiedad del recurso en cada ruta (<code>rol_requerido</code>). D-13 efectivo antes y después."),
    ("A.5.16", "Gestión de identidades", "Parcial", "Parcial", "Ahora la identidad se confirma por correo (V-08) y hay estados pendiente, activo y rechazado. Falta la baja de cuentas."),
    ("A.5.17", "Información de autenticación", "No cumple", "Parcial", "Sin credenciales por defecto (V-01), política de 12 caracteres (V-09), hash scrypt. Falta cambio y recuperación de contraseña."),
    ("A.5.18", "Derechos de acceso", "Parcial", "Parcial", "A los profesionales los aprueba un administrador, y ya no sin correo confirmado. No hay revisión periódica de accesos."),
    ("A.5.34", "Privacidad y protección de datos personales", "Parcial", "Parcial", "Métricas visibles al profesional solo con consentimiento; el limitador guarda huellas, no correos. Sin cifrado en reposo ni política de retención."),
    ("A.8.2", "Derechos de acceso privilegiado", "No cumple", "Parcial", "Backend sin root en MySQL (V-07, D-06) y contenedores sin root (V-02, D-07). La cuenta root de MySQL sigue existiendo para la administración y el administrador de la aplicación no tiene segundo factor."),
    ("A.8.3", "Restricción de acceso a la información", "Cumple", "Cumple", "Pruebas de acceso a recursos ajenos y <code>/api/internal</code> no expuesto (D-13)."),
    ("A.8.5", "Autenticación segura", "No cumple", "Parcial", "Bloqueo por intentos (V-04), sesión revocable con caducidad por inactividad (V-05), cookie Secure. Falta MFA."),
    ("A.8.8", "Gestión de vulnerabilidades técnicas", "No cumple", "Parcial", "Escaneos repetibles y 0 CVE con parche pendiente. Quedan 142 detecciones altas sin parche y el escaneo no corre de forma periódica."),
    ("A.8.9", "Gestión de la configuración", "No cumple", "Parcial", "Configuración como código, arranque que rechaza secretos débiles, Trivy sin fallos de configuración. No se contrastó contra una guía formal de endurecimiento."),
    ("A.8.12", "Prevención de fuga de datos", "Parcial", "Parcial", "<code>no-store</code> en la API, registro sin enumeración (V-12), sin credenciales válidas en el árbol actual. Sin cifrado en reposo."),
    ("A.8.13", "Copias de seguridad de la información", "No cumple", "No cumple", "No hay copias de la base ni prueba de restauración."),
    ("A.8.15", "Registro de eventos", "Parcial", "Parcial", "Se registran ingresos fallidos y bloqueos con IP y hora, además del registro de accesos. Sin retención ni protección de los registros."),
    ("A.8.16", "Actividades de monitoreo", "No cumple", "No cumple", "Solo comprobaciones de salud de los contenedores; nadie recibe alertas."),
    ("A.8.20", "Seguridad de redes", "Parcial", "Parcial", "La aplicación solo entra por TLS y los puertos se publican solo en <code>127.0.0.1</code>. MySQL (3306) y Mailpit (8025) también se publican en el anfitrión y el tráfico interno va en claro."),
    ("A.8.21", "Seguridad de los servicios de red", "No cumple", "Parcial", "TLS 1.2/1.3 con HSTS en el borde (V-06). Certificado autofirmado y tráfico interno en claro."),
    ("A.8.22", "Segregación de redes", "Parcial", "Parcial", "<code>/api/internal</code> bloqueado en nginx y protegido por token; todos los servicios comparten una sola red."),
    ("A.8.24", "Uso de criptografía", "No cumple", "Parcial", "TLS en tránsito, scrypt para contraseñas, huellas SHA-256 de sesiones y tokens, secretos aleatorios. Sin cifrado en reposo ni rotación de llaves."),
    ("A.8.25", "Ciclo de vida de desarrollo seguro", "Parcial", "Parcial", "Decisiones documentadas (ADR 0001 y 0002), commits identificados por hallazgo y una verificación repetible para cada uno. Los escaneos aún no corren en integración continua."),
    ("A.8.26", "Requisitos de seguridad de las aplicaciones", "Parcial", "Cumple", "Autenticación, sesión, transporte y validación de entradas definidos y cubiertos por pruebas."),
    ("A.8.27", "Arquitectura segura y principios de ingeniería", "Parcial", "Cumple", "Mínimo privilegio, fallo cerrado y defensa en profundidad aplicados y documentados en el ADR 0002."),
    ("A.8.28", "Codificación segura", "Cumple", "Cumple", "Consultas parametrizadas y validación central; Semgrep y Bandit sin hallazgos reales."),
    ("A.8.29", "Pruebas de seguridad en desarrollo y aceptación", "Parcial", "Cumple", "Suite de integración de 167 pruebas, 16 controles dinámicos, ZAP y análisis estático, todos repetibles con un comando."),
    ("A.8.31", "Separación de entornos de desarrollo, prueba y producción", "Parcial", "Parcial", "Perfil de pruebas separado y explícito (<code>--pruebas</code>); no existe un entorno de producción definido."),
    ("A.8.32", "Gestión de cambios", "Parcial", "Parcial", "Rama propia, commits identificados por hallazgo y regresión completa al cierre de la fase. No hay revisión por pares registrada ni integración continua."),
    ("A.8.33", "Información de prueba", "Parcial", "Parcial", "Solo datos sintéticos, y las contraseñas de las cuentas de prueba ya no son públicas (V-01). La semilla sigue creando esas cuentas en todo despliegue."),
]

CUMPLIMIENTO_PCI = [
    ("1.4.2", "Tráfico entrante limitado a los servicios públicos autorizados", "Parcial", "Parcial", "Solo nginx recibe tráfico de la aplicación; MySQL (3306) y Mailpit (8025) siguen publicados en <code>127.0.0.1</code> para el laboratorio."),
    ("2.2.1", "Estándares de configuración y endurecimiento de todos los componentes", "No cumple", "Parcial", "Dockerfiles sin fallos según Trivy y cabeceras endurecidas. No se contrastó contra una guía formal (CIS)."),
    ("2.2.2", "Cuentas por defecto del proveedor cambiadas o deshabilitadas", "No cumple", "Cumple", "V-01 y V-07: root de MySQL con contraseña aleatoria y sin uso por la aplicación. D-04 y D-15."),
    ("2.2.4", "Solo los servicios y funciones necesarios están habilitados", "Parcial", "Parcial", "V-03: sin compilador en el robot, sin <code>pip</code>, <code>gosu</code> ni MySQL Shell en las imágenes de servicio. Las imágenes base conservan utilidades del sistema que la aplicación no usa (ahí están los CVE residuales)."),
    ("2.2.6", "Parámetros de seguridad configurados para evitar el mal uso", "No cumple", "Cumple", "V-10 y V-06: CSP, HSTS, atributos de la cookie, <code>server_tokens off</code>. D-01 y D-03."),
    ("2.2.7", "Acceso administrativo no de consola cifrado", "No cumple", "Parcial", "El panel de administración solo se sirve por TLS (D-02), con certificado autofirmado. La administración de MySQL por el puerto 3306 no va cifrada."),
    ("4.2.1", "Criptografía fuerte en la transmisión por redes públicas", "No cumple", "Parcial", "TLS 1.2/1.3 obligatorio (V-06). El certificado es autofirmado: no cumple «solo certificados de confianza»."),
    ("6.2.1", "Software a medida desarrollado de forma segura", "Parcial", "Parcial", "Decisiones de seguridad documentadas (ADR 0001 y 0002) y una verificación por control. No hay revisión de código formal, y faltan MFA y el ciclo de vida de la contraseña."),
    ("6.2.4", "Técnicas para prevenir ataques comunes (inyección, control de acceso, lógica de negocio)", "Parcial", "Cumple", "Consultas parametrizadas, control de origen y de acceso (D-13, D-14); abuso de referidos cerrado (V-08)."),
    ("6.3.1", "Vulnerabilidades identificadas y clasificadas por riesgo", "No cumple", "Parcial", "Secciones 2 y 3 de este informe: 14 hallazgos con CVSS 3.1 y prioridad. Se hizo una vez; no hay un proceso periódico ni fuentes de alerta suscritas."),
    ("6.3.2", "Inventario de componentes propios y de terceros", "Parcial", "Parcial", "Dependencias de la aplicación fijadas e inventario CycloneDX de 107 componentes en <code>docs/seguridad/sbom/</code>. El inventario no incluye los paquetes del sistema de las imágenes."),
    ("6.3.3", "Parches de seguridad instalados (los críticos, en un mes)", "No cumple", "Parcial", "V-03 y V-11: 0 detecciones con parche disponible en imágenes y dependencias a la fecha del escaneo. No hay un proceso que garantice el plazo."),
    ("6.4.2", "Solución automática que detecta y bloquea ataques web", "No cumple", "No cumple", "No hay cortafuegos de aplicación web."),
    ("6.5.6", "Datos y cuentas de prueba retirados antes de producción", "No cumple", "Parcial", "Las cuentas de prueba ya no tienen contraseña pública, pero la semilla las sigue creando siempre."),
    ("7.2.1", "Modelo de control de acceso definido", "Cumple", "Cumple", "Tres roles (paciente, profesional, administrador) con permisos por ruta."),
    ("7.2.2", "Acceso asignado por función y mínimo privilegio", "Cumple", "Cumple", "Nadie elige su rol privilegiado: el profesional requiere aprobación y el administrador lo crea la semilla."),
    ("7.2.5", "Cuentas de aplicación y de sistema con mínimo privilegio", "No cumple", "Cumple", "V-07 (cuenta de MySQL restringida, D-06) y V-02 (procesos sin root, D-07)."),
    ("8.2.1", "Identificador único por usuario", "Cumple", "Cumple", "Una cuenta por correo, con restricción de unicidad en la base."),
    ("8.2.8", "Reautenticación tras 15 minutos de inactividad", "No cumple", "Cumple", "V-05: la sesión caduca a los 15 minutos sin uso (vigente al minuto 14, rechazada al 16; <code>despues/sesion-inactividad.txt</code>)."),
    ("8.3.1", "Todo acceso se autentica con al menos un factor", "Cumple", "Cumple", "Toda ruta con datos exige sesión; las internas, token."),
    ("8.3.2", "Factores de autenticación ilegibles en tránsito y en almacenamiento", "No cumple", "Parcial", "TLS hasta nginx (V-06) y scrypt en la base; de sesiones y tokens solo se guarda la huella. Entre nginx y el backend la contraseña viaja en claro por la red interna."),
    ("8.3.4", "Bloqueo tras no más de 10 intentos, por al menos 30 minutos", "No cumple", "Cumple", "V-04: bloqueo al sexto intento durante 30 minutos (D-16 y <code>test_fase3_fuerza_bruta.py</code>)."),
    ("8.3.5", "Contraseña inicial única y cambio forzado en el primer uso", "No cumple", "Parcial", "Las contraseñas iniciales son únicas por instalación; no se fuerza el cambio."),
    ("8.3.6", "Contraseñas de 12 caracteres con letras y números", "No cumple", "Cumple", "V-09 (D-08)."),
    ("8.3.7", "No reutilizar las últimas cuatro contraseñas", "No cumple", "No cumple", "No existe cambio de contraseña."),
    ("8.3.9", "Cambio cada 90 días o análisis dinámico de la cuenta", "No cumple", "No cumple", "No existe cambio de contraseña ni análisis de riesgo de la cuenta."),
    ("8.4.2", "Autenticación multifactor", "No cumple", "No cumple", "No existe; pendiente (sección 7)."),
    ("8.6.2", "Sin contraseñas de cuentas de sistema escritas en código o configuración", "No cumple", "Cumple", "V-01 y V-13: la plantilla no trae valores, el arranque rechaza los públicos (D-04, D-15) y el robot ya no lleva un token compilado."),
    ("10.2.1", "Registros de auditoría activos en todos los componentes", "Parcial", "Parcial", "Registro de accesos de nginx y gunicorn y eventos de seguridad del backend, solo en la salida de los contenedores."),
    ("10.2.1.4", "Se registran los intentos de acceso inválidos", "Parcial", "Cumple", "«Ingreso fallido» e «Ingreso bloqueado» con IP y hora (<code>rutas_auth.py</code>)."),
    ("10.2.2", "Cada evento registra usuario, tipo, fecha, resultado y origen", "Parcial", "Parcial", "Tipo, fecha, resultado y origen sí; el fallo de ingreso no registra el correo, a propósito."),
    ("11.3.1", "Escaneos internos de vulnerabilidades y corrección de altos y críticos", "No cumple", "Parcial", "Escaneo, corrección y reescaneo hechos una vez; falta la periodicidad trimestral."),
    ("11.4.1", "Metodología de pruebas de penetración definida", "No cumple", "Parcial", "16 pruebas dirigidas basadas en OWASP WSTG y ZAP autenticado; no es una prueba de penetración independiente."),
]


def CONCLUSIONES_MEJORAS(A, D, v):
    return [
        f"<strong>Los {len(v['altos'])} hallazgos altos y críticos quedaron tratados</strong> (el requisito era el 80 %): V-01 y V-02 "
        f"cerrados, y V-03 corregido en todo lo corregible ({A['img_total']['CRITICAL']} → {D['img_total']['CRITICAL']} detecciones críticas y "
        f"{v['chp_antes']} → {v['chp_despues']} altas y críticas con parche). De los 11 hallazgos medios y bajos se cerraron los 11.",
        f"<strong>Riesgo residual declarado.</strong> Las detecciones altas y críticas de Trivy bajaron de {v['ch_antes']} a {v['ch_despues']}. "
        f"Las {v['ch_despues']} que quedan ({v['cve_unicos_despues']} CVE distintos) no tienen parche del proveedor: no cuentan como "
        "hallazgo sin corregir, pero tampoco se dan por cerradas.",
        "<strong>El árbol actual no contiene credenciales válidas</strong> y la aplicación no arranca con un secreto débil. Los valores "
        "antiguos siguen en el historial de git, pero el arranque los rechaza (<code>VALORES_PUBLICOS</code>).",
        f"<strong>Los 16 controles dinámicos pasan</strong> (antes, {A['dast_ok']}): transporte cifrado, sesión revocable, freno de fuerza "
        "bruta, verificación de correo y mínimo privilegio en base de datos y contenedores.",
        f"<strong>ZAP no reporta alertas de riesgo medio ni bajo</strong> (antes, {v['zap_ml_antes']}) sobre las mismas {D['zap_urls']} URL recorridas.",
        f"<strong>El cumplimiento ponderado subió</strong> de {v['iso_a']['ponderado']} % a {v['iso_d']['ponderado']} % en ISO/IEC 27001 y de "
        f"{v['pci_a']['ponderado']} % a {v['pci_d']['ponderado']} % en PCI DSS (estricto: {v['iso_a']['estricto']} % → {v['iso_d']['estricto']} % y "
        f"{v['pci_a']['estricto']} % → {v['pci_d']['estricto']} %).",
        f"<strong>La suite creció de {A['pytest_pasan']} a {v['pruebas_despues']} pruebas</strong>, y cada hallazgo tiene una verificación "
        "repetible: una prueba de la suite, una prueba dirigida o un escáner.",
    ]


OPORTUNIDADES = [
    "<strong>Integración continua.</strong> Ejecutar los guiones de <code>docs/seguridad/herramientas/</code> en cada cambio y bloquear la "
    "fusión ante hallazgos altos; hoy dependen de que alguien los corra.",
    "<strong>Imágenes mínimas.</strong> Pasar backend y robots a imágenes sin distribución (distroless) eliminaría casi todos los CVE "
    "sin parche, que están en utilidades que la aplicación no usa.",
    "<strong>Ciclo de vida de la contraseña y MFA.</strong> Cambio, recuperación por correo y un segundo factor TOTP son la base "
    "para los requisitos 8.3.5, 8.3.7, 8.3.9 y 8.4.2 de PCI DSS.",
    "<strong>Operación.</strong> Registros centralizados con retención, alertas ante bloqueos repetidos, copias de la base y un "
    "cortafuegos de aplicación delante de nginx.",
    "<strong>Auditoría independiente.</strong> Repetir la revisión con un grupo que no haya escrito el código, que es lo que esta "
    "fase no pudo tener.",
]


# Plan de remediación: acción correctiva (una línea) e impacto (para la tabla de análisis), por hallazgo.
PLAN = {
    "V-01": ("Vaciar los secretos de la plantilla, generarlos al azar en cada instalación y rechazar en el arranque los valores públicos o cortos.",
             "Sesión de administrador y de las cuentas de prueba para cualquiera que lea el repositorio."),
    "V-02": ("Usuario propio sin privilegios en cada imagen; uid sin privilegios para la imagen de terceros.",
             "Una ejecución de código en el backend daría root dentro del contenedor."),
    "V-03": ("Actualizar imágenes base y paquetes, compilar el robot en dos etapas y retirar las piezas sin uso.",
             "Componentes con vulnerabilidades públicas, varias con parche ya disponible."),
    "V-04": ("Contador de intentos por cuenta y por IP en la base de datos, con bloqueo de 30 minutos.",
             "Adivinar contraseñas por prueba y error sin ningún límite."),
    "V-05": ("Registrar cada sesión en el servidor, con cierre real y caducidad por inactividad.",
             "Una cookie copiada seguía valiendo 8 horas después de cerrar sesión."),
    "V-06": ("TLS en nginx, redirección de HTTP, HSTS y cookie con Secure.",
             "Contraseñas, sesión y datos de salud legibles en la ruta de red."),
    "V-07": ("Cuenta de MySQL propia de la aplicación, solo con los cuatro permisos que usa.",
             "Cualquier inyección tendría privilegios de administración de la base."),
    "V-08": ("Verificación de correo con enlace de un solo uso, puntos al confirmar y tope de altas por IP.",
             "Cuentas títere que canjean puntos de referido por un plan premium."),
    "V-09": ("Exigir 12 caracteres con letras y números y rechazar las contraseñas comunes.",
             "Cuentas protegidas con contraseñas triviales."),
    "V-10": ("CSP estricta y demás cabeceras en nginx, ocultar la versión del servidor y <code>no-store</code> en la API.",
             "Sin defensa adicional frente a XSS y clickjacking; versión del servidor visible."),
    "V-11": ("Actualizar pytest a la versión corregida (9.0.3).",
             "Escalada local en la máquina que ejecuta las pruebas."),
    "V-12": ("Respuesta única del registro y aviso por correo al titular de la cuenta.",
             "Saber qué correos son usuarios de una aplicación de salud."),
    "V-13": ("El robot exige su token, valida el intervalo y deja de usar funciones inseguras.",
             "Token conocido para las rutas internas si se omite la variable."),
    "V-14": ("Declarar <code>HEALTHCHECK</code> en cada imagen de servicio.",
             "Un servicio colgado figura como activo."),
}
