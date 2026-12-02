// Cliente mínimo para el backend. Todas las rutas son relativas (/api/...).

export class ErrorApi extends Error {
  constructor(mensaje, estado) {
    super(mensaje);
    this.estado = estado;
  }
}

// Con `formData` se envía multipart: no se fija Content-Type para que el
// navegador agregue el boundary correcto.
export async function api(ruta, { metodo = "GET", cuerpo, formData } = {}) {
  const opciones = {
    method: metodo,
    credentials: "include",
    headers: { Accept: "application/json" },
  };
  if (formData) {
    opciones.body = formData;
  } else if (metodo !== "GET") {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(cuerpo ?? {});
  }
  const respuesta = await fetch(`/api${ruta}`, opciones);
  const datos = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok) {
    throw new ErrorApi(datos.error || `Error ${respuesta.status}`, respuesta.status);
  }
  return datos;
}

// Descarga binaria (p. ej. la foto de una solicitud). Los errores llegan como JSON.
export async function apiBlob(ruta) {
  const respuesta = await fetch(`/api${ruta}`, { credentials: "include" });
  if (!respuesta.ok) {
    const datos = await respuesta.json().catch(() => ({}));
    throw new ErrorApi(datos.error || `Error ${respuesta.status}`, respuesta.status);
  }
  return respuesta.blob();
}
