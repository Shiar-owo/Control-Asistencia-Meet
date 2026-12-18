/** Cliente HTTP JSON, guardias de concurrencia y apertura en el sistema. */

import { showToast } from "./ui/toast.js";

const guardiasActivas = new Set();

export async function conGuardia(clave, fn, btnEl = null) {
  if (guardiasActivas.has(clave)) return;
  guardiasActivas.add(clave);
  if (btnEl) btnEl.disabled = true;
  try {
    return await fn();
  } finally {
    guardiasActivas.delete(clave);
    if (btnEl) btnEl.disabled = false;
  }
}

export async function apiJson(url, options = {}) {
  const opts = { ...options };
  if (opts.body !== undefined && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
    opts.headers = {
      "Content-Type": "application/json",
      ...(opts.headers || {}),
    };
  }
  const resp = await fetch(url, opts);
  let data = {};
  const text = await resp.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch (_) {
      data = { error: text };
    }
  }
  if (!resp.ok) {
    const err = new Error(data.error || `Error HTTP ${resp.status}`);
    err.status = resp.status;
    err.data = data;
    throw err;
  }
  return data;
}

export async function abrirEnSistema(tipo, fecha = null) {
  try {
    const res = await apiJson("/api/abrir", {
      method: "POST",
      body: { tipo, fecha },
    });
    showToast(`Abriendo: ${res.ruta}`, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}
