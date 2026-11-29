// Estado de la sesión en el navegador. La cookie es HttpOnly, así que el
// servidor es la única fuente de verdad: se consulta con GET /auth/yo.
import { reactive } from "vue";
import { api } from "./api";

export const sesion = reactive({
  usuario: null,

  async cargar() {
    try {
      this.usuario = (await api("/auth/yo")).usuario;
    } catch {
      // 401 u otro fallo: sin sesión válida.
      this.usuario = null;
    }
  },

  iniciar(usuario) {
    this.usuario = usuario;
  },

  async salir() {
    await api("/auth/salir", { metodo: "POST" }).catch(() => {});
    this.usuario = null;
  },

  activa() {
    return this.usuario !== null;
  },
});
