<script setup>
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import { api } from "@/api";
import { sesion } from "@/sesion";
import { CLASES_ESTADO_CITA, ETIQUETAS_ESTADO_CITA, fechaLocal } from "@/formato";

const esProfesional = computed(() => sesion.usuario?.rol === "profesional");

const cargando = ref(true);
const error = ref("");
const mensaje = ref("");
const citas = ref([]);

// Evita doble envío: mientras hay una acción en curso se ignoran las demás.
const procesando = ref(false);

// --- Paciente
const profesionales = ref([]);
const consentimiento = ref(false);
// Franja elegida, pendiente de confirmar en línea (sin window.confirm).
const reservando = ref(null);

// --- Profesional
const franjas = ref([]);
const tarifa = ref(20);
const inicio = ref("");

async function cargarCitas() {
  citas.value = (await api("/consultas/citas")).citas;
}

async function cargarProfesionales() {
  profesionales.value = (await api("/consultas/profesionales")).profesionales;
}

async function cargarFranjas() {
  franjas.value = (await api("/consultas/franjas")).franjas;
}

async function refrescar() {
  try {
    if (esProfesional.value) await Promise.all([cargarCitas(), cargarFranjas()]);
    else await Promise.all([cargarCitas(), cargarProfesionales()]);
  } catch (e) {
    error.value = e.message;
  }
}

// Acción mutadora con la guarda `procesando`; refresca al terminar.
async function ejecutar(accion, textoExito) {
  if (procesando.value) return;
  procesando.value = true;
  error.value = "";
  mensaje.value = "";
  try {
    await accion();
    mensaje.value = textoExito;
  } catch (e) {
    error.value = e.message;
  } finally {
    await refrescar();
    procesando.value = false;
  }
}

function pedirReserva(profesional, franja) {
  reservando.value = { profesional, franja };
}

async function confirmarReserva() {
  if (!reservando.value) return;
  const { franja } = reservando.value;
  const compartir = consentimiento.value;
  reservando.value = null;
  await ejecutar(
    () => api("/consultas/citas", { metodo: "POST", cuerpo: { franja_id: franja.id, consentimiento_metricas: compartir } }),
    "Cita reservada.",
  );
}

async function guardarTarifa() {
  const valor = Number(tarifa.value);
  if (!Number.isInteger(valor) || valor < 1 || valor > 500) {
    error.value = "La tarifa debe ser un entero entre 1 y 500.";
    return;
  }
  await ejecutar(() => api("/consultas/tarifa", { metodo: "PUT", cuerpo: { tarifa: valor } }), "Tarifa actualizada.");
}

async function crearFranja() {
  error.value = "";
  if (!inicio.value) {
    error.value = "Elige fecha y hora.";
    return;
  }
  const fecha = new Date(inicio.value);
  // Solo UX: el backend vuelve a validar minuto 0/30 y futuro.
  if (Number.isNaN(fecha.getTime()) || (fecha.getUTCMinutes() !== 0 && fecha.getUTCMinutes() !== 30) || fecha.getUTCSeconds() !== 0) {
    error.value = "La hora debe terminar en :00 o :30.";
    return;
  }
  await ejecutar(async () => {
    await api("/consultas/franjas", { metodo: "POST", cuerpo: { inicio: fecha.toISOString() } });
    inicio.value = "";
  }, "Franja creada.");
}

async function borrarFranja(franja) {
  await ejecutar(() => api(`/consultas/franjas/${franja.id}`, { metodo: "DELETE" }), "Franja eliminada.");
}

onMounted(async () => {
  await refrescar();
  cargando.value = false;
});
</script>

<template>
  <div>
    <h1 class="h3 mb-3">Consultas</h1>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <p v-if="cargando" class="text-secondary">Cargando...</p>

    <template v-else>
      <!-- Profesional -->
      <template v-if="esProfesional">
        <section class="card mb-4" aria-labelledby="titulo-tarifa">
          <div class="card-body">
            <h2 id="titulo-tarifa" class="h5">Mi tarifa</h2>
            <form class="row g-2 align-items-end" @submit.prevent="guardarTarifa">
              <div class="col-sm-5">
                <label class="form-label" for="tarifa">Créditos por consulta (1 a 500)</label>
                <input id="tarifa" v-model="tarifa" type="number" min="1" max="500" step="1" class="form-control" required />
              </div>
              <div class="col-auto">
                <button class="btn btn-dark" :disabled="procesando">Guardar tarifa</button>
              </div>
            </form>
          </div>
        </section>

        <section class="card mb-4" aria-labelledby="titulo-franjas">
          <div class="card-body">
            <h2 id="titulo-franjas" class="h5">Mis franjas</h2>
            <form class="row g-2 align-items-end mb-3" @submit.prevent="crearFranja">
              <div class="col-sm-5">
                <label class="form-label" for="franja-inicio">Nueva franja (30 min, hora local)</label>
                <input id="franja-inicio" v-model="inicio" type="datetime-local" step="1800" class="form-control" required />
              </div>
              <div class="col-auto">
                <button class="btn btn-primary" :disabled="procesando">Crear franja</button>
              </div>
            </form>
            <p v-if="!franjas.length" class="text-secondary mb-0">Aún no tienes franjas.</p>
            <ul v-else class="list-group">
              <li v-for="f in franjas" :key="f.id" class="list-group-item d-flex justify-content-between align-items-center flex-wrap gap-2">
                <span>
                  {{ fechaLocal(f.inicio) }}
                  <span class="badge ms-2" :class="f.estado === 'libre' ? 'text-bg-success' : 'text-bg-secondary'">{{ f.estado }}</span>
                </span>
                <button
                  v-if="f.estado === 'libre'"
                  class="btn btn-outline-danger btn-sm"
                  :disabled="procesando"
                  :aria-label="`Borrar franja ${fechaLocal(f.inicio)}`"
                  @click="borrarFranja(f)"
                >
                  Borrar
                </button>
              </li>
            </ul>
          </div>
        </section>
      </template>

      <!-- Paciente -->
      <section v-else class="mb-4" aria-labelledby="titulo-profesionales">
        <h2 id="titulo-profesionales" class="h5">Profesionales disponibles</h2>
        <div class="form-check mb-3">
          <input id="consentimiento" v-model="consentimiento" type="checkbox" class="form-check-input" />
          <label class="form-check-label" for="consentimiento">
            El profesional podrá ver tus métricas de wearables durante esta cita.
          </label>
        </div>
        <div v-if="reservando" class="alert alert-warning" role="alert">
          <p class="mb-2">
            Reservar con {{ reservando.profesional.nombre }} el {{ fechaLocal(reservando.franja.inicio) }} por
            {{ reservando.profesional.tarifa }} créditos.
            {{ consentimiento ? "Compartirás tus métricas." : "No compartirás tus métricas." }}
          </p>
          <button class="btn btn-primary btn-sm me-2" :disabled="procesando" @click="confirmarReserva">Confirmar reserva</button>
          <button class="btn btn-outline-secondary btn-sm" @click="reservando = null">Cancelar</button>
        </div>
        <p v-if="!profesionales.length" class="text-secondary">No hay profesionales disponibles.</p>
        <div v-for="p in profesionales" :key="p.id" class="card mb-3">
          <div class="card-body">
            <h3 class="h6 mb-1">{{ p.nombre }}</h3>
            <p class="text-secondary small mb-2">{{ p.especialidad }} · {{ p.tarifa }} créditos</p>
            <p v-if="!p.franjas.length" class="text-secondary small mb-0">Sin franjas libres.</p>
            <div v-else class="d-flex flex-wrap gap-2">
              <button
                v-for="f in p.franjas"
                :key="f.id"
                class="btn btn-outline-primary btn-sm"
                :disabled="procesando"
                @click="pedirReserva(p, f)"
              >
                {{ fechaLocal(f.inicio) }}
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- Historial -->
      <section aria-labelledby="titulo-historial">
        <h2 id="titulo-historial" class="h5">Historial de citas</h2>
        <p v-if="!citas.length" class="text-secondary">Aún no tienes citas.</p>
        <div v-else class="table-responsive">
          <table class="table align-middle">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>{{ esProfesional ? "Paciente" : "Profesional" }}</th>
                <th>Estado</th>
                <th>Costo</th>
                <th><span class="visually-hidden">Detalle</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in citas" :key="c.id">
                <td>{{ fechaLocal(c.inicio) }}</td>
                <td>{{ c.contraparte.nombre }}</td>
                <td><span class="badge" :class="CLASES_ESTADO_CITA[c.estado]">{{ ETIQUETAS_ESTADO_CITA[c.estado] || c.estado }}</span></td>
                <td>{{ c.costo }}</td>
                <td><RouterLink :to="`/citas/${c.id}`">Ver</RouterLink></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
