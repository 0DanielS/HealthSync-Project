<script setup>
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api } from "@/api";
import { ETIQUETAS_METRICA, ETIQUETAS_OPERADOR, fechaLocal } from "@/formato";

const tipos = Object.keys(ETIQUETAS_METRICA);

const alertas = ref([]);
const disparos = ref([]);
const profesionales = ref([]);
const cargando = ref(true);
const error = ref("");
const mensaje = ref("");

const tipo = ref("heart-rate");
const operador = ref("mayor");
const umbral = ref(100);
const notificar = ref(false);
const profesionalId = ref("");

const sinProfesionales = computed(() => profesionales.value.length === 0);

// Evita doble envío: mientras hay una acción en curso se ignoran las demás.
const procesando = ref(false);

async function cargarAlertas() {
  alertas.value = (await api("/alertas")).alertas;
}

async function cargarProfesionales() {
  profesionales.value = (await api("/alertas/profesionales-vinculados")).profesionales;
}

// El refresco periódico omite el tick si la petición anterior sigue en vuelo.
let disparosEnVuelo = false;
let temporizador = null;
let montado = true;

function detenerRefresco() {
  if (temporizador) clearInterval(temporizador);
  temporizador = null;
}

async function cargarDisparos() {
  if (disparosEnVuelo || !montado) return;
  disparosEnVuelo = true;
  try {
    disparos.value = (await api("/alertas/disparos")).disparos;
  } catch (e) {
    // Sin sesión no tiene sentido seguir consultando cada 10 s.
    if (e.estado === 401) detenerRefresco();
    error.value = e.message;
  } finally {
    disparosEnVuelo = false;
  }
}

async function crear() {
  if (procesando.value) return;
  error.value = "";
  mensaje.value = "";
  const valor = Number(umbral.value);
  if (umbral.value === "" || umbral.value === null || !Number.isFinite(valor) || valor < 0 || valor > 100000) {
    error.value = "El umbral debe estar entre 0 y 100000.";
    return;
  }
  if (notificar.value && !profesionalId.value) {
    error.value = "Selecciona el profesional a avisar.";
    return;
  }
  procesando.value = true;
  try {
    const cuerpo = {
      tipo: tipo.value,
      operador: operador.value,
      umbral: valor,
      notificar_profesional: notificar.value,
    };
    if (notificar.value) cuerpo.profesional_id = Number(profesionalId.value);
    await api("/alertas", { metodo: "POST", cuerpo });
    mensaje.value = "Alerta creada.";
    notificar.value = false;
    profesionalId.value = "";
  } catch (e) {
    error.value = e.message;
  } finally {
    try {
      await cargarAlertas();
    } catch (e) {
      error.value = e.message;
    }
    procesando.value = false;
  }
}

async function cambiarActiva(alerta) {
  if (procesando.value) return;
  procesando.value = true;
  error.value = "";
  mensaje.value = "";
  try {
    await api(`/alertas/${alerta.id}`, { metodo: "PUT", cuerpo: { activa: !alerta.activa } });
  } catch (e) {
    error.value = e.message;
  } finally {
    try {
      await cargarAlertas();
    } catch (e) {
      error.value = e.message;
    }
    procesando.value = false;
  }
}

async function borrar(alerta) {
  if (procesando.value) return;
  procesando.value = true;
  error.value = "";
  mensaje.value = "";
  try {
    await api(`/alertas/${alerta.id}`, { metodo: "DELETE" });
    mensaje.value = "Alerta eliminada.";
  } catch (e) {
    error.value = e.message;
  } finally {
    try {
      await cargarAlertas();
    } catch (e) {
      error.value = e.message;
    }
    procesando.value = false;
  }
}

onMounted(async () => {
  // El intervalo se crea antes del await: si la vista se desmonta durante la
  // carga inicial, onUnmounted ya puede limpiarlo.
  temporizador = setInterval(cargarDisparos, 10000);
  try {
    await Promise.all([cargarAlertas(), cargarProfesionales(), cargarDisparos()]);
  } catch (e) {
    error.value = e.message;
  } finally {
    cargando.value = false;
  }
});

onUnmounted(() => {
  montado = false;
  detenerRefresco();
});
</script>

<template>
  <div>
    <h1 class="h3 mb-3">Alertas</h1>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <p v-if="cargando" class="text-secondary">Cargando...</p>

    <template v-else>
      <section class="card mb-4" aria-labelledby="titulo-nueva">
        <div class="card-body">
          <h2 id="titulo-nueva" class="h5">Nueva alerta</h2>
          <form class="row g-2 align-items-end" @submit.prevent="crear">
            <div class="col-md-4">
              <label class="form-label" for="alerta-tipo">Métrica</label>
              <select id="alerta-tipo" v-model="tipo" class="form-select">
                <option v-for="t in tipos" :key="t" :value="t">{{ ETIQUETAS_METRICA[t] }}</option>
              </select>
            </div>
            <div class="col-sm-6 col-md-3">
              <label class="form-label" for="alerta-operador">Condición</label>
              <select id="alerta-operador" v-model="operador" class="form-select">
                <option v-for="(etiqueta, valor) in ETIQUETAS_OPERADOR" :key="valor" :value="valor">{{ etiqueta }}</option>
              </select>
            </div>
            <div class="col-sm-6 col-md-3">
              <label class="form-label" for="alerta-umbral">Umbral</label>
              <input id="alerta-umbral" v-model="umbral" type="number" min="0" max="100000" step="any" class="form-control" required />
            </div>
            <div class="col-12">
              <div class="form-check">
                <input
                  id="alerta-notificar"
                  v-model="notificar"
                  type="checkbox"
                  class="form-check-input"
                  :disabled="sinProfesionales"
                  aria-describedby="ayuda-notificar"
                />
                <label class="form-check-label" for="alerta-notificar">Avisar a mi profesional</label>
              </div>
              <div v-if="sinProfesionales" id="ayuda-notificar" class="form-text">
                Necesitas un profesional vinculado para activar este aviso.
              </div>
            </div>
            <div v-if="notificar" class="col-md-4">
              <label class="form-label" for="alerta-profesional">Profesional</label>
              <select id="alerta-profesional" v-model="profesionalId" class="form-select" required>
                <option value="" disabled>Selecciona...</option>
                <option v-for="p in profesionales" :key="p.id" :value="p.id">{{ p.nombre }}</option>
              </select>
            </div>
            <div class="col-12">
              <button class="btn btn-primary" :disabled="procesando">Crear alerta</button>
            </div>
          </form>
        </div>
      </section>

      <section class="mb-4" aria-labelledby="titulo-alertas">
        <h2 id="titulo-alertas" class="h5">Mis alertas</h2>
        <p v-if="!alertas.length" class="text-secondary">Aún no tienes alertas.</p>
        <ul v-else class="list-group">
          <li v-for="a in alertas" :key="a.id" class="list-group-item d-flex justify-content-between align-items-center flex-wrap gap-2">
            <div>
              {{ ETIQUETAS_METRICA[a.tipo] || a.tipo }} {{ ETIQUETAS_OPERADOR[a.operador] || a.operador }} {{ a.umbral }}
              <span v-if="a.notificar_profesional" class="badge text-bg-info ms-2">Avisa al profesional</span>
              <span class="badge ms-2" :class="a.activa ? 'text-bg-success' : 'text-bg-secondary'">{{ a.activa ? "Activa" : "Inactiva" }}</span>
            </div>
            <div class="text-nowrap">
              <button class="btn btn-outline-secondary btn-sm me-1" :disabled="procesando" @click="cambiarActiva(a)">
                {{ a.activa ? "Desactivar" : "Activar" }}
              </button>
              <button class="btn btn-outline-danger btn-sm" :disabled="procesando" @click="borrar(a)">Borrar</button>
            </div>
          </li>
        </ul>
      </section>

      <section aria-labelledby="titulo-disparos">
        <h2 id="titulo-disparos" class="h5">Disparos</h2>
        <p v-if="!disparos.length" class="text-secondary">Sin disparos todavía. Se actualiza cada 10 segundos.</p>
        <div v-else class="table-responsive">
          <table class="table table-sm align-middle">
            <thead>
              <tr>
                <th>Disparada</th>
                <th>Alerta</th>
                <th>Valor</th>
                <th>Medido</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="d in disparos" :key="d.id">
                <td>{{ fechaLocal(d.disparada_en) }}</td>
                <td>{{ ETIQUETAS_METRICA[d.tipo] || d.tipo }} {{ ETIQUETAS_OPERADOR[d.operador] || d.operador }} {{ d.umbral }}</td>
                <td>{{ d.valor }}</td>
                <td>{{ fechaLocal(d.medido_en) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
