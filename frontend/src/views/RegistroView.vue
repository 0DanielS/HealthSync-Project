<script setup>
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/api";

const MAX_FOTO = 2 * 1024 * 1024;
const TIPOS_FOTO = ["image/png", "image/jpeg"];

const route = useRoute();
const roles = ref({});
const vacio = () => ({
  nombre: "",
  email: "",
  password: "",
  fecha_nacimiento: "",
  rol: "",
  codigo_referido: "",
  numero_tarjeta: "",
  especialidad: "",
});
const formulario = ref(vacio());
const foto = ref(null);
const entradaFoto = ref(null);
const mensaje = ref("");
const error = ref("");
const enviando = ref(false);

// Solo se muestran en el formulario los roles de registro público.
const rolesPublicos = computed(() =>
  Object.entries(roles.value)
    .filter(([, datos]) => datos.registro_publico)
    .map(([clave, datos]) => ({ clave, etiqueta: datos.etiqueta })),
);

const esProfesional = computed(() => formulario.value.rol === "profesional");

// El input de archivo se destruye al cambiar de rol; se descarta también el archivo retenido.
watch(esProfesional, () => {
  foto.value = null;
});

onMounted(async () => {
  // El código de referido llega por enlace (?ref=...) y queda editable.
  const ref_ = route.query.ref;
  if (typeof ref_ === "string") formulario.value.codigo_referido = ref_;
  try {
    roles.value = (await api("/config")).roles;
    if (rolesPublicos.value.length) formulario.value.rol = rolesPublicos.value[0].clave;
  } catch (e) {
    error.value = e.message;
  }
});

function elegirFoto(evento) {
  foto.value = evento.target.files?.[0] ?? null;
}

// Validaciones solo de UX; el backend es la autoridad.
function validar() {
  const f = formulario.value;
  if (f.password.length < 12) return "La contraseña debe tener al menos 12 caracteres.";
  if (!/\p{L}/u.test(f.password) || !/\d/.test(f.password)) return "La contraseña debe combinar letras y números.";
  if (!f.fecha_nacimiento) return "La fecha de nacimiento es obligatoria.";
  if (esProfesional.value && foto.value) {
    if (!TIPOS_FOTO.includes(foto.value.type)) return "La foto debe ser PNG o JPEG.";
    if (foto.value.size > MAX_FOTO) return "La foto no debe superar 2 MB.";
  }
  return "";
}

async function registrar() {
  mensaje.value = "";
  error.value = validar();
  if (error.value) return;

  const f = formulario.value;
  const datos = new FormData();
  for (const campo of ["nombre", "email", "password", "rol", "fecha_nacimiento"]) datos.append(campo, f[campo]);
  if (f.codigo_referido) datos.append("codigo_referido", f.codigo_referido);
  if (esProfesional.value) {
    datos.append("numero_tarjeta", f.numero_tarjeta);
    datos.append("especialidad", f.especialidad);
    if (foto.value) datos.append("foto_tarjeta", foto.value);
  }

  enviando.value = true;
  try {
    mensaje.value = (await api("/auth/registro", { metodo: "POST", formData: datos })).mensaje;
    const rol = f.rol;
    formulario.value = { ...vacio(), rol };
    foto.value = null;
    if (entradaFoto.value) entradaFoto.value.value = "";
  } catch (e) {
    error.value = e.message;
  } finally {
    enviando.value = false;
  }
}
</script>

<template>
  <div class="col-md-6">
    <h1 class="h3 mb-3">Registro</h1>
    <form @submit.prevent="registrar">
      <div class="mb-3">
        <label class="form-label" for="nombre">Nombre</label>
        <input id="nombre" v-model="formulario.nombre" class="form-control" />
      </div>
      <div class="mb-3">
        <label class="form-label" for="email">Correo</label>
        <input id="email" v-model="formulario.email" type="email" class="form-control" autocomplete="email" />
      </div>
      <div class="mb-3">
        <label class="form-label" for="password">Contraseña</label>
        <input id="password" v-model="formulario.password" type="password" class="form-control" autocomplete="new-password" />
        <div class="form-text">Mínimo 12 caracteres, con letras y números.</div>
      </div>
      <div class="mb-3">
        <label class="form-label" for="fecha_nacimiento">Fecha de nacimiento</label>
        <input id="fecha_nacimiento" v-model="formulario.fecha_nacimiento" type="date" class="form-control" />
      </div>
      <div class="mb-3">
        <label class="form-label" for="rol">Tipo de cuenta</label>
        <select id="rol" v-model="formulario.rol" class="form-select">
          <option v-for="rol in rolesPublicos" :key="rol.clave" :value="rol.clave">{{ rol.etiqueta }}</option>
        </select>
      </div>
      <div class="mb-3">
        <label class="form-label" for="codigo_referido">Código de referido (opcional)</label>
        <input id="codigo_referido" v-model="formulario.codigo_referido" class="form-control" autocomplete="off" />
      </div>
      <template v-if="esProfesional">
        <div class="mb-3">
          <label class="form-label" for="numero_tarjeta">Número de tarjeta profesional</label>
          <input id="numero_tarjeta" v-model="formulario.numero_tarjeta" class="form-control" maxlength="20" autocomplete="off" />
        </div>
        <div class="mb-3">
          <label class="form-label" for="especialidad">Especialidad</label>
          <input id="especialidad" v-model="formulario.especialidad" class="form-control" maxlength="80" />
        </div>
        <div class="mb-3">
          <label class="form-label" for="foto_tarjeta">Foto de la tarjeta (PNG o JPEG, máx. 2 MB)</label>
          <input
            id="foto_tarjeta"
            ref="entradaFoto"
            type="file"
            accept="image/png,image/jpeg"
            class="form-control"
            @change="elegirFoto"
          />
        </div>
      </template>
      <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
      <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
      <button class="btn btn-dark" :disabled="enviando">Registrarse</button>
    </form>
  </div>
</template>
