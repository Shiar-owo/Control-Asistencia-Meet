/** Gestión de tema claro / oscuro con persistencia local. */

import { state } from "../state.js";

export const THEME_STORAGE_KEY = "cepre-asistencia-theme";

export function obtenerTemaInicial() {
  const actual = document.documentElement.dataset.theme;
  if (actual === "dark" || actual === "light") return actual;
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "dark" || saved === "light") return saved;
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
  } catch (_e) {
    // Ignorar si localStorage no está disponible
  }
  return "light";
}

export function actualizarBotonTema(tema) {
  const btn = document.getElementById("btn-toggle-tema");
  if (!btn) return;
  const esOscuro = tema === "dark";
  const icono = esOscuro
    ? `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line></svg>`
    : `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>`;
  const slot = btn.querySelector(".theme-icon-slot");
  const label = btn.querySelector(".theme-label");
  if (slot) slot.innerHTML = icono;
  if (label) label.textContent = esOscuro ? "Modo claro" : "Modo oscuro";
  btn.setAttribute("aria-pressed", esOscuro ? "true" : "false");
  btn.title = esOscuro ? "Cambiar a modo claro" : "Cambiar a modo oscuro";
}

export function aplicarTema(tema, persistir = true) {
  const valido = tema === "dark" ? "dark" : "light";
  state.tema = valido;
  document.documentElement.dataset.theme = valido;
  if (persistir) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, valido);
    } catch (_e) {
      // Ignorar si localStorage está bloqueado
    }
  }
  actualizarBotonTema(valido);
}


export function registrarEventosTema() {
  document.getElementById("btn-toggle-tema").addEventListener("click", () => {
    aplicarTema(state.tema === "dark" ? "light" : "dark", true);
  });
}
