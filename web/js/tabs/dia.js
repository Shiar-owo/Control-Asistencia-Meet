/** Pestaña 2: Consulta por día, edición puntual y reproceso del día. */

import { abrirEnSistema, apiJson, conGuardia } from "../api.js";
import { actualizarBotonesReprocesarLote as notificarBotonesReprocesar } from "../router.js";
import { state } from "../state.js";
import { pedirConfirmacion } from "../ui/modales.js";
import { renderAuditFueraDeLista, renderTablaAsistenciaHtml } from "../ui/tabla-asistencia.js";
import { copiarAlPortapapeles, showToast } from "../ui/toast.js";
import {
  MESES_NOMBRE,
  debounce,
  diaSemanaDmy,
  dmyToIso,
  escapeHtml,
  fmtFechaConDia,
  fmtMesClave,
  fmtMinutos,
  isoToDmy,
  leerMinimoDeInputs,
} from "../utils/formato.js";
import {
  desplazarAlInicioDe,
  paginarArray,
  renderOpcionesPorPaginaHtml,
  renderPaginacionHtml,
} from "../utils/paginacion.js";

export let _stickyScrollRaf = null;
export let _auditHighlightTimer = null;
let _diaReqSeq = 0;

export function sincronizarAlturaTopbar() {
  const topbar = document.querySelector(".topbar");
  if (!topbar) return;
  const h = Math.round(topbar.getBoundingClientRect().height);
  if (h > 0) {
    document.documentElement.style.setProperty("--topbar-height", `${h}px`);
  }
}

export function actualizarStickyDia() {
  const card = document.getElementById("dia-toolbar-card");
  const sentinel = document.getElementById("dia-sticky-sentinel");
  if (!card || !sentinel) return;
  if (state.activeTab !== "dia") {
    card.classList.remove("is-stuck");
    return;
  }
  const pos = window.getComputedStyle(card).position;
  if (pos !== "sticky") {
    card.classList.remove("is-stuck");
    return;
  }
  const topbar = document.querySelector(".topbar");
  const topbarH = topbar ? topbar.getBoundingClientRect().height : 118;
  const stuck = sentinel.getBoundingClientRect().top < topbarH + 8;
  card.classList.toggle("is-stuck", stuck);
}

export function iniciarStickyDia() {
  sincronizarAlturaTopbar();
  const topbar = document.querySelector(".topbar");
  if (topbar && typeof ResizeObserver === "function") {
    const ro = new ResizeObserver(() => {
      sincronizarAlturaTopbar();
      actualizarStickyDia();
    });
    ro.observe(topbar);
  }
  const programarActualizacion = () => {
    if (_stickyScrollRaf) return;
    _stickyScrollRaf = requestAnimationFrame(() => {
      _stickyScrollRaf = null;
      actualizarStickyDia();
    });
  };
  window.addEventListener("scroll", programarActualizacion, { passive: true });
  window.addEventListener("resize", () => {
    sincronizarAlturaTopbar();
    programarActualizacion();
  });
  actualizarStickyDia();
}

export function actualizarResumenMinimoReprocesar() {
  const total = leerMinimoDeInputs("dia-reprocesar-horas", "dia-reprocesar-minutos");
  document.getElementById("dia-reprocesar-total").textContent = `(${total} min · ${fmtMinutos(total)})`;
  return total;
}

export function mesClaveDeDia(dia) {
  if (dia && dia.mes_clave) return dia.mes_clave;
  const dmy = dia ? dia.fecha : "";
  const m = /^\d{2}-(\d{2})-(\d{4})$/.exec(String(dmy || ""));
  return m ? `${m[2]}-${m[1]}` : "";
}

/** Pinta la fecha destacada del reporte (tile de calendario + día de la semana). */
export function renderFechaHero(diaObj, idx = -1, total = 0) {
  const hero = document.getElementById("dia-fecha-hero");
  if (!hero) return;
  const mesEl = document.getElementById("dia-hero-mes");
  const diaEl = document.getElementById("dia-hero-dia");
  const anioEl = document.getElementById("dia-hero-anio");
  const fechaEl = document.getElementById("dia-hero-fecha");
  const posEl = document.getElementById("dia-hero-posicion");
  const chipUltimo = document.getElementById("dia-hero-ultimo");
  const btnUltimo = document.getElementById("btn-dia-ir-ultimo");

  const m = diaObj ? /^(\d{2})-(\d{2})-(\d{4})$/.exec(String(diaObj.fecha || "")) : null;
  if (!m) {
    hero.classList.add("is-empty");
    hero.removeAttribute("title");
    mesEl.textContent = "---";
    diaEl.textContent = "--";
    anioEl.textContent = "----";
    fechaEl.textContent = "Sin reporte";
    posEl.textContent = "Aún no hay días registrados";
    chipUltimo.classList.add("is-hidden");
    btnUltimo.classList.add("is-hidden");
    return;
  }

  const [, dd, mm, yyyy] = m;
  const mesNombre = MESES_NOMBRE[Number(mm) - 1] || mm;
  const diaSemana = diaSemanaDmy(diaObj.fecha, diaObj.dia_semana);
  const esUltimo = total > 0 && idx === total - 1;

  hero.classList.remove("is-empty");
  hero.title = `${diaSemana}, ${Number(dd)} de ${mesNombre.toLowerCase()} de ${yyyy} (${diaObj.fecha})`;
  mesEl.textContent = mesNombre.slice(0, 3);
  diaEl.textContent = dd;
  anioEl.textContent = yyyy;
  fechaEl.textContent = diaSemana || diaObj.fecha;
  posEl.textContent = total > 0 && idx >= 0 ? `Día ${idx + 1} de ${total} registrados` : "";
  chipUltimo.classList.toggle("is-hidden", !esUltimo);
  btnUltimo.classList.toggle("is-hidden", esUltimo || total === 0);
}

export function poblarSelectoresDia() {
  const mesSel = document.getElementById("dia-mes-selector");
  const diaSel = document.getElementById("dia-selector");
  const irInput = document.getElementById("dia-ir-fecha");
  const btnAnt = document.getElementById("btn-dia-anterior");
  const btnSig = document.getElementById("btn-dia-siguiente");

  if (!state.dias.length) {
    mesSel.innerHTML = `<option value="">Sin meses</option>`;
    mesSel.disabled = true;
    diaSel.innerHTML = `<option value="">Sin reportes disponibles</option>`;
    diaSel.disabled = true;
    if (irInput) {
      irInput.value = "";
      irInput.disabled = true;
    }
    if (btnAnt) btnAnt.disabled = true;
    if (btnSig) btnSig.disabled = true;
    renderFechaHero(null);
    return;
  }

  mesSel.disabled = false;
  diaSel.disabled = false;
  if (irInput) irInput.disabled = false;

  const diaObjActual =
    state.dias.find((d) => d.fecha === state.diaSeleccionado) ||
    state.dias[state.dias.length - 1];
  state.diaSeleccionado = diaObjActual.fecha;
  state.diaMesSeleccionado = mesClaveDeDia(diaObjActual);

  // Agrupar meses manteniendo orden más reciente primero
  const mesesMap = new Map();
  for (let i = state.dias.length - 1; i >= 0; i--) {
    const d = state.dias[i];
    const mk = mesClaveDeDia(d);
    if (!mesesMap.has(mk)) mesesMap.set(mk, []);
    mesesMap.get(mk).push(d);
  }

  mesSel.innerHTML = Array.from(mesesMap.entries())
    .map(([mk, lista]) => {
      const label = `${fmtMesClave(mk)} · ${lista.length} ${lista.length === 1 ? "día" : "días"}`;
      return `<option value="${escapeHtml(mk)}">${escapeHtml(label)}</option>`;
    })
    .join("");
  mesSel.value = state.diaMesSeleccionado;

  const diasDelMes = mesesMap.get(state.diaMesSeleccionado) || [];
  diaSel.innerHTML = diasDelMes
    .map((d) => {
      // Solo día y día de la semana: mes/año ya están en el selector de mes y el resumen va aparte.
      const etiqueta = `${String(d.fecha).slice(0, 2)} · ${diaSemanaDmy(d.fecha, d.dia_semana)}`;
      return `<option value="${escapeHtml(d.fecha)}">${escapeHtml(etiqueta)}</option>`;
    })
    .join("");
  diaSel.value = state.diaSeleccionado;

  if (irInput) {
    // Se deja vacío para no repetir la fecha ya destacada; solo se acota al rango registrado.
    const primero = state.dias[0];
    const ultimo = state.dias[state.dias.length - 1];
    irInput.value = "";
    irInput.min = primero.fecha_iso || dmyToIso(primero.fecha);
    irInput.max = ultimo.fecha_iso || dmyToIso(ultimo.fecha);
  }

  const idxGlobal = state.dias.findIndex((d) => d.fecha === state.diaSeleccionado);
  const total = state.dias.length;
  if (btnAnt) {
    btnAnt.disabled = idxGlobal <= 0;
    const prev = idxGlobal > 0 ? state.dias[idxGlobal - 1] : null;
    btnAnt.title = prev ? `Día anterior: ${fmtFechaConDia(prev.fecha, prev.dia_semana)}` : "No hay un día registrado anterior";
  }
  if (btnSig) {
    btnSig.disabled = idxGlobal < 0 || idxGlobal >= total - 1;
    const sig = idxGlobal >= 0 && idxGlobal < total - 1 ? state.dias[idxGlobal + 1] : null;
    btnSig.title = sig ? `Día siguiente: ${fmtFechaConDia(sig.fecha, sig.dia_semana)}` : "No hay un día registrado siguiente";
  }
  renderFechaHero(diaObjActual, idxGlobal, total);
}

/**
 * Carga la lista de días y el reporte seleccionado.
 * Con `irAlUltimo` (al entrar a la pestaña) siempre se abre el último día procesado.
 */
export async function cargarDiasYReporte({ irAlUltimo = false } = {}) {
  try {
    const data = await apiJson("/api/dias");
    state.dias = data.dias || [];
    state.raws = data.raws || [];
    notificarBotonesReprocesar();
    const badgeDias = document.getElementById("tab-badge-dias");
    if (badgeDias) {
      badgeDias.textContent = String(state.dias.length);
      badgeDias.classList.toggle("is-hidden", state.dias.length === 0);
    }
    if (!state.dias.length) {
      state.diaSeleccionado = "";
      state.diaMesSeleccionado = "";
      state.diaReporteActual = null;
      state.diaTodosRegistros = [];
      poblarSelectoresDia();
      actualizarControlesDia();
      document.getElementById("dia-contenido").innerHTML = `
        <div class="card">
          <p class="empty-state">Aún no hay reportes generados en <code>reportes/</code>. Sube un informe en la primera pestaña.</p>
        </div>
      `;
      return;
    }

    const ultimoDia = state.dias[state.dias.length - 1].fecha;
    if (irAlUltimo && state.diaSeleccionado !== ultimoDia) {
      state.diaPagina = 1;
      state.diaAuditPagina = 1;
    }
    const existeActual = state.dias.some((d) => d.fecha === state.diaSeleccionado);
    if (irAlUltimo || !existeActual) {
      state.diaSeleccionado = ultimoDia;
    }

    poblarSelectoresDia();
    await cargarReporteDia({ recargarTodos: true });
  } catch (err) {
    showToast(`Error al cargar días: ${err.message}`, "error");
  }
}

export function actualizarControlesDia() {
  const rep = state.diaReporteActual;
  const tieneDia = Boolean(state.diaSeleccionado && rep);
  document.getElementById("btn-dia-abrir-reporte").disabled = !tieneDia;
  document.getElementById("btn-dia-copiar-af").disabled = !tieneDia;
  document.getElementById("btn-dia-copiar-ausentes").disabled = !tieneDia;
  const btnRaw = document.getElementById("btn-dia-abrir-raw");
  const btnRep = document.getElementById("btn-dia-reprocesar");
  const btnToggleRep = document.getElementById("btn-dia-toggle-reprocesar");
  const repBar = document.getElementById("dia-reprocesar-bar");
  const btnFuera = document.getElementById("btn-dia-ir-fuera-lista");
  const badgeFuera = document.getElementById("dia-badge-fuera-lista");
  const tieneRaw = Boolean(rep && rep.tiene_raw);

  btnRaw.disabled = !tieneRaw;
  btnRaw.title = tieneRaw ? "Abrir archivo raw original" : "No hay archivo raw guardado para este día";
  btnRep.disabled = !tieneRaw;
  btnRep.title = tieneRaw ? "Re-evaluar el archivo raw con el nuevo mínimo" : "No hay archivo raw para reprocesar";

  if (btnToggleRep) {
    btnToggleRep.disabled = !tieneRaw;
    btnToggleRep.title = tieneRaw
      ? "Mostrar u ocultar opciones para recalcular este día"
      : "No hay archivo raw para reprocesar";
    if (!tieneRaw && repBar) {
      repBar.classList.add("is-hidden");
      btnToggleRep.setAttribute("aria-expanded", "false");
    }
  }

  if (btnFuera && badgeFuera) {
    const fueraLista = tieneRaw && Array.isArray(rep.fuera_de_lista) ? rep.fuera_de_lista : [];
    const cantFuera = fueraLista.length;
    badgeFuera.textContent = String(cantFuera);
    btnFuera.disabled = !tieneRaw;
    btnFuera.classList.toggle("has-items", tieneRaw && cantFuera > 0);
    btnFuera.title = tieneRaw
      ? `Ir a 'En Meet pero fuera de lista.csv' (${cantFuera})`
      : "No hay archivo raw asociado para auditar correos fuera de lista";
  }

  const resumenEl = document.getElementById("dia-toolbar-resumen");
  if (resumenEl) {
    if (!tieneDia) {
      resumenEl.classList.add("is-empty");
      resumenEl.innerHTML = `<span class="muted">Sin reporte seleccionado</span>`;
    } else {
      const sum = rep.resumen || {};
      const pctNum = Number(sum.porcentaje) || 0;
      const pctCls = pctNum >= 80 ? "pct-alta" : pctNum >= 60 ? "pct-media" : "pct-baja";
      const minMin = Number(rep.minimo_considerado ?? state.config.minimo_defecto ?? 155);
      const minCorto = fmtMinutos(minMin);
      const totalEst = Number(sum.total) || 0;
      const asist = Number(sum.asistencias) || 0;
      const falt = Number(sum.faltas) || 0;
      const justif = Number(sum.justificados) || 0;
      const casi = Number(sum.casi_llego) || 0;

      resumenEl.classList.remove("is-empty");
      resumenEl.innerHTML = `
        <div class="dia-live-pct ${pctCls}" title="Porcentaje de asistencia">${escapeHtml(sum.porcentaje ?? 0)}%</div>
        <div class="dia-live-metrics">
          <div class="dia-live-badges">
            <span class="badge badge-a">${asist} A</span>
            <span class="badge badge-f">${falt} F</span>
            ${justif > 0 ? `<span class="badge badge-j">${justif} J</span>` : ""}
            ${casi > 0 ? `<span class="badge badge-casi">${casi} casi</span>` : ""}
          </div>
          <div class="dia-live-sub">Mín. ${escapeHtml(minCorto)} · ${totalEst} est.</div>
        </div>
      `;
    }
  }

  actualizarStickyDia();
}

export function irAFueraDeListaDia() {
  const auditEl = document.getElementById("dia-audit-fuera-lista");
  if (!auditEl) {
    showToast("No hay auditoría fuera de lista para este día.", "info");
    return;
  }
  auditEl.open = true;

  const topbar = document.querySelector(".topbar");
  const toolbarCard = document.getElementById("dia-toolbar-card");
  const topbarH = topbar ? topbar.getBoundingClientRect().height : 0;
  const stickyCardH =
    toolbarCard && window.getComputedStyle(toolbarCard).position === "sticky"
      ? toolbarCard.getBoundingClientRect().height
      : 0;
  const offset = topbarH + stickyCardH + 16;
  const y = auditEl.getBoundingClientRect().top + window.scrollY - offset;
  window.scrollTo({ top: Math.max(0, y), behavior: "smooth" });

  auditEl.classList.remove("is-highlighted");
  void auditEl.offsetWidth;
  auditEl.classList.add("is-highlighted");
  if (_auditHighlightTimer) clearTimeout(_auditHighlightTimer);
  _auditHighlightTimer = setTimeout(() => {
    auditEl.classList.remove("is-highlighted");
  }, 1600);

  const summary = auditEl.querySelector("summary");
  if (summary && typeof summary.focus === "function") {
    summary.focus({ preventScroll: true });
  }
}

export async function cargarReporteDia({ recargarTodos = false } = {}) {
  const cont = document.getElementById("dia-contenido");
  if (!state.diaSeleccionado) return;
  const seq = ++_diaReqSeq;

  const params = new URLSearchParams({
    fecha: state.diaSeleccionado,
    margen_casi: String(state.config.margen_casi_defecto ?? 10),
    minimo_ref: String(state.config.minimo_defecto ?? 155),
  });
  if (state.diaEstadoFiltro) params.set("estado", state.diaEstadoFiltro);
  if (state.diaBusqueda.trim()) params.set("q", state.diaBusqueda.trim());

  try {
    const rep = await apiJson(`/api/reporte?${params.toString()}`);
    if (seq !== _diaReqSeq) return;
    state.diaReporteActual = rep;

    if (!state.diaEstadoFiltro && !state.diaBusqueda.trim()) {
      state.diaTodosRegistros = rep.registros || [];
    } else if (recargarTodos) {
      const fullParams = new URLSearchParams({
        fecha: state.diaSeleccionado,
        margen_casi: String(state.config.margen_casi_defecto ?? 10),
        minimo_ref: String(state.config.minimo_defecto ?? 155),
      });
      const fullRep = await apiJson(`/api/reporte?${fullParams.toString()}`);
      if (seq !== _diaReqSeq) return;
      state.diaTodosRegistros = fullRep.registros || [];
    }

    actualizarControlesDia();
    renderDiaContenido();
  } catch (err) {
    if (seq !== _diaReqSeq) return;
    state.diaTodosRegistros = [];
    state.diaReporteActual = null;
    actualizarControlesDia();
    cont.innerHTML = `<div class="card"><p class="empty-state">${escapeHtml(err.message)}</p></div>`;
  }
}

export function renderDiaTablaHtml(rep) {
  const registros = (rep && rep.registros) || [];
  if (!registros.length) {
    return renderTablaAsistenciaHtml([], {
      mostrarAccionEditar: true,
      contexto: "dia",
      fecha: rep ? rep.fecha : "",
    });
  }

  const pag = paginarArray(registros, state.diaPagina, state.diaPorPagina);
  state.diaPagina = pag.pagina;

  const tablaHtml = renderTablaAsistenciaHtml(pag.items, {
    mostrarAccionEditar: true,
    contexto: "dia",
    fecha: rep.fecha,
    inicioIndice: pag.inicio,
  });
  const paginacionHtml = renderPaginacionHtml(
    pag.pagina,
    pag.totalPaginas,
    pag.total,
    pag.inicio,
    pag.fin,
    "dia-tabla",
    false
  );
  return `${tablaHtml}${paginacionHtml}`;
}

export function renderDiaTablaRegion() {
  const region = document.getElementById("dia-tabla-region");
  if (!region || !state.diaReporteActual) return;
  region.innerHTML = renderDiaTablaHtml(state.diaReporteActual);
}

export function renderDiaContenido() {
  const cont = document.getElementById("dia-contenido");
  const rep = state.diaReporteActual;
  if (!rep) return;

  const sum = rep.resumen || {};
  const pills = [
    { id: "", label: `Todos (${sum.total ?? 0})` },
    { id: "A", label: `A (${sum.asistencias ?? 0})` },
    { id: "F", label: `F (${sum.faltas ?? 0})` },
    { id: "J", label: `J (${sum.justificados ?? 0})` },
    { id: "CASI", label: `Casi llegó (${sum.casi_llego ?? 0})` },
  ];

  const minimoFmt = rep.minimo_considerado_fmt || sum.minimo_considerado_fmt || `${fmtMinutos(state.config.minimo_defecto ?? 155)} (${state.config.minimo_defecto ?? 155} min)`;
  const minimoNota = rep.minimo_estimado
    ? Number(rep.minimo_considerado) === Number(state.config.minimo_defecto)
      ? " (referencia por defecto)"
      : " (estimado)"
    : "";

  cont.innerHTML = `
    <div class="card card-elevated">
      <div class="card-header">
        <div>
          <h2>Reporte del ${escapeHtml(fmtFechaConDia(rep.fecha, rep.dia_semana))}</h2>
          <div class="reporte-meta-row">
            <span class="muted">Archivo: <code>${escapeHtml(rep.archivo_reporte)}</code>${rep.archivo_raw ? ` · Raw: <code>${escapeHtml(rep.archivo_raw)}</code>` : " · Sin raw asociado"}</span>
            <span class="reporte-minimo-pill">Tiempo mínimo considerado: <strong>${escapeHtml(minimoFmt)}</strong>${escapeHtml(minimoNota)}</span>
          </div>
        </div>
        <span class="badge badge-neutral" id="dia-contador-filtrados">Mostrando ${escapeHtml(sum.filtrados ?? 0)} de ${escapeHtml(sum.total ?? 0)}</span>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Total</div>
          <div class="kpi-value">${escapeHtml(sum.total)}</div>
        </div>
        <div class="kpi-card kpi-a">
          <div class="kpi-label">Asistencias (A)</div>
          <div class="kpi-value">${escapeHtml(sum.asistencias)}</div>
        </div>
        <div class="kpi-card kpi-f">
          <div class="kpi-label">Faltas (F)</div>
          <div class="kpi-value">${escapeHtml(sum.faltas)}</div>
        </div>
        <div class="kpi-card kpi-j">
          <div class="kpi-label">Justificados (J)</div>
          <div class="kpi-value">${escapeHtml(sum.justificados)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">% Asistencia</div>
          <div class="kpi-value">${escapeHtml(sum.porcentaje)}%</div>
        </div>
        <div class="kpi-card kpi-casi">
          <div class="kpi-label">Casi llegó</div>
          <div class="kpi-value">${escapeHtml(sum.casi_llego)}</div>
        </div>
      </div>

      <div class="filter-bar control-pod">
        <div class="filter-search">
          <input type="search" id="dia-buscar-input" value="${escapeHtml(state.diaBusqueda)}" placeholder="Buscar por apellidos, nombres, correo u observación...">
        </div>
        <div class="dia-filter-right">
          <div class="pill-group" role="group" aria-label="Filtrar por estado">
            ${pills
              .map(
                (p) =>
                  `<button type="button" class="pill-btn ${state.diaEstadoFiltro === p.id ? "is-active" : ""}" data-estado="${escapeHtml(p.id)}">${escapeHtml(p.label)}</button>`
              )
              .join("")}
          </div>
          <label class="dia-page-size">
            <span>Por página</span>
            <select id="dia-por-pagina">
              ${renderOpcionesPorPaginaHtml(state.diaPorPagina)}
            </select>
          </label>
        </div>
      </div>

      <div id="dia-tabla-region">
        ${renderDiaTablaHtml(rep)}
      </div>

      <div id="dia-audit-region">
        ${
          rep.tiene_raw
            ? renderAuditFueraDeLista(
                rep.fuera_de_lista,
                state.diaOcultarMonitores,
                "switch-monitores-dia",
                "dia-audit-fuera-lista",
                { pagina: state.diaAuditPagina, porPagina: state.diaAuditPorPagina, scope: "dia-audit" }
              )
            : ""
        }
      </div>
    </div>
  `;

  const searchInput = document.getElementById("dia-buscar-input");
  if (searchInput) {
    searchInput.addEventListener(
      "input",
      debounce((e) => {
        state.diaBusqueda = e.target.value;
        state.diaPagina = 1;
        actualizarSoloTablaDia();
      }, 160)
    );
  }
}

export async function actualizarSoloTablaDia() {
  if (!state.diaSeleccionado) return;
  const seq = ++_diaReqSeq;
  const params = new URLSearchParams({
    fecha: state.diaSeleccionado,
    margen_casi: String(state.config.margen_casi_defecto ?? 10),
    minimo_ref: String(state.config.minimo_defecto ?? 155),
  });
  if (state.diaEstadoFiltro) params.set("estado", state.diaEstadoFiltro);
  if (state.diaBusqueda.trim()) params.set("q", state.diaBusqueda.trim());
  try {
    const rep = await apiJson(`/api/reporte?${params.toString()}`);
    if (seq !== _diaReqSeq) return;
    state.diaReporteActual = rep;
    const contador = document.getElementById("dia-contador-filtrados");
    if (contador && rep.resumen) {
      contador.textContent = `Mostrando ${rep.resumen.filtrados ?? 0} de ${rep.resumen.total ?? 0}`;
    }
    renderDiaTablaRegion();
  } catch (err) {
    if (seq !== _diaReqSeq) return;
    showToast(err.message, "error");
  }
}

export function reprocesarDiaActual() {
  return conGuardia("reprocesar", reprocesarDiaActualInterno, document.getElementById("btn-dia-reprocesar")).finally(
    actualizarControlesDia
  );
}

export async function reprocesarDiaActualInterno() {
  if (!state.diaSeleccionado || !state.diaReporteActual?.tiene_raw) return;
  const minimo = leerMinimoDeInputs("dia-reprocesar-horas", "dia-reprocesar-minutos");
  if (minimo < 1) {
    showToast("El tiempo mínimo para reprocesar debe ser al menos 1 minuto.", "error");
    return;
  }

  const justificados = state.diaReporteActual?.resumen?.justificados || 0;
  const avisoJustificados = justificados > 0
    ? `<p>Este día tiene <strong>${justificados}</strong> registro(s) justificado(s) (<code>J</code>). <strong>No se modificarán las asistencias justificadas ni sus observaciones.</strong></p>`
    : `<p class="muted">Las asistencias justificadas (<code>J</code>) y sus observaciones no se modifican al reprocesar.</p>`;
  const ok = await pedirConfirmacion({
    titulo: "Reprocesar día",
    mensajeHtml: `<p>Se volverá a evaluar el día <strong>${escapeHtml(fmtFechaConDia(state.diaSeleccionado))}</strong> desde el archivo <code>raw/</code> con un mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong>.</p>${avisoJustificados}<p>¿Deseas continuar?</p>`,
    textoBoton: "Reprocesar",
  });
  if (!ok) return;

  try {
    const res = await apiJson("/api/reprocesar", {
      method: "POST",
      body: { fecha: state.diaSeleccionado, minimo },
    });
    const extraJust = res.preservados_justificados
      ? ` · ${res.preservados_justificados} justificado(s) conservado(s)`
      : "";
    showToast(`Día ${fmtFechaConDia(state.diaSeleccionado)} reprocesado con mínimo de ${fmtMinutos(minimo)}${extraJust}.`, "success");
    await cargarDiasYReporte();
  } catch (err) {
    showToast(err.message, "error");
  }
}

export async function cargarDiasYReporteSilencioso() {
  await actualizarBadgeDias();
}

export async function actualizarBadgeDias() {
  try {
    const data = await apiJson("/api/dias");
    const dias = data.dias || [];
    state.dias = dias;
    state.raws = data.raws || [];
    notificarBotonesReprocesar();
    const badgeDias = document.getElementById("tab-badge-dias");
    if (badgeDias) {
      badgeDias.textContent = String(dias.length);
      badgeDias.classList.toggle("is-hidden", dias.length === 0);
    }
  } catch (_e) {
    // Ignorar en precarga silenciosa
  }
}


export function registrarEventosDia() {
  document.getElementById("dia-mes-selector").addEventListener("change", (e) => {
    const mesClave = e.target.value;
    const diasMes = state.dias.filter((d) => mesClaveDeDia(d) === mesClave);
    if (diasMes.length) {
      state.diaMesSeleccionado = mesClave;
      state.diaSeleccionado = diasMes[diasMes.length - 1].fecha;
      state.diaPagina = 1;
      state.diaAuditPagina = 1;
      poblarSelectoresDia();
      cargarReporteDia({ recargarTodos: true });
    }
  });
  document.getElementById("dia-selector").addEventListener("change", (e) => {
    state.diaSeleccionado = e.target.value;
    state.diaPagina = 1;
    state.diaAuditPagina = 1;
    poblarSelectoresDia();
    cargarReporteDia({ recargarTodos: true });
  });
  document.getElementById("btn-dia-anterior").addEventListener("click", () => {
    const idx = state.dias.findIndex((d) => d.fecha === state.diaSeleccionado);
    if (idx > 0) {
      state.diaSeleccionado = state.dias[idx - 1].fecha;
      state.diaPagina = 1;
      state.diaAuditPagina = 1;
      poblarSelectoresDia();
      cargarReporteDia({ recargarTodos: true });
    }
  });
  document.getElementById("btn-dia-siguiente").addEventListener("click", () => {
    const idx = state.dias.findIndex((d) => d.fecha === state.diaSeleccionado);
    if (idx >= 0 && idx < state.dias.length - 1) {
      state.diaSeleccionado = state.dias[idx + 1].fecha;
      state.diaPagina = 1;
      state.diaAuditPagina = 1;
      poblarSelectoresDia();
      cargarReporteDia({ recargarTodos: true });
    }
  });
  document.getElementById("btn-dia-ir-ultimo").addEventListener("click", () => {
    if (!state.dias.length) return;
    state.diaSeleccionado = state.dias[state.dias.length - 1].fecha;
    state.diaPagina = 1;
    state.diaAuditPagina = 1;
    poblarSelectoresDia();
    cargarReporteDia({ recargarTodos: true });
  });
  document.getElementById("dia-ir-fecha").addEventListener("change", (e) => {
    const iso = e.target.value;
    if (!iso) return;
    const dmy = isoToDmy(iso);
    const encontrado = state.dias.find((d) => d.fecha === dmy);
    if (encontrado) {
      state.diaSeleccionado = encontrado.fecha;
      state.diaPagina = 1;
      state.diaAuditPagina = 1;
      poblarSelectoresDia();
      cargarReporteDia({ recargarTodos: true });
    } else {
      showToast(`No hay reporte registrado para el ${fmtFechaConDia(dmy)}.`, "warning");
      e.target.value = "";
    }
  });
  document.getElementById("btn-dia-abrir-reporte").addEventListener("click", () => {
    if (state.diaSeleccionado) abrirEnSistema("reporte", state.diaSeleccionado);
  });
  document.getElementById("btn-dia-abrir-raw").addEventListener("click", () => {
    if (state.diaSeleccionado) abrirEnSistema("raw", state.diaSeleccionado);
  });
  document.getElementById("btn-dia-copiar-af").addEventListener("click", () => {
    const regs = state.diaTodosRegistros;
    if (!regs.length) return;
    const texto = regs.map((r) => r.asistencia).join("\n");
    copiarAlPortapapeles(texto, `Columna A/F copiada (${regs.length} filas).`);
  });
  document.getElementById("btn-dia-copiar-ausentes").addEventListener("click", () => {
    const aus = state.diaTodosRegistros.filter((r) => r.asistencia === "F");
    if (!aus.length) {
      showToast("No hay estudiantes ausentes en este día.", "info");
      return;
    }
    const texto = aus
      .map((r) => `${r.apellidos}, ${r.nombres} — ${r.correo} (${r.permanencia})`)
      .join("\n");
    copiarAlPortapapeles(texto, `${aus.length} ausente(s) copiado(s).`);
  });
  document.getElementById("btn-dia-ir-fuera-lista").addEventListener("click", irAFueraDeListaDia);
  document.getElementById("btn-dia-toggle-reprocesar").addEventListener("click", () => {
    const bar = document.getElementById("dia-reprocesar-bar");
    const btn = document.getElementById("btn-dia-toggle-reprocesar");
    if (!bar || !btn) return;
    const oculto = bar.classList.toggle("is-hidden");
    btn.setAttribute("aria-expanded", oculto ? "false" : "true");
    actualizarStickyDia();
  });
  document.getElementById("dia-reprocesar-horas").addEventListener("input", actualizarResumenMinimoReprocesar);
  document.getElementById("dia-reprocesar-minutos").addEventListener("input", actualizarResumenMinimoReprocesar);
  document.getElementById("btn-dia-reprocesar").addEventListener("click", reprocesarDiaActual);

  document.getElementById("dia-contenido").addEventListener("click", (e) => {
    const pill = e.target.closest(".pill-btn[data-estado]");
    if (pill) {
      state.diaEstadoFiltro = pill.dataset.estado;
      state.diaPagina = 1;
      const group = pill.closest(".pill-group");
      if (group) {
        group.querySelectorAll(".pill-btn[data-estado]").forEach((btn) => {
          btn.classList.toggle("is-active", btn === pill);
        });
      }
      actualizarSoloTablaDia();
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
