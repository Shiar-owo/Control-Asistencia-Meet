/** Pestaña 3: Consulta por estudiante e historial día por día. */

import { apiJson } from "../api.js";
import { state } from "../state.js";
import { showToast } from "../ui/toast.js";
import {
  badgeEstadoHtml,
  debounce,
  escapeHtml,
  fmtFechaConDia,
  fmtMinutos,
  normTexto,
} from "../utils/formato.js";
import {
  desplazarAlInicioDe,
  paginarArray,
  renderOpcionesPorPaginaHtml,
  renderPaginacionHtml,
} from "../utils/paginacion.js";

export function obtenerEstudiantesSidebarFiltrados() {
  if (!state.estSoloFaltas) return state.estudiantesLista;
  return state.estudiantesLista.filter((est) => Number(est.faltas) > 0);
}

export function ubicarPaginaEstudiante(correo) {
  if (!correo) return;
  const filtrados = obtenerEstudiantesSidebarFiltrados();
  const idx = filtrados.findIndex(
    (est) => normTexto(est.correo) === normTexto(correo)
  );
  if (idx >= 0) {
    state.estPagina = Math.floor(idx / state.estPorPagina) + 1;
  }
}

export async function cargarEstudiantesSidebar() {
  const q = document.getElementById("est-buscar").value.trim();
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  const cont = document.getElementById("est-lista-resultados");

  try {
    const data = await apiJson(`/api/estudiantes?${params.toString()}`);
    state.estudiantesLista = data.estudiantes || [];
    if (state.estudianteSeleccionadoCorreo) {
      ubicarPaginaEstudiante(state.estudianteSeleccionadoCorreo);
    }
    renderEstudiantesSidebar();
  } catch (err) {
    cont.innerHTML = `<p class="empty-state">${escapeHtml(err.message)}</p>`;
    const pagEl = document.getElementById("est-lista-paginacion");
    if (pagEl) pagEl.classList.add("is-hidden");
  }
}

export function renderEstudiantesSidebar() {
  const cont = document.getElementById("est-lista-resultados");
  const resumenEl = document.getElementById("est-lista-resumen");
  const pagEl = document.getElementById("est-lista-paginacion");
  const filtrados = obtenerEstudiantesSidebarFiltrados();
  const total = filtrados.length;

  if (resumenEl) {
    resumenEl.textContent = `${total} estudiante${total === 1 ? "" : "s"}`;
  }

  if (!total) {
    cont.innerHTML = `<p class="empty-state">${
      state.estSoloFaltas
        ? "No hay estudiantes con faltas para este criterio."
        : "No se encontraron estudiantes."
    }</p>`;
    if (pagEl) {
      pagEl.innerHTML = "";
      pagEl.classList.add("is-hidden");
    }
    return;
  }

  const totalPaginas = Math.max(1, Math.ceil(total / state.estPorPagina));
  state.estPagina = Math.min(Math.max(1, state.estPagina), totalPaginas);
  const inicio = (state.estPagina - 1) * state.estPorPagina;
  const fin = Math.min(total, inicio + state.estPorPagina);
  const paginaItems = filtrados.slice(inicio, fin);

  cont.innerHTML = paginaItems
    .map((est) => {
      const selected =
        normTexto(est.correo) === normTexto(state.estudianteSeleccionadoCorreo);
      const alertaBadge = est.alerta_faltas
        ? `<span class="badge badge-casi">Alerta</span>`
        : "";
      const inactivoBadge = est.activo === false
        ? `<span class="badge badge-neutral">Inactivo</span>`
        : "";
      return `
        <button type="button" class="est-item-btn ${selected ? "is-selected" : ""}" data-correo="${escapeHtml(est.correo)}">
          <span class="est-item-name">${escapeHtml(est.apellidos)}, ${escapeHtml(est.nombres)}</span>
          <span class="est-item-mail mono-text">${escapeHtml(est.correo)}</span>
          <span class="est-item-badges">
            <span class="badge badge-neutral">${escapeHtml(est.porcentaje)}%</span>
            <span class="badge badge-a">${escapeHtml(est.asistencias)} A</span>
            <span class="badge badge-f">${escapeHtml(est.faltas)} F</span>
            ${est.justificados ? `<span class="badge badge-j">${escapeHtml(est.justificados)} J</span>` : ""}
            ${inactivoBadge}
            ${alertaBadge}
          </span>
        </button>
      `;
    })
    .join("");

  if (pagEl) {
    if (totalPaginas > 1) {
      pagEl.innerHTML = renderPaginacionHtml(
        state.estPagina,
        totalPaginas,
        total,
        inicio,
        fin,
        "est-sidebar",
        true
      );
      pagEl.classList.remove("is-hidden");
    } else {
      pagEl.innerHTML = "";
      pagEl.classList.add("is-hidden");
    }
  }
}

export async function seleccionarEstudiante(correo) {
  const cambioEstudiante =
    normTexto(correo) !== normTexto(state.estudianteSeleccionadoCorreo);
  state.estudianteSeleccionadoCorreo = correo;
  if (cambioEstudiante) {
    state.estHistPagina = 1;
  }
  ubicarPaginaEstudiante(correo);
  renderEstudiantesSidebar();
  const cont = document.getElementById("est-detalle");

  try {
    const params = new URLSearchParams({ correo });
    const data = await apiJson(`/api/estudiante?${params.toString()}`);
    state.estudianteDetalle = data;
    renderEstudianteDetalle();
  } catch (err) {
    cont.innerHTML = `<div class="card"><p class="empty-state">${escapeHtml(err.message)}</p></div>`;
  }
}

export function renderEstudianteDetalle() {
  const cont = document.getElementById("est-detalle");
  const data = state.estudianteDetalle;
  if (!data || !data.estudiante) return;

  const est = data.estudiante;
  const hist = data.historial || [];
  const total = hist.length;
  const asistencias = hist.filter((h) => h.asistencia === "A").length;
  const faltas = hist.filter((h) => h.asistencia === "F").length;
  const justificados = hist.filter((h) => h.asistencia === "J").length;
  const pct = total ? ((asistencias / total) * 100).toFixed(1) : "0.0";
  const pctJust = total ? (((asistencias + justificados) / total) * 100).toFixed(1) : "0.0";
  const promMin = total
    ? hist.reduce((acc, h) => acc + (Number(h.minutos) || 0), 0) / total
    : 0;

  // Alerta del backend (racha>=2 o faltas>=3); si el estudiante no está en la lista lateral, se replica la regla.
  const estLista = state.estudiantesLista.find(
    (x) => normTexto(x.correo) === normTexto(est.correo)
  );
  let alertaDetalle;
  if (estLista && typeof estLista.alerta_faltas === "boolean") {
    alertaDetalle = estLista.alerta_faltas;
  } else {
    // hist viene ordenado de más reciente a más antigua: la racha actual son las "F" consecutivas al inicio.
    let rachaActual = 0;
    for (const h of hist) {
      if (h.asistencia === "F") rachaActual += 1;
      else break;
    }
    alertaDetalle = rachaActual >= 2 || faltas >= 3;
  }

  const histFiltrado = state.estHistFiltro
    ? hist.filter((h) => h.asistencia === state.estHistFiltro)
    : hist;
  const pagHist = paginarArray(histFiltrado, state.estHistPagina, state.estHistPorPagina);
  state.estHistPagina = pagHist.pagina;
  const totalFiltrado = pagHist.total;
  const totalPaginas = pagHist.totalPaginas;
  const inicio = pagHist.inicio;
  const fin = pagHist.fin;
  const histPagina = pagHist.items;

  let contenidoTablaHtml = "";
  if (!total) {
    contenidoTablaHtml = `<p class="empty-state">Este estudiante aún no tiene sesiones registradas en los reportes.</p>`;
  } else if (!totalFiltrado) {
    const msgVacio =
      state.estHistFiltro === "F"
        ? "Este estudiante no registra faltas."
        : "No hay sesiones registradas para el filtro seleccionado.";
    contenidoTablaHtml = `<p class="empty-state">${msgVacio}</p>`;
  } else {
    contenidoTablaHtml = `
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Fecha</th>
              <th>Permanencia</th>
              <th>Asistencia</th>
              <th>Observaciones</th>
              <th>Acción</th>
            </tr>
          </thead>
          <tbody>
            ${histPagina
              .map(
                (h) => `
              <tr>
                <td class="num"><strong>${escapeHtml(fmtFechaConDia(h.fecha, h.dia_semana))}</strong></td>
                <td class="num">${escapeHtml(h.permanencia)}</td>
                <td>${badgeEstadoHtml(h.asistencia)}</td>
                <td>${escapeHtml(h.observaciones || "")}</td>
                <td>
                  <button type="button" class="btn btn-secondary btn-xs btn-editar-registro"
                    data-ctx="estudiante"
                    data-fecha="${escapeHtml(h.fecha)}"
                    data-correo="${escapeHtml(est.correo)}"
                    data-apellidos="${escapeHtml(est.apellidos)}"
                    data-nombres="${escapeHtml(est.nombres)}"
                    data-estado="${escapeHtml(h.asistencia)}"
                    data-obs="${escapeHtml(h.observaciones || "")}"
                    data-perm="${escapeHtml(h.permanencia)}">
                    Editar / Justificar
                  </button>
                </td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
      ${renderPaginacionHtml(
        state.estHistPagina,
        totalPaginas,
        totalFiltrado,
        inicio,
        fin,
        "est-hist",
        false
      )}
    `;
  }

  const toolbarHistorialHtml = total
    ? `
      <div class="est-historial-toolbar deck-strip">
        <div class="pill-group" role="group" aria-label="Filtrar historial del estudiante">
          <button type="button" class="pill-btn ${state.estHistFiltro === "" ? "is-active" : ""}" data-est-hist-estado="">
            Todas (${total})
          </button>
          <button type="button" class="pill-btn ${state.estHistFiltro === "F" ? "is-active" : ""}" data-est-hist-estado="F">
            Solo faltas (${faltas})
          </button>
          <button type="button" class="pill-btn ${state.estHistFiltro === "A" ? "is-active" : ""}" data-est-hist-estado="A">
            Asistencias (${asistencias})
          </button>
          <button type="button" class="pill-btn ${state.estHistFiltro === "J" ? "is-active" : ""}" data-est-hist-estado="J">
            Justificados (${justificados})
          </button>
        </div>
        <label class="est-hist-size">
          <span>Por página</span>
          <select id="est-hist-por-pagina">
            ${renderOpcionesPorPaginaHtml(state.estHistPorPagina)}
          </select>
        </label>
      </div>
    `
    : "";

  const iniAp = String(est.apellidos || "").trim().charAt(0).toUpperCase();
  const iniNom = String(est.nombres || "").trim().charAt(0).toUpperCase();
  const iniciales = `${iniAp}${iniNom}` || "?";

  cont.innerHTML = `
    <div class="card section-hero-card">
      <div class="card-header">
        <div class="card-title-row">
          <span class="est-avatar-badge" aria-hidden="true">${escapeHtml(iniciales)}</span>
          <div>
            <h2>${escapeHtml(est.apellidos)}, ${escapeHtml(est.nombres)}</h2>
            <p class="muted mono-text">${escapeHtml(est.correo)}</p>
          </div>
        </div>
        <div class="badges-inline">
          ${
            est.activo === false
              ? `<span class="badge badge-neutral">Inactivo</span>`
              : ""
          }
          ${
            alertaDetalle
              ? `<span class="badge badge-casi">Alerta: ${faltas} faltas</span>`
              : ""
          }
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card kpi-a">
          <div class="kpi-label">Asistencias (A)</div>
          <div class="kpi-value">${asistencias}</div>
        </div>
        <div class="kpi-card kpi-f">
          <div class="kpi-label">Faltas (F)</div>
          <div class="kpi-value">${faltas}</div>
        </div>
        <div class="kpi-card kpi-j">
          <div class="kpi-label">Justificados (J)</div>
          <div class="kpi-value">${justificados}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">% Asistencia</div>
          <div class="kpi-value">${pct}%</div>
          <div class="progress-track" aria-hidden="true">
            <div class="progress-fill" style="width: ${Math.max(0, Math.min(100, Number(pct) || 0))}%"></div>
          </div>
          <div class="muted">${pctJust}% c/ justif.</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Permanencia prom.</div>
          <div class="kpi-value">${escapeHtml(fmtMinutos(promMin))}</div>
        </div>
      </div>

      ${toolbarHistorialHtml}
      ${contenidoTablaHtml}
    </div>
  `;
}


export function registrarEventosEstudiante() {
  document.getElementById("btn-toggle-tema").addEventListener("click", () => {
    aplicarTema(state.tema === "dark" ? "light" : "dark", true);
  });
  document.getElementById("est-buscar").addEventListener(
    "input",
    debounce(() => {
      state.estPagina = 1;
      cargarEstudiantesSidebar();
    }, 180)
  );
  document.getElementById("est-solo-faltas").addEventListener("change", (e) => {
    state.estSoloFaltas = e.target.checked;
    state.estPagina = 1;
    renderEstudiantesSidebar();
  });
  document.getElementById("est-lista-resultados").addEventListener("click", (e) => {
    const btn = e.target.closest(".est-item-btn");
    if (btn && btn.dataset.correo) {
      seleccionarEstudiante(btn.dataset.correo);
    }
  });
  document.getElementById("est-lista-paginacion").addEventListener("click", (e) => {
    const btn = e.target.closest(".page-btn[data-page-scope='est-sidebar']");
    if (btn && !btn.disabled) {
      const page = Number(btn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.estPagina = page;
        renderEstudiantesSidebar();
      }
    }
  });
  document.getElementById("est-detalle").addEventListener("click", (e) => {
    const pill = e.target.closest(".pill-btn[data-est-hist-estado]");
    if (pill) {
      state.estHistFiltro = pill.dataset.estHistEstado;
      state.estHistPagina = 1;
      renderEstudianteDetalle();
      return;
    }
    const pageBtn = e.target.closest(".page-btn[data-page-scope='est-hist']");
    if (pageBtn && !pageBtn.disabled) {
      const page = Number(pageBtn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.estHistPagina = page;
        renderEstudianteDetalle();
        desplazarAlInicioDe(document.getElementById("est-detalle"));
      }
    }
  });
  document.getElementById("est-detalle").addEventListener("change", (e) => {
    if (e.target.id === "est-hist-por-pagina") {
      const val = Number(e.target.value);
      if ([0, 10, 25, 50, 100].includes(val)) {
        state.estHistPorPagina = val;
        state.estHistPagina = 1;
        renderEstudianteDetalle();
      }
    }
  });

}
