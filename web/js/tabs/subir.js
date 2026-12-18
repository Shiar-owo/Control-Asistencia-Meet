/** Pestaña 1: Subir informes, Descargas y resultados de evaluación. */

import { apiJson, conGuardia } from "../api.js";
import { abrirReprocesarLote, irAPestana, notificarBadgeDias } from "../router.js";
import { state } from "../state.js";
import { abrirModal, cerrarModal, pedirConfirmacion } from "../ui/modales.js";
import { copiarAlPortapapeles, showToast } from "../ui/toast.js";
import {
  arrayBufferToBase64,
  badgeEstadoHtml,
  debounce,
  detectarFechaDeNombre,
  escapeHtml,
  fmtDiaComaFecha,
  fmtFechaConDia,
  fmtMinutos,
  fmtTamano,
  isoToDmy,
  leerMinimoDeInputs,
  normTexto,
} from "../utils/formato.js";
import {
  desplazarAlInicioDe,
  paginarArray,
  renderOpcionesPorPaginaHtml,
  renderPaginacionHtml,
} from "../utils/paginacion.js";

export function actualizarResumenMinimoSubir() {
  const total = leerMinimoDeInputs("subir-horas", "subir-minutos");
  const resumen = document.getElementById("subir-minimo-resumen");
  const errEl = document.getElementById("subir-minimo-error");
  const valido = total >= 1;
  errEl.classList.toggle("is-hidden", valido);
  resumen.innerHTML = valido
    ? `Total: <strong>${total} min</strong> (${escapeHtml(fmtMinutos(total))})`
    : `Total: <strong>${total} min</strong> (inválido)`;
  return valido ? total : null;
}

export async function cargarDescargas() {
  const cont = document.getElementById("descargas-lista");
  const carpetaEl = document.getElementById("descargas-carpeta");
  try {
    const data = await apiJson("/api/descargas");
    state.descargas = data.archivos || [];
    carpetaEl.textContent = data.carpeta || "Carpeta de descargas no disponible";
    const badgeDesc = document.getElementById("tab-badge-descargas");
    if (badgeDesc) {
      const pendientes = state.descargas.filter((d) => !d.ya_procesado).length;
      badgeDesc.textContent = String(pendientes);
      badgeDesc.classList.toggle("is-hidden", pendientes === 0);
    }
    renderDescargas();
    renderSubirFaltantesBanner();
  } catch (err) {
    cont.innerHTML = `<p class="empty-state">${escapeHtml(err.message)}</p>`;
  }
}

export function renderDescargas() {
  const cont = document.getElementById("descargas-lista");
  const pagEl = document.getElementById("descargas-paginacion");
  const contadorEl = document.getElementById("descargas-contador");
  const totalDetectados = state.descargas.length;
  const totalPendientes = state.descargas.filter((d) => !d.ya_procesado).length;
  if (contadorEl) {
    contadorEl.textContent = totalDetectados
      ? `${totalDetectados} detectados · ${totalPendientes} pendiente${totalPendientes === 1 ? "" : "s"}`
      : "0 detectados";
  }
  const pendCard = document.getElementById("descargas-pendientes-card");
  const pendValor = document.getElementById("descargas-pendientes-valor");
  const pendMeta = document.getElementById("descargas-pendientes-meta");
  const pendSub = document.getElementById("descargas-pendientes-sub");
  if (pendValor) pendValor.textContent = String(totalPendientes);
  if (pendMeta) pendMeta.textContent = `de ${totalDetectados} detectado${totalDetectados === 1 ? "" : "s"}`;
  if (pendSub) {
    pendSub.textContent = totalDetectados > 0 && totalPendientes === 0
      ? "Todos los informes detectados ya fueron procesados"
      : "Informes de Meet sin procesar";
  }
  if (pendCard) {
    pendCard.classList.toggle("has-pendientes", totalPendientes > 0);
    pendCard.classList.toggle("is-active", Boolean(state.descargasSoloPendientes));
    pendCard.setAttribute("aria-pressed", state.descargasSoloPendientes ? "true" : "false");
  }
  const btnTodosPend = document.getElementById("btn-procesar-todos-pendientes");
  const lblTodosPend = document.getElementById("btn-procesar-pendientes-label");
  if (btnTodosPend) btnTodosPend.disabled = totalPendientes === 0;
  if (lblTodosPend) {
    lblTodosPend.textContent = totalPendientes > 0
      ? `Procesar todos los pendientes (${totalPendientes})`
      : "Sin pendientes";
  }

  if (!totalDetectados) {
    cont.innerHTML = `<p class="empty-state">No se detectaron informes compatibles en Descargas.</p>`;
    if (pagEl) {
      pagEl.innerHTML = "";
      pagEl.classList.add("is-hidden");
    }
    return;
  }

  const tokens = normTexto(state.descargasBusqueda).split(/\s+/).filter(Boolean);
  const filtrados = state.descargas.filter((item) => {
    if (state.descargasSoloPendientes && item.ya_procesado) return false;
    if (!tokens.length) return true;
    const texto = normTexto(
      `${item.nombre || ""} ${item.fecha_detectada || ""} ${item.dia_semana_detectado || ""}`
    );
    return tokens.every((tk) => texto.includes(tk));
  });

  if (!filtrados.length) {
    cont.innerHTML = `<p class="empty-state">No hay informes en Descargas que coincidan con el filtro actual.</p>`;
    if (pagEl) {
      pagEl.innerHTML = "";
      pagEl.classList.add("is-hidden");
    }
    return;
  }

  const pag = paginarArray(filtrados, state.descargasPagina, state.descargasPorPagina);
  state.descargasPagina = pag.pagina;
  const faltantesSet = new Set(
    ((state.subirFaltantesCtx && state.subirFaltantesCtx.dias) || []).map((d) => d.fecha)
  );

  cont.innerHTML = pag.items
    .map((item) => {
      const realIdx = state.descargas.indexOf(item);
      const esFaltanteMatch = Boolean(item.fecha_detectada && faltantesSet.has(item.fecha_detectada));
      const fechaBadge = item.fecha_detectada
        ? `<span class="badge badge-primary">${escapeHtml(fmtFechaConDia(item.fecha_detectada, item.dia_semana_detectado))}</span>`
        : `<span class="badge badge-casi">Sin fecha detectada</span>`;
      const faltanteBadge = esFaltanteMatch
        ? `<span class="badge badge-casi">Faltante del rango</span>`
        : "";
      const estadoBadge = item.ya_procesado
        ? `<span class="badge badge-neutral">Ya procesado</span>`
        : `<span class="badge badge-a">Pendiente</span>`;
      const fechaInput = !item.fecha_detectada
        ? `<label class="descarga-fecha-manual">
             <span class="muted">Fecha:</span>
             <input type="date" class="descarga-fecha-input" data-idx="${realIdx}">
           </label>`
        : "";
      return `
        <div class="descarga-item ${esFaltanteMatch ? "is-faltante-match" : ""}">
          <div class="descarga-top">
            <span class="descarga-nombre">${escapeHtml(item.nombre)}</span>
            <div class="badges-inline">
              ${fechaBadge}
              ${faltanteBadge}
              ${estadoBadge}
            </div>
          </div>
          <div class="descarga-actions">
            <div class="descarga-meta">
              <span>${escapeHtml(item.modificado)}</span>
              <span>·</span>
              <span class="num">${escapeHtml(fmtTamano(item.tamano))}</span>
            </div>
            <div class="badges-inline">
              ${fechaInput}
              <button type="button" class="btn btn-primary btn-sm btn-procesar-descarga" data-idx="${realIdx}">
                Procesar en 1 clic
              </button>
            </div>
          </div>
        </div>
      `;
    })
    .join("");

  if (pagEl) {
    if (pag.totalPaginas > 1) {
      pagEl.innerHTML = renderPaginacionHtml(
        pag.pagina,
        pag.totalPaginas,
        pag.total,
        pag.inicio,
        pag.fin,
        "descargas",
        false
      );
      pagEl.classList.remove("is-hidden");
    } else {
      pagEl.innerHTML = "";
      pagEl.classList.add("is-hidden");
    }
  }
}


export function procesarDesdeDescargas(idx) {
  return conGuardia("descargas", () => procesarDesdeDescargasInterno(idx));
}

export async function procesarDesdeDescargasInterno(idx) {
  const minimo = actualizarResumenMinimoSubir();
  if (!minimo) {
    showToast("El tiempo mínimo debe ser de al menos 1 minuto.", "error");
    return;
  }
  const item = state.descargas[idx];
  if (!item) return;

  let sobrescribir = false;
  if (item.ya_procesado) {
    const ok = await pedirConfirmacion({
      titulo: "Informe ya procesado",
      mensajeHtml: `<p>El informe para la fecha <strong>${escapeHtml(fmtFechaConDia(item.fecha_detectada, item.dia_semana_detectado))}</strong> (${escapeHtml(item.nombre)}) ya fue procesado.</p><p>¿Deseas sobrescribir el archivo <code>raw/</code> y regenerar el reporte?</p>`,
      textoBoton: "Sobrescribir y procesar",
    });
    if (!ok) return;
    sobrescribir = true;
  }

  const fechasManuales = {};
  if (!item.fecha_detectada) {
    const input = document.querySelector(`.descarga-fecha-input[data-idx="${idx}"]`);
    if (input && input.value) {
      fechasManuales[item.nombre] = isoToDmy(input.value);
    }
  }

  await ejecutarProcesamiento({
    minimo,
    sobrescribir,
    desde_descargas: [item.nombre],
    ...(Object.keys(fechasManuales).length ? { fechas_manuales: fechasManuales } : {}),
  });
}

export function procesarTodosPendientes() {
  const btn = document.getElementById("btn-procesar-todos-pendientes");
  return conGuardia("descargas", procesarTodosPendientesInterno, btn).finally(() => {
    renderDescargas();
  });
}

export async function procesarTodosPendientesInterno() {
  const minimo = actualizarResumenMinimoSubir();
  if (!minimo) {
    showToast("El tiempo mínimo debe ser de al menos 1 minuto.", "error");
    return;
  }

  const pendientes = state.descargas.filter((d) => !d.ya_procesado);
  if (!pendientes.length) {
    showToast("No hay informes pendientes por procesar en Descargas.", "info");
    return;
  }

  const fechasManuales = {};
  const procesables = [];
  const sinFecha = [];
  pendientes.forEach((item) => {
    if (item.fecha_detectada) {
      procesables.push(item);
      return;
    }
    const realIdx = state.descargas.indexOf(item);
    const input = document.querySelector(`.descarga-fecha-input[data-idx="${realIdx}"]`);
    if (input && input.value) {
      fechasManuales[item.nombre] = isoToDmy(input.value);
      procesables.push(item);
    } else {
      sinFecha.push(item);
    }
  });

  if (!procesables.length) {
    showToast(
      "Los informes pendientes no tienen fecha detectada. Selecciona una fecha manual en cada uno antes de procesarlos.",
      "warning",
      5000
    );
    return;
  }

  const notaSinFecha = sinFecha.length
    ? `<p class="muted">Se omitirán <strong>${sinFecha.length}</strong> archivo(s) sin fecha detectada ni manual asignada.</p>`
    : "";
  const ok = await pedirConfirmacion({
    titulo: "Procesar todos los pendientes",
    mensajeHtml:
      `<p>Se procesarán <strong>${procesables.length}</strong> informe(s) pendiente(s) de Descargas usando un tiempo mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong> (${minimo} min).</p>` +
      notaSinFecha,
    textoBoton: `Procesar ${procesables.length} informe(s)`,
  });
  if (!ok) return;

  await ejecutarProcesamiento({
    minimo,
    sobrescribir: false,
    desde_descargas: procesables.map((i) => i.nombre),
    ...(Object.keys(fechasManuales).length ? { fechas_manuales: fechasManuales } : {}),
  });
}

export async function agregarArchivosACola(fileList) {
  const archivos = Array.from(fileList || []);
  if (!archivos.length) return;

  const extensionesValidas = [".csv", ".xlsx", ".xlsm", ".ods"];
  for (const file of archivos) {
    const nombreBajo = file.name.toLowerCase();
    if (nombreBajo.endsWith(".xls")) {
      showToast(
        `El formato ".xls" de "${file.name}" no es compatible. Guárdalo como .xlsx, .ods o .csv.`,
        "warning"
      );
      continue;
    }
    if (!extensionesValidas.some((ext) => nombreBajo.endsWith(ext))) {
      showToast(
        `Se omitió "${file.name}" porque no es un formato compatible (.csv, .xlsx, .xlsm, .ods).`,
        "warning"
      );
      continue;
    }
    try {
      const buffer = await file.arrayBuffer();
      const b64 = arrayBufferToBase64(buffer);
      const detectada = detectarFechaDeNombre(file.name);
      state.cola.push({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        nombre: file.name,
        tamano: file.size,
        contenido_b64: b64,
        fechaIso: detectada ? detectada.iso : "",
      });
    } catch (err) {
      showToast(`No se pudo leer "${file.name}": ${err.message}`, "error");
    }
  }
  renderCola();
}

export function renderCola() {
  const wrapper = document.getElementById("cola-archivos-wrapper");
  const cont = document.getElementById("cola-archivos");
  const countEl = document.getElementById("cola-cantidad");

  countEl.textContent = String(state.cola.length);
  wrapper.classList.toggle("is-hidden", state.cola.length === 0);
  if (!state.cola.length) {
    cont.innerHTML = "";
    return;
  }

  cont.innerHTML = state.cola
    .map((item) => {
      const tieneFecha = Boolean(item.fechaIso);
      const dmy = tieneFecha ? isoToDmy(item.fechaIso) : "";
      const badgeFecha = tieneFecha
        ? `<span class="badge badge-primary">${escapeHtml(fmtFechaConDia(dmy))}</span>`
        : `<span class="badge badge-casi">Sin fecha — elige una</span>`;
      return `
        <div class="cola-item ${tieneFecha ? "" : "needs-date"}">
          <div class="cola-item-info">
            <div class="descarga-nombre">${escapeHtml(item.nombre)}</div>
            <div class="descarga-meta">
              <span>${escapeHtml(fmtTamano(item.tamano))}</span>
              <span>·</span>
              ${badgeFecha}
            </div>
          </div>
          <div class="cola-item-controls">
            <input type="date" class="cola-fecha-input" data-id="${escapeHtml(item.id)}" value="${escapeHtml(item.fechaIso)}" aria-label="Fecha para ${escapeHtml(item.nombre)}">
            <button type="button" class="btn btn-ghost btn-sm btn-quitar-cola" data-id="${escapeHtml(item.id)}">Quitar</button>
          </div>
        </div>
      `;
    })
    .join("");
}

export async function procesarCola() {
  if (!state.cola.length || state.procesandoCola) return;
  const minimo = actualizarResumenMinimoSubir();
  if (!minimo) {
    showToast("El tiempo mínimo debe ser de al menos 1 minuto.", "error");
    return;
  }

  const idsEnviados = state.cola.map((item) => item.id);
  const archivosPayload = state.cola.map((item) => ({
    nombre: item.nombre,
    contenido_b64: item.contenido_b64,
    fecha: item.fechaIso ? isoToDmy(item.fechaIso) : null,
  }));

  const btnProc = document.getElementById("btn-procesar-cola");
  state.procesandoCola = true;
  if (btnProc) btnProc.disabled = true;
  let resultado;
  try {
    resultado = await ejecutarProcesamiento(
      {
        minimo,
        sobrescribir: false,
        archivos: archivosPayload,
      },
      archivosPayload
    );
  } finally {
    state.procesandoCola = false;
    if (btnProc) btnProc.disabled = false;
  }

  if (resultado && resultado.procesadosOkNombres.length) {
    // Se consume un elemento de la cola por cada resultado OK (nombres repetidos no se borran de más).
    const pendientes = resultado.procesadosOkNombres.slice();
    const enviados = new Set(idsEnviados);
    state.cola = state.cola.filter((item) => {
      if (!enviados.has(item.id)) return true;
      const pos = pendientes.indexOf(item.nombre);
      if (pos === -1) return true;
      pendientes.splice(pos, 1);
      return false;
    });
    renderCola();
  }
}

export async function ejecutarProcesamiento(payload, archivosOrigen = null) {
  try {
    const resp = await apiJson("/api/procesar", {
      method: "POST",
      body: payload,
    });
    const resultados = resp.resultados || [];
    const conflictos = resultados.filter((r) => r.conflicto);
    const finales = resultados.filter((r) => !r.conflicto);

    if (conflictos.length) {
      const listaHtml = conflictos
        .map((c) => {
          const detalle = [
            c.raw_existe ? "raw/" : null,
            c.reporte_existe ? "reportes/" : null,
          ]
            .filter(Boolean)
            .join(" y ");
          return `<li><strong>${escapeHtml(fmtFechaConDia(c.fecha, c.dia_semana))}</strong> — ${escapeHtml(c.nombre)} ${detalle ? `(ya existe en ${escapeHtml(detalle)})` : ""}</li>`;
        })
        .join("");
      const confirmar = await pedirConfirmacion({
        titulo: "Reportes existentes detectados",
        mensajeHtml: `<p>Los siguientes archivos corresponden a fechas que ya tienen datos guardados:</p><ul>${listaHtml}</ul><p>¿Deseas sobrescribirlos y reprocesarlos?</p>`,
        textoBoton: "Sobrescribir",
      });
      if (confirmar) {
        let retryPayload;
        if (payload.desde_descargas) {
          retryPayload = {
            ...payload,
            sobrescribir: true,
            desde_descargas: conflictos.map((c) => c.nombre),
          };
        } else {
          const conflictNames = new Set(conflictos.map((c) => c.nombre));
          const archivosRetry = (archivosOrigen || payload.archivos || []).filter((a) =>
            conflictNames.has(a.nombre)
          );
          retryPayload = {
            minimo: payload.minimo,
            sobrescribir: true,
            archivos: archivosRetry,
          };
        }
        const respRetry = await apiJson("/api/procesar", {
          method: "POST",
          body: retryPayload,
        });
        finales.push(...(respRetry.resultados || []));
      } else {
        finales.push(...conflictos);
      }
    }

    state.subirResultados = finales;
    state.subirResultadosPaginas = {};
    renderSubirResultados();

    const okCount = finales.filter((r) => r.ok).length;
    const errCount = finales.filter((r) => !r.ok && !r.conflicto).length;
    if (okCount > 0) {
      showToast(
        okCount === 1
          ? "Informe procesado correctamente."
          : `${okCount} informes procesados correctamente.`,
        "success"
      );
      if (state.subirFaltantesCtx && Array.isArray(state.subirFaltantesCtx.dias)) {
        const procesadas = new Set(finales.filter((r) => r.ok && r.fecha).map((r) => r.fecha));
        state.subirFaltantesCtx.dias = state.subirFaltantesCtx.dias.filter(
          (d) => !procesadas.has(d.fecha)
        );
        renderSubirFaltantesBanner();
      }
      cargarDescargas();
      actualizarBadgeDias();
    }
    if (errCount > 0) {
      const tieneNoDate = finales.some((r) => r.error_codigo === "NO_DATE");
      showToast(
        tieneNoDate
          ? "Uno o más archivos no tienen fecha en su nombre. Elige una fecha manual e inténtalo de nuevo."
          : `${errCount} archivo(s) tuvieron observaciones o errores.`,
        "warning"
      );
    }

    return {
      resultados: finales,
      procesadosOkNombres: finales.filter((r) => r.ok).map((r) => r.nombre),
    };
  } catch (err) {
    showToast(err.message, "error");
    return null;
  }
}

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

export function renderSubirResultados() {
  const cont = document.getElementById("subir-resultados");
  if (!state.subirResultados.length) {
    cont.classList.add("is-hidden");
    cont.innerHTML = "";
    return;
  }
  cont.classList.remove("is-hidden");

  cont.innerHTML = state.subirResultados
    .map((res, rIdx) => {
      if (!res.ok) {
        const msg = res.conflicto
          ? `Ya existe un reporte para la fecha ${fmtFechaConDia(res.fecha)} y no se sobrescribió.`
          : res.error || "No se pudo procesar el archivo.";
        return `
          <div class="card resultado-card-error">
            <div class="card-header">
              <div>
                <h2>${escapeHtml(res.nombre)}</h2>
                <p class="field-error">${escapeHtml(msg)}</p>
              </div>
              <span class="badge badge-f">${escapeHtml(res.error_codigo || (res.conflicto ? "CONFLICTO" : "ERROR"))}</span>
            </div>
          </div>
        `;
      }

      const sum = res.resumen || {};
      const minimoFmt = res.minimo_considerado_fmt || `${sum.minimo_fmt || fmtMinutos(sum.minimo || 155)} (${sum.minimo || 155} min)`;
      const cfgPag = state.subirResultadosPaginas[rIdx] || { pagina: 1, porPagina: 25 };
      const pag = paginarArray(res.registros || [], cfgPag.pagina, cfgPag.porPagina);
      state.subirResultadosPaginas[rIdx] = { pagina: pag.pagina, porPagina: cfgPag.porPagina };
      const tablaPaginadaHtml = pag.total
        ? `
          <div class="subir-res-toolbar">
            <span class="muted small-count">Mostrando ${pag.inicio + 1}–${pag.fin} de ${pag.total} participante(s)</span>
            <label class="table-page-size">
              <span>Por página</span>
              <select class="subir-res-por-pagina" data-ridx="${rIdx}">
                ${renderOpcionesPorPaginaHtml(cfgPag.porPagina)}
              </select>
            </label>
          </div>
          ${renderTablaAsistenciaHtml(pag.items, {
            mostrarAccionEditar: true,
            contexto: "subir",
            fecha: res.fecha,
            resIdx: rIdx,
            inicioIndice: pag.inicio,
          })}
          ${renderPaginacionHtml(
            pag.pagina,
            pag.totalPaginas,
            pag.total,
            pag.inicio,
            pag.fin,
            `subir-res-${rIdx}`,
            false
          )}
        `
        : renderTablaAsistenciaHtml([], {
            mostrarAccionEditar: true,
            contexto: "subir",
            fecha: res.fecha,
            resIdx: rIdx,
          });
      return `
        <div class="card card-elevated" data-subir-res-card="${rIdx}">
          <div class="card-header">
            <div>
              <h2>Resultado: ${escapeHtml(fmtFechaConDia(res.fecha, res.dia_semana))} <span class="muted">(${escapeHtml(res.archivo)})</span></h2>
              <div class="reporte-meta-row">
                <span class="muted">Origen: ${escapeHtml(res.nombre)}</span>
                <span class="reporte-minimo-pill">Tiempo mínimo considerado: <strong>${escapeHtml(minimoFmt)}</strong></span>
              </div>
            </div>
            <div class="toolbar-buttons">
              <button type="button" class="btn btn-primary btn-sm btn-subir-abrir-reporte" data-fecha="${escapeHtml(res.fecha)}">
                Abrir reporte
              </button>
              <button type="button" class="btn btn-secondary btn-sm btn-subir-copiar-af" data-ridx="${rIdx}">
                Copiar columna A/F
              </button>
              <button type="button" class="btn btn-secondary btn-sm btn-subir-copiar-ausentes" data-ridx="${rIdx}">
                Copiar ausentes
              </button>
            </div>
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
              <div class="kpi-value">${escapeHtml(sum.justificados || 0)}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">% Asistencia</div>
              <div class="kpi-value">${escapeHtml(sum.porcentaje)}%</div>
            </div>
            <div class="kpi-card kpi-casi">
              <div class="kpi-label">Casi llegó</div>
              <div class="kpi-value">${escapeHtml(sum.casi_llego || 0)}</div>
            </div>
          </div>

          ${tablaPaginadaHtml}

          ${renderAuditFueraDeLista(res.fuera_de_lista, state.subirOcultarMonitores, "switch-monitores-subir")}
        </div>
      `;
    })
    .join("");
}

export function renderSubirFaltantesBanner() {
  const banner = document.getElementById("subir-faltantes-banner");
  const ctx = state.subirFaltantesCtx;
  if (!banner) return;
  if (!ctx) {
    banner.classList.add("is-hidden");
    return;
  }

  const subtitulo = document.getElementById("subir-faltantes-subtitulo");
  const chipsEl = document.getElementById("subir-faltantes-chips");
  const notaEl = document.getElementById("subir-faltantes-descargas-nota");
  const rangoDesc = [
    ctx.desdeIso ? fmtDiaComaFecha(isoToDmy(ctx.desdeIso)) : null,
    ctx.hastaIso ? fmtDiaComaFecha(isoToDmy(ctx.hastaIso)) : null,
  ]
    .filter(Boolean)
    .join(" → ");

  if (!ctx.dias.length) {
    banner.classList.add("is-complete");
    if (subtitulo) {
      subtitulo.textContent = `Todos los informes faltantes del rango${rangoDesc ? ` (${rangoDesc})` : ""} ya fueron cargados.`;
    }
    if (chipsEl) {
      chipsEl.innerHTML = `<span class="badge badge-a">Listo para reprocesar el rango completo</span>`;
    }
    if (notaEl) {
      notaEl.textContent = 'Haz clic en "Volver a reprocesar rango" para recalcular todos los días.';
    }
    banner.classList.remove("is-hidden");
    return;
  }

  banner.classList.remove("is-complete");
  if (subtitulo) {
    subtitulo.textContent = `Faltan ${ctx.dias.length} día(s) por cargar${rangoDesc ? ` en el rango ${rangoDesc}` : ""}. Selecciónalos desde Descargas o arrástralos manualmente.`;
  }

  const descargasFechas = new Set(
    (state.descargas || []).map((d) => d.fecha_detectada).filter(Boolean)
  );
  let coincidenciasDescargas = 0;
  if (chipsEl) {
    chipsEl.innerHTML = ctx.dias
      .map((d) => {
        const enDesc = descargasFechas.has(d.fecha);
        if (enDesc) coincidenciasDescargas += 1;
        return `<span class="faltante-chip ${enDesc ? "is-in-downloads" : ""}">${escapeHtml(fmtDiaComaFecha(d.fecha, d.dia_semana))}${enDesc ? ' <span class="badge badge-primary">En Descargas</span>' : ""}</span>`;
      })
      .join("");
  }
  if (notaEl) {
    notaEl.textContent = coincidenciasDescargas > 0
      ? `Se detectaron ${coincidenciasDescargas} archivo(s) coincidente(s) en Descargas (resaltados abajo).`
      : "No se detectaron coincidencias automáticas en Descargas; búscalos manualmente en tu equipo o actualiza Descargas.";
  }
  banner.classList.remove("is-hidden");
}

export function irASubirInformesFaltantes({ dias, desdeIso, hastaIso, minimo }) {
  cerrarModal("modal-faltantes-rango");
  cerrarModal("modal-reprocesar-lote");
  state.subirFaltantesCtx = {
    dias: (dias || []).map((d) => ({ ...d })),
    desdeIso: desdeIso || "",
    hastaIso: hastaIso || "",
    minimo: Number(minimo) >= 1 ? Number(minimo) : (Number(state.config.minimo_defecto) || 155),
  };
  if (Number(minimo) >= 1) {
    document.getElementById("subir-horas").value = String(Math.floor(minimo / 60));
    document.getElementById("subir-minutos").value = String(minimo % 60);
    actualizarResumenMinimoSubir();
  }
  state.descargasBusqueda = "";
  state.descargasSoloPendientes = false;
  state.descargasPagina = 1;
  const descBuscar = document.getElementById("descargas-buscar");
  const descPend = document.getElementById("descargas-solo-pendientes");
  if (descBuscar) descBuscar.value = "";
  if (descPend) descPend.checked = false;
  irAPestana("subir");
  renderSubirFaltantesBanner();
  window.scrollTo({ top: 0, behavior: "smooth" });
}


export function registrarEventosSubir() {
  document.getElementById("btn-ir-subir-lista").addEventListener("click", () => {
    cambiarTab("lista");
  });
  document.querySelectorAll(".btn-minimo-preset[data-minimo]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mins = Number(btn.dataset.minimo);
      if (Number.isFinite(mins) && mins >= 1) {
        document.getElementById("subir-horas").value = String(Math.floor(mins / 60));
        document.getElementById("subir-minutos").value = String(mins % 60);
        actualizarResumenMinimoSubir();
      }
    });
  });
  document.getElementById("subir-horas").addEventListener("input", actualizarResumenMinimoSubir);
  document.getElementById("subir-minutos").addEventListener("input", actualizarResumenMinimoSubir);
  document.getElementById("btn-restaurar-minimo").addEventListener("click", () => {
    const def = Number(state.config.minimo_defecto) || 155;
    document.getElementById("subir-horas").value = String(Math.floor(def / 60));
    document.getElementById("subir-minutos").value = String(def % 60);
    actualizarResumenMinimoSubir();
  });

  document.getElementById("btn-actualizar-descargas").addEventListener("click", cargarDescargas);
  document.getElementById("descargas-buscar").addEventListener(
    "input",
    debounce((e) => {
      state.descargasBusqueda = e.target.value;
      state.descargasPagina = 1;
      renderDescargas();
    }, 150)
  );
  document.getElementById("descargas-solo-pendientes").addEventListener("change", (e) => {
    state.descargasSoloPendientes = e.target.checked;
    state.descargasPagina = 1;
    renderDescargas();
  });
  document.getElementById("descargas-pendientes-card").addEventListener("click", () => {
    state.descargasSoloPendientes = !state.descargasSoloPendientes;
    const chk = document.getElementById("descargas-solo-pendientes");
    if (chk) chk.checked = state.descargasSoloPendientes;
    state.descargasPagina = 1;
    renderDescargas();
  });
  document.getElementById("btn-procesar-todos-pendientes").addEventListener("click", procesarTodosPendientes);

  document.getElementById("btn-subir-faltantes-examinar").addEventListener("click", () => {
    document.getElementById("input-archivos").click();
  });
  document.getElementById("btn-subir-faltantes-descargas").addEventListener("click", async () => {
    await cargarDescargas();
    desplazarAlInicioDe(document.getElementById("descargas-lista"));
  });
  document.getElementById("btn-subir-faltantes-reprocesar").addEventListener("click", () => {
    const ctx = state.subirFaltantesCtx || {};
    abrirModalReprocesarLote({
      desdeIso: ctx.desdeIso || "",
      hastaIso: ctx.hastaIso || "",
      minimo: ctx.minimo || null,
    });
  });
  document.getElementById("btn-cerrar-subir-faltantes").addEventListener("click", () => {
    state.subirFaltantesCtx = null;
    renderSubirFaltantesBanner();
    renderDescargas();
  });

  document.getElementById("descargas-lista").addEventListener("click", (e) => {
    const btn = e.target.closest(".btn-procesar-descarga");
    if (btn) procesarDesdeDescargas(Number(btn.dataset.idx));
  });
  document.getElementById("descargas-paginacion").addEventListener("click", (e) => {
    const btn = e.target.closest(".page-btn[data-page-scope='descargas']");
    if (btn && !btn.disabled) {
      const page = Number(btn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.descargasPagina = page;
        renderDescargas();
        desplazarAlInicioDe(document.getElementById("descargas-lista"));
      }
    }
  });

  const dropzone = document.getElementById("dropzone");
  const inputArchivos = document.getElementById("input-archivos");
  dropzone.addEventListener("click", () => inputArchivos.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      inputArchivos.click();
    }
  });
  inputArchivos.addEventListener("change", (e) => {
    agregarArchivosACola(e.target.files);
    inputArchivos.value = "";
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    if (e.dataTransfer && e.dataTransfer.files) {
      agregarArchivosACola(e.dataTransfer.files);
    }
  });

  document.getElementById("cola-archivos").addEventListener("change", (e) => {
    const inp = e.target.closest(".cola-fecha-input");
    if (inp) {
      const idx = state.cola.findIndex((it) => it.id === inp.dataset.id);
      if (state.cola[idx]) {
        state.cola[idx].fechaIso = inp.value;
        renderCola();
      }
    }
  });
  document.getElementById("cola-archivos").addEventListener("click", (e) => {
    const btn = e.target.closest(".btn-quitar-cola");
    if (btn) {
      const id = btn.dataset.id;
      state.cola = state.cola.filter((it) => it.id !== id);
      renderCola();
    }
  });
  document.getElementById("btn-limpiar-cola").addEventListener("click", () => {
    state.cola = [];
    renderCola();
  });
  document.getElementById("btn-procesar-cola").addEventListener("click", procesarCola);

  document.getElementById("subir-resultados").addEventListener("click", (e) => {
    const pageBtn = e.target.closest(".page-btn[data-page-scope^='subir-res-']");
    if (pageBtn && !pageBtn.disabled) {
      const rIdx = Number(pageBtn.dataset.pageScope.replace("subir-res-", ""));
      const page = Number(pageBtn.dataset.page);
      if (Number.isFinite(rIdx) && Number.isFinite(page) && page >= 1) {
        const prev = state.subirResultadosPaginas[rIdx] || { pagina: 1, porPagina: 25 };
        state.subirResultadosPaginas[rIdx] = { ...prev, pagina: page };
        const abiertos = capturarDetallesAbiertos("subir-resultados");
        renderSubirResultados();
        restaurarDetallesAbiertos("subir-resultados", abiertos);
        const card = document.querySelector(`[data-subir-res-card="${rIdx}"]`);
        desplazarAlInicioDe(card);
      }
      return;
    }
    const btnAbrir = e.target.closest(".btn-subir-abrir-reporte");
    if (btnAbrir) {
      abrirEnSistema("reporte", btnAbrir.dataset.fecha);
      return;
    }
    const btnAf = e.target.closest(".btn-subir-copiar-af");
    if (btnAf) {
      const res = state.subirResultados[Number(btnAf.dataset.ridx)];
      if (res && res.registros) {
        const texto = res.registros.map((r) => r.asistencia).join("\n");
        copiarAlPortapapeles(texto, `Columna A/F copiada (${res.registros.length} filas).`);
      }
      return;
    }
    const btnAus = e.target.closest(".btn-subir-copiar-ausentes");
    if (btnAus) {
      const res = state.subirResultados[Number(btnAus.dataset.ridx)];
      if (res && res.registros) {
        const aus = res.registros.filter((r) => r.asistencia === "F");
        if (!aus.length) {
          showToast("No hay estudiantes ausentes en este reporte.", "info");
        } else {
          const texto = aus
            .map((r) => `${r.apellidos}, ${r.nombres} — ${r.correo} (${r.permanencia})`)
            .join("\n");
          copiarAlPortapapeles(texto, `${aus.length} ausente(s) copiado(s).`);
        }
      }
    }
  });

  document.getElementById("subir-resultados").addEventListener("change", (e) => {
    if (e.target.classList.contains("subir-res-por-pagina")) {
      const rIdx = Number(e.target.dataset.ridx);
      const val = Number(e.target.value);
      if (Number.isFinite(rIdx) && [0, 10, 25, 50, 100].includes(val)) {
        state.subirResultadosPaginas[rIdx] = { pagina: 1, porPagina: val };
        const abiertos = capturarDetallesAbiertos("subir-resultados");
        renderSubirResultados();
        restaurarDetallesAbiertos("subir-resultados", abiertos);
      }
      return;
    }
    if (e.target.classList.contains("switch-monitores-subir")) {
      state.subirOcultarMonitores = e.target.checked;
      const abiertos = capturarDetallesAbiertos("subir-resultados");
      renderSubirResultados();
      restaurarDetallesAbiertos("subir-resultados", abiertos);
    }
  });

    const texto = aus
      .map((r) => `${r.apellidos}, ${r.nombres} — ${r.correo} (${r.permanencia})`)
      .join("\n");
    copiarAlPortapapeles(texto, `${aus.length} ausente(s) copiado(s).`);
  });

}
