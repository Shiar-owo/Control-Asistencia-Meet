/** Modales base y diálogo genérico de confirmación. */

import { state } from "../state.js";

export function abrirModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove("is-hidden");
}

export function cerrarModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add("is-hidden");
}

export function pedirConfirmacion({ titulo, mensajeHtml, textoBoton = "Confirmar", peligro = false }) {
  return new Promise((resolve) => {
    document.getElementById("modal-confirmar-titulo").textContent = titulo;
    document.getElementById("modal-confirmar-mensaje").innerHTML = mensajeHtml;
    const btnAceptar = document.getElementById("btn-confirmar-aceptar");
    btnAceptar.textContent = textoBoton;
    btnAceptar.className = peligro ? "btn btn-danger" : "btn btn-primary";

    if (state.confirmCallback) state.confirmCallback(false);
    const cb = (ok) => {
      if (state.confirmCallback === cb) state.confirmCallback = null;
      cerrarModal("modal-confirmar");
      resolve(ok);
    };
    state.confirmCallback = cb;
    abrirModal("modal-confirmar");
    btnAceptar.focus();
  });
}


export function registrarEventosModales() {
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.closeModal;
      if (id === "modal-confirmar" && state.confirmCallback) {
        state.confirmCallback(false);
      } else if (id === "modal-confirmar-combinar" && state.combinarResolve) {
        state.combinarResolve(false);
      } else if (id === "modal-faltantes-rango" && state.faltantesRangoResolve) {
        state.faltantesRangoResolve("cancelar");
      } else {
        cerrarModal(id);
      }
    });
  });

  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target !== backdrop) return;
      if (backdrop.id === "modal-confirmar" && state.confirmCallback) {
        state.confirmCallback(false);
        return;
      }
      if (backdrop.id === "modal-confirmar-combinar" && state.combinarResolve) {
        state.combinarResolve(false);
        return;
      }
      if (backdrop.id === "modal-faltantes-rango" && state.faltantesRangoResolve) {
        state.faltantesRangoResolve("cancelar");
        return;
      }
      if (backdrop.id !== "overlay-apagado") {
        cerrarModal(backdrop.id);
      }
    });
  });

  document.getElementById("btn-confirmar-aceptar").addEventListener("click", () => {
    if (state.confirmCallback) state.confirmCallback(true);
  });
  document.getElementById("btn-confirmar-combinar-aceptar").addEventListener("click", () => {
    if (state.combinarResolve) state.combinarResolve(true);
  });
  document.getElementById("btn-faltantes-aceptar").addEventListener("click", () => {
    if (state.faltantesRangoResolve) state.faltantesRangoResolve("aceptar");
  });
  document.getElementById("btn-faltantes-rechazar").addEventListener("click", () => {
    if (state.faltantesRangoResolve) state.faltantesRangoResolve("rechazar");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!document.getElementById("modal-confirmar").classList.contains("is-hidden")) {
        if (state.confirmCallback) state.confirmCallback(false);
        else cerrarModal("modal-confirmar");
      } else if (!document.getElementById("modal-confirmar-combinar").classList.contains("is-hidden")) {
        if (state.combinarResolve) state.combinarResolve(false);
        else cerrarModal("modal-confirmar-combinar");
      } else if (!document.getElementById("modal-faltantes-rango").classList.contains("is-hidden")) {
        if (state.faltantesRangoResolve) state.faltantesRangoResolve("cancelar");
        else cerrarModal("modal-faltantes-rango");
      } else if (!document.getElementById("modal-reprocesar-lote").classList.contains("is-hidden")) {
        cerrarModal("modal-reprocesar-lote");
      } else if (!document.getElementById("modal-justificar").classList.contains("is-hidden")) {
        cerrarModal("modal-justificar");
      } else if (!document.getElementById("modal-participante").classList.contains("is-hidden")) {
        cerrarModal("modal-participante");
      }
    }
  });
}
