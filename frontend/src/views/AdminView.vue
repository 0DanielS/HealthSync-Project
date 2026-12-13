<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { api, apiBlob } from "@/api";
import { fechaLocal } from "@/formato";

const solicitudes = ref([]);
const cargando = ref(true);
const error = ref("");
const mensaje = ref("");

// Foto visible: una sola a la vez; la URL anterior se revoca al cambiar.
const fotoUrl = ref("");
const fotoDe = ref(null);

// Rechazo en línea: id de la solicitud y motivo escrito.
const rechazando = ref(null);
const motivo = ref("");

function soltarFoto() {
  if (fotoUrl.value) URL.revokeObjectURL(fotoUrl.value);
  fotoUrl.value = "";
  fotoDe.value = null;
}

async function cargar() {
  try {
    solicitudes.value = (await api("/admin/solicitudes")).solicitudes;
  } catch (e) {
    error.value = e.message;
  } finally {
    cargando.value = false;
  }
}

async function verFoto(solicitud) {
  error.value = "";
  try {
    const blob = await apiBlob(`/admin/solicitudes/${solicitud.id}/foto`);
    soltarFoto();
    fotoUrl.value = URL.createObjectURL(blob);
    fotoDe.value = solicitud.id;
  } catch (e) {
    error.value = e.message;
  }
}

// Evita doble envío: mientras hay una acción en curso se ignoran las demás.
const procesando = ref(false);

async function accion(solicitud, tipo, cuerpo) {
  if (procesando.value) return;
  procesando.value = true;
  mensaje.value = "";
  error.value = "";
  try {
    await api(`/admin/solicitudes/${solicitud.id}/${tipo}`, { metodo: "POST", cuerpo });
    mensaje.value = tipo === "aprobar" ? `Solicitud de ${solicitud.nombre} aprobada.` : `Solicitud de ${solicitud.nombre} rechazada.`;
    if (fotoDe.value === solicitud.id) soltarFoto();
    rechazando.value = null;
    motivo.value = "";
  } catch (e) {
    error.value = e.message;
  } finally {
    await cargar();
    procesando.value = false;
  }
}

function abrirRechazo(solicitud) {
  rechazando.value = solicitud.id;
  motivo.value = "";
}

async function confirmarRechazo(solicitud) {
  if (procesando.value) return;
  const texto = motivo.value.trim();
  if (!texto) {
    error.value = "El motivo del rechazo es obligatorio.";
    return;
  }
  await accion(solicitud, "rechazar", { motivo: texto });
}

onMounted(cargar);
onBeforeUnmount(soltarFoto);
</script>

<template>
  <div>
    <h1 class="h3 mb-3">Solicitudes de profesionales</h1>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <p v-if="cargando" class="text-secondary">Cargando...</p>
    <p v-else-if="!solicitudes.length" class="text-secondary">No hay solicitudes pendientes.</p>
    <div v-else class="table-responsive">
      <table class="table align-middle">
        <thead>
          <tr>
            <th>Nombre</th>
            <th>Correo</th>
            <th>Nacimiento</th>
            <th>Tarjeta</th>
            <th>Especialidad</th>
            <th>Creada</th>
            <th>Acciones</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="s in solicitudes" :key="s.id">
            <tr>
              <td>{{ s.nombre }}</td>
              <td>
                {{ s.email }}
                <span v-if="!s.correo_verificado" class="badge text-bg-warning">Sin confirmar</span>
              </td>
              <td>{{ s.fecha_nacimiento }}</td>
              <td>{{ s.numero_tarjeta }}</td>
              <td>{{ s.especialidad }}</td>
              <td>{{ fechaLocal(s.creado_en) }}</td>
              <td class="text-nowrap">
                <button v-if="s.tiene_foto" class="btn btn-outline-secondary btn-sm me-1" :disabled="procesando" @click="verFoto(s)">Ver foto</button>
                <button class="btn btn-success btn-sm me-1" :disabled="procesando || !s.correo_verificado" @click="accion(s, 'aprobar')">Aprobar</button>
                <button class="btn btn-outline-danger btn-sm" :disabled="procesando" @click="abrirRechazo(s)">Rechazar</button>
              </td>
            </tr>
            <tr v-if="rechazando === s.id">
              <td colspan="7">
                <form class="d-flex gap-2" @submit.prevent="confirmarRechazo(s)">
                  <input
                    v-model="motivo"
                    class="form-control"
                    maxlength="255"
                    placeholder="Motivo del rechazo (obligatorio)"
                    :aria-label="`Motivo del rechazo para ${s.nombre}`"
                  />
                  <button class="btn btn-danger" :disabled="procesando">Confirmar</button>
                  <button type="button" class="btn btn-outline-secondary" @click="rechazando = null">Cancelar</button>
                </form>
              </td>
            </tr>
            <tr v-if="fotoDe === s.id && fotoUrl">
              <td colspan="7">
                <img :src="fotoUrl" :alt="`Tarjeta profesional de ${s.nombre}`" class="img-fluid border alto-maximo" />
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>
