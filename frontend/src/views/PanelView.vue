<script setup>
import { onMounted, ref } from "vue";
import { api } from "@/api";
import { sesion } from "@/sesion";

const cuenta = ref(null);
const nombre = ref("");
const mensaje = ref("");
const resultado = ref(null);
const error = ref("");

onMounted(async () => {
  try {
    cuenta.value = (await api(`/cuentas/${sesion.usuario.id}`)).cuenta;
    nombre.value = cuenta.value.nombre;
  } catch (e) {
    error.value = e.message;
  }
});

async function guardarPerfil() {
  mensaje.value = "";
  error.value = "";
  try {
    cuenta.value = (await api(`/cuentas/${sesion.usuario.id}`, { metodo: "PUT", cuerpo: { nombre: nombre.value } })).cuenta;
    sesion.iniciar({ ...sesion.usuario, nombre: cuenta.value.nombre });
    mensaje.value = "Perfil actualizado.";
  } catch (e) {
    error.value = e.message;
  }
}

async function probarApiExterna() {
  error.value = "";
  resultado.value = null;
  try {
    resultado.value = await api("/ejemplo/api-externa");
  } catch (e) {
    error.value = e.message;
  }
}
</script>

<template>
  <div class="col-lg-8">
    <h1 class="h3">Panel</h1>
    <p v-if="cuenta">Bienvenido, <span>{{ cuenta.nombre }}</span>. Rol: <strong>{{ cuenta.rol }}</strong>.</p>

    <h2 class="h5 mt-4">Accesos</h2>
    <div class="d-flex flex-wrap gap-2">
      <RouterLink v-if="sesion.usuario?.rol === 'paciente'" class="btn btn-outline-primary btn-sm" to="/wearables">Wearables</RouterLink>
      <RouterLink v-if="sesion.usuario?.rol === 'paciente'" class="btn btn-outline-primary btn-sm" to="/alertas">Alertas</RouterLink>
      <RouterLink v-if="sesion.usuario?.rol === 'paciente' || sesion.usuario?.rol === 'profesional'" class="btn btn-outline-primary btn-sm" to="/consultas">Consultas</RouterLink>
      <RouterLink v-if="sesion.usuario?.rol === 'admin'" class="btn btn-outline-primary btn-sm" to="/admin">Solicitudes</RouterLink>
      <RouterLink class="btn btn-outline-primary btn-sm" to="/creditos">Créditos</RouterLink>
    </div>

    <h2 class="h5 mt-4">Mi perfil</h2>
    <form class="d-flex gap-2 mb-3" @submit.prevent="guardarPerfil">
      <input v-model="nombre" class="form-control" />
      <button class="btn btn-dark">Guardar</button>
    </form>
    <div v-if="mensaje" class="alert alert-success py-2">{{ mensaje }}</div>

    <h2 class="h5 mt-4">API externa</h2>
    <button class="btn btn-outline-dark btn-sm" @click="probarApiExterna">Probar la API externa (simulada)</button>
    <div v-if="error" class="alert alert-danger py-2 mt-3">{{ error }}</div>
    <pre v-if="resultado" class="bg-light border rounded p-3 mt-3 small">{{ JSON.stringify(resultado, null, 2) }}</pre>
  </div>
</template>
