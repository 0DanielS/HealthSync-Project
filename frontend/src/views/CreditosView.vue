<script setup>
import { computed, onMounted, ref } from "vue";
import { api } from "@/api";
import { fechaLocal, fechaSoloDia } from "@/formato";

const ETIQUETAS_MOVIMIENTO = {
  semilla: "Saldo inicial",
  consulta: "Consulta",
  reembolso: "Reembolso",
  transferencia_enviada: "Transferencia enviada",
  transferencia_recibida: "Transferencia recibida",
};

const saldo = ref(0);
const movimientos = ref([]);
const cargando = ref(true);
const error = ref("");
const mensaje = ref("");

// Evita doble envío: mientras hay una acción en curso se ignoran las demás.
const procesando = ref(false);

const emailDestino = ref("");
const monto = ref(1);

// Referidos
const referidos = ref(null);
const errorReferidos = ref("");
const copiado = ref("");

const enlace = computed(() => (referidos.value ? `${location.origin}/registro?ref=${referidos.value.codigo}` : ""));

async function cargarCreditos() {
  const datos = await api("/creditos");
  saldo.value = datos.saldo;
  movimientos.value = datos.movimientos;
}

async function cargarReferidos() {
  referidos.value = await api("/referidos");
}

// El backend guarda el monto con signo (salidas negativas): se muestra tal cual, con "+" en entradas.
function montoConSigno(m) {
  return m.monto > 0 ? `+${m.monto}` : String(m.monto);
}

async function transferir() {
  if (procesando.value) return;
  error.value = "";
  mensaje.value = "";
  const valor = Number(monto.value);
  if (!emailDestino.value.trim()) {
    error.value = "Indica el correo del destinatario.";
    return;
  }
  if (!Number.isInteger(valor) || valor < 1 || valor > 10000) {
    error.value = "El monto debe ser un entero entre 1 y 10000.";
    return;
  }
  procesando.value = true;
  try {
    const datos = await api("/creditos/transferir", {
      metodo: "POST",
      cuerpo: { email_destino: emailDestino.value.trim(), monto: valor },
    });
    saldo.value = datos.saldo;
    mensaje.value = `Transferiste ${valor} ${valor === 1 ? "crédito" : "créditos"}.`;
    emailDestino.value = "";
    monto.value = 1;
  } catch (e) {
    error.value = e.message;
  } finally {
    try {
      await cargarCreditos();
    } catch (e) {
      error.value = e.message;
    }
    procesando.value = false;
  }
}

async function canjear() {
  if (procesando.value) return;
  procesando.value = true;
  errorReferidos.value = "";
  mensaje.value = "";
  try {
    await api("/referidos/canjear", { metodo: "POST" });
    mensaje.value = "Canje realizado: se sumó un mes premium.";
  } catch (e) {
    errorReferidos.value = e.message;
  } finally {
    try {
      await cargarReferidos();
    } catch (e) {
      errorReferidos.value = e.message;
    }
    procesando.value = false;
  }
}

async function copiarEnlace() {
  copiado.value = "";
  try {
    await navigator.clipboard.writeText(enlace.value);
    copiado.value = "Enlace copiado.";
  } catch {
    // Sin permiso de portapapeles: se deja el campo seleccionable.
    copiado.value = "No se pudo copiar; selecciona el enlace y cópialo manualmente.";
  }
}

onMounted(async () => {
  try {
    await cargarCreditos();
  } catch (e) {
    error.value = e.message;
  }
  try {
    await cargarReferidos();
  } catch (e) {
    errorReferidos.value = e.message;
  }
  cargando.value = false;
});
</script>

<template>
  <div class="col-lg-9">
    <h1 class="h3 mb-3">Créditos</h1>
    <div v-if="mensaje" class="alert alert-success py-2" role="status">{{ mensaje }}</div>
    <div v-if="error" class="alert alert-danger py-2" role="alert">{{ error }}</div>
    <p v-if="cargando" class="text-secondary">Cargando...</p>

    <template v-else>
      <section class="card mb-4" aria-labelledby="titulo-saldo">
        <div class="card-body">
          <h2 id="titulo-saldo" class="h5">Saldo</h2>
          <p class="display-6 mb-0">{{ saldo }} <span class="fs-6 text-secondary">créditos</span></p>
        </div>
      </section>

      <section class="card mb-4" aria-labelledby="titulo-transferir">
        <div class="card-body">
          <h2 id="titulo-transferir" class="h5">Transferir</h2>
          <form class="row g-2 align-items-end" @submit.prevent="transferir">
            <div class="col-md-6">
              <label class="form-label" for="transferir-email">Correo del destinatario</label>
              <input id="transferir-email" v-model="emailDestino" type="email" class="form-control" required />
            </div>
            <div class="col-sm-6 col-md-3">
              <label class="form-label" for="transferir-monto">Monto (1 a 10000)</label>
              <input id="transferir-monto" v-model="monto" type="number" min="1" max="10000" step="1" class="form-control" required />
            </div>
            <div class="col-auto">
              <button class="btn btn-primary" :disabled="procesando">Transferir</button>
            </div>
          </form>
        </div>
      </section>

      <section class="mb-4" aria-labelledby="titulo-movimientos">
        <h2 id="titulo-movimientos" class="h5">Movimientos</h2>
        <p v-if="!movimientos.length" class="text-secondary">Sin movimientos.</p>
        <div v-else class="table-responsive">
          <table class="table table-sm align-middle">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Tipo</th>
                <th>Contraparte</th>
                <th class="text-end">Monto</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in movimientos" :key="m.id">
                <td>{{ fechaLocal(m.creado_en) }}</td>
                <td>{{ ETIQUETAS_MOVIMIENTO[m.tipo] || m.tipo }}</td>
                <td>{{ m.contraparte || "" }}</td>
                <td class="text-end" :class="m.monto < 0 ? 'text-danger' : 'text-success'">{{ montoConSigno(m) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="card mb-4" aria-labelledby="titulo-referidos">
        <div class="card-body">
          <h2 id="titulo-referidos" class="h5">Referidos</h2>
          <div v-if="errorReferidos" class="alert alert-danger py-2" role="alert">{{ errorReferidos }}</div>
          <template v-if="referidos">
            <p class="mb-1">Tu código: <strong>{{ referidos.codigo }}</strong></p>
            <label class="form-label" for="enlace-referido">Tu enlace de invitación</label>
            <div class="input-group mb-1">
              <input id="enlace-referido" class="form-control" :value="enlace" readonly />
              <button type="button" class="btn btn-outline-secondary" @click="copiarEnlace">Copiar</button>
            </div>
            <p v-if="copiado" class="small text-secondary" role="status">{{ copiado }}</p>
            <p class="mb-1">Puntos: <strong>{{ referidos.puntos }}</strong> (100 puntos = 1 mes premium)</p>
            <p class="mb-2">Premium hasta: {{ referidos.premium_hasta ? fechaSoloDia(referidos.premium_hasta) : "sin premium" }}</p>
            <button class="btn btn-dark btn-sm" :disabled="procesando || referidos.puntos < 100" @click="canjear">Canjear 100 puntos</button>
          </template>
        </div>
      </section>
    </template>
  </div>
</template>
