/** Punto de entrada ES Module de la interfaz web. */

import { abrirEnSistema, apiJson } from "./api.js";
import { registrarCoordinador } from "./router.js";
import { state } from "./state.js";
import {
  actualizarBadgeDias,
  actualizarResumenMinimoReprocesar,
  actualizarStickyDia,
  cargarDiasYReporte,
  cargarDiasYReporteSilencioso,
  iniciarStickyDia,
  registrarEventosDia,
} from "./tabs/dia.js";
import {
  cargarEstudiantesSidebar,
  registrarEventosEstudiante,
  seleccionarEstudiante,
} from "./tabs/estudiante.js";
import { cargarListaBase, registrarEventosLista } from "./tabs/lista.js";
import { cargarResumenYMatriz, registrarEventosMatriz } from "./tabs/matriz.js";
import {
  actualizarResumenMinimoSubir,
  cargarDescargas,
  irASubirInformesFaltantes,
  registrarEventosSubir,
} from "./tabs/subir.js";
import { registrarEventosJustificar } from "./ui/modal-justificar.js";
import {
  abrirModalReprocesarLote,
  actualizarBotonesReprocesarLote,
  actualizarResumenMinimoReprocLote,
  registrarEventosReprocesar,
} from "./ui/modal-reprocesar.js";
import { abrirModal, pedirConfirmacion, registrarEventosModales } from "./ui/modales.js";
import { aplicarTema, obtenerTemaInicial, registrarEventosTema } from "./ui/tema.js";
import { showToast } from "./ui/toast.js";
import { fmtMinutos } from "./utils/formato.js";

export function cambiarTab(tabName, opts = {}) {
  state.activeTab = tabName;
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("is-active", panel.id === `panel-${tabName}`);
  });

  if (tabName === "subir") {
    cargarDescargas();
  } else if (tabName === "dia") {
    // Al entrar a "Por día" siempre se muestra el último día procesado.
    cargarDiasYReporte({ irAlUltimo: true });
    requestAnimationFrame(actualizarStickyDia);
  } else if (tabName === "estudiante") {
    const correoObj = opts.correoEstudiante || state.estudianteSeleccionadoCorreo;
    cargarEstudiantesSidebar().then(() => {
      const destino = opts.correoEstudiante || correoObj;
      if (destino && state.activeTab === "estudiante") {
        seleccionarEstudiante(destino);
      }
    });
  } else if (tabName === "matriz") {
    cargarResumenYMatriz();
  } else if (tabName === "lista") {
    cargarListaBase();
  }
}

export async function cargarConfig() {
  try {
    const cfg = await apiJson("/api/config");
    state.config = cfg;
    const def = Number(cfg.minimo_defecto) || 155;
    const h = Math.floor(def / 60);
    const m = def % 60;
    document.getElementById("subir-horas").value = String(h);
    document.getElementById("subir-minutos").value = String(m);
    document.getElementById("dia-reprocesar-horas").value = String(h);
    document.getElementById("dia-reprocesar-minutos").value = String(m);
    const loteH = document.getElementById("reproc-lote-horas");
    const loteM = document.getElementById("reproc-lote-minutos");
    if (loteH) loteH.value = String(h);
    if (loteM) loteM.value = String(m);
    document.getElementById("btn-restaurar-minimo").textContent = `Restaurar ${fmtMinutos(def)}`;
    const presetDef = document.getElementById("btn-preset-defecto");
    if (presetDef) {
      presetDef.dataset.minimo = String(def);
      presetDef.textContent = `${fmtMinutos(def)} (Defecto)`;
    }
    const presetLoteDef = document.getElementById("btn-reproc-lote-defecto");
    if (presetLoteDef) {
      presetLoteDef.dataset.minimo = String(def);
      presetLoteDef.textContent = `${fmtMinutos(def)} (Defecto)`;
    }
    actualizarResumenMinimoSubir();
    actualizarResumenMinimoReprocesar();
    actualizarResumenMinimoReprocLote();

    const alertaLista = document.getElementById("alerta-sin-lista");
    alertaLista.classList.toggle("is-hidden", Boolean(cfg.lista_existe));

    const sub = document.getElementById("topbar-estado-lista");
    sub.textContent = cfg.lista_existe
      ? "Sistema local activo · lista.csv cargada"
      : "Sistema local activo · Falta lista.csv";
  } catch (err) {
    showToast(`No se pudo cargar la configuración: ${err.message}`, "error");
  }
}

export async function apagarServidor() {
  const ok = await pedirConfirmacion({
    titulo: "Apagar servidor",
    mensajeHtml:
      "<p>¿Deseas detener el servidor local de Control de Asistencia?</p>" +
      '<p class="muted">Podrás volver a iniciarlo cuando lo necesites.</p>',
    textoBoton: "Apagar servidor",
    peligro: true,
  });
  if (!ok) return;

  try {
    await apiJson("/api/apagar", { method: "POST", body: {} });
    abrirModal("overlay-apagado");
  } catch (err) {
    showToast(`Error al apagar servidor: ${err.message}`, "error");
  }
}


async function refrescarVistaTrasReprocesoLote() {
  if (state.activeTab === "dia") {
    await cargarDiasYReporte();
  } else if (state.activeTab === "estudiante") {
    await cargarEstudiantesSidebar();
    if (state.estudianteSeleccionadoCorreo) {
      await seleccionarEstudiante(state.estudianteSeleccionadoCorreo);
    }
  } else if (state.activeTab === "matriz") {
    await cargarResumenYMatriz();
  }
}

function registrarEventosGlobales() {
  document.getElementById("btn-abrir-carpeta-reportes").addEventListener("click", () => {
    abrirEnSistema("carpeta_reportes");
  });
  document.getElementById("btn-apagar-servidor").addEventListener("click", apagarServidor);
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => cambiarTab(btn.dataset.tab));
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  registrarCoordinador({
    cambiarTab,
    seleccionarEstudiante,
    abrirModalReprocesarLote,
    actualizarBotonesReprocesarLote,
    irASubirInformesFaltantes,
    actualizarBadgeDias,
  });

  aplicarTema(obtenerTemaInicial(), false);
  registrarEventosTema();
  registrarEventosGlobales();
  registrarEventosModales();
  registrarEventosSubir();
  registrarEventosDia();
  registrarEventosReprocesar(refrescarVistaTrasReprocesoLote);
  registrarEventosEstudiante();
  registrarEventosMatriz();
  registrarEventosLista(cargarConfig);
  registrarEventosJustificar();

  iniciarStickyDia();
  await cargarConfig();
  await Promise.all([cargarDescargas(), cargarDiasYReporteSilencioso()]);
});
