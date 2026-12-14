// Robots periódicos en C++ (servicio "worker-validacion" y "worker-alertas").
//
// ROBOT_MODO=validacion: aprueba profesionales con expediente completo y
//   sincroniza wearables.
// ROBOT_MODO=alertas: evalúa alertas de métricas y dispara las que se cumplen.
// La decisión vive en logica.hpp (probada en test_logica.cpp).

#include <curl/curl.h>

#include <csignal>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <unistd.h>

#include "logica.hpp"

static volatile sig_atomic_t detener = 0;
static const char* RUTA_LATIDO = "/tmp/robot.latido";

static void manejar_senal(int) { detener = 1; }

static size_t acumular(char* datos, size_t tam, size_t n, void* destino) {
    static_cast<std::string*>(destino)->append(datos, tam * n);
    return tam * n;
}

// Petición HTTP común. cuerpo == nullptr -> GET; si no, POST form-urlencoded.
static std::string peticion(const std::string& url, const std::string& token,
                            const std::string* cuerpo_post, long* codigo) {
    std::string respuesta;
    *codigo = 0;
    CURL* curl = curl_easy_init();
    if (!curl) return respuesta;

    std::string encabezado = "X-Internal-Token: " + token;
    curl_slist* encabezados = curl_slist_append(nullptr, encabezado.c_str());
    if (cuerpo_post) {
        encabezados = curl_slist_append(encabezados, "Content-Type: application/x-www-form-urlencoded");
        curl_easy_setopt(curl, CURLOPT_POST, 1L);
        curl_easy_setopt(curl, CURLOPT_POSTFIELDS, cuerpo_post->c_str());
        curl_easy_setopt(curl, CURLOPT_POSTFIELDSIZE, static_cast<long>(cuerpo_post->size()));
    }
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, encabezados);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 15L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, acumular);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &respuesta);

    if (curl_easy_perform(curl) == CURLE_OK) {
        curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, codigo);
    }
    curl_slist_free_all(encabezados);
    curl_easy_cleanup(curl);
    return respuesta;
}

static std::string get(const std::string& url, const std::string& token, long* codigo) {
    return peticion(url, token, nullptr, codigo);
}

static std::string post(const std::string& url, const std::string& token,
                        const std::string& cuerpo, long* codigo) {
    return peticion(url, token, &cuerpo, codigo);
}

// Convierte con strtod exigiendo que se consuma todo el texto.
static bool a_numero(const std::string& texto, double* salida) {
    if (texto.empty()) return false;
    char* fin = nullptr;
    double v = std::strtod(texto.c_str(), &fin);
    if (fin == texto.c_str() || *fin != '\0') return false;
    *salida = v;
    return true;
}

static void ciclo_validacion(const std::string& backend, const std::string& token) {
    const std::string tag = "[robot:validacion] ";
    long codigo = 0;
    std::string respuesta = get(backend + "/api/internal/profesionales/pendientes", token, &codigo);
    if (codigo != 200) {
        std::cout << tag << "pendientes respondió " << codigo << std::endl;
    } else {
        std::time_t ahora = std::time(nullptr);
        std::tm utc{};
        gmtime_r(&ahora, &utc);
        int anio = utc.tm_year + 1900, mes = utc.tm_mon + 1, dia = utc.tm_mday;

        std::istringstream lineas(respuesta);
        std::string linea;
        while (std::getline(lineas, linea)) {
            if (!linea.empty() && linea.back() == '\r') linea.pop_back();
            if (linea.empty()) continue;
            auto campos = partir_linea(linea);
            if (campos.size() != 5 || !solo_digitos(campos[0])) {
                std::cout << tag << "línea mal formada, omitida" << std::endl;
                continue;
            }
            const std::string& id = campos[0];
            if (!profesional_completo(campos, anio, mes, dia)) {
                std::cout << tag << "incompleto #" << id << std::endl;
                continue;
            }
            long c = 0;
            post(backend + "/api/internal/profesionales/" + id + "/aprobar", token, "", &c);
            if (c == 200) {
                std::cout << tag << "aprobado #" << id << std::endl;
            } else {
                std::cout << tag << "aprobar #" << id << " respondió " << c << std::endl;
            }
        }
    }

    // Wearables: cualquier respuesta distinta de 200 solo se registra; el ciclo continúa.
    long c = 0;
    post(backend + "/api/internal/wearables/sincronizar", token, "", &c);
    if (c != 200) std::cout << tag << "sincronizar wearables respondió " << c << std::endl;
}

static void ciclo_alertas(const std::string& backend, const std::string& token) {
    const std::string tag = "[robot:alertas] ";
    long codigo = 0;
    std::string respuesta = get(backend + "/api/internal/alertas/evaluables", token, &codigo);
    if (codigo != 200) {
        std::cout << tag << "evaluables respondió " << codigo << std::endl;
        return;
    }
    std::istringstream lineas(respuesta);
    std::string linea;
    while (std::getline(lineas, linea)) {
        if (!linea.empty() && linea.back() == '\r') linea.pop_back();
        if (linea.empty()) continue;
        // alerta_id|operador|umbral|metrica_id|valor
        auto campos = partir_linea(linea);
        double umbral = 0, valor = 0;
        if (campos.size() != 5 || !solo_digitos(campos[0]) || !solo_digitos(campos[3]) ||
            !a_numero(campos[2], &umbral) || !a_numero(campos[4], &valor)) {
            std::cout << tag << "línea mal formada, omitida" << std::endl;
            continue;
        }
        if (!alerta_cumple(campos[1], valor, umbral)) continue;
        long c = 0;
        post(backend + "/api/internal/alertas/disparar", token,
             "alerta_id=" + campos[0] + "&metrica_id=" + campos[3], &c);
        if (c == 200) {
            std::cout << tag << "disparada alerta #" << campos[0] << " metrica #" << campos[3] << std::endl;
        } else {
            std::cout << tag << "disparar alerta #" << campos[0] << " respondió " << c << std::endl;
        }
    }
}

int main() {
    signal(SIGTERM, manejar_senal);
    signal(SIGINT, manejar_senal);

    const char* backend = getenv("BACKEND_URL");
    const char* token = getenv("WORKER_TOKEN");
    const char* intervalo_txt = getenv("WORKER_INTERVAL_SECONDS");
    const char* modo_txt = getenv("ROBOT_MODO");
    std::string url_backend = backend ? backend : "http://backend:8000";
    // Sin token no se arranca: un valor por defecto en el binario sería una credencial pública.
    if (!token || std::string(token).empty()) {
        std::cout << "[robot] Falta WORKER_TOKEN." << std::endl;
        return 1;
    }
    std::string token_worker = token;
    std::string modo = modo_txt ? modo_txt : "validacion";
    int intervalo = intervalo_valido(intervalo_txt);
    if (modo != "validacion" && modo != "alertas") {
        std::cout << "[robot] ROBOT_MODO desconocido: " << modo << std::endl;
        return 1;
    }

    curl_global_init(CURL_GLOBAL_DEFAULT);
    std::cout << "[robot:" << modo << "] Iniciado. Intervalo: " << intervalo << " s" << std::endl;

    while (!detener) {
        if (modo == "alertas") {
            ciclo_alertas(url_backend, token_worker);
        } else {
            ciclo_validacion(url_backend, token_worker);
        }
        std::ofstream(RUTA_LATIDO) << time(nullptr) << std::endl;
        const timespec pausa = {0, 200000000};
        for (int i = 0; i < intervalo * 5 && !detener; i++) {
            nanosleep(&pausa, nullptr);
        }
    }

    curl_global_cleanup();
    std::cout << "[robot:" << modo << "] Detenido." << std::endl;
    return 0;
}
