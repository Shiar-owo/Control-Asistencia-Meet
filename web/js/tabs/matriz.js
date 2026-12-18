/** Pestaña 4: Resumen, gráfica SVG de tendencia, matriz y consolidado. */

import { apiJson } from "../api.js";
import { irAEstudiante } from "../router.js";
import { state } from "../state.js";
import { showToast } from "../ui/toast.js";
import {
  debounce,
  escapeHtml,
  fmtFechaConDia,
  fmtMinutos,
  isoToDmy,
} from "../utils/formato.js";
import {
  desplazarAlInicioDe,
  paginarArray,
  renderOpcionesPorPaginaHtml,
  renderPaginacionHtml,
} from "../utils/paginacion.js";

export async function cargarResumenYMatriz() {
  const desdeIso = document.getElementById("matriz-desde").value;
  const hastaIso = document.getElementById("matriz-hasta").value;
  const q = document.getElementById("matriz-buscar").value.trim();
  const minFaltas = document.getElementById("matriz-min-faltas").value.trim();
  const minConsec = document.getElementById("matriz-min-consecutivas").value.trim();

  const desde = desdeIso ? isoToDmy(desdeIso) : "";
  const hasta = hastaIso ? isoToDmy(hastaIso) : "";

  const paramsMatriz = new URLSearchParams();
  if (desde) paramsMatriz.set("desde", desde);
  if (hasta) paramsMatriz.set("hasta", hasta);
  if (q) paramsMatriz.set("q", q);

  const paramsEst = new URLSearchParams();
  if (desde) paramsEst.set("desde", desde);
  if (hasta) paramsEst.set("hasta", hasta);
  if (q) paramsEst.set("q", q);
  if (minFaltas !== "") paramsEst.set("min_faltas", minFaltas);
  if (minConsec !== "") paramsEst.set("min_consecutivas", minConsec);

  try {
    const [matrizData, estData] = await Promise.all([
      apiJson(`/api/matriz?${paramsMatriz.toString()}`),
      apiJson(`/api/estudiantes?${paramsEst.toString()}`),
    ]);
    state.matrizData = matrizData;
    state.matrizEstudiantes = estData.estudiantes || [];

    const rangoInfo = document.getElementById("matriz-rango-info");
    if (estData.dias_analizados > 0) {
      rangoInfo.textContent = `${estData.dias_analizados} sesión(es) analizada(s) · Del ${fmtFechaConDia(estData.desde)} al ${fmtFechaConDia(estData.hasta)}`;
    } else {
      rangoInfo.textContent = "Sin sesiones registradas en el rango seleccionado.";
    }

    renderGraficoTendencia(matrizData.tendencia || []);
    renderVistaResumenOMatriz();
  } catch (err) {
    showToast(`Error al cargar resumen y matriz: ${err.message}`, "error");
    const msgErr = `<p class="empty-state">No se pudo cargar: ${escapeHtml(err.message)}</p>`;
    ["matriz-grafico", "matriz-contenido"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = msgErr;
    });
  }
}

export function renderGraficoTendencia(tendencia) {
  const cont = document.getElementById("matriz-grafico");
  if (!tendencia.length) {
    cont.innerHTML = `<p class="empty-state">No hay datos diarios suficientes para graficar la tendencia.</p>`;
    return;
  }

  const W = 860;
  const H = 230;
  const padL = 46;
  const padR = 24;
  const padT = 20;
  const padB = 42;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;

  const n = tendencia.length;
  const xPos = (i) => (n === 1 ? padL + innerW / 2 : padL + (i / (n - 1)) * innerW);
  const yPos = (pct) => padT + innerH - (Math.max(0, Math.min(100, Number(pct) || 0)) / 100) * innerH;

  const coords = tendencia.map((d, i) => ({
    x: xPos(i),
    y: yPos(d.porcentaje),
    data: d,
  }));

  const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const areaPoints = [
    `${coords[0].x.toFixed(1)},${(padT + innerH).toFixed(1)}`,
    ...coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`),
    `${coords[coords.length - 1].x.toFixed(1)},${(padT + innerH).toFixed(1)}`,
  ].join(" ");

  const yTicks = [0, 25, 50, 75, 100];
  const gridHtml = yTicks
    .map((val) => {
      const y = yPos(val).toFixed(1);
      return `
        <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--chart-grid)" stroke-dasharray="${val === 0 ? "" : "4 4"}"/>
        <text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" font-size="11" fill="var(--chart-text)">${val}%</text>
      `;
    })
    .join("");

  const stepLabel = Math.max(1, Math.ceil(n / 10));
  const xLabelsHtml = coords
    .map((c, idx) => {
      if (idx % stepLabel !== 0 && idx !== n - 1) return "";
      const corta = c.data.fecha.slice(0, 5);
      return `<text x="${c.x.toFixed(1)}" y="${H - 14}" text-anchor="middle" font-size="11" fill="var(--chart-text)">${escapeHtml(corta)}</text>`;
    })
    .join("");

  const puntosHtml = coords
    .map((c, idx) => {
      const d = c.data;
      const fechaDia = fmtFechaConDia(d.fecha, d.dia_semana);
      const title = `${fechaDia}: ${d.porcentaje}% (${d.asistencias} A, ${d.faltas} F, ${d.justificados} J de ${d.total})`;
      return `
        <g class="chart-point-group" data-idx="${idx}">
          <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="11" fill="transparent" style="cursor:pointer"/>
          <circle class="chart-dot" cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4.5" fill="var(--chart-line)" stroke="var(--chart-dot-stroke)" stroke-width="2">
            <title>${escapeHtml(title)}</title>
          </circle>
        </g>
      `;
    })
    .join("");

  cont.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Gráfico de tendencia diaria de asistencia">
      <defs>
        <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--chart-area-color)" stop-opacity="0.26"/>
          <stop offset="100%" stop-color="var(--chart-area-color)" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      ${gridHtml}
      ${n > 1 ? `<polygon points="${areaPoints}" fill="url(#areaGrad)"/>` : ""}
      ${n > 1 ? `<polyline fill="none" stroke="var(--chart-line)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="${linePoints}"/>` : ""}
      ${xLabelsHtml}
      ${puntosHtml}
    </svg>
    <div class="svg-tooltip is-hidden" id="svg-chart-tooltip"></div>
  `;

  const tooltip = document.getElementById("svg-chart-tooltip");
  cont.querySelectorAll(".chart-point-group").forEach((g) => {
    const idx = Number(g.dataset.idx);
    const d = tendencia[idx];
    const showTip = () => {
      const svgRect = cont.getBoundingClientRect();
      const gRect = g.getBoundingClientRect();
      tooltip.innerHTML = `
        <div><strong>${escapeHtml(fmtFechaConDia(d.fecha, d.dia_semana))}</strong> — ${escapeHtml(d.porcentaje)}%</div>
        <div>${escapeHtml(d.asistencias)} A · ${escapeHtml(d.faltas)} F · ${escapeHtml(d.justificados)} J (Total ${escapeHtml(d.total)})</div>
      `;
      tooltip.classList.remove("is-hidden");
      const left = Math.min(
        Math.max(8, gRect.left - svgRect.left - 40),
        Math.max(8, svgRect.width - tooltip.offsetWidth - 8)
      );
      const top = Math.max(4, gRect.top - svgRect.top - tooltip.offsetHeight - 8);
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
    };
    const hideTip = () => tooltip.classList.add("is-hidden");
    g.addEventListener("mouseenter", showTip);
    g.addEventListener("mouseleave", hideTip);
  });
}

export function renderVistaResumenOMatriz() {
  const ordenWrapper = document.getElementById("matriz-orden-wrapper");
  ordenWrapper.classList.toggle("is-hidden", state.matrizVista !== "resumen");

  if (state.matrizVista === "resumen") {
    renderTablaResumenEstudiantes();
  } else {
    renderMatrizVisual();
  }
}

export function renderTablaResumenEstudiantes() {
  const cont = document.getElementById("matriz-contenido");
  const lista = [...state.matrizEstudiantes];
  if (!lista.length) {
    cont.innerHTML = `<p class="empty-state">No hay estudiantes que coincidan con los filtros aplicados.</p>`;
    return;
  }

  if (state.matrizOrden === "mas_faltas") {
    lista.sort((a, b) => b.faltas - a.faltas || a.porcentaje - b.porcentaje || normTexto(a.apellidos).localeCompare(normTexto(b.apellidos)));
  } else if (state.matrizOrden === "menor_pct") {
    lista.sort((a, b) => a.porcentaje - b.porcentaje || b.faltas - a.faltas || normTexto(a.apellidos).localeCompare(normTexto(b.apellidos)));
  }

  const pag = paginarArray(lista, state.matrizPagina, state.matrizPorPagina);
  state.matrizPagina = pag.pagina;

  cont.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Apellidos</th>
            <th>Nombres</th>
            <th>Correo</th>
            <th>Días</th>
            <th>A</th>
            <th>F</th>
            <th>J</th>
            <th>% Asist.</th>
            <th>Prom. permanencia</th>
          </tr>
        </thead>
        <tbody>
          ${pag.items
            .map((e, i) => {
              const alerta = e.alerta_faltas
                ? `<span class="badge badge-casi">Alerta</span>`
                : "";
              const inact = e.activo === false
                ? `<span class="badge badge-neutral">Inactivo</span>`
                : "";
              return `
                <tr class="row-clickable btn-ir-estudiante ${e.activo === false ? "row-inactivo" : ""}" data-correo="${escapeHtml(e.correo)}" title="Clic para ver ficha del estudiante">
                  <td class="num muted">${pag.inicio + i + 1}</td>
                  <td><strong>${escapeHtml(e.apellidos)}</strong> ${inact}</td>
                  <td>${escapeHtml(e.nombres)}</td>
                  <td class="mono-text">${escapeHtml(e.correo)}</td>
                  <td class="num">${escapeHtml(e.dias_totales)}</td>
                  <td class="num"><span class="badge badge-a">${escapeHtml(e.asistencias)}</span></td>
                  <td class="num">
                    <div class="badges-inline">
                      <span class="badge badge-f">${escapeHtml(e.faltas)}</span>
                      ${alerta}
                    </div>
                  </td>
                  <td class="num">${e.justificados ? `<span class="badge badge-j">${escapeHtml(e.justificados)}</span>` : "0"}</td>
                  <td class="num"><strong>${escapeHtml(e.porcentaje)}%</strong></td>
                  <td class="num">${escapeHtml(e.promedio_fmt)}</td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    </div>
    ${renderPaginacionHtml(
      pag.pagina,
      pag.totalPaginas,
      pag.total,
      pag.inicio,
      pag.fin,
      "matriz-contenido",
      false
    )}
  `;
}

export function renderMatrizVisual() {
  const cont = document.getElementById("matriz-contenido");
  const m = state.matrizData;
  if (!m || !m.fechas || !m.fechas.length) {
    cont.innerHTML = `<p class="empty-state">No hay fechas registradas para mostrar la matriz.</p>`;
    return;
  }

  const correosPermitidos = new Set(state.matrizEstudiantes.map((e) => normTexto(e.correo)));
  const filas = (m.filas || []).filter((f) => correosPermitidos.has(normTexto(f.correo)));

  if (!filas.length) {
    cont.innerHTML = `<p class="empty-state">No hay estudiantes que coincidan con los filtros aplicados.</p>`;
    return;
  }

  const fechas = m.fechas;
  const pag = paginarArray(filas, state.matrizPagina, state.matrizPorPagina);
  state.matrizPagina = pag.pagina;

  cont.innerHTML = `
    <div class="table-wrap">
      <table class="matriz-table">
        <thead>
          <tr>
            <th class="sticky-col">Estudiante</th>
            <th>A / F / J</th>
            <th>%</th>
            ${fechas
              .map((f) => {
                const corto = diaCortoDmy(f);
                const completo = fmtFechaConDia(f);
                return `<th class="num" title="${escapeHtml(completo)}"><div class="matriz-th-dia"><span>${escapeHtml(f.slice(0, 5))}</span><span class="matriz-th-dow">${escapeHtml(corto)}</span></div></th>`;
              })
              .join("")}
          </tr>
        </thead>
        <tbody>
          ${pag.items
            .map(
              (fila) => `
            <tr class="${fila.activo === false ? "row-inactivo" : ""}">
              <td class="sticky-col">
                <div><strong>${escapeHtml(fila.apellidos)}</strong>, ${escapeHtml(fila.nombres)} ${fila.activo === false ? `<span class="badge badge-neutral">Inactivo</span>` : ""}</div>
                <div class="muted mono-text">${escapeHtml(fila.correo)}</div>
              </td>
              <td class="num">${escapeHtml(fila.asistencias)} / ${escapeHtml(fila.faltas)} / ${escapeHtml(fila.justificados)}</td>
              <td class="num"><strong>${escapeHtml(fila.porcentaje)}%</strong></td>
              ${fechas
                .map((f) => {
                  const celda = fila.celdas ? fila.celdas[f] : null;
                  if (!celda) {
                    return `<td class="matriz-cell-wrap muted">—</td>`;
                  }
                  const est = String(celda.asistencia || "").toUpperCase();
                  const cls = est === "A" ? "cell-a" : est === "F" ? "cell-f" : "cell-j";
                  const tip = `${fmtFechaConDia(f)} · ${celda.permanencia}${celda.observaciones ? ` · ${celda.observaciones}` : ""}`;
                  return `
                    <td class="matriz-cell-wrap">
                      <button type="button"
                        class="matriz-cell-btn ${cls} btn-editar-registro"
                        title="${escapeHtml(tip)}"
                        data-ctx="matriz"
                        data-fecha="${escapeHtml(f)}"
                        data-correo="${escapeHtml(fila.correo)}"
                        data-apellidos="${escapeHtml(fila.apellidos)}"
                        data-nombres="${escapeHtml(fila.nombres)}"
                        data-estado="${escapeHtml(est)}"
                        data-obs="${escapeHtml(celda.observaciones || "")}"
                        data-perm="${escapeHtml(celda.permanencia || "")}">
                        ${escapeHtml(est)}
                      </button>
                    </td>
                  `;
                })
                .join("")}
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    </div>
    ${renderPaginacionHtml(
      pag.pagina,
      pag.totalPaginas,
      pag.total,
      pag.inicio,
      pag.fin,
      "matriz-contenido",
      false
    )}
  `;
}

export async function abrirConsolidado() {
  const desdeIso = document.getElementById("matriz-desde").value;
  const hastaIso = document.getElementById("matriz-hasta").value;
  try {
    const res = await apiJson("/api/consolidado/abrir", {
      method: "POST",
      body: {
        desde: desdeIso ? isoToDmy(desdeIso) : null,
        hasta: hastaIso ? isoToDmy(hastaIso) : null,
      },
    });
    showToast(`Consolidado generado y abierto: ${res.archivo}`, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}


export function registrarEventosMatriz() {
  const recargarMatrizDebounced = debounce(() => {
    state.matrizPagina = 1;
    cargarResumenYMatriz();
  }, 200);
  document.getElementById("matriz-desde").addEventListener("change", () => {
    state.matrizPagina = 1;
    cargarResumenYMatriz();
  });
  document.getElementById("matriz-hasta").addEventListener("change", () => {
    state.matrizPagina = 1;
    cargarResumenYMatriz();
  });
  document.getElementById("matriz-buscar").addEventListener("input", recargarMatrizDebounced);
  document.getElementById("matriz-min-faltas").addEventListener("input", recargarMatrizDebounced);
  document.getElementById("matriz-min-consecutivas").addEventListener("input", recargarMatrizDebounced);
  document.getElementById("btn-matriz-limpiar").addEventListener("click", () => {
    document.getElementById("matriz-desde").value = "";
    document.getElementById("matriz-hasta").value = "";
    document.getElementById("matriz-buscar").value = "";
    document.getElementById("matriz-min-faltas").value = "";
    document.getElementById("matriz-min-consecutivas").value = "";
    state.matrizPagina = 1;
    cargarResumenYMatriz();
  });

  document.getElementById("btn-vista-resumen").addEventListener("click", () => {
    state.matrizVista = "resumen";
    state.matrizPagina = 1;
    document.getElementById("btn-vista-resumen").classList.add("is-active");
    document.getElementById("btn-vista-matriz").classList.remove("is-active");
    renderVistaResumenOMatriz();
  });
  document.getElementById("btn-vista-matriz").addEventListener("click", () => {
    state.matrizVista = "matriz";
    state.matrizPagina = 1;
    document.getElementById("btn-vista-matriz").classList.add("is-active");
    document.getElementById("btn-vista-resumen").classList.remove("is-active");
    renderVistaResumenOMatriz();
  });
  document.getElementById("matriz-orden").addEventListener("change", (e) => {
    state.matrizOrden = e.target.value;
    state.matrizPagina = 1;
    renderVistaResumenOMatriz();
  });
  document.getElementById("matriz-por-pagina").addEventListener("change", (e) => {
    const val = Number(e.target.value);
    if ([0, 10, 25, 50, 100].includes(val)) {
      state.matrizPorPagina = val;
      state.matrizPagina = 1;
      renderVistaResumenOMatriz();
    }
  });
  document.getElementById("btn-abrir-consolidado").addEventListener("click", abrirConsolidado);

  document.getElementById("matriz-contenido").addEventListener("click", (e) => {
    const pageBtn = e.target.closest(".page-btn[data-page-scope='matriz-contenido']");
    if (pageBtn && !pageBtn.disabled) {
      const page = Number(pageBtn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.matrizPagina = page;
        renderVistaResumenOMatriz();
        desplazarAlInicioDe(document.getElementById("matriz-contenido"));
      }
      return;
    }
    const row = e.target.closest(".btn-ir-estudiante");
    if (row) {
      const correo = row.dataset.correo;
      cambiarTab("estudiante");
      seleccionarEstudiante(correo);
    }
  });

}
