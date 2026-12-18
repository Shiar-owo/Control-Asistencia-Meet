/** Helpers compartidos de renderizado de tablas de asistencia y auditoría fuera de lista. */

import { badgeEstadoHtml, escapeHtml } from "../utils/formato.js";
import { paginarArray, renderPaginacionHtml } from "../utils/paginacion.js";

export function capturarDetallesAbiertos(contId) {
  const cont = document.getElementById(contId);
  if (!cont) return [];
  return Array.from(cont.querySelectorAll("details.audit-details")).map((d) => d.open);
}

export function restaurarDetallesAbiertos(contId, abiertos) {
  const cont = document.getElementById(contId);
  if (!cont) return;
  cont.querySelectorAll("details.audit-details").forEach((d, i) => {
    if (abiertos[i]) d.open = true;
  });
}

export function renderAuditFueraDeLista(fueraLista, ocultarMonitores, switchClass, idAttr = "", pagOpts = null) {
  const lista = Array.isArray(fueraLista) ? fueraLista : [];
  const visibles = ocultarMonitores ? lista.filter((x) => !x.es_monitor) : lista;
  const monitoresCount = lista.filter((x) => x.es_monitor).length;

  let filasVisibles = visibles;
  let pagHtml = "";
  if (pagOpts && visibles.length) {
    const pag = paginarArray(visibles, pagOpts.pagina, pagOpts.porPagina);
    filasVisibles = pag.items;
    if (pag.totalPaginas > 1) {
      pagHtml = renderPaginacionHtml(
        pag.pagina,
        pag.totalPaginas,
        pag.total,
        pag.inicio,
        pag.fin,
        pagOpts.scope,
        false
      );
    }
  }

  const rowsHtml = filasVisibles.length
    ? `<div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Nombre en Meet</th>
              <th>Correo</th>
              <th>Permanencia</th>
              <th>Posibles coincidencias en lista.csv</th>
            </tr>
          </thead>
          <tbody>
            ${filasVisibles
              .map((item) => {
                const nombreCompleto = [item.nombre, item.apellido].filter(Boolean).join(" ") || "—";
                const monBadge = item.es_monitor
                  ? ` <span class="badge badge-neutral">Monitor</span>`
                  : "";
                const coincHtml =
                  item.posibles_coincidencias && item.posibles_coincidencias.length
                    ? `<div class="coincidencias-list">
                        ${item.posibles_coincidencias
                          .map(
                            (c) =>
                              `<span class="coincidencia-chip">${escapeHtml(c.apellidos)}, ${escapeHtml(c.nombres)} <span class="muted">(${escapeHtml(c.correo)})</span></span>`
                          )
                          .join("")}
                      </div>`
                    : `<span class="muted">Sin sugerencias</span>`;
                return `
                  <tr>
                    <td>${escapeHtml(nombreCompleto)}${monBadge}</td>
                    <td class="mono-text">${escapeHtml(item.correo)}</td>
                    <td class="num">${escapeHtml(item.permanencia)}</td>
                    <td>${coincHtml}</td>
                  </tr>
                `;
              })
              .join("")}
          </tbody>
        </table>
      </div>`
    : `<p class="empty-state">No hay asistentes fuera de lista para mostrar con el filtro actual.</p>`;

  return `
    <details class="audit-details"${idAttr ? ` id="${escapeHtml(idAttr)}"` : ""}>
      <summary class="audit-summary">
        <span>En Meet pero fuera de lista.csv (${lista.length}${monitoresCount ? ` · ${monitoresCount} monitor(es)` : ""})</span>
        <span class="muted">Clic para desplegar</span>
      </summary>
      <div class="audit-body">
        <div class="audit-controls">
          <span class="muted">Personas conectadas en Meet cuyo correo no está en <code>lista.csv</code>.</span>
          <label class="switch-label">
            <input type="checkbox" class="${escapeHtml(switchClass)}" ${ocultarMonitores ? "checked" : ""}>
            Ocultar monitores
          </label>
        </div>
        ${rowsHtml}
        ${pagHtml}
      </div>
    </details>
  `;
}

export function renderTablaAsistenciaHtml(registros, opciones = {}) {
  const {
    mostrarAccionEditar = false,
    contexto = "dia",
    fecha = "",
    resIdx = 0,
    inicioIndice = 0,
  } = opciones;

  if (!registros.length) {
    return `<p class="empty-state">No hay registros que coincidan con el filtro.</p>`;
  }

  return `
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Apellidos</th>
            <th>Nombres</th>
            <th>Correo</th>
            <th>Permanencia</th>
            <th>Asistencia</th>
            <th>Observaciones</th>
            ${mostrarAccionEditar ? "<th>Acción</th>" : ""}
          </tr>
        </thead>
        <tbody>
          ${registros
            .map((r, i) => {
              const casiBadge = r.casi_llego
                ? `<span class="badge badge-casi">Casi llegó</span>`
                : "";
              const accionTd = mostrarAccionEditar
                ? `<td>
                     <button type="button" class="btn btn-secondary btn-xs btn-editar-registro"
                       data-ctx="${escapeHtml(contexto)}"
                       data-fecha="${escapeHtml(fecha)}"
                       data-correo="${escapeHtml(r.correo)}"
                       data-apellidos="${escapeHtml(r.apellidos)}"
                       data-nombres="${escapeHtml(r.nombres)}"
                       data-estado="${escapeHtml(r.asistencia)}"
                       data-obs="${escapeHtml(r.observaciones)}"
                       data-perm="${escapeHtml(r.permanencia)}"
                       data-res-idx="${resIdx}">
                       Editar / Justificar
                     </button>
                   </td>`
                : "";
              return `
                <tr class="${r.casi_llego ? "row-casi" : ""}">
                  <td class="num muted">${inicioIndice + i + 1}</td>
                  <td><strong>${escapeHtml(r.apellidos)}</strong></td>
                  <td>${escapeHtml(r.nombres)}</td>
                  <td class="mono-text">${escapeHtml(r.correo)}</td>
                  <td class="num">${escapeHtml(r.permanencia)}</td>
                  <td>
                    <div class="badges-inline">
                      ${badgeEstadoHtml(r.asistencia)}
                      ${casiBadge}
                    </div>
                  </td>
                  <td>${escapeHtml(r.observaciones || "")}</td>
                  ${accionTd}
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}
