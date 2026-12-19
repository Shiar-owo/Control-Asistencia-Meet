/** Coordinador ligero de navegación entre pestañas y acciones transversales (evita ciclos ESM). */

const handlers = {
  cambiarTab: null,
  seleccionarEstudiante: null,
  abrirModalReprocesarLote: null,
  actualizarBotonesReprocesarLote: null,
  irASubirInformesFaltantes: null,
  actualizarBadgeDias: null,
};

export function registrarCoordinador(mapa) {
  Object.assign(handlers, mapa);
}

export function irAPestana(tabName) {
  if (handlers.cambiarTab) handlers.cambiarTab(tabName);
}

export function irAEstudiante(correo) {
  if (handlers.cambiarTab) {
    handlers.cambiarTab("estudiante", { correoEstudiante: correo });
  } else if (handlers.seleccionarEstudiante) {
    handlers.seleccionarEstudiante(correo);
  }
}

export function abrirReprocesarLote(opts = {}) {
  if (handlers.abrirModalReprocesarLote) return handlers.abrirModalReprocesarLote(opts);
}

export function actualizarBotonesReprocesarLote() {
  if (handlers.actualizarBotonesReprocesarLote) handlers.actualizarBotonesReprocesarLote();
}

export function irASubirFaltantes(ctx) {
  if (handlers.irASubirInformesFaltantes) handlers.irASubirInformesFaltantes(ctx);
}

export function notificarBadgeDias() {
  if (handlers.actualizarBadgeDias) return handlers.actualizarBadgeDias();
}
