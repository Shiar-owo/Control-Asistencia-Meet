/** Modal Editar / Justificar asistencia desde cualquier pestaña. */

import { apiJson } from "../api.js";
import { state } from "../state.js";
import { cargarDiasYReporte } from "../tabs/dia.js";
import { cargarEstudiantesSidebar, seleccionarEstudiante } from "../tabs/estudiante.js";
import { cargarResumenYMatriz } from "../tabs/matriz.js";
import { renderSubirResultados } from "../tabs/subir.js";
import { abrirModal, cerrarModal } from "./modales.js";
import { showToast } from "./toast.js";
import { escapeHtml, fmtFechaConDia, normTexto } from "../utils/formato.js";

export function abrirModalJustificar(dataset) {
  state.justificarCtx = {
    ctx: dataset.ctx,
    fecha: dataset.fecha,
    correo: dataset.correo,
    resIdx: Number(dataset.resIdx || 0),
  };

  document.getElementById("justificar-info").innerHTML = `
    <div><strong>${escapeHtml(dataset.apellidos)}, ${escapeHtml(dataset.nombres)}</strong></div>
    <div class="muted mono-text">${escapeHtml(dataset.correo)}</div>
    <div class="muted">Fecha: <strong>${escapeHtml(fmtFechaConDia(dataset.fecha))}</strong> · Permanencia: ${escapeHtml(dataset.perm || "—")}</div>
  `;

  const estActual = (dataset.estado || "F").toUpperCase();
  document.querySelectorAll('input[name="justificar-estado"]').forEach((radio) => {
    radio.checked = radio.value === estActual;
  });
  document.getElementById("justificar-observacion").value = dataset.obs || "";
  abrirModal("modal-justificar");
}

export async function guardarJustificacion(e) {
  e.preventDefault();
  const ctx = state.justificarCtx;
  if (!ctx) return;

  const radio = document.querySelector('input[name="justificar-estado"]:checked');
  const estado = radio ? radio.value : "F";
  const observacion = document.getElementById("justificar-observacion").value.trim();

  const btnGuardar = e.currentTarget.querySelector('[type="submit"]');
  if (btnGuardar && btnGuardar.disabled) return;
  if (btnGuardar) btnGuardar.disabled = true;
  try {
    const resp = await apiJson("/api/reporte/registro", {
      method: "PATCH",
      body: {
        fecha: ctx.fecha,
        correo: ctx.correo,
        estado,
        observacion,
      },
    });
    cerrarModal("modal-justificar");
    showToast(`Registro actualizado (${fmtFechaConDia(ctx.fecha)} → ${estado}).`, "success");

    // Actualizar vistas relevantes
    if (ctx.ctx === "subir") {
      const resItem = state.subirResultados[ctx.resIdx];
      if (resItem && resItem.registros) {
        const target = resItem.registros.find(
          (r) => normTexto(r.correo) === normTexto(ctx.correo)
        );
        if (target && resp.registro) {
          Object.assign(target, resp.registro);
          if (target.asistencia !== "F") target.casi_llego = false;
          resItem.resumen.casi_llego = resItem.registros.filter(
            (r) => r.casi_llego && r.asistencia === "F"
          ).length;
          resItem.resumen.asistencias = resItem.registros.filter((r) => r.asistencia === "A").length;
          resItem.resumen.faltas = resItem.registros.filter((r) => r.asistencia === "F").length;
          resItem.resumen.justificados = resItem.registros.filter((r) => r.asistencia === "J").length;
          resItem.resumen.porcentaje = resItem.registros.length
            ? Number(((resItem.resumen.asistencias / resItem.registros.length) * 100).toFixed(1))
            : 0;
        }
        renderSubirResultados();
      }
    } else if (ctx.ctx === "dia") {
      await cargarDiasYReporte();
    } else if (ctx.ctx === "estudiante") {
      await Promise.all([
        cargarEstudiantesSidebar(),
        seleccionarEstudiante(ctx.correo),
      ]);
    } else if (ctx.ctx === "matriz") {
      await cargarResumenYMatriz();
    }
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    if (btnGuardar) btnGuardar.disabled = false;
  }
}


export function registrarEventosJustificar() {
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".btn-editar-registro");
    if (btn) {
      abrirModalJustificar(btn.dataset);
    }
  });

  // Chips rápidos y submit de modal justificar
  document.querySelectorAll(".chip-btn[data-chip]").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.getElementById("justificar-observacion").value = chip.dataset.chip;
    });
  });
  document.getElementById("form-justificar").addEventListener("submit", guardarJustificacion);
}
