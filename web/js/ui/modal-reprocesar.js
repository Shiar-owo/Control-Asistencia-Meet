/** Modal de reprocesamiento por lote (todos los días o rango de fechas). */

import { apiJson, conGuardia } from "../api.js";
import { irASubirFaltantes, notificarBadgeDias } from "../router.js";
import { state } from "../state.js";
import {
  calcularFaltantesEnRango,
  escapeHtml,
  fmtDiaComaFecha,
  fmtFechaConDia,
  fmtMinutos,
  isoToDmy,
  leerMinimoDeInputs,
} from "../utils/formato.js";
import { abrirModal, cerrarModal } from "./modales.js";
import { showToast } from "./toast.js";

let _onDespuesDeReproceso = null;

export function actualizarBotonesReprocesarLote() {
  const hayRaws = Array.isArray(state.raws) && state.raws.length > 0;
  const ids = [
    "btn-abrir-reprocesar-lote",
    "btn-matriz-reprocesar-lote",
    "btn-lista-reprocesar-lote",
  ];
  ids.forEach((id) => {
    const btn = document.getElementById(id);
    if (!btn) return;
    btn.disabled = !hayRaws;
    btn.title = hayRaws
      ? "Reprocesar reportes usando los archivos Meet cargados en raw/"
      : "No hay archivos raw/ cargados para reprocesar";
  });
}

export function actualizarResumenMinimoReprocLote() {
  const total = leerMinimoDeInputs("reproc-lote-horas", "reproc-lote-minutos");
  const el = document.getElementById("reproc-lote-total");
  if (el) {
    el.textContent = total >= 1
      ? `Total: ${total} min (${fmtMinutos(total)})`
      : `Total: ${total} min (inválido)`;
  }
  return total;
}

export function actualizarResumenReprocesarLote() {
  const modoRadio = document.querySelector('input[name="reproc-lote-modo"]:checked');
  const modo = modoRadio ? modoRadio.value : "todos";
  const rangoFields = document.getElementById("reproc-lote-rango-fields");
  if (rangoFields) rangoFields.classList.toggle("is-hidden", modo !== "rango");

  const desdeIso = document.getElementById("reproc-lote-desde").value;
  const hastaIso = document.getElementById("reproc-lote-hasta").value;
  const minimo = actualizarResumenMinimoReprocLote();
  const resumenEl = document.getElementById("reproc-lote-resumen");
  const faltantesBox = document.getElementById("reproc-lote-faltantes-box");
  const btnConfirmar = document.getElementById("btn-confirmar-reprocesar-lote");
  const ocultarFaltantes = () => {
    if (faltantesBox) {
      faltantesBox.classList.add("is-hidden");
      faltantesBox.innerHTML = "";
    }
  };

  if (!state.raws.length) {
    if (resumenEl) {
      resumenEl.innerHTML = `<span class="field-error">No hay informes de Meet cargados en <code>raw/</code> para reprocesar.</span>`;
    }
    ocultarFaltantes();
    if (btnConfirmar) btnConfirmar.disabled = true;
    return;
  }

  if (modo === "rango" && !desdeIso && !hastaIso) {
    if (resumenEl) {
      resumenEl.innerHTML = `<span class="field-error">Selecciona al menos una fecha ("Desde" o "Hasta") para el rango.</span>`;
    }
    ocultarFaltantes();
    if (btnConfirmar) btnConfirmar.disabled = true;
    return;
  }

  if (modo === "rango" && desdeIso && hastaIso && desdeIso > hastaIso) {
    if (resumenEl) {
      resumenEl.innerHTML = `<span class="field-error">El rango de fechas es inválido: "Desde" no puede ser posterior a "Hasta".</span>`;
    }
    ocultarFaltantes();
    if (btnConfirmar) btnConfirmar.disabled = true;
    return;
  }

  const rawsFiltrados = state.raws.filter((r) => {
    if (modo !== "rango") return true;
    if (desdeIso && r.fecha_iso < desdeIso) return false;
    if (hastaIso && r.fecha_iso > hastaIso) return false;
    return true;
  });

  const fechasRawSet = new Set(state.raws.map((r) => r.fecha_iso));
  const omitidosSinRaw = state.dias.filter((d) => {
    if (modo === "rango") {
      if (desdeIso && d.fecha_iso < desdeIso) return false;
      if (hastaIso && d.fecha_iso > hastaIso) return false;
    }
    return !fechasRawSet.has(d.fecha_iso);
  });

  const totalJustificados = rawsFiltrados.reduce((acc, r) => acc + (Number(r.justificados) || 0), 0);
  const faltantes = modo === "rango"
    ? calcularFaltantesEnRango(desdeIso, hastaIso)
    : { dias: [], truncado: false };

  if (faltantesBox && modo === "rango" && faltantes.dias.length > 0) {
    const itemsHtml = faltantes.dias
      .map(
        (d) =>
          `<li><strong>${escapeHtml(fmtDiaComaFecha(d.fecha, d.dia_semana))}</strong>${d.tiene_reporte ? ' <span class="badge badge-neutral">Tiene reporte sin raw</span>' : ""}</li>`
      )
      .join("");
    const btnSubirDirecto = rawsFiltrados.length === 0
      ? `<div><button type="button" class="btn btn-primary btn-sm btn-ir-subir-desde-lote">Buscar y subir informes de estos días</button></div>`
      : "";
    faltantesBox.innerHTML = `
      <div><strong>Días sin informe de Meet cargado en <code>raw/</code> (${faltantes.dias.length}${faltantes.truncado ? "+" : ""}):</strong></div>
      <ul class="reproc-faltantes-list">${itemsHtml}</ul>
      ${btnSubirDirecto}
    `;
    faltantesBox.classList.remove("is-hidden");
  } else {
    ocultarFaltantes();
  }

  if (!rawsFiltrados.length) {
    if (resumenEl) {
      resumenEl.innerHTML = `<span class="field-error">No hay archivos <code>raw/</code> dentro del rango seleccionado.</span>`;
    }
    if (btnConfirmar) btnConfirmar.disabled = true;
    return;
  }

  const primero = rawsFiltrados[0];
  const ultimo = rawsFiltrados[rawsFiltrados.length - 1];
  const spanTxt = rawsFiltrados.length === 1
    ? fmtFechaConDia(primero.fecha, primero.dia_semana)
    : `del ${fmtFechaConDia(primero.fecha, primero.dia_semana)} al ${fmtFechaConDia(ultimo.fecha, ultimo.dia_semana)}`;

  const notas = [];
  if (totalJustificados > 0) {
    notas.push(`Se conservarán sin modificar <strong>${totalJustificados}</strong> registro(s) justificado(s) (<code>J</code>) y sus observaciones.`);
  }
  if (omitidosSinRaw.length > 0) {
    notas.push(`Se omitirán <strong>${omitidosSinRaw.length}</strong> reporte(s) sin archivo <code>raw/</code> asociado.`);
  }

  if (resumenEl) {
    resumenEl.innerHTML = `
      <div>Se reprocesarán <strong>${rawsFiltrados.length}</strong> día(s) (${escapeHtml(spanTxt)}) con mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong> (${minimo} min).</div>
      ${notas.length ? `<div class="muted">${notas.join(" ")}</div>` : ""}
    `;
  }
  if (btnConfirmar) {
    btnConfirmar.disabled = minimo < 1;
  }
}

export async function abrirModalReprocesarLote({ desdeIso = "", hastaIso = "", minimo = null } = {}) {
  try {
    const data = await apiJson("/api/dias");
    state.dias = data.dias || [];
    state.raws = data.raws || [];
    actualizarBotonesReprocesarLote();
  } catch (_e) {
    // Continuar con lo que haya en memoria
  }

  const def = Number(minimo) >= 1 ? Number(minimo) : Number(state.config.minimo_defecto) || 155;
  document.getElementById("reproc-lote-horas").value = String(Math.floor(def / 60));
  document.getElementById("reproc-lote-minutos").value = String(def % 60);

  const usarRango = Boolean(desdeIso || hastaIso);
  document.querySelectorAll('input[name="reproc-lote-modo"]').forEach((r) => {
    r.checked = r.value === (usarRango ? "rango" : "todos");
  });
  document.getElementById("reproc-lote-desde").value = desdeIso || "";
  document.getElementById("reproc-lote-hasta").value = hastaIso || "";

  actualizarResumenReprocesarLote();
  abrirModal("modal-reprocesar-lote");
}

export function pedirConfirmacionFaltantesRango({ faltantes, disponiblesCount, minimo, truncado }) {
  return new Promise((resolve) => {
    const body = document.getElementById("faltantes-rango-body");
    const listaHtml = faltantes
      .map(
        (d) =>
          `<li><strong>${escapeHtml(fmtDiaComaFecha(d.fecha, d.dia_semana))}</strong>${d.tiene_reporte ? ' <span class="badge badge-neutral">Tiene reporte sin raw</span>' : ""}</li>`
      )
      .join("");

    body.innerHTML = `
      <div class="banner banner-warning">
        <strong>Atención:</strong> En el rango seleccionado no se encontraron informes de Meet (<code>raw/</code>) para <strong>${faltantes.length}${truncado ? "+" : ""}</strong> día(s).
      </div>
      <div class="combinar-section">
        <div class="combinar-section-header">
          <h4>Días sin informe de Meet</h4>
          <span class="badge badge-casi">${faltantes.length}${truncado ? "+" : ""}</span>
        </div>
        <div class="reproc-faltantes-box">
          <ul class="reproc-faltantes-list">${listaHtml}</ul>
        </div>
      </div>
      <p style="margin: 0;">
        Si eliges <strong>Aceptar y reprocesar disponibles</strong>, se reprocesarán únicamente los <strong>${disponiblesCount}</strong> día(s) que sí tienen informe en <code>raw/</code> (con mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong>). Los registros justificados (<code>J</code>) y sus observaciones no se modificarán.
      </p>
      <p class="muted" style="margin: 0; font-size: 12.5px;">
        Si eliges <strong>Rechazar y subir informes</strong>, irás al panel <strong>Subir informes</strong> para buscar y cargar los archivos de Meet de estos días antes de reprocesar.
      </p>
    `;

    const btnAceptar = document.getElementById("btn-faltantes-aceptar");
    if (state.faltantesRangoResolve) state.faltantesRangoResolve("cancelar");
    const cb = (decision) => {
      if (state.faltantesRangoResolve === cb) state.faltantesRangoResolve = null;
      cerrarModal("modal-faltantes-rango");
      resolve(decision);
    };
    state.faltantesRangoResolve = cb;
    abrirModal("modal-faltantes-rango");
    btnAceptar.focus();
  });
}

export function ejecutarReprocesarLote(e) {
  e.preventDefault();
  return conGuardia(
    "reprocesar-lote",
    ejecutarReprocesarLoteInterno,
    document.getElementById("btn-confirmar-reprocesar-lote")
  );
}

export async function ejecutarReprocesarLoteInterno() {
  const modoRadio = document.querySelector('input[name="reproc-lote-modo"]:checked');
  const modo = modoRadio ? modoRadio.value : "todos";
  const minimo = leerMinimoDeInputs("reproc-lote-horas", "reproc-lote-minutos");
  if (minimo < 1) {
    showToast("El tiempo mínimo debe ser de al menos 1 minuto.", "error");
    return;
  }

  const body = { modo, minimo };
  if (modo === "rango") {
    const desdeIso = document.getElementById("reproc-lote-desde").value;
    const hastaIso = document.getElementById("reproc-lote-hasta").value;
    if (desdeIso) body.desde = isoToDmy(desdeIso);
    if (hastaIso) body.hasta = isoToDmy(hastaIso);

    const rawsFiltrados = state.raws.filter((r) => {
      if (desdeIso && r.fecha_iso < desdeIso) return false;
      if (hastaIso && r.fecha_iso > hastaIso) return false;
      return true;
    });
    const faltantes = calcularFaltantesEnRango(desdeIso, hastaIso);
    if (faltantes.dias.length > 0) {
      const decision = await pedirConfirmacionFaltantesRango({
        faltantes: faltantes.dias,
        disponiblesCount: rawsFiltrados.length,
        minimo,
        truncado: faltantes.truncado,
      });
      if (decision === "cancelar") {
        return;
      }
      if (decision === "rechazar") {
        irASubirFaltantes({
          dias: faltantes.dias,
          desdeIso,
          hastaIso,
          minimo,
        });
        return;
      }
    }
  }

  try {
    const res = await apiJson("/api/reprocesar/lote", {
      method: "POST",
      body,
    });
    cerrarModal("modal-reprocesar-lote");

    const banner = document.getElementById("lista-banner-reprocesar");
    if (banner) banner.classList.add("is-hidden");

    const extraOmit = res.omitidos_sin_raw && res.omitidos_sin_raw.length
      ? ` · ${res.omitidos_sin_raw.length} sin raw omitido(s)`
      : "";
    const extraPres = res.preservados_inactivos_total
      ? ` · ${res.preservados_inactivos_total} registro(s) históricos de inactivos preservados`
      : "";
    const extraJust = res.preservados_justificados_total
      ? ` · ${res.preservados_justificados_total} justificado(s) conservado(s)`
      : "";
    showToast(
      `Se reprocesaron ${res.procesados} de ${res.total_encontrados} día(s) con mínimo de ${fmtMinutos(minimo)}${extraOmit}${extraPres}${extraJust}.`,
      res.errores_count ? "warning" : "success",
      6000
    );

    await notificarBadgeDias();
    if (state.activeTab === "dia") {
      if (_onDespuesDeReproceso) await _onDespuesDeReproceso();
    } else if (state.activeTab === "estudiante") {
      await cargarEstudiantesSidebar();
      if (state.estudianteSeleccionadoCorreo) {
        await seleccionarEstudiante(state.estudianteSeleccionadoCorreo);
      }
    } else if (state.activeTab === "matriz") {
      if (_onDespuesDeReproceso) await _onDespuesDeReproceso();
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}


export function registrarEventosReprocesar(onDespuesDeReproceso) {
  _onDespuesDeReproceso = onDespuesDeReproceso;
  // Reprocesar por lote (modal y disparadores)
  document.getElementById("btn-abrir-reprocesar-lote").addEventListener("click", () => {
    abrirModalReprocesarLote();
  });
  document.getElementById("btn-matriz-reprocesar-lote").addEventListener("click", () => {
    abrirModalReprocesarLote({
      desdeIso: document.getElementById("matriz-desde").value,
      hastaIso: document.getElementById("matriz-hasta").value,
    });
  });
  document.getElementById("btn-lista-reprocesar-lote").addEventListener("click", () => {
    abrirModalReprocesarLote();
  });
  document.getElementById("btn-banner-reprocesar-lote").addEventListener("click", () => {
    abrirModalReprocesarLote();
  });
  document.getElementById("btn-cerrar-banner-reprocesar").addEventListener("click", () => {
    document.getElementById("lista-banner-reprocesar").classList.add("is-hidden");
  });
  document.querySelectorAll('input[name="reproc-lote-modo"]').forEach((r) => {
    r.addEventListener("change", actualizarResumenReprocesarLote);
  });
  document.getElementById("reproc-lote-desde").addEventListener("change", actualizarResumenReprocesarLote);
  document.getElementById("reproc-lote-hasta").addEventListener("change", actualizarResumenReprocesarLote);
  document.getElementById("reproc-lote-horas").addEventListener("input", actualizarResumenReprocesarLote);
  document.getElementById("reproc-lote-minutos").addEventListener("input", actualizarResumenReprocesarLote);
  document.querySelectorAll(".btn-reproc-lote-preset[data-minimo]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mins = Number(btn.dataset.minimo);
      if (Number.isFinite(mins) && mins >= 1) {
        document.getElementById("reproc-lote-horas").value = String(Math.floor(mins / 60));
        document.getElementById("reproc-lote-minutos").value = String(mins % 60);
        actualizarResumenReprocesarLote();
      }
    });
  });
  document.getElementById("form-reprocesar-lote").addEventListener("submit", ejecutarReprocesarLote);
  document.getElementById("reproc-lote-faltantes-box").addEventListener("click", (e) => {
    const btn = e.target.closest(".btn-ir-subir-desde-lote");
    if (!btn) return;
    const desdeIso = document.getElementById("reproc-lote-desde").value;
    const hastaIso = document.getElementById("reproc-lote-hasta").value;
    const minimo = leerMinimoDeInputs("reproc-lote-horas", "reproc-lote-minutos");
    const faltantes = calcularFaltantesEnRango(desdeIso, hastaIso);
    irASubirInformesFaltantes({
      dias: faltantes.dias,
      desdeIso,
      hastaIso,
      minimo,
    });
  });

  document.getElementById("dia-contenido").addEventListener("click", (e) => {
    const pill = e.target.closest(".pill-btn[data-estado]");
    if (pill) {
      state.diaEstadoFiltro = pill.dataset.estado;
      state.diaPagina = 1;
      cargarReporteDia();
      return;
    }
    const pageBtn = e.target.closest(".page-btn[data-page-scope='dia-tabla']");
    if (pageBtn && !pageBtn.disabled) {
      const page = Number(pageBtn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.diaPagina = page;
        renderDiaTablaRegion();
        desplazarAlInicioDe(document.getElementById("dia-tabla-region"), true);
      }
      return;
    }
    const auditPageBtn = e.target.closest(".page-btn[data-page-scope='dia-audit']");
    if (auditPageBtn && !auditPageBtn.disabled) {
      const page = Number(auditPageBtn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.diaAuditPagina = page;
        const auditRegion = document.getElementById("dia-audit-region");
        const rep = state.diaReporteActual;
        if (auditRegion && rep && rep.tiene_raw) {
          auditRegion.innerHTML = renderAuditFueraDeLista(
            rep.fuera_de_lista,
            state.diaOcultarMonitores,
            "switch-monitores-dia",
            "dia-audit-fuera-lista",
            { pagina: state.diaAuditPagina, porPagina: state.diaAuditPorPagina, scope: "dia-audit" }
          );
          const nuevoDetails = document.getElementById("dia-audit-fuera-lista");
          if (nuevoDetails) nuevoDetails.open = true;
          desplazarAlInicioDe(nuevoDetails, true);
        }
      }
    }
  });
  document.getElementById("dia-contenido").addEventListener("change", (e) => {
    if (e.target.id === "dia-por-pagina") {
      const val = Number(e.target.value);
      if ([0, 10, 25, 50, 100].includes(val)) {
        state.diaPorPagina = val;
        state.diaPagina = 1;
        renderDiaTablaRegion();
      }
      return;
    }
    if (e.target.classList.contains("switch-monitores-dia")) {
      state.diaOcultarMonitores = e.target.checked;
      state.diaAuditPagina = 1;
      const auditRegion = document.getElementById("dia-audit-region");
      const rep = state.diaReporteActual;
      if (auditRegion && rep && rep.tiene_raw) {
        const prevDetails = document.getElementById("dia-audit-fuera-lista");
        const estabaAbierto = Boolean(prevDetails && prevDetails.open);
        auditRegion.innerHTML = renderAuditFueraDeLista(
          rep.fuera_de_lista,
          state.diaOcultarMonitores,
          "switch-monitores-dia",
          "dia-audit-fuera-lista",
          { pagina: state.diaAuditPagina, porPagina: state.diaAuditPorPagina, scope: "dia-audit" }
        );
        const nuevoDetails = document.getElementById("dia-audit-fuera-lista");
        if (nuevoDetails && estabaAbierto) {
          nuevoDetails.open = true;
        }
      }
    }
  });

}
