// Utilidades de presentación compartidas por las vistas de wearables y alertas.

// El backend entrega ISO 8601 en UTC con "Z"; se muestra en hora local del navegador.
export function fechaLocal(iso) {
  if (!iso) return "";
  const fecha = new Date(iso);
  return Number.isNaN(fecha.getTime()) ? "" : fecha.toLocaleString("es-CO");
}

export const ETIQUETAS_METRICA = {
  "heart-rate": "Frecuencia cardíaca",
  "step-count": "Pasos",
  "oxygen-saturation": "Saturación de oxígeno",
  "sleep-duration": "Horas de sueño",
};

export const ETIQUETAS_OPERADOR = {
  mayor: "mayor que",
  menor: "menor que",
};

export const ETIQUETAS_ESTADO_CITA = {
  confirmada: "Confirmada",
  completada: "Completada",
  cancelada: "Cancelada",
};

export const CLASES_ESTADO_CITA = {
  confirmada: "text-bg-primary",
  completada: "text-bg-success",
  cancelada: "text-bg-secondary",
};
