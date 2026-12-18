/** Helpers reutilizables de paginación y desplazamiento. */

import { escapeHtml } from "./formato.js";

export function construirPaginasVisibles(actual, total, maxBotones = 7) {
  if (total <= maxBotones) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }
  const paginas = [1];
  const radio = maxBotones <= 5 ? 1 : 2;
  let ini = Math.max(2, actual - radio);
  let fin = Math.min(total - 1, actual + radio);
  if (actual <= radio + 2) {
    fin = Math.min(total - 1, maxBotones - 2);
  } else if (actual >= total - radio - 1) {
    ini = Math.max(2, total - maxBotones + 3);
  }
  if (ini > 2) paginas.push("...");
  for (let p = ini; p <= fin; p++) paginas.push(p);
  if (fin < total - 1) paginas.push("...");
  paginas.push(total);
  return paginas;
}

export function renderPaginacionHtml(paginaActual, totalPaginas, totalItems, inicio, fin, scope, compact = false) {
  if (!totalItems || totalPaginas <= 1) {
    return totalItems
      ? `<div class="pagination-bar ${compact ? "pagination-compact" : ""}">
          <span class="pagination-info">Mostrando ${inicio + 1}–${fin} de ${totalItems}</span>
        </div>`
      : "";
  }
  const items = construirPaginasVisibles(paginaActual, totalPaginas, compact ? 5 : 7);
  const scopeEsc = escapeHtml(scope);
  const botonesHtml = items
    .map((item) => {
      if (item === "...") {
        return `<span class="page-ellipsis" aria-hidden="true">&hellip;</span>`;
      }
      return `<button type="button" class="page-btn ${item === paginaActual ? "is-active" : ""}" data-page-scope="${scopeEsc}" data-page="${item}" aria-label="Página ${item}">${item}</button>`;
    })
    .join("");

  return `
    <div class="pagination-bar ${compact ? "pagination-compact" : ""}">
      <span class="pagination-info">Mostrando ${inicio + 1}–${fin} de ${totalItems}</span>
      <div class="pagination-controls" role="navigation" aria-label="Paginación">
        <button type="button" class="page-btn" data-page-scope="${scopeEsc}" data-page="${paginaActual - 1}" ${paginaActual <= 1 ? "disabled" : ""} aria-label="Página anterior">&lsaquo;</button>
        ${botonesHtml}
        <button type="button" class="page-btn" data-page-scope="${scopeEsc}" data-page="${paginaActual + 1}" ${paginaActual >= totalPaginas ? "disabled" : ""} aria-label="Página siguiente">&rsaquo;</button>
      </div>
    </div>
  `;
}

export const OPCIONES_POR_PAGINA = [
  { val: 10, label: "10" },
  { val: 25, label: "25" },
  { val: 50, label: "50" },
  { val: 100, label: "100" },
  { val: 0, label: "Todos" },
];

export function renderOpcionesPorPaginaHtml(seleccionado) {
  return OPCIONES_POR_PAGINA.map(
    (o) =>
      `<option value="${o.val}" ${Number(seleccionado) === o.val ? "selected" : ""}>${escapeHtml(o.label)}</option>`
  ).join("");
}

export function paginarArray(lista, pagina, porPagina) {
  const arr = Array.isArray(lista) ? lista : [];
  const total = arr.length;
  if (!total) {
    return { items: [], pagina: 1, totalPaginas: 1, inicio: 0, fin: 0, total: 0 };
  }
  const size = Number(porPagina);
  if (!size || size <= 0) {
    return { items: arr, pagina: 1, totalPaginas: 1, inicio: 0, fin: total, total };
  }
  const totalPaginas = Math.max(1, Math.ceil(total / size));
  const pagSegura = Math.min(Math.max(1, Number(pagina) || 1), totalPaginas);
  const inicio = (pagSegura - 1) * size;
  const fin = Math.min(total, inicio + size);
  return {
    items: arr.slice(inicio, fin),
    pagina: pagSegura,
    totalPaginas,
    inicio,
    fin,
    total,
  };
}

export function desplazarAlInicioDe(el, incluirStickyDia = false) {
  if (!el) return;
  const topbar = document.querySelector(".topbar");
  const topbarH = topbar ? topbar.getBoundingClientRect().height : 0;
  let stickyH = 0;
  if (incluirStickyDia) {
    const toolbarCard = document.getElementById("dia-toolbar-card");
    if (toolbarCard && window.getComputedStyle(toolbarCard).position === "sticky") {
      stickyH = toolbarCard.getBoundingClientRect().height;
    }
  }
  const umbral = topbarH + stickyH + 12;
  const rect = el.getBoundingClientRect();
  if (rect.top < umbral) {
    window.scrollTo({
      top: Math.max(0, rect.top + window.scrollY - umbral),
      behavior: "smooth",
    });
  }
}
