import "bootstrap/dist/css/bootstrap.min.css";
import "./estilos.css";
import { createApp } from "vue";
import App from "./App.vue";
import router from "./router";

import { sesion } from "./sesion";

// Se carga la sesión antes de registrar el router y montar, para que la barra
// y los guardias vean el estado real tras recargar en cualquier ruta.
await sesion.cargar();

createApp(App).use(router).mount("#app");
