/** Utilidades de formato, normalización, fechas y validación. */

import { state } from "../state.js";

export function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function normTexto(str) {
  return String(str || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

export function fmtMinutos(minutos) {
  const total = Math.max(0, Math.round(Number(minutos) || 0));
  const h = Math.floor(total / 60);
  const m = total % 60;
  return `${h} h ${String(m).padStart(2, "0")} min`;
}

export function fmtTamano(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export function isoToDmy(iso) {
  if (!iso) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso).trim());
  if (!m) return "";
  return `${m[3]}-${m[2]}-${m[1]}`;
}

export const DIAS_SEMANA = [
  "Domingo",
  "Lunes",
  "Martes",
  "Miércoles",
  "Jueves",
  "Viernes",
  "Sábado",
];
export const DIAS_SEMANA_CORTOS = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
export const MESES_NOMBRE = [
  "Enero",
  "Febrero",
  "Marzo",
  "Abril",
  "Mayo",
  "Junio",
  "Julio",
  "Agosto",
  "Septiembre",
  "Octubre",
  "Noviembre",
  "Diciembre",
];

export function parseFechaDmyLocal(dmy) {
  const m = /^(\d{2})-(\d{2})-(\d{4})$/.exec(String(dmy || "").trim());
  if (!m) return null;
  const dia = Number(m[1]);
  const mes = Number(m[2]);
  const anio = Number(m[3]);
  const d = new Date(anio, mes - 1, dia);
  if (d.getFullYear() !== anio || d.getMonth() !== mes - 1 || d.getDate() !== dia) {
    return null;
  }
  return d;
}

export function diaSemanaDmy(dmy, diaServidor = null) {
  if (diaServidor) return diaServidor;
  const d = parseFechaDmyLocal(dmy);
  return d ? DIAS_SEMANA[d.getDay()] : "";
}

export function diaCortoDmy(dmy, diaCortoServidor = null) {
  if (diaCortoServidor) return diaCortoServidor;
  const d = parseFechaDmyLocal(dmy);
  return d ? DIAS_SEMANA_CORTOS[d.getDay()] : "";
}

export function parseIsoLocal(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || "").trim());
  if (!m) return null;
  const anio = Number(m[1]);
  const mes = Number(m[2]);
  const dia = Number(m[3]);
  const d = new Date(anio, mes - 1, dia);
  if (d.getFullYear() !== anio || d.getMonth() !== mes - 1 || d.getDate() !== dia) {
    return null;
  }
  return d;
}

export function fmtFechaConDia(dmy, diaServidor = null) {
  if (!dmy) return "";
  const dia = diaSemanaDmy(dmy, diaServidor);
  return dia ? `${dmy} (${dia})` : String(dmy);
}

export function fmtDiaComaFecha(dmy, diaServidor = null) {
  if (!dmy) return "";
  const dia = diaSemanaDmy(dmy, diaServidor);
  return dia ? `${dia}, ${dmy}` : String(dmy);
}

export function enumerarDiasRangoIso(desdeIso, hastaIso, maxDias = 366) {
  const dIni = parseIsoLocal(desdeIso);
  const dFin = parseIsoLocal(hastaIso);
  if (!dIni || !dFin || dIni > dFin) {
    return { dias: [], truncado: false };
  }
  const dias = [];
  const cursor = new Date(dIni.getTime());
  let truncado = false;
  while (cursor <= dFin) {
    if (dias.length >= maxDias) {
      truncado = true;
      break;
    }
    const anio = cursor.getFullYear();
    const mes = String(cursor.getMonth() + 1).padStart(2, "0");
    const dia = String(cursor.getDate()).padStart(2, "0");
    const fecha_iso = `${anio}-${mes}-${dia}`;
    const fecha = `${dia}-${mes}-${anio}`;
    const dia_semana = DIAS_SEMANA[cursor.getDay()];
    dias.push({ fecha, fecha_iso, dia_semana });
    cursor.setDate(cursor.getDate() + 1);
  }
  return { dias, truncado };
}

export function calcularFaltantesEnRango(desdeIso, hastaIso) {
  const todasFechasIso = [
    ...(state.raws || []).map((r) => r.fecha_iso),
    ...(state.dias || []).map((d) => d.fecha_iso),
  ]
    .filter(Boolean)
    .sort();

  let effDesdeIso = desdeIso;
  let effHastaIso = hastaIso;
  if (!effDesdeIso && effHastaIso) {
    effDesdeIso = todasFechasIso.length && todasFechasIso[0] < effHastaIso
      ? todasFechasIso[0]
      : effHastaIso;
  } else if (effDesdeIso && !effHastaIso) {
    const ultima = todasFechasIso.length ? todasFechasIso[todasFechasIso.length - 1] : effDesdeIso;
    effHastaIso = ultima > effDesdeIso ? ultima : effDesdeIso;
  }

  if (!effDesdeIso || !effHastaIso || effDesdeIso > effHastaIso) {
    return { dias: [], truncado: false, effDesdeIso, effHastaIso };
  }

  const { dias: todosDias, truncado } = enumerarDiasRangoIso(effDesdeIso, effHastaIso);
  const fechasRawSet = new Set((state.raws || []).map((r) => r.fecha_iso));
  const fechasDiasSet = new Set((state.dias || []).map((d) => d.fecha_iso));
  const faltantes = todosDias
    .filter((d) => !fechasRawSet.has(d.fecha_iso))
    .map((d) => ({
      ...d,
      tiene_reporte: fechasDiasSet.has(d.fecha_iso),
    }));

  return { dias: faltantes, truncado, effDesdeIso, effHastaIso };
}

export function fmtMesClave(mesClave) {
  const m = /^(\d{4})-(\d{2})$/.exec(String(mesClave || "").trim());
  if (!m) return String(mesClave || "");
  const mesIdx = Number(m[2]) - 1;
  const nombre = MESES_NOMBRE[mesIdx] || m[2];
  return `${nombre} ${m[1]}`;
}

export function dmyToIso(dmy) {
  if (!dmy) return "";
  const m = /^(\d{2})-(\d{2})-(\d{4})$/.exec(String(dmy).trim());
  if (!m) return "";
  return `${m[3]}-${m[2]}-${m[1]}`;
}

export function validarFechaCalendario(anio, mes, dia) {
  const d = new Date(anio, mes - 1, dia);
  return (
    d.getFullYear() === anio &&
    d.getMonth() === mes - 1 &&
    d.getDate() === dia
  );
}

export function detectarFechaDeNombre(nombre) {
  const base = String(nombre || "").split(/[\\/]/).pop() || "";
  const patrones = [
    {
      re: /(?<!\d)(\d{2})-(\d{2})-(\d{4})(?!\d)/g,
      extract: (g) => [Number(g[3]), Number(g[2]), Number(g[1])],
    },
    {
      re: /(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)/g,
      extract: (g) => [Number(g[1]), Number(g[2]), Number(g[3])],
    },
    {
      re: /(?<!\d)(\d{2})-(\d{2})-(\d{2})(?!\d)/g,
      extract: (g) => [2000 + Number(g[3]), Number(g[2]), Number(g[1])],
    },
  ];
  for (const p of patrones) {
    let match;
    while ((match = p.re.exec(base)) !== null) {
      const [anio, mes, dia] = p.extract(match);
      if (validarFechaCalendario(anio, mes, dia)) {
        const iso = `${String(anio).padStart(4, "0")}-${String(mes).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
        const dmy = `${String(dia).padStart(2, "0")}-${String(mes).padStart(2, "0")}-${String(anio).padStart(4, "0")}`;
        return { iso, dmy };
      }
    }
  }
  return null;
}

export function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const chunk = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode.apply(null, chunk);
  }
  return btoa(binary);
}

export function debounce(fn, delayMs) {
  let timer = null;
  return (...args) => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delayMs);
  };
}

export function badgeEstadoHtml(estado) {
  const est = String(estado || "").toUpperCase();
  if (est === "A") return `<span class="badge badge-a">A</span>`;
  if (est === "F") return `<span class="badge badge-f">F</span>`;
  if (est === "J") return `<span class="badge badge-j">J</span>`;
  return `<span class="badge badge-neutral">${escapeHtml(est || "—")}</span>`;
}

export function leerMinimoDeInputs(horasId, minId) {
  const hRaw = Number(document.getElementById(horasId).value);
  const mRaw = Number(document.getElementById(minId).value);
  const h = Number.isFinite(hRaw) ? Math.max(0, Math.floor(hRaw)) : 0;
  const m = Number.isFinite(mRaw) ? Math.max(0, Math.floor(mRaw)) : 0;
  return h * 60 + m;
}
