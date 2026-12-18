/** Notificaciones toast y copiado al portapapeles. */

export function showToast(mensaje, tipo = "info", duracion = 4000) {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = `toast toast-${tipo}`;
  const span = document.createElement("span");
  span.textContent = String(mensaje ?? "");
  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "toast-close";
  closeBtn.setAttribute("aria-label", "Cerrar aviso");
  closeBtn.innerHTML = "&times;";
  const remove = () => {
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  };
  closeBtn.addEventListener("click", remove);
  toast.appendChild(span);
  toast.appendChild(closeBtn);
  container.appendChild(toast);
  if (duracion > 0) {
    setTimeout(remove, duracion);
  }
}

export async function copiarAlPortapapeles(texto, mensajeExito) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(texto);
    } else {
      const ta = document.createElement("textarea");
      ta.value = texto;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    showToast(mensajeExito, "success");
  } catch (err) {
    showToast(`No se pudo copiar al portapapeles: ${err.message}`, "error");
  }
}
