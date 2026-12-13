<script setup>
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/api";

const route = useRoute();
const mensaje = ref("");
const error = ref("");
const verificando = ref(true);

onMounted(async () => {
  // El token llega en el fragmento (#token=...), que el navegador no envía al servidor.
  const token = new URLSearchParams(route.hash.replace(/^#/, "")).get("token");
  if (!token) {
    error.value = "El enlace de confirmación está incompleto.";
    verificando.value = false;
    return;
  }
  try {
    mensaje.value = (await api("/auth/verificar", { metodo: "POST", cuerpo: { token } })).mensaje;
  } catch (e) {
    error.value = e.message;
  } finally {
    verificando.value = false;
  }
});
</script>

<template>
  <div class="col-md-6">
    <h1 class="h3 mb-3">Confirmación de correo</h1>
    <p v-if="verificando" class="text-secondary">Confirmando...</p>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <RouterLink v-if="mensaje" class="btn btn-dark" :to="{ name: 'ingresar' }">Ingresar</RouterLink>
    <RouterLink v-if="error" class="btn btn-outline-dark" :to="{ name: 'registro' }">Volver al registro</RouterLink>
  </div>
</template>
