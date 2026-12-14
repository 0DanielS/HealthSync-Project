// Pruebas de la lógica de decisión de los robots. Los assert deben estar activos.
#include <cassert>
#include <iostream>

#include "logica.hpp"

int main() {
    assert(edad_en("2000-02-29", 2018, 2, 28) == 17);
    assert(edad_en("2000-02-29", 2018, 3, 1) == 18);
    assert(edad_en("2000-13-01", 2018, 3, 1) == -1);
    assert(edad_en("abc", 2018, 3, 1) == -1);
    assert(edad_en("2001-02-29", 2018, 3, 1) == -1);
    assert(edad_en("1800-01-01", 2018, 3, 1) == -1);

    assert(tarjeta_valida("TP-1234"));
    assert(!tarjeta_valida("12"));
    assert(!tarjeta_valida("<script>"));

    std::vector<std::string> ok = {"7", "1", "TP-1234", "Cardiología", "1980-01-01"};
    assert(profesional_completo(ok, 2026, 11, 28));
    auto sin_foto = ok;
    sin_foto[1] = "0";
    assert(!profesional_completo(sin_foto, 2026, 11, 28));
    auto sin_esp = ok;
    sin_esp[3] = "";
    assert(!profesional_completo(sin_esp, 2026, 11, 28));
    auto cuatro = std::vector<std::string>{"7", "1", "TP-1234", "Cardiología"};
    assert(!profesional_completo(cuatro, 2026, 11, 28));
    auto menor = ok;
    menor[4] = "2012-01-01";
    assert(!profesional_completo(menor, 2026, 11, 28));

    assert(alerta_cumple("mayor", 121, 120));
    assert(!alerta_cumple("mayor", 120, 120));
    assert(alerta_cumple("menor", 85, 90));
    assert(!alerta_cumple("igual", 1, 1));

    assert(partir_linea("a||c").size() == 3);

    assert(intervalo_valido("1") == 1);
    assert(intervalo_valido("3600") == 3600);
    assert(intervalo_valido(nullptr) == 60);
    assert(intervalo_valido("") == 60);
    assert(intervalo_valido("0") == 60);
    assert(intervalo_valido("-5") == 60);
    assert(intervalo_valido("3601") == 60);
    assert(intervalo_valido("12abc") == 60);
    assert(intervalo_valido("99999999999999999999") == 60);

    std::cout << "test_logica: OK" << std::endl;
    return 0;
}
