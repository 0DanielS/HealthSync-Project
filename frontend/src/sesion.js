// Estado de la sesión en el navegador. La cookie es HttpOnly, así que el
// servidor es la única fuente de verdad: se consulta con GET /auth/yo.
import { reactive } from "vue";
import { api } from "./api";

let pendiente = null;

export const sesion = reactive({
  usuario: null,

  // Se memoiza la promesa en curso para que llamadas solapadas compartan una sola petición.
  cargar() {
    if (!pendiente) {
      pendiente = api("/auth/yo")
        .then((datos) => {
          this.usuario = datos.usuario;
        })
        .catch(() => {
          // 401 u otro fallo: sin sesión válida.
          this.usuario = null;
        })
        .finally(() => {
          pendiente = null;
        });
    }
    return pendiente;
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
