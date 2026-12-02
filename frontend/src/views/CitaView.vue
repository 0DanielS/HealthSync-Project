<script setup>
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, RouterLink } from "vue-router";
import { api } from "@/api";
import { sesion } from "@/sesion";
import { CLASES_ESTADO_CITA, ETIQUETAS_ESTADO_CITA, ETIQUETAS_METRICA, fechaLocal } from "@/formato";

const route = useRoute();
const cita = ref(null);
const cargando = ref(true);
const error = ref("");
const mensaje = ref("");

// Evita doble envío: mientras hay una acción en curso se ignoran las demás.
const procesando = ref(false);

const esProfesional = computed(() => sesion.usuario?.rol === "profesional");
const esPaciente = computed(() => sesion.usuario?.rol === "paciente");
const confirmada = computed(() => cita.value?.estado === "confirmada");
// Solo UX: el backend decide si la cancelación procede.
const cancelable = computed(() => esPaciente.value && confirmada.value && new Date(cita.value.inicio) > new Date());

const confirmandoCancelar = ref(false);

// Notas
const diagnostico = ref("");
const notas = ref("");

// Métricas (profesional)
const dias = ref(7);
const metricas = ref([]);
const resumen = ref({});
const errorMetricas = ref("");
const cargandoMetricas = ref(false);

const tipos = Object.keys(ETIQUETAS_METRICA);

async function cargarCita() {
  cita.value = (await api(`/consultas/citas/${route.params.id}`)).cita;
  diagnostico.value = cita.value.diagnostico || "";
  notas.value = cita.value.notas || "";
}

async function cargarMetricas() {
  metricas.value = [];
  resumen.value = {};
  errorMetricas.value = "";
  if (!esProfesional.value || !cita.value || !cita.value.consentimiento_metricas || cita.value.estado === "cancelada") return;
  const d = Number(dias.value);
  if (!Number.isInteger(d) || d < 1 || d > 30) {
    errorMetricas.value = "Los días deben estar entre 1 y 30.";
    return;
  }
  cargandoMetricas.value = true;
  try {
    const datos = await api(`/consultas/citas/${cita.value.id}/metricas?dias=${d}`);
    metricas.value = datos.metricas;
    resumen.value = datos.resumen;
  } catch (e) {
    errorMetricas.value =
      e.estado === 403 ? "No puedes ver las métricas: el paciente no dio su consentimiento o lo revocó." : e.message;
  } finally {
    cargandoMetricas.value = false;
  }
}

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
    try {
      await cargarCita();
      await cargarMetricas();
    } catch (e) {
      error.value = e.message;
    }
    procesando.value = false;
  }
}

async function cambiarConsentimiento() {
  const nuevo = !cita.value.consentimiento_metricas;
  await ejecutar(
    () => api(`/consultas/citas/${cita.value.id}/consentimiento`, { metodo: "PUT", cuerpo: { consentimiento_metricas: nuevo } }),
    nuevo ? "Compartes tus métricas con el profesional." : "Dejaste de compartir tus métricas.",
  );
}

async function cancelar() {
  confirmandoCancelar.value = false;
  await ejecutar(() => api(`/consultas/citas/${cita.value.id}/cancelar`, { metodo: "POST" }), "Cita cancelada y créditos reembolsados.");
}

// El backend sobrescribe ambos campos: siempre se envían los dos valores actuales.
async function guardarNotas(completar) {
  await ejecutar(
    () =>
      api(`/consultas/citas/${cita.value.id}/notas`, {
        metodo: "PUT",
        cuerpo: { diagnostico: diagnostico.value, notas: notas.value, completar },
      }),
    completar ? "Cita completada." : "Notas guardadas.",
  );
}

onMounted(async () => {
  try {
    await cargarCita();
    await cargarMetricas();
  } catch (e) {
    error.value = e.estado === 404 ? "Cita no encontrada." : e.message;
  } finally {
    cargando.value = false;
  }
});

watch(dias, cargarMetricas);
</script>

<template>
  <div class="col-lg-9">
    <RouterLink to="/consultas">&larr; Volver a consultas</RouterLink>
    <h1 class="h3 my-3">Detalle de la cita</h1>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <p v-if="cargando" class="text-secondary">Cargando...</p>

    <template v-else-if="cita">
      <dl class="row">
        <dt class="col-sm-3">{{ esProfesional ? "Paciente" : "Profesional" }}</dt>
        <dd class="col-sm-9">{{ cita.contraparte.nombre }}</dd>
        <dt class="col-sm-3">Inicio</dt>
        <dd class="col-sm-9">{{ fechaLocal(cita.inicio) }}</dd>
        <dt class="col-sm-3">Fin</dt>
        <dd class="col-sm-9">{{ fechaLocal(cita.fin) }}</dd>
        <dt class="col-sm-3">Estado</dt>
        <dd class="col-sm-9"><span class="badge" :class="CLASES_ESTADO_CITA[cita.estado]">{{ ETIQUETAS_ESTADO_CITA[cita.estado] || cita.estado }}</span></dd>
        <dt class="col-sm-3">Costo</dt>
        <dd class="col-sm-9">{{ cita.costo }} créditos</dd>
        <dt class="col-sm-3">Métricas compartidas</dt>
        <dd class="col-sm-9">{{ cita.consentimiento_metricas ? "Sí" : "No" }}</dd>
        <template v-if="cita.diagnostico">
          <dt class="col-sm-3">Diagnóstico</dt>
          <dd class="col-sm-9">{{ cita.diagnostico }}</dd>
        </template>
        <template v-if="cita.notas">
          <dt class="col-sm-3">Notas</dt>
          <dd class="col-sm-9" style="white-space: pre-wrap">{{ cita.notas }}</dd>
        </template>
      </dl>

      <!-- Paciente -->
      <section v-if="esPaciente && cita.estado !== 'cancelada'" class="mb-4" aria-labelledby="titulo-acciones">
        <h2 id="titulo-acciones" class="h5">Mis opciones</h2>
        <div class="d-flex flex-wrap gap-2 mb-2">
          <button class="btn btn-outline-secondary btn-sm" :disabled="procesando" @click="cambiarConsentimiento">
            {{ cita.consentimiento_metricas ? "Dejar de compartir mis métricas" : "Compartir mis métricas" }}
          </button>
          <button v-if="cancelable && !confirmandoCancelar" class="btn btn-outline-danger btn-sm" :disabled="procesando" @click="confirmandoCancelar = true">
            Cancelar cita
          </button>
        </div>
        <div v-if="confirmandoCancelar" class="alert alert-warning" role="alert">
          <p class="mb-2">Se cancelará la cita y se reembolsarán {{ cita.costo }} créditos.</p>
          <button class="btn btn-danger btn-sm me-2" :disabled="procesando" @click="cancelar">Sí, cancelar</button>
          <button class="btn btn-outline-secondary btn-sm" @click="confirmandoCancelar = false">Volver</button>
        </div>
      </section>

      <!-- Profesional: métricas -->
      <section v-if="esProfesional && cita.estado !== 'cancelada'" class="mb-4" aria-labelledby="titulo-metricas">
        <h2 id="titulo-metricas" class="h5">Métricas del paciente</h2>
        <p v-if="!cita.consentimiento_metricas" class="text-secondary">El paciente no ha compartido sus métricas en esta cita.</p>
        <template v-else>
          <div class="row g-2 align-items-end mb-2">
            <div class="col-auto">
              <label class="form-label" for="metricas-dias">Últimos días (1 a 30)</label>
              <input id="metricas-dias" v-model.number="dias" type="number" min="1" max="30" class="form-control" />
            </div>
          </div>
          <div v-if="errorMetricas" class="alert alert-warning py-2" role="alert">{{ errorMetricas }}</div>
          <p v-else-if="cargandoMetricas" class="text-secondary">Cargando métricas...</p>
          <template v-else>
            <div class="row g-2 mb-3">
              <div v-for="tipo in tipos" :key="tipo" class="col-6 col-md-3">
                <div class="card h-100">
                  <div class="card-body py-2">
                    <div class="text-secondary small">{{ ETIQUETAS_METRICA[tipo] }}</div>
                    <template v-if="resumen[tipo]">
                      <div class="fs-5">{{ resumen[tipo].valor }} <span class="fs-6 text-secondary">{{ resumen[tipo].unidad }}</span></div>
                      <div class="text-secondary small">{{ fechaLocal(resumen[tipo].medido_en) }}</div>
                    </template>
                    <div v-else class="text-secondary">Sin lecturas</div>
                  </div>
                </div>
              </div>
            </div>
            <p v-if="!metricas.length" class="text-secondary">No hay lecturas en este periodo.</p>
            <div v-else class="table-responsive" style="max-height: 320px">
              <table class="table table-sm align-middle">
                <thead>
                  <tr>
                    <th>Medido</th>
                    <th>Métrica</th>
                    <th>Valor</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="m in metricas" :key="m.id">
                    <td>{{ fechaLocal(m.medido_en) }}</td>
                    <td>{{ ETIQUETAS_METRICA[m.tipo] || m.tipo }}</td>
                    <td>{{ m.valor }} {{ m.unidad }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </template>
      </section>

      <!-- Profesional: notas -->
      <section v-if="esProfesional && confirmada" aria-labelledby="titulo-notas">
        <h2 id="titulo-notas" class="h5">Diagnóstico y notas</h2>
        <form @submit.prevent="guardarNotas(false)">
          <div class="mb-2">
            <label class="form-label" for="diagnostico">Diagnóstico</label>
            <input id="diagnostico" v-model="diagnostico" class="form-control" maxlength="255" />
          </div>
          <div class="mb-2">
            <label class="form-label" for="notas">Notas</label>
            <textarea id="notas" v-model="notas" class="form-control" rows="5" maxlength="5000"></textarea>
          </div>
          <button class="btn btn-dark me-2" :disabled="procesando">Guardar</button>
          <button type="button" class="btn btn-success" :disabled="procesando" @click="guardarNotas(true)">Guardar y completar</button>
        </form>
      </section>
    </template>
  </div>
</template>
