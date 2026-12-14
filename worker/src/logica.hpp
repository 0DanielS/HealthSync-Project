// Lógica de decisión de los robots, separada de la red para poder probarla.
#pragma once

#include <cerrno>
#include <cstdlib>
#include <string>
#include <vector>

inline std::vector<std::string> partir_linea(const std::string& linea, char sep = '|') {
    std::vector<std::string> campos;
    std::string actual;
    for (char c : linea) {
        if (c == sep) {
            campos.push_back(actual);
            actual.clear();
        } else {
            actual.push_back(c);
        }
    }
    campos.push_back(actual);
    return campos;
}

inline bool solo_digitos(const std::string& s) {
    if (s.empty()) return false;
    for (char c : s) {
        if (c < '0' || c > '9') return false;
    }
    return true;
}

// Edad en años cumplidos a la fecha dada; -1 si la fecha no es AAAA-MM-DD válida.
inline int edad_en(const std::string& fecha_iso, int anio, int mes, int dia) {
    if (fecha_iso.size() != 10 || fecha_iso[4] != '-' || fecha_iso[7] != '-') return -1;
    std::string a = fecha_iso.substr(0, 4), m = fecha_iso.substr(5, 2), d = fecha_iso.substr(8, 2);
    if (!solo_digitos(a) || !solo_digitos(m) || !solo_digitos(d)) return -1;
    int na = std::stoi(a), nm = std::stoi(m), nd = std::stoi(d);
    if (na < 1900 || nm < 1 || nm > 12 || nd < 1) return -1;
    static const int dias[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    bool bisiesto = (na % 4 == 0 && na % 100 != 0) || na % 400 == 0;
    int maximo = dias[nm - 1] + ((nm == 2 && bisiesto) ? 1 : 0);
    if (nd > maximo) return -1;
    int edad = anio - na;
    if (mes < nm || (mes == nm && dia < nd)) edad--;
    return edad;
}

inline bool tarjeta_valida(const std::string& numero) {
    if (numero.size() < 4 || numero.size() > 20) return false;
    for (char c : numero) {
        bool ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-';
        if (!ok) return false;
    }
    return true;
}

// campos = {id, tiene_foto, numero, especialidad, fecha_nacimiento}
inline bool profesional_completo(const std::vector<std::string>& campos, int anio, int mes, int dia) {
    if (campos.size() != 5) return false;
    if (campos[1] != "1") return false;
    if (!tarjeta_valida(campos[2])) return false;
    if (campos[3].empty()) return false;
    return edad_en(campos[4], anio, mes, dia) >= 18;
}

inline bool alerta_cumple(const std::string& operador, double valor, double umbral) {
    if (operador == "mayor") return valor > umbral;
    if (operador == "menor") return valor < umbral;
    return false;
}

// Intervalo del robot en segundos: entre 1 y 3600; cualquier otro valor (vacío, texto, fuera de
// rango o desbordado) vuelve al valor por defecto en vez de quedar indefinido como con atoi.
inline int intervalo_valido(const char* texto, int por_defecto = 60) {
    if (texto == nullptr || *texto == '\0') return por_defecto;
    char* fin = nullptr;
    errno = 0;
    long valor = std::strtol(texto, &fin, 10);
    if (errno != 0 || *fin != '\0' || valor < 1 || valor > 3600) return por_defecto;
    return static_cast<int>(valor);
}
