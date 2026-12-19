/** Pestaña 5: Gestión CRUD e importación de lista.csv. */

import { apiJson } from "../api.js";
import { notificarBadgeDias } from "../router.js";
import { state } from "../state.js";
import { abrirModal, cerrarModal, pedirConfirmacion } from "../ui/modales.js";
import { showToast } from "../ui/toast.js";
import {
  arrayBufferToBase64,
  debounce,
  escapeHtml,
  fmtTamano,
  normTexto,
} from "../utils/formato.js";
import {
  desplazarAlInicioDe,
  paginarArray,
  renderPaginacionHtml,
} from "../utils/paginacion.js";

let _onListaActualizada = null;

export async function seleccionarArchivoListaCsv(fileList) {
  const file = fileList && fileList[0];
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".csv")) {
    showToast("Solo se permiten archivos .csv para la lista base.", "warning");
    return;
  }
  try {
    const buffer = await file.arrayBuffer();
    state.listaArchivoPendiente = {
      nombre: file.name,
      tamano: file.size,
      contenido_b64: arrayBufferToBase64(buffer),
    };
    renderListaImportPreview();
  } catch (err) {
    showToast(`No se pudo leer "${file.name}": ${err.message}`, "error");
  }
}

export function renderListaImportPreview() {
  const previewEl = document.getElementById("lista-import-preview");
  const btnImport = document.getElementById("btn-importar-lista-csv");
  const btnLimpiar = document.getElementById("btn-limpiar-lista-csv");
  const archivo = state.listaArchivoPendiente;

  if (!archivo) {
    previewEl.classList.add("is-hidden");
    previewEl.innerHTML = "";
    btnImport.disabled = true;
    btnLimpiar.classList.add("is-hidden");
    return;
  }

  previewEl.innerHTML = `
    <span>Archivo listo: <strong>${escapeHtml(archivo.nombre)}</strong></span>
    <span class="mono-text">${escapeHtml(fmtTamano(archivo.tamano))}</span>
  `;
  previewEl.classList.remove("is-hidden");
  btnImport.disabled = false;
  btnLimpiar.classList.remove("is-hidden");
}

export function renderTablaPreviewCombinar(lista, vacioTexto) {
  if (!lista || !lista.length) {
    return `<p class="muted" style="padding: 10px 12px; margin: 0;">${escapeHtml(vacioTexto)}</p>`;
  }
  return `
    <table class="combinar-list-table">
      <thead>
        <tr>
          <th>Apellidos</th>
          <th>Nombres</th>
          <th>Correo</th>
        </tr>
      </thead>
      <tbody>
        ${lista
          .map(
            (p) => `
          <tr>
            <td><strong>${escapeHtml(p.apellidos)}</strong></td>
            <td>${escapeHtml(p.nombres)}</td>
            <td class="mono-text">${escapeHtml(p.correo)}</td>
          </tr>
        `
          )
          .join("")}
      </tbody>
    </table>
  `;
}

export function pedirConfirmacionCombinar(preview, nombreArchivo) {
  return new Promise((resolve) => {
    const nuevos = preview.nuevos || [];
    const desactivados = preview.desactivados || [];
    const reactivados = preview.reactivados || [];
    const mantenidos = Number(preview.mantenidos_count) || 0;

    const notasOmit = [];
    if (preview.omitidos_sin_correo) {
      notasOmit.push(`${preview.omitidos_sin_correo} fila(s) sin correo en el archivo`);
    }

    const reactivadosHtml = reactivados.length
      ? `
        <div class="combinar-section">
          <div class="combinar-section-header">
            <h4>Estudiantes que se reactivarán</h4>
            <span class="badge badge-j">${reactivados.length}</span>
          </div>
          <div class="combinar-list-scroll">
            ${renderTablaPreviewCombinar(reactivados, "")}
          </div>
        </div>
      `
      : "";

    const body = document.getElementById("combinar-preview-body");
    body.innerHTML = `
      <p style="margin: 0;">
        Vista previa al combinar <strong>${escapeHtml(nombreArchivo)}</strong> con la lista base actual:
      </p>

      <div class="combinar-kpi-grid">
        <div class="combinar-kpi-card">
          <div class="kpi-label">Nuevos a agregar</div>
          <div class="kpi-value">${nuevos.length}</div>
        </div>
        <div class="combinar-kpi-card">
          <div class="kpi-label">Ya no están (Inactivo)</div>
          <div class="kpi-value">${desactivados.length}</div>
        </div>
        <div class="combinar-kpi-card">
          <div class="kpi-label">Se mantienen activos</div>
          <div class="kpi-value">${mantenidos}</div>
        </div>
        <div class="combinar-kpi-card">
          <div class="kpi-label">Activos resultantes</div>
          <div class="kpi-value">${Number(preview.activos_resultante) || 0}</div>
        </div>
      </div>

      <div class="combinar-section">
        <div class="combinar-section-header">
          <h4>Nuevos estudiantes que serán agregados</h4>
          <span class="badge badge-a">${nuevos.length}</span>
        </div>
        <div class="combinar-list-scroll">
          ${renderTablaPreviewCombinar(nuevos, "No hay estudiantes nuevos por agregar.")}
        </div>
      </div>

      <div class="combinar-section">
        <div class="combinar-section-header">
          <h4>Estudiantes que ya no están en la nueva lista</h4>
          <span class="badge badge-casi">${desactivados.length}</span>
        </div>
        <p class="muted" style="margin: 0; font-size: 12.5px;">
          Permanecerán registrados en la lista como <code>Inactivo</code>, conservarán su historial anterior y ya no se llenarán sus asistencias en nuevos reportes.
        </p>
        <div class="combinar-list-scroll">
          ${renderTablaPreviewCombinar(desactivados, "Todos los estudiantes activos actuales siguen en la nueva lista.")}
        </div>
      </div>

      ${reactivadosHtml}

      <p class="muted small-note" style="margin: 0;">
        Se guardará un respaldo automático en <code>.backups/</code> antes de aplicar cambios.${notasOmit.length ? ` Omitidos: ${escapeHtml(notasOmit.join(", "))}.` : ""}
      </p>
    `;

    const btnAceptar = document.getElementById("btn-confirmar-combinar-aceptar");
    if (state.combinarResolve) state.combinarResolve(false);
    const cb = (ok) => {
      if (state.combinarResolve === cb) state.combinarResolve = null;
      cerrarModal("modal-confirmar-combinar");
      resolve(ok);
    };
    state.combinarResolve = cb;
    abrirModal("modal-confirmar-combinar");
    btnAceptar.focus();
  });
}

export async function importarListaCsv() {
  const archivo = state.listaArchivoPendiente;
  if (!archivo) return;

  const modoRadio = document.querySelector('input[name="lista-import-modo"]:checked');
  const modo = modoRadio ? modoRadio.value : "reemplazar";

  const btnImport = document.getElementById("btn-importar-lista-csv");
  if (btnImport.disabled) return;
  btnImport.disabled = true;

  if (modo === "reemplazar") {
    // Total real de la lista (no el subconjunto filtrado por #lista-buscar).
    let totalPrevio = null;
    let hayLista = true;
    try {
      const datos = await apiJson("/api/lista");
      totalPrevio = (datos.participantes || []).length;
      hayLista = datos.lista_existe !== false && totalPrevio > 0;
    } catch (_e) {
      hayLista = true; // por seguridad, confirmar siempre
    }
    if (hayLista) {
      const cuenta = totalPrevio === null ? "la lista actual" : `la lista actual (<strong>${totalPrevio}</strong> participantes)`;
      const ok = await pedirConfirmacion({
        titulo: "Reemplazar lista base",
        mensajeHtml:
          `<p>Se reemplazará ${cuenta} usando <strong>${escapeHtml(archivo.nombre)}</strong>.</p>` +
          `<p class="muted">Se guardará un respaldo automático previo en <code>.backups/</code>.</p>`,
        textoBoton: "Reemplazar lista",
      });
      if (!ok) {
        btnImport.disabled = false;
        return;
      }
    }
  } else if (modo === "combinar") {
    let preview;
    try {
      preview = await apiJson("/api/lista/previsualizar", {
        method: "POST",
        body: {
          contenido_b64: archivo.contenido_b64,
          modo: "combinar",
        },
      });
    } catch (err) {
      showToast(err.message, "error");
      btnImport.disabled = false;
      return;
    }
    const ok = await pedirConfirmacionCombinar(preview, archivo.nombre);
    if (!ok) {
      btnImport.disabled = false;
      return;
    }
  }

  try {
    const res = await apiJson("/api/lista/importar", {
      method: "POST",
      body: {
        contenido_b64: archivo.contenido_b64,
        modo,
      },
    });
    state.listaArchivoPendiente = null;
    state.listaPagina = 1;
    renderListaImportPreview();
    const extraDup = res.omitidos_duplicados
      ? ` · ${res.omitidos_duplicados} duplicado(s) omitido(s)`
      : "";
    const extraSinCorreo = res.omitidos_sin_correo
      ? ` · ${res.omitidos_sin_correo} fila(s) omitida(s) por no tener correo`
      : "";
    const extraDesact = res.desactivados
      ? ` · ${res.desactivados} pasado(s) a Inactivo`
      : "";
    const extraReact = res.reactivados
      ? ` · ${res.reactivados} reactivado(s)`
      : "";
    const msg =
      modo === "combinar"
        ? `Lista combinada: +${res.agregados} nuevo(s)${extraDesact}${extraReact}, ${res.total} total (${res.activos ?? res.total} activos)${extraSinCorreo}.`
        : `Lista base importada: ${res.total} participante(s)${extraDup}${extraSinCorreo}.`;
    showToast(msg, res.omitidos_sin_correo ? "warning" : "success", 6000);
    await Promise.all([
      _onListaActualizada ? _onListaActualizada() : null,
      cargarListaBase(),
      notificarBadgeDias(),
    ]);

    const bannerReproc = document.getElementById("lista-banner-reprocesar");
    if (bannerReproc) {
      const mostrarBanner =
        modo === "combinar" &&
        (res.agregados > 0 || res.reactivados > 0) &&
        Array.isArray(state.raws) &&
        state.raws.length > 0;
      bannerReproc.classList.toggle("is-hidden", !mostrarBanner);
    }
  } catch (err) {
    showToast(err.message, "error");
    btnImport.disabled = false;
  }
}

export async function cargarListaBase() {
  const q = document.getElementById("lista-buscar").value.trim();
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  const cont = document.getElementById("lista-tabla-wrapper");

  try {
    const data = await apiJson(`/api/lista?${params.toString()}`);
    state.listaParticipantes = data.participantes || [];
    renderListaBase(data.lista_existe !== false);
  } catch (err) {
    cont.innerHTML = `<p class="empty-state">${escapeHtml(err.message)}</p>`;
  }
}

export function renderListaBase(listaExiste = true) {
  const cont = document.getElementById("lista-tabla-wrapper");
  const countEl = document.getElementById("lista-contador");
  const todos = state.listaParticipantes;
  const activosTotal = todos.filter((p) => p.activo !== false).length;
  const inactivosTotal = todos.length - activosTotal;
  countEl.textContent = inactivosTotal > 0
    ? `${todos.length} participantes (${activosTotal} activos · ${inactivosTotal} inactivos)`
    : `${todos.length} participante${todos.length === 1 ? "" : "s"}`;

  const filtrados = todos.filter((p) => {
    if (state.listaFiltroEstado === "activos") return p.activo !== false;
    if (state.listaFiltroEstado === "inactivos") return p.activo === false;
    return true;
  });

  if (!filtrados.length) {
    cont.innerHTML = `<p class="empty-state">${
      !listaExiste
        ? "Aún no existe <code>lista.csv</code>. Sube un CSV arriba o agrega el primer estudiante."
        : "No hay participantes para mostrar con el filtro actual."
    }</p>`;
    return;
  }

  const pag = paginarArray(filtrados, state.listaPagina, state.listaPorPagina);
  state.listaPagina = pag.pagina;

  cont.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Apellidos</th>
            <th>Nombres</th>
            <th>Correo</th>
            <th>Estado</th>
            <th>Acciones</th>
          </tr>
        </thead>
        <tbody>
          ${pag.items
            .map((p, i) => {
              const realIdx = state.listaParticipantes.indexOf(p);
              const esActivo = p.activo !== false;
              const estadoBadge = esActivo
                ? `<span class="badge badge-a">Activo</span>`
                : `<span class="badge badge-neutral">Inactivo</span>`;
              return `
            <tr class="${esActivo ? "" : "row-inactivo"}">
              <td class="num muted">${pag.inicio + i + 1}</td>
              <td><strong>${escapeHtml(p.apellidos)}</strong></td>
              <td>${escapeHtml(p.nombres)}</td>
              <td class="mono-text">${escapeHtml(p.correo)}</td>
              <td>${estadoBadge}</td>
              <td>
                <div class="cell-actions">
                  <button type="button" class="btn btn-secondary btn-xs btn-editar-participante" data-idx="${realIdx}">Editar</button>
                  <button type="button" class="btn btn-danger btn-xs btn-eliminar-participante" data-idx="${realIdx}">Eliminar</button>
                </div>
              </td>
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
      "lista-base",
      false
    )}
  `;
}

export function actualizarAvisoCambioCorreo() {
  const aviso = document.getElementById("part-correo-aviso");
  const correoEl = document.getElementById("part-correo");
  if (!aviso || !correoEl) return;
  const ctx = state.participanteCtx;
  const mostrar = Boolean(
    ctx &&
    ctx.modo === "editar" &&
    normTexto(correoEl.value) &&
    normTexto(correoEl.value) !== normTexto(ctx.correoOriginal)
  );
  aviso.classList.toggle("is-hidden", !mostrar);
}

export function abrirModalParticipante(modo, participante = null) {
  state.participanteCtx = {
    modo,
    correoOriginal: participante ? participante.correo : "",
  };
  document.getElementById("modal-participante-titulo").textContent =
    modo === "editar" ? "Editar estudiante" : "Agregar estudiante";
  document.getElementById("part-apellidos").value = participante ? participante.apellidos : "";
  document.getElementById("part-nombres").value = participante ? participante.nombres : "";
  document.getElementById("part-correo").value = participante ? participante.correo : "";
  const activoGroup = document.getElementById("part-activo-group");
  const activoCheck = document.getElementById("part-activo");
  if (activoGroup && activoCheck) {
    activoGroup.classList.toggle("is-hidden", modo !== "editar");
    activoCheck.checked = participante ? participante.activo !== false : true;
  }
  actualizarAvisoCambioCorreo();
  abrirModal("modal-participante");
  document.getElementById("part-apellidos").focus();
}

export async function guardarParticipante(e) {
  e.preventDefault();
  const apellidos = document.getElementById("part-apellidos").value.trim();
  const nombres = document.getElementById("part-nombres").value.trim();
  const correo = document.getElementById("part-correo").value.trim();
  if (!apellidos || !nombres || !correo) {
    showToast("Apellidos, nombres y correo son obligatorios.", "error");
    return;
  }

  const ctx = state.participanteCtx || { modo: "agregar" };
  const btnGuardarPart = e.currentTarget.querySelector('[type="submit"]');
  if (btnGuardarPart && btnGuardarPart.disabled) return;
  if (btnGuardarPart) btnGuardarPart.disabled = true;
  try {
    if (ctx.modo === "editar") {
      const activoCheck = document.getElementById("part-activo");
      const activo = activoCheck ? Boolean(activoCheck.checked) : true;
      await apiJson("/api/lista", {
        method: "PUT",
        body: {
          correo_original: ctx.correoOriginal,
          apellidos,
          nombres,
          correo,
          activo,
        },
      });
      showToast("Estudiante actualizado (respaldo creado en .backups/).", "success");
    } else {
      await apiJson("/api/lista", {
        method: "POST",
        body: { apellidos, nombres, correo },
      });
      showToast("Estudiante agregado a lista.csv (respaldo creado en .backups/).", "success");
    }
    cerrarModal("modal-participante");
    await cargarListaBase();
    if (_onListaActualizada) _onListaActualizada();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    if (btnGuardarPart) btnGuardarPart.disabled = false;
  }
}

export async function eliminarParticipante(idx) {
  if (state.eliminandoParticipante) return;
  const p = state.listaParticipantes[idx];
  if (!p) return;
  const ok = await pedirConfirmacion({
    titulo: "Eliminar estudiante",
    mensajeHtml: `<p>¿Seguro que deseas eliminar a <strong>${escapeHtml(p.apellidos)}, ${escapeHtml(p.nombres)}</strong> (<span class="mono-text">${escapeHtml(p.correo)}</span>) de <code>lista.csv</code>?</p><p class="muted">Se guardará un respaldo automático en <code>.backups/</code> antes de eliminar.</p>`,
    textoBoton: "Eliminar",
    peligro: true,
  });
  if (!ok) return;

  state.eliminandoParticipante = true;
  try {
    await apiJson("/api/lista", {
      method: "DELETE",
      body: { correo: p.correo },
    });
    showToast("Estudiante eliminado de lista.csv.", "success");
    await cargarListaBase();
    if (_onListaActualizada) await _onListaActualizada();
    await notificarBadgeDias();
    if (Array.isArray(state.raws) && state.raws.length > 0) {
      const banner = document.getElementById("lista-banner-reprocesar");
      if (banner) banner.classList.remove("is-hidden");
    }
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    state.eliminandoParticipante = false;
  }
}


export function registrarEventosLista(onListaActualizada) {
  _onListaActualizada = onListaActualizada;
  const listaDropzone = document.getElementById("lista-dropzone");
  const inputListaCsv = document.getElementById("input-lista-csv");
  listaDropzone.addEventListener("click", () => inputListaCsv.click());
  listaDropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      inputListaCsv.click();
    }
  });
  inputListaCsv.addEventListener("change", (e) => {
    seleccionarArchivoListaCsv(e.target.files);
    inputListaCsv.value = "";
  });
  listaDropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    listaDropzone.classList.add("is-dragover");
  });
  listaDropzone.addEventListener("dragleave", () => listaDropzone.classList.remove("is-dragover"));
  listaDropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    listaDropzone.classList.remove("is-dragover");
    if (e.dataTransfer && e.dataTransfer.files) {
      seleccionarArchivoListaCsv(e.dataTransfer.files);
    }
  });
  document.getElementById("btn-limpiar-lista-csv").addEventListener("click", () => {
    state.listaArchivoPendiente = null;
    state.listaPagina = 1;
    renderListaImportPreview();
  });
  document.getElementById("btn-importar-lista-csv").addEventListener("click", importarListaCsv);

  document.getElementById("lista-buscar").addEventListener(
    "input",
    debounce(() => {
      state.listaPagina = 1;
      cargarListaBase();
    }, 180)
  );
  document.getElementById("lista-filtro-estado").addEventListener("click", (e) => {
    const btn = e.target.closest(".pill-btn[data-lista-estado]");
    if (!btn) return;
    state.listaFiltroEstado = btn.dataset.listaEstado;
    state.listaPagina = 1;
    document.querySelectorAll("#lista-filtro-estado .pill-btn").forEach((b) => {
      b.classList.toggle("is-active", b === btn);
    });
    renderListaBase();
  });
  document.getElementById("lista-por-pagina").addEventListener("change", (e) => {
    const val = Number(e.target.value);
    if ([0, 10, 25, 50, 100].includes(val)) {
      state.listaPorPagina = val;
      state.listaPagina = 1;
      renderListaBase();
    }
  });
  document.getElementById("btn-agregar-estudiante").addEventListener("click", () => {
    abrirModalParticipante("agregar");
  });
  document.getElementById("lista-tabla-wrapper").addEventListener("click", (e) => {
    const pageBtn = e.target.closest(".page-btn[data-page-scope='lista-base']");
    if (pageBtn && !pageBtn.disabled) {
      const page = Number(pageBtn.dataset.page);
      if (Number.isFinite(page) && page >= 1) {
        state.listaPagina = page;
        renderListaBase();
        desplazarAlInicioDe(document.getElementById("lista-tabla-wrapper"));
      }
      return;
    }
    const btnEdit = e.target.closest(".btn-editar-participante");
    if (btnEdit) {
      const p = state.listaParticipantes[Number(btnEdit.dataset.idx)];
      if (p) abrirModalParticipante("editar", p);
      return;
    }
    const btnDel = e.target.closest(".btn-eliminar-participante");
    if (btnDel) {
      eliminarParticipante(Number(btnDel.dataset.idx));
    }
  });
  document.getElementById("part-correo").addEventListener("input", actualizarAvisoCambioCorreo);
  document.getElementById("form-participante").addEventListener("submit", guardarParticipante);

}
