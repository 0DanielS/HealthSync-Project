<script setup>
import { onMounted, ref } from "vue";
import { api } from "@/api";
import { ETIQUETAS_METRICA, fechaLocal } from "@/formato";

const tipos = Object.keys(ETIQUETAS_METRICA);

const dispositivo = ref(null);
const resumen = ref({});
const metricas = ref([]);
const cargando = ref(true);
const error = ref("");
const mensaje = ref("");

const proveedor = ref("");
const identificador = ref("");
const filtroTipo = ref("heart-rate");
const filtroDias = ref(7);

// Evita doble envío: mientras hay una acción en curso se ignoran las demás.
const procesando = ref(false);

async function cargarDispositivo() {
  dispositivo.value = (await api("/wearables/dispositivo")).dispositivo;
}

async function cargarResumen() {
  resumen.value = (await api("/wearables/resumen")).resumen;
}

async function cargarMetricas() {
  const dias = Math.min(30, Math.max(1, Number(filtroDias.value) || 1));
  filtroDias.value = dias;
  const consulta = `tipo=${encodeURIComponent(filtroTipo.value)}&dias=${dias}`;
  metricas.value = (await api(`/wearables/metricas?${consulta}`)).metricas;
}

// Recarga todo lo que depende del dispositivo; cada bloque informa su propio error.
async function recargar() {
  try {
    await Promise.all([cargarDispositivo(), cargarResumen(), cargarMetricas()]);
  } catch (e) {
    error.value = e.message;
  }
}

function textoLecturas(n) {
  return n === 1 ? "1 lectura nueva" : `${n} lecturas nuevas`;
}

async function vincular() {
  if (procesando.value) return;
  procesando.value = true;
  mensaje.value = "";
  error.value = "";
  try {
    const datos = await api("/wearables/dispositivo", {
      metodo: "POST",
      cuerpo: { proveedor: proveedor.value.trim(), identificador: identificador.value.trim() },
    });
    mensaje.value = `Dispositivo vinculado: ${textoLecturas(datos.importadas)}.`;
    proveedor.value = "";
    identificador.value = "";
  } catch (e) {
    // En 502 el dispositivo queda vinculado aunque la importación falle.
    error.value = e.message;
  } finally {
    await recargar();
    procesando.value = false;
  }
}

async function desvincular() {
  if (procesando.value) return;
  procesando.value = true;
  mensaje.value = "";
  error.value = "";
  try {
    await api("/wearables/dispositivo", { metodo: "DELETE" });
    mensaje.value = "Dispositivo desvinculado.";
  } catch (e) {
    error.value = e.message;
  } finally {
    await recargar();
    procesando.value = false;
  }
}

async function sincronizar() {
  if (procesando.value) return;
  procesando.value = true;
  mensaje.value = "";
  error.value = "";
  try {
    const datos = await api("/wearables/sincronizar", { metodo: "POST" });
    mensaje.value = textoLecturas(datos.importadas) + ".";
  } catch (e) {
    error.value = e.message;
  } finally {
    await recargar();
    procesando.value = false;
  }
}

async function filtrar() {
  error.value = "";
  try {
    await cargarMetricas();
  } catch (e) {
    error.value = e.message;
  }
}

onMounted(async () => {
  await recargar();
  cargando.value = false;
});
</script>

<template>
  <div>
    <h1 class="h3 mb-3">Wearables</h1>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <p v-if="cargando" class="text-secondary">Cargando...</p>

    <template v-else>
      <section class="card mb-4" aria-labelledby="titulo-dispositivo">
        <div class="card-body">
          <h2 id="titulo-dispositivo" class="h5">Dispositivo</h2>
          <div v-if="dispositivo">
            <p class="mb-1">
              <strong>{{ dispositivo.proveedor }}</strong> ({{ dispositivo.identificador }})
            </p>
            <p class="text-secondary small mb-3">
              Vinculado: {{ fechaLocal(dispositivo.vinculado_en) }} · Última sincronización:
              {{ dispositivo.ultima_sincronizacion ? fechaLocal(dispositivo.ultima_sincronizacion) : "nunca" }}
            </p>
            <button class="btn btn-primary me-2" :disabled="procesando" @click="sincronizar">Sincronizar</button>
            <button class="btn btn-outline-danger" :disabled="procesando" @click="desvincular">Desvincular</button>
          </div>
          <form v-else class="row g-2 align-items-end" @submit.prevent="vincular">
            <div class="col-md-4">
              <label class="form-label" for="proveedor">Proveedor</label>
              <input id="proveedor" v-model="proveedor" class="form-control" maxlength="50" required />
            </div>
            <div class="col-md-4">
              <label class="form-label" for="identificador">Identificador</label>
              <input id="identificador" v-model="identificador" class="form-control" maxlength="80" required />
            </div>
            <div class="col-md-4">
              <button class="btn btn-primary" :disabled="procesando">Vincular</button>
            </div>
          </form>
        </div>
      </section>

      <section class="mb-4" aria-labelledby="titulo-resumen">
        <h2 id="titulo-resumen" class="h5">Resumen</h2>
        <div class="row g-3">
          <div v-for="tipo in tipos" :key="tipo" class="col-6 col-md-3">
            <div class="card h-100">
              <div class="card-body">
                <div class="text-secondary small">{{ ETIQUETAS_METRICA[tipo] }}</div>
                <template v-if="resumen[tipo]">
                  <div class="fs-4">{{ resumen[tipo].valor }} <span class="fs-6 text-secondary">{{ resumen[tipo].unidad }}</span></div>
                  <div class="text-secondary small">{{ fechaLocal(resumen[tipo].medido_en) }}</div>
                </template>
                <div v-else class="text-secondary">Sin datos</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section aria-labelledby="titulo-metricas">
        <h2 id="titulo-metricas" class="h5">Métricas</h2>
        <form class="row g-2 align-items-end mb-3" @submit.prevent="filtrar">
          <div class="col-sm-5 col-md-4">
            <label class="form-label" for="filtro-tipo">Tipo</label>
            <select id="filtro-tipo" v-model="filtroTipo" class="form-select">
              <option v-for="tipo in tipos" :key="tipo" :value="tipo">{{ ETIQUETAS_METRICA[tipo] }}</option>
            </select>
          </div>
          <div class="col-sm-3 col-md-2">
            <label class="form-label" for="filtro-dias">Días</label>
            <input id="filtro-dias" v-model.number="filtroDias" type="number" min="1" max="30" class="form-control" />
          </div>
          <div class="col-auto">
            <button class="btn btn-outline-secondary">Filtrar</button>
          </div>
        </form>
        <p v-if="!metricas.length" class="text-secondary">No hay lecturas para este filtro.</p>
        <div v-else class="table-responsive">
          <table class="table table-sm align-middle">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Valor</th>
                <th>Unidad</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in metricas" :key="m.id">
                <td>{{ fechaLocal(m.medido_en) }}</td>
                <td>{{ m.valor }}</td>
                <td>{{ m.unidad }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
