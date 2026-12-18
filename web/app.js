(() => {
  "use strict";

  // -------------------------------------------------------------------------
  // Estado global de la aplicación
  // -------------------------------------------------------------------------
  const state = {
    activeTab: "subir",
    config: {
      minimo_defecto: 155,
      margen_casi_defecto: 10,
      carpeta_descargas: "",
      lista_existe: true,
    },
    descargas: [],
    descargasBusqueda: "",
    descargasSoloPendientes: false,
    descargasPagina: 1,
    descargasPorPagina: 6,
    cola: [],
    subirResultados: [],
    subirResultadosPaginas: {},
    dias: [],
    diaMesSeleccionado: "",
    diaSeleccionado: "",
    diaReporteActual: null,
    diaTodosRegistros: [],
    diaEstadoFiltro: "",
    diaBusqueda: "",
    diaOcultarMonitores: false,
    diaPagina: 1,
    diaPorPagina: 25,
    diaAuditPagina: 1,
    diaAuditPorPagina: 10,
    subirOcultarMonitores: false,
    raws: [],
    estudiantesLista: [],
    estudianteSeleccionadoCorreo: "",
    estudianteDetalle: null,
    estSoloFaltas: false,
    estPagina: 1,
    estPorPagina: 10,
    estHistFiltro: "",
    estHistPagina: 1,
    estHistPorPagina: 10,
    tema: "light",
    matrizVista: "resumen",
    matrizOrden: "alfabetico",
    matrizData: null,
    matrizEstudiantes: [],
    matrizPagina: 1,
    matrizPorPagina: 25,
    listaParticipantes: [],
    listaFiltroEstado: "",
    listaPagina: 1,
    listaPorPagina: 25,
    listaArchivoPendiente: null,
    justificarCtx: null,
    participanteCtx: null,
    confirmCallback: null,
    combinarResolve: null,
    faltantesRangoResolve: null,
    subirFaltantesCtx: null,
  };

  // -------------------------------------------------------------------------
  // Utilidades de seguridad, formato y red
  // -------------------------------------------------------------------------
  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function normTexto(str) {
    return String(str || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .trim();
  }

  function fmtMinutos(minutos) {
    const total = Math.max(0, Math.round(Number(minutos) || 0));
    const h = Math.floor(total / 60);
    const m = total % 60;
    return `${h} h ${String(m).padStart(2, "0")} min`;
  }

  // -------------------------------------------------------------------------
  // Tema claro / oscuro y paginación reutilizable
  // -------------------------------------------------------------------------
  const THEME_STORAGE_KEY = "cepre-asistencia-theme";

  function obtenerTemaInicial() {
    const actual = document.documentElement.dataset.theme;
    if (actual === "dark" || actual === "light") return actual;
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "dark" || saved === "light") return saved;
      if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
        return "dark";
      }
    } catch (_e) {
      // Ignorar si localStorage no está disponible
    }
    return "light";
  }

  function actualizarBotonTema(tema) {
    const btn = document.getElementById("btn-toggle-tema");
    if (!btn) return;
    const esOscuro = tema === "dark";
    const icono = esOscuro
      ? `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line></svg>`
      : `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>`;
    const slot = btn.querySelector(".theme-icon-slot");
    const label = btn.querySelector(".theme-label");
    if (slot) slot.innerHTML = icono;
    if (label) label.textContent = esOscuro ? "Modo claro" : "Modo oscuro";
    btn.setAttribute("aria-pressed", esOscuro ? "true" : "false");
    btn.title = esOscuro ? "Cambiar a modo claro" : "Cambiar a modo oscuro";
  }

  function aplicarTema(tema, persistir = true) {
    const valido = tema === "dark" ? "dark" : "light";
    state.tema = valido;
    document.documentElement.dataset.theme = valido;
    if (persistir) {
      try {
        localStorage.setItem(THEME_STORAGE_KEY, valido);
      } catch (_e) {
        // Ignorar si localStorage está bloqueado
      }
    }
    actualizarBotonTema(valido);
  }

  function construirPaginasVisibles(actual, total, maxBotones = 7) {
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

  function renderPaginacionHtml(paginaActual, totalPaginas, totalItems, inicio, fin, scope, compact = false) {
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

  const OPCIONES_POR_PAGINA = [
    { val: 10, label: "10" },
    { val: 25, label: "25" },
    { val: 50, label: "50" },
    { val: 100, label: "100" },
    { val: 0, label: "Todos" },
  ];

  function renderOpcionesPorPaginaHtml(seleccionado) {
    return OPCIONES_POR_PAGINA.map(
      (o) =>
        `<option value="${o.val}" ${Number(seleccionado) === o.val ? "selected" : ""}>${escapeHtml(o.label)}</option>`
    ).join("");
  }

  function paginarArray(lista, pagina, porPagina) {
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

  function desplazarAlInicioDe(el, incluirStickyDia = false) {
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

  function fmtTamano(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function isoToDmy(iso) {
    if (!iso) return "";
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso).trim());
    if (!m) return "";
    return `${m[3]}-${m[2]}-${m[1]}`;
  }

  const DIAS_SEMANA = [
    "Domingo",
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
  ];
  const DIAS_SEMANA_CORTOS = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
  const MESES_NOMBRE = [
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

  function parseFechaDmyLocal(dmy) {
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

  function diaSemanaDmy(dmy, diaServidor = null) {
    if (diaServidor) return diaServidor;
    const d = parseFechaDmyLocal(dmy);
    return d ? DIAS_SEMANA[d.getDay()] : "";
  }

  function diaCortoDmy(dmy, diaCortoServidor = null) {
    if (diaCortoServidor) return diaCortoServidor;
    const d = parseFechaDmyLocal(dmy);
    return d ? DIAS_SEMANA_CORTOS[d.getDay()] : "";
  }

  function parseIsoLocal(iso) {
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

  function fmtFechaConDia(dmy, diaServidor = null) {
    if (!dmy) return "";
    const dia = diaSemanaDmy(dmy, diaServidor);
    return dia ? `${dmy} (${dia})` : String(dmy);
  }

  function fmtDiaComaFecha(dmy, diaServidor = null) {
    if (!dmy) return "";
    const dia = diaSemanaDmy(dmy, diaServidor);
    return dia ? `${dia}, ${dmy}` : String(dmy);
  }

  function enumerarDiasRangoIso(desdeIso, hastaIso, maxDias = 366) {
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

  function calcularFaltantesEnRango(desdeIso, hastaIso) {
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

  function fmtMesClave(mesClave) {
    const m = /^(\d{4})-(\d{2})$/.exec(String(mesClave || "").trim());
    if (!m) return String(mesClave || "");
    const mesIdx = Number(m[2]) - 1;
    const nombre = MESES_NOMBRE[mesIdx] || m[2];
    return `${nombre} ${m[1]}`;
  }

  function dmyToIso(dmy) {
    if (!dmy) return "";
    const m = /^(\d{2})-(\d{2})-(\d{4})$/.exec(String(dmy).trim());
    if (!m) return "";
    return `${m[3]}-${m[2]}-${m[1]}`;
  }

  function validarFechaCalendario(anio, mes, dia) {
    const d = new Date(anio, mes - 1, dia);
    return (
      d.getFullYear() === anio &&
      d.getMonth() === mes - 1 &&
      d.getDate() === dia
    );
  }

  function detectarFechaDeNombre(nombre) {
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

  function arrayBufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    const chunkSize = 0x8000;
    let binary = "";
    for (let i = 0; i < bytes.length; i += chunkSize) {
      const chunk = bytes.subarray(i, i + chunkSize);
      binary += String.fromCharCode.apply(null, chunk);
    }
    return btoa(binary);
  }

  function debounce(fn, delayMs) {
    let timer = null;
    return (...args) => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => fn(...args), delayMs);
    };
  }

  async function apiJson(url, options = {}) {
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

  function showToast(mensaje, tipo = "info", duracion = 4000) {
    const container = document.getElementById("toast-container");
    const toast = document.createElement("div");
    toast.className = `toast toast-${tipo}`;
    toast.innerHTML = `
      <span>${escapeHtml(mensaje)}</span>
      <button type="button" class="toast-close" aria-label="Cerrar aviso">&times;</button>
    `;
    const closeBtn = toast.querySelector(".toast-close");
    const remove = () => {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    };
    closeBtn.addEventListener("click", remove);
    container.appendChild(toast);
    if (duracion > 0) {
      setTimeout(remove, duracion);
    }
  }

  async function copiarAlPortapapeles(texto, mensajeExito) {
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

  function badgeEstadoHtml(estado) {
    const est = String(estado || "").toUpperCase();
    if (est === "A") return `<span class="badge badge-a">A</span>`;
    if (est === "F") return `<span class="badge badge-f">F</span>`;
    if (est === "J") return `<span class="badge badge-j">J</span>`;
    return `<span class="badge badge-neutral">${escapeHtml(est || "—")}</span>`;
  }

  // -------------------------------------------------------------------------
  // Modales
  // -------------------------------------------------------------------------
  function abrirModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove("is-hidden");
  }

  function cerrarModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add("is-hidden");
  }

  function pedirConfirmacion({ titulo, mensajeHtml, textoBoton = "Confirmar", peligro = false }) {
    return new Promise((resolve) => {
      document.getElementById("modal-confirmar-titulo").textContent = titulo;
      document.getElementById("modal-confirmar-mensaje").innerHTML = mensajeHtml;
      const btnAceptar = document.getElementById("btn-confirmar-aceptar");
      btnAceptar.textContent = textoBoton;
      btnAceptar.className = peligro ? "btn btn-danger" : "btn btn-primary";

      if (state.confirmCallback) state.confirmCallback(false);
      const cb = (ok) => {
        if (state.confirmCallback === cb) state.confirmCallback = null;
        cerrarModal("modal-confirmar");
        resolve(ok);
      };
      state.confirmCallback = cb;
      abrirModal("modal-confirmar");
      btnAceptar.focus();
    });
  }

  // -------------------------------------------------------------------------
  // Navegación por pestañas
  // -------------------------------------------------------------------------
  function cambiarTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("is-active", panel.id === `panel-${tabName}`);
    });

    if (tabName === "subir") {
      cargarDescargas();
    } else if (tabName === "dia") {
      cargarDiasYReporte();
      requestAnimationFrame(actualizarStickyDia);
    } else if (tabName === "estudiante") {
      cargarEstudiantesSidebar().then(() => {
        if (state.estudianteSeleccionadoCorreo && state.activeTab === "estudiante") {
          seleccionarEstudiante(state.estudianteSeleccionadoCorreo);
        }
      });
    } else if (tabName === "matriz") {
      cargarResumenYMatriz();
    } else if (tabName === "lista") {
      cargarListaBase();
    }
  }

  // -------------------------------------------------------------------------
  // Configuración inicial y barra superior
  // -------------------------------------------------------------------------
  async function cargarConfig() {
    try {
      const cfg = await apiJson("/api/config");
      state.config = cfg;
      const def = Number(cfg.minimo_defecto) || 155;
      const h = Math.floor(def / 60);
      const m = def % 60;
      document.getElementById("subir-horas").value = String(h);
      document.getElementById("subir-minutos").value = String(m);
      document.getElementById("dia-reprocesar-horas").value = String(h);
      document.getElementById("dia-reprocesar-minutos").value = String(m);
      const loteH = document.getElementById("reproc-lote-horas");
      const loteM = document.getElementById("reproc-lote-minutos");
      if (loteH) loteH.value = String(h);
      if (loteM) loteM.value = String(m);
      document.getElementById("btn-restaurar-minimo").textContent = `Restaurar ${fmtMinutos(def)}`;
      const presetDef = document.getElementById("btn-preset-defecto");
      if (presetDef) {
        presetDef.dataset.minimo = String(def);
        presetDef.textContent = `${fmtMinutos(def)} (Defecto)`;
      }
      const presetLoteDef = document.getElementById("btn-reproc-lote-defecto");
      if (presetLoteDef) {
        presetLoteDef.dataset.minimo = String(def);
        presetLoteDef.textContent = `${fmtMinutos(def)} (Defecto)`;
      }
      actualizarResumenMinimoSubir();
      actualizarResumenMinimoReprocesar();
      actualizarResumenMinimoReprocLote();

      const alertaLista = document.getElementById("alerta-sin-lista");
      alertaLista.classList.toggle("is-hidden", Boolean(cfg.lista_existe));

      const sub = document.getElementById("topbar-estado-lista");
      sub.textContent = cfg.lista_existe
        ? "Sistema local activo · lista.csv cargada"
        : "Sistema local activo · Falta lista.csv";
    } catch (err) {
      showToast(`No se pudo cargar la configuración: ${err.message}`, "error");
    }
  }

  async function abrirEnSistema(tipo, fecha = null) {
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

  async function apagarServidor() {
    const ok = await pedirConfirmacion({
      titulo: "Apagar servidor",
      mensajeHtml:
        "<p>¿Deseas detener el servidor local de Control de Asistencia?</p>" +
        '<p class="muted">Podrás volver a iniciarlo cuando lo necesites.</p>',
      textoBoton: "Apagar servidor",
      peligro: true,
    });
    if (!ok) return;

    try {
      await apiJson("/api/apagar", { method: "POST", body: {} });
      abrirModal("overlay-apagado");
    } catch (err) {
      showToast(`Error al apagar servidor: ${err.message}`, "error");
    }
  }

  // -------------------------------------------------------------------------
  // Pestaña 1: Subir informes
  // -------------------------------------------------------------------------
  function leerMinimoDeInputs(horasId, minId) {
    const hRaw = Number(document.getElementById(horasId).value);
    const mRaw = Number(document.getElementById(minId).value);
    const h = Number.isFinite(hRaw) ? Math.max(0, Math.floor(hRaw)) : 0;
    const m = Number.isFinite(mRaw) ? Math.max(0, Math.floor(mRaw)) : 0;
    return h * 60 + m;
  }

  function actualizarResumenMinimoSubir() {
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

  async function cargarDescargas() {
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

  function renderDescargas() {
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

  const enVuelo = new Set();
  async function conGuardia(clave, fn, boton = null) {
    if (enVuelo.has(clave)) return undefined;
    enVuelo.add(clave);
    if (boton) boton.disabled = true;
    try {
      return await fn();
    } finally {
      enVuelo.delete(clave);
      if (boton) boton.disabled = false;
    }
  }

  function procesarDesdeDescargas(idx) {
    return conGuardia("descargas", () => procesarDesdeDescargasInterno(idx));
  }

  async function procesarDesdeDescargasInterno(idx) {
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

  function procesarTodosPendientes() {
    const btn = document.getElementById("btn-procesar-todos-pendientes");
    return conGuardia("descargas", procesarTodosPendientesInterno, btn).finally(() => {
      renderDescargas();
    });
  }

  async function procesarTodosPendientesInterno() {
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

  async function agregarArchivosACola(fileList) {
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

  function renderCola() {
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

  async function procesarCola() {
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

  async function ejecutarProcesamiento(payload, archivosOrigen = null) {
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

  function capturarDetallesAbiertos(contId) {
    const cont = document.getElementById(contId);
    if (!cont) return [];
    return Array.from(cont.querySelectorAll("details.audit-details")).map((d) => d.open);
  }

  function restaurarDetallesAbiertos(contId, abiertos) {
    const cont = document.getElementById(contId);
    if (!cont) return;
    cont.querySelectorAll("details.audit-details").forEach((d, i) => {
      if (abiertos[i]) d.open = true;
    });
  }

  function renderAuditFueraDeLista(fueraLista, ocultarMonitores, switchClass, idAttr = "", pagOpts = null) {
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

  function renderTablaAsistenciaHtml(registros, opciones = {}) {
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

  function renderSubirResultados() {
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

  // -------------------------------------------------------------------------
  // Pestaña 2: Por día
  // -------------------------------------------------------------------------
  let _stickyScrollRaf = null;
  let _auditHighlightTimer = null;

  function sincronizarAlturaTopbar() {
    const topbar = document.querySelector(".topbar");
    if (!topbar) return;
    const h = Math.round(topbar.getBoundingClientRect().height);
    if (h > 0) {
      document.documentElement.style.setProperty("--topbar-height", `${h}px`);
    }
  }

  function actualizarStickyDia() {
    const card = document.getElementById("dia-toolbar-card");
    const sentinel = document.getElementById("dia-sticky-sentinel");
    if (!card || !sentinel) return;
    if (state.activeTab !== "dia") {
      card.classList.remove("is-stuck");
      return;
    }
    const pos = window.getComputedStyle(card).position;
    if (pos !== "sticky") {
      card.classList.remove("is-stuck");
      return;
    }
    const topbar = document.querySelector(".topbar");
    const topbarH = topbar ? topbar.getBoundingClientRect().height : 118;
    const stuck = sentinel.getBoundingClientRect().top < topbarH + 8;
    card.classList.toggle("is-stuck", stuck);
  }

  function iniciarStickyDia() {
    sincronizarAlturaTopbar();
    const topbar = document.querySelector(".topbar");
    if (topbar && typeof ResizeObserver === "function") {
      const ro = new ResizeObserver(() => {
        sincronizarAlturaTopbar();
        actualizarStickyDia();
      });
      ro.observe(topbar);
    }
    const programarActualizacion = () => {
      if (_stickyScrollRaf) return;
      _stickyScrollRaf = requestAnimationFrame(() => {
        _stickyScrollRaf = null;
        actualizarStickyDia();
      });
    };
    window.addEventListener("scroll", programarActualizacion, { passive: true });
    window.addEventListener("resize", () => {
      sincronizarAlturaTopbar();
      programarActualizacion();
    });
    actualizarStickyDia();
  }

  function actualizarResumenMinimoReprocesar() {
    const total = leerMinimoDeInputs("dia-reprocesar-horas", "dia-reprocesar-minutos");
    document.getElementById("dia-reprocesar-total").textContent = `(${total} min · ${fmtMinutos(total)})`;
    return total;
  }

  function mesClaveDeDia(dia) {
    if (dia && dia.mes_clave) return dia.mes_clave;
    const dmy = dia ? dia.fecha : "";
    const m = /^\d{2}-(\d{2})-(\d{4})$/.exec(String(dmy || ""));
    return m ? `${m[2]}-${m[1]}` : "";
  }

  function poblarSelectoresDia() {
    const mesSel = document.getElementById("dia-mes-selector");
    const diaSel = document.getElementById("dia-selector");
    const irInput = document.getElementById("dia-ir-fecha");
    const btnAnt = document.getElementById("btn-dia-anterior");
    const btnSig = document.getElementById("btn-dia-siguiente");

    if (!state.dias.length) {
      mesSel.innerHTML = `<option value="">Sin meses</option>`;
      mesSel.disabled = true;
      diaSel.innerHTML = `<option value="">Sin reportes disponibles</option>`;
      diaSel.disabled = true;
      if (irInput) {
        irInput.value = "";
        irInput.disabled = true;
      }
      if (btnAnt) btnAnt.disabled = true;
      if (btnSig) btnSig.disabled = true;
      return;
    }

    mesSel.disabled = false;
    diaSel.disabled = false;
    if (irInput) irInput.disabled = false;

    const diaObjActual =
      state.dias.find((d) => d.fecha === state.diaSeleccionado) ||
      state.dias[state.dias.length - 1];
    state.diaSeleccionado = diaObjActual.fecha;
    state.diaMesSeleccionado = mesClaveDeDia(diaObjActual);

    // Agrupar meses manteniendo orden más reciente primero
    const mesesMap = new Map();
    for (let i = state.dias.length - 1; i >= 0; i--) {
      const d = state.dias[i];
      const mk = mesClaveDeDia(d);
      if (!mesesMap.has(mk)) mesesMap.set(mk, []);
      mesesMap.get(mk).push(d);
    }

    mesSel.innerHTML = Array.from(mesesMap.entries())
      .map(([mk, lista]) => {
        const label = `${fmtMesClave(mk)} (${lista.length} ${lista.length === 1 ? "día" : "días"})`;
        return `<option value="${escapeHtml(mk)}">${escapeHtml(label)}</option>`;
      })
      .join("");
    mesSel.value = state.diaMesSeleccionado;

    const diasDelMes = mesesMap.get(state.diaMesSeleccionado) || [];
    diaSel.innerHTML = diasDelMes
      .map((d) => {
        const etiqueta = `${fmtFechaConDia(d.fecha, d.dia_semana)} — ${d.porcentaje}% (${d.asistencias}/${d.total} A)`;
        return `<option value="${escapeHtml(d.fecha)}">${escapeHtml(etiqueta)}</option>`;
      })
      .join("");
    diaSel.value = state.diaSeleccionado;

    if (irInput) {
      irInput.value = diaObjActual.fecha_iso || dmyToIso(diaObjActual.fecha);
    }

    const idxGlobal = state.dias.findIndex((d) => d.fecha === state.diaSeleccionado);
    if (btnAnt) btnAnt.disabled = idxGlobal <= 0;
    if (btnSig) btnSig.disabled = idxGlobal < 0 || idxGlobal >= state.dias.length - 1;
  }

  async function cargarDiasYReporte() {
    try {
      const data = await apiJson("/api/dias");
      state.dias = data.dias || [];
      state.raws = data.raws || [];
      actualizarBotonesReprocesarLote();
      const badgeDias = document.getElementById("tab-badge-dias");
      if (badgeDias) {
        badgeDias.textContent = String(state.dias.length);
        badgeDias.classList.toggle("is-hidden", state.dias.length === 0);
      }
      if (!state.dias.length) {
        state.diaSeleccionado = "";
        state.diaMesSeleccionado = "";
        state.diaReporteActual = null;
        state.diaTodosRegistros = [];
        poblarSelectoresDia();
        actualizarControlesDia();
        document.getElementById("dia-contenido").innerHTML = `
          <div class="card">
            <p class="empty-state">Aún no hay reportes generados en <code>reportes/</code>. Sube un informe en la primera pestaña.</p>
          </div>
        `;
        return;
      }

      const existeActual = state.dias.some((d) => d.fecha === state.diaSeleccionado);
      if (!existeActual) {
        state.diaSeleccionado = state.dias[state.dias.length - 1].fecha;
      }

      poblarSelectoresDia();
      await cargarReporteDia({ recargarTodos: true });
    } catch (err) {
      showToast(`Error al cargar días: ${err.message}`, "error");
    }
  }

  function actualizarControlesDia() {
    const rep = state.diaReporteActual;
    const tieneDia = Boolean(state.diaSeleccionado && rep);
    document.getElementById("btn-dia-abrir-reporte").disabled = !tieneDia;
    document.getElementById("btn-dia-copiar-af").disabled = !tieneDia;
    document.getElementById("btn-dia-copiar-ausentes").disabled = !tieneDia;
    const btnRaw = document.getElementById("btn-dia-abrir-raw");
    const btnRep = document.getElementById("btn-dia-reprocesar");
    const btnToggleRep = document.getElementById("btn-dia-toggle-reprocesar");
    const repBar = document.getElementById("dia-reprocesar-bar");
    const btnFuera = document.getElementById("btn-dia-ir-fuera-lista");
    const badgeFuera = document.getElementById("dia-badge-fuera-lista");
    const tieneRaw = Boolean(rep && rep.tiene_raw);

    btnRaw.disabled = !tieneRaw;
    btnRaw.title = tieneRaw ? "Abrir archivo raw original" : "No hay archivo raw guardado para este día";
    btnRep.disabled = !tieneRaw;
    btnRep.title = tieneRaw ? "Re-evaluar el archivo raw con el nuevo mínimo" : "No hay archivo raw para reprocesar";

    if (btnToggleRep) {
      btnToggleRep.disabled = !tieneRaw;
      btnToggleRep.title = tieneRaw
        ? "Mostrar u ocultar opciones para recalcular este día"
        : "No hay archivo raw para reprocesar";
      if (!tieneRaw && repBar) {
        repBar.classList.add("is-hidden");
        btnToggleRep.setAttribute("aria-expanded", "false");
      }
    }

    if (btnFuera && badgeFuera) {
      const fueraLista = tieneRaw && Array.isArray(rep.fuera_de_lista) ? rep.fuera_de_lista : [];
      const cantFuera = fueraLista.length;
      badgeFuera.textContent = String(cantFuera);
      btnFuera.disabled = !tieneRaw;
      btnFuera.classList.toggle("has-items", tieneRaw && cantFuera > 0);
      btnFuera.title = tieneRaw
        ? `Ir a 'En Meet pero fuera de lista.csv' (${cantFuera})`
        : "No hay archivo raw asociado para auditar correos fuera de lista";
    }

    const resumenEl = document.getElementById("dia-toolbar-resumen");
    if (resumenEl) {
      if (!tieneDia) {
        resumenEl.classList.add("is-empty");
        resumenEl.innerHTML = `<span class="muted">Sin reporte seleccionado</span>`;
      } else {
        const sum = rep.resumen || {};
        const pctNum = Number(sum.porcentaje) || 0;
        const pctCls = pctNum >= 80 ? "pct-alta" : pctNum >= 60 ? "pct-media" : "pct-baja";
        const minMin = Number(rep.minimo_considerado ?? state.config.minimo_defecto ?? 155);
        const minCorto = fmtMinutos(minMin);
        const totalEst = Number(sum.total) || 0;
        const asist = Number(sum.asistencias) || 0;
        const falt = Number(sum.faltas) || 0;
        const justif = Number(sum.justificados) || 0;
        const casi = Number(sum.casi_llego) || 0;

        resumenEl.classList.remove("is-empty");
        resumenEl.innerHTML = `
          <div class="dia-live-pct ${pctCls}" title="Porcentaje de asistencia">${escapeHtml(sum.porcentaje ?? 0)}%</div>
          <div class="dia-live-metrics">
            <div class="dia-live-badges">
              <span class="badge badge-a">${asist} A</span>
              <span class="badge badge-f">${falt} F</span>
              ${justif > 0 ? `<span class="badge badge-j">${justif} J</span>` : ""}
              ${casi > 0 ? `<span class="badge badge-casi">${casi} casi</span>` : ""}
            </div>
            <div class="dia-live-sub">Mín. ${escapeHtml(minCorto)} · ${totalEst} est.</div>
          </div>
        `;
      }
    }

    actualizarStickyDia();
  }

  function irAFueraDeListaDia() {
    const auditEl = document.getElementById("dia-audit-fuera-lista");
    if (!auditEl) {
      showToast("No hay auditoría fuera de lista para este día.", "info");
      return;
    }
    auditEl.open = true;

    const topbar = document.querySelector(".topbar");
    const toolbarCard = document.getElementById("dia-toolbar-card");
    const topbarH = topbar ? topbar.getBoundingClientRect().height : 0;
    const stickyCardH =
      toolbarCard && window.getComputedStyle(toolbarCard).position === "sticky"
        ? toolbarCard.getBoundingClientRect().height
        : 0;
    const offset = topbarH + stickyCardH + 16;
    const y = auditEl.getBoundingClientRect().top + window.scrollY - offset;
    window.scrollTo({ top: Math.max(0, y), behavior: "smooth" });

    auditEl.classList.remove("is-highlighted");
    void auditEl.offsetWidth;
    auditEl.classList.add("is-highlighted");
    if (_auditHighlightTimer) clearTimeout(_auditHighlightTimer);
    _auditHighlightTimer = setTimeout(() => {
      auditEl.classList.remove("is-highlighted");
    }, 1600);

    const summary = auditEl.querySelector("summary");
    if (summary && typeof summary.focus === "function") {
      summary.focus({ preventScroll: true });
    }
  }

  async function cargarReporteDia({ recargarTodos = false } = {}) {
    const cont = document.getElementById("dia-contenido");
    if (!state.diaSeleccionado) return;

    const params = new URLSearchParams({
      fecha: state.diaSeleccionado,
      margen_casi: String(state.config.margen_casi_defecto ?? 10),
      minimo_ref: String(state.config.minimo_defecto ?? 155),
    });
    if (state.diaEstadoFiltro) params.set("estado", state.diaEstadoFiltro);
    if (state.diaBusqueda.trim()) params.set("q", state.diaBusqueda.trim());

    try {
      const rep = await apiJson(`/api/reporte?${params.toString()}`);
      state.diaReporteActual = rep;

      if (!state.diaEstadoFiltro && !state.diaBusqueda.trim()) {
        state.diaTodosRegistros = rep.registros || [];
      } else if (recargarTodos) {
        const fullParams = new URLSearchParams({
          fecha: state.diaSeleccionado,
          margen_casi: String(state.config.margen_casi_defecto ?? 10),
          minimo_ref: String(state.config.minimo_defecto ?? 155),
        });
        const fullRep = await apiJson(`/api/reporte?${fullParams.toString()}`);
        state.diaTodosRegistros = fullRep.registros || [];
      }

      actualizarControlesDia();
      renderDiaContenido();
    } catch (err) {
      state.diaTodosRegistros = [];
      state.diaReporteActual = null;
      actualizarControlesDia();
      cont.innerHTML = `<div class="card"><p class="empty-state">${escapeHtml(err.message)}</p></div>`;
    }
  }

  function renderDiaTablaHtml(rep) {
    const registros = (rep && rep.registros) || [];
    if (!registros.length) {
      return renderTablaAsistenciaHtml([], {
        mostrarAccionEditar: true,
        contexto: "dia",
        fecha: rep ? rep.fecha : "",
      });
    }

    const pag = paginarArray(registros, state.diaPagina, state.diaPorPagina);
    state.diaPagina = pag.pagina;

    const tablaHtml = renderTablaAsistenciaHtml(pag.items, {
      mostrarAccionEditar: true,
      contexto: "dia",
      fecha: rep.fecha,
      inicioIndice: pag.inicio,
    });
    const paginacionHtml = renderPaginacionHtml(
      pag.pagina,
      pag.totalPaginas,
      pag.total,
      pag.inicio,
      pag.fin,
      "dia-tabla",
      false
    );
    return `${tablaHtml}${paginacionHtml}`;
  }

  function renderDiaTablaRegion() {
    const region = document.getElementById("dia-tabla-region");
    if (!region || !state.diaReporteActual) return;
    region.innerHTML = renderDiaTablaHtml(state.diaReporteActual);
  }

  function renderDiaContenido() {
    const cont = document.getElementById("dia-contenido");
    const rep = state.diaReporteActual;
    if (!rep) return;

    const sum = rep.resumen || {};
    const pills = [
      { id: "", label: `Todos (${sum.total ?? 0})` },
      { id: "A", label: `A (${sum.asistencias ?? 0})` },
      { id: "F", label: `F (${sum.faltas ?? 0})` },
      { id: "J", label: `J (${sum.justificados ?? 0})` },
      { id: "CASI", label: `Casi llegó (${sum.casi_llego ?? 0})` },
    ];

    const minimoFmt = rep.minimo_considerado_fmt || sum.minimo_considerado_fmt || `${fmtMinutos(state.config.minimo_defecto ?? 155)} (${state.config.minimo_defecto ?? 155} min)`;
    const minimoNota = rep.minimo_estimado
      ? Number(rep.minimo_considerado) === Number(state.config.minimo_defecto)
        ? " (referencia por defecto)"
        : " (estimado)"
      : "";

    cont.innerHTML = `
      <div class="card card-elevated">
        <div class="card-header">
          <div>
            <h2>Reporte del ${escapeHtml(fmtFechaConDia(rep.fecha, rep.dia_semana))}</h2>
            <div class="reporte-meta-row">
              <span class="muted">Archivo: <code>${escapeHtml(rep.archivo_reporte)}</code>${rep.archivo_raw ? ` · Raw: <code>${escapeHtml(rep.archivo_raw)}</code>` : " · Sin raw asociado"}</span>
              <span class="reporte-minimo-pill">Tiempo mínimo considerado: <strong>${escapeHtml(minimoFmt)}</strong>${escapeHtml(minimoNota)}</span>
            </div>
          </div>
          <span class="badge badge-neutral" id="dia-contador-filtrados">Mostrando ${escapeHtml(sum.filtrados ?? 0)} de ${escapeHtml(sum.total ?? 0)}</span>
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
            <div class="kpi-value">${escapeHtml(sum.justificados)}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">% Asistencia</div>
            <div class="kpi-value">${escapeHtml(sum.porcentaje)}%</div>
          </div>
          <div class="kpi-card kpi-casi">
            <div class="kpi-label">Casi llegó</div>
            <div class="kpi-value">${escapeHtml(sum.casi_llego)}</div>
          </div>
        </div>

        <div class="filter-bar control-pod">
          <div class="filter-search">
            <input type="search" id="dia-buscar-input" value="${escapeHtml(state.diaBusqueda)}" placeholder="Buscar por apellidos, nombres, correo u observación...">
          </div>
          <div class="dia-filter-right">
            <div class="pill-group" role="group" aria-label="Filtrar por estado">
              ${pills
                .map(
                  (p) =>
                    `<button type="button" class="pill-btn ${state.diaEstadoFiltro === p.id ? "is-active" : ""}" data-estado="${escapeHtml(p.id)}">${escapeHtml(p.label)}</button>`
                )
                .join("")}
            </div>
            <label class="dia-page-size">
              <span>Por página</span>
              <select id="dia-por-pagina">
                ${renderOpcionesPorPaginaHtml(state.diaPorPagina)}
              </select>
            </label>
          </div>
        </div>

        <div id="dia-tabla-region">
          ${renderDiaTablaHtml(rep)}
        </div>

        <div id="dia-audit-region">
          ${
            rep.tiene_raw
              ? renderAuditFueraDeLista(
                  rep.fuera_de_lista,
                  state.diaOcultarMonitores,
                  "switch-monitores-dia",
                  "dia-audit-fuera-lista",
                  { pagina: state.diaAuditPagina, porPagina: state.diaAuditPorPagina, scope: "dia-audit" }
                )
              : ""
          }
        </div>
      </div>
    `;

    const searchInput = document.getElementById("dia-buscar-input");
    if (searchInput) {
      searchInput.addEventListener(
        "input",
        debounce((e) => {
          state.diaBusqueda = e.target.value;
          state.diaPagina = 1;
          actualizarSoloTablaDia();
        }, 160)
      );
    }
  }

  async function actualizarSoloTablaDia() {
    if (!state.diaSeleccionado) return;
    const params = new URLSearchParams({
      fecha: state.diaSeleccionado,
      margen_casi: String(state.config.margen_casi_defecto ?? 10),
      minimo_ref: String(state.config.minimo_defecto ?? 155),
    });
    if (state.diaEstadoFiltro) params.set("estado", state.diaEstadoFiltro);
    if (state.diaBusqueda.trim()) params.set("q", state.diaBusqueda.trim());
    try {
      const rep = await apiJson(`/api/reporte?${params.toString()}`);
      state.diaReporteActual = rep;
      const contador = document.getElementById("dia-contador-filtrados");
      if (contador && rep.resumen) {
        contador.textContent = `Mostrando ${rep.resumen.filtrados ?? 0} de ${rep.resumen.total ?? 0}`;
      }
      renderDiaTablaRegion();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function reprocesarDiaActual() {
    return conGuardia("reprocesar", reprocesarDiaActualInterno, document.getElementById("btn-dia-reprocesar")).finally(
      actualizarControlesDia
    );
  }

  async function reprocesarDiaActualInterno() {
    if (!state.diaSeleccionado || !state.diaReporteActual?.tiene_raw) return;
    const minimo = leerMinimoDeInputs("dia-reprocesar-horas", "dia-reprocesar-minutos");
    if (minimo < 1) {
      showToast("El tiempo mínimo para reprocesar debe ser al menos 1 minuto.", "error");
      return;
    }

    const justificados = state.diaReporteActual?.resumen?.justificados || 0;
    const avisoJustificados = justificados > 0
      ? `<p>Este día tiene <strong>${justificados}</strong> registro(s) justificado(s) (<code>J</code>). <strong>No se modificarán las asistencias justificadas ni sus observaciones.</strong></p>`
      : `<p class="muted">Las asistencias justificadas (<code>J</code>) y sus observaciones no se modifican al reprocesar.</p>`;
    const ok = await pedirConfirmacion({
      titulo: "Reprocesar día",
      mensajeHtml: `<p>Se volverá a evaluar el día <strong>${escapeHtml(fmtFechaConDia(state.diaSeleccionado))}</strong> desde el archivo <code>raw/</code> con un mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong>.</p>${avisoJustificados}<p>¿Deseas continuar?</p>`,
      textoBoton: "Reprocesar",
    });
    if (!ok) return;

    try {
      const res = await apiJson("/api/reprocesar", {
        method: "POST",
        body: { fecha: state.diaSeleccionado, minimo },
      });
      const extraJust = res.preservados_justificados
        ? ` · ${res.preservados_justificados} justificado(s) conservado(s)`
        : "";
      showToast(`Día ${fmtFechaConDia(state.diaSeleccionado)} reprocesado con mínimo de ${fmtMinutos(minimo)}${extraJust}.`, "success");
      await cargarDiasYReporte();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function actualizarBotonesReprocesarLote() {
    const hayRaws = Array.isArray(state.raws) && state.raws.length > 0;
    const ids = [
      "btn-abrir-reprocesar-lote",
      "btn-matriz-reprocesar-lote",
      "btn-lista-reprocesar-lote",
    ];
    ids.forEach((id) => {
      const btn = document.getElementById(id);
      if (!btn) return;
      btn.disabled = !hayRaws;
      btn.title = hayRaws
        ? "Reprocesar reportes usando los archivos Meet cargados en raw/"
        : "No hay archivos raw/ cargados para reprocesar";
    });
  }

  function actualizarResumenMinimoReprocLote() {
    const total = leerMinimoDeInputs("reproc-lote-horas", "reproc-lote-minutos");
    const el = document.getElementById("reproc-lote-total");
    if (el) {
      el.textContent = total >= 1
        ? `Total: ${total} min (${fmtMinutos(total)})`
        : `Total: ${total} min (inválido)`;
    }
    return total;
  }

  function actualizarResumenReprocesarLote() {
    const modoRadio = document.querySelector('input[name="reproc-lote-modo"]:checked');
    const modo = modoRadio ? modoRadio.value : "todos";
    const rangoFields = document.getElementById("reproc-lote-rango-fields");
    if (rangoFields) rangoFields.classList.toggle("is-hidden", modo !== "rango");

    const desdeIso = document.getElementById("reproc-lote-desde").value;
    const hastaIso = document.getElementById("reproc-lote-hasta").value;
    const minimo = actualizarResumenMinimoReprocLote();
    const resumenEl = document.getElementById("reproc-lote-resumen");
    const faltantesBox = document.getElementById("reproc-lote-faltantes-box");
    const btnConfirmar = document.getElementById("btn-confirmar-reprocesar-lote");
    const ocultarFaltantes = () => {
      if (faltantesBox) {
        faltantesBox.classList.add("is-hidden");
        faltantesBox.innerHTML = "";
      }
    };

    if (!state.raws.length) {
      if (resumenEl) {
        resumenEl.innerHTML = `<span class="field-error">No hay informes de Meet cargados en <code>raw/</code> para reprocesar.</span>`;
      }
      ocultarFaltantes();
      if (btnConfirmar) btnConfirmar.disabled = true;
      return;
    }

    if (modo === "rango" && !desdeIso && !hastaIso) {
      if (resumenEl) {
        resumenEl.innerHTML = `<span class="field-error">Selecciona al menos una fecha ("Desde" o "Hasta") para el rango.</span>`;
      }
      ocultarFaltantes();
      if (btnConfirmar) btnConfirmar.disabled = true;
      return;
    }

    if (modo === "rango" && desdeIso && hastaIso && desdeIso > hastaIso) {
      if (resumenEl) {
        resumenEl.innerHTML = `<span class="field-error">El rango de fechas es inválido: "Desde" no puede ser posterior a "Hasta".</span>`;
      }
      ocultarFaltantes();
      if (btnConfirmar) btnConfirmar.disabled = true;
      return;
    }

    const rawsFiltrados = state.raws.filter((r) => {
      if (modo !== "rango") return true;
      if (desdeIso && r.fecha_iso < desdeIso) return false;
      if (hastaIso && r.fecha_iso > hastaIso) return false;
      return true;
    });

    const fechasRawSet = new Set(state.raws.map((r) => r.fecha_iso));
    const omitidosSinRaw = state.dias.filter((d) => {
      if (modo === "rango") {
        if (desdeIso && d.fecha_iso < desdeIso) return false;
        if (hastaIso && d.fecha_iso > hastaIso) return false;
      }
      return !fechasRawSet.has(d.fecha_iso);
    });

    const totalJustificados = rawsFiltrados.reduce((acc, r) => acc + (Number(r.justificados) || 0), 0);
    const faltantes = modo === "rango"
      ? calcularFaltantesEnRango(desdeIso, hastaIso)
      : { dias: [], truncado: false };

    if (faltantesBox && modo === "rango" && faltantes.dias.length > 0) {
      const itemsHtml = faltantes.dias
        .map(
          (d) =>
            `<li><strong>${escapeHtml(fmtDiaComaFecha(d.fecha, d.dia_semana))}</strong>${d.tiene_reporte ? ' <span class="badge badge-neutral">Tiene reporte sin raw</span>' : ""}</li>`
        )
        .join("");
      const btnSubirDirecto = rawsFiltrados.length === 0
        ? `<div><button type="button" class="btn btn-primary btn-sm btn-ir-subir-desde-lote">Buscar y subir informes de estos días</button></div>`
        : "";
      faltantesBox.innerHTML = `
        <div><strong>Días sin informe de Meet cargado en <code>raw/</code> (${faltantes.dias.length}${faltantes.truncado ? "+" : ""}):</strong></div>
        <ul class="reproc-faltantes-list">${itemsHtml}</ul>
        ${btnSubirDirecto}
      `;
      faltantesBox.classList.remove("is-hidden");
    } else {
      ocultarFaltantes();
    }

    if (!rawsFiltrados.length) {
      if (resumenEl) {
        resumenEl.innerHTML = `<span class="field-error">No hay archivos <code>raw/</code> dentro del rango seleccionado.</span>`;
      }
      if (btnConfirmar) btnConfirmar.disabled = true;
      return;
    }

    const primero = rawsFiltrados[0];
    const ultimo = rawsFiltrados[rawsFiltrados.length - 1];
    const spanTxt = rawsFiltrados.length === 1
      ? fmtFechaConDia(primero.fecha, primero.dia_semana)
      : `del ${fmtFechaConDia(primero.fecha, primero.dia_semana)} al ${fmtFechaConDia(ultimo.fecha, ultimo.dia_semana)}`;

    const notas = [];
    if (totalJustificados > 0) {
      notas.push(`Se conservarán sin modificar <strong>${totalJustificados}</strong> registro(s) justificado(s) (<code>J</code>) y sus observaciones.`);
    }
    if (omitidosSinRaw.length > 0) {
      notas.push(`Se omitirán <strong>${omitidosSinRaw.length}</strong> reporte(s) sin archivo <code>raw/</code> asociado.`);
    }

    if (resumenEl) {
      resumenEl.innerHTML = `
        <div>Se reprocesarán <strong>${rawsFiltrados.length}</strong> día(s) (${escapeHtml(spanTxt)}) con mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong> (${minimo} min).</div>
        ${notas.length ? `<div class="muted">${notas.join(" ")}</div>` : ""}
      `;
    }
    if (btnConfirmar) {
      btnConfirmar.disabled = minimo < 1;
    }
  }

  async function abrirModalReprocesarLote({ desdeIso = "", hastaIso = "", minimo = null } = {}) {
    try {
      const data = await apiJson("/api/dias");
      state.dias = data.dias || [];
      state.raws = data.raws || [];
      actualizarBotonesReprocesarLote();
    } catch (_e) {
      // Continuar con lo que haya en memoria
    }

    const def = Number(minimo) >= 1 ? Number(minimo) : Number(state.config.minimo_defecto) || 155;
    document.getElementById("reproc-lote-horas").value = String(Math.floor(def / 60));
    document.getElementById("reproc-lote-minutos").value = String(def % 60);

    const usarRango = Boolean(desdeIso || hastaIso);
    document.querySelectorAll('input[name="reproc-lote-modo"]').forEach((r) => {
      r.checked = r.value === (usarRango ? "rango" : "todos");
    });
    document.getElementById("reproc-lote-desde").value = desdeIso || "";
    document.getElementById("reproc-lote-hasta").value = hastaIso || "";

    actualizarResumenReprocesarLote();
    abrirModal("modal-reprocesar-lote");
  }

  function pedirConfirmacionFaltantesRango({ faltantes, disponiblesCount, minimo, truncado }) {
    return new Promise((resolve) => {
      const body = document.getElementById("faltantes-rango-body");
      const listaHtml = faltantes
        .map(
          (d) =>
            `<li><strong>${escapeHtml(fmtDiaComaFecha(d.fecha, d.dia_semana))}</strong>${d.tiene_reporte ? ' <span class="badge badge-neutral">Tiene reporte sin raw</span>' : ""}</li>`
        )
        .join("");

      body.innerHTML = `
        <div class="banner banner-warning">
          <strong>Atención:</strong> En el rango seleccionado no se encontraron informes de Meet (<code>raw/</code>) para <strong>${faltantes.length}${truncado ? "+" : ""}</strong> día(s).
        </div>
        <div class="combinar-section">
          <div class="combinar-section-header">
            <h4>Días sin informe de Meet</h4>
            <span class="badge badge-casi">${faltantes.length}${truncado ? "+" : ""}</span>
          </div>
          <div class="reproc-faltantes-box">
            <ul class="reproc-faltantes-list">${listaHtml}</ul>
          </div>
        </div>
        <p style="margin: 0;">
          Si eliges <strong>Aceptar y reprocesar disponibles</strong>, se reprocesarán únicamente los <strong>${disponiblesCount}</strong> día(s) que sí tienen informe en <code>raw/</code> (con mínimo de <strong>${escapeHtml(fmtMinutos(minimo))}</strong>). Los registros justificados (<code>J</code>) y sus observaciones no se modificarán.
        </p>
        <p class="muted" style="margin: 0; font-size: 12.5px;">
          Si eliges <strong>Rechazar y subir informes</strong>, irás al panel <strong>Subir informes</strong> para buscar y cargar los archivos de Meet de estos días antes de reprocesar.
        </p>
      `;

      const btnAceptar = document.getElementById("btn-faltantes-aceptar");
      if (state.faltantesRangoResolve) state.faltantesRangoResolve("cancelar");
      const cb = (decision) => {
        if (state.faltantesRangoResolve === cb) state.faltantesRangoResolve = null;
        cerrarModal("modal-faltantes-rango");
        resolve(decision);
      };
      state.faltantesRangoResolve = cb;
      abrirModal("modal-faltantes-rango");
      btnAceptar.focus();
    });
  }

  function renderSubirFaltantesBanner() {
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

  function irASubirInformesFaltantes({ dias, desdeIso, hastaIso, minimo }) {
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
    cambiarTab("subir");
    renderSubirFaltantesBanner();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function ejecutarReprocesarLote(e) {
    e.preventDefault();
    return conGuardia(
      "reprocesar-lote",
      ejecutarReprocesarLoteInterno,
      document.getElementById("btn-confirmar-reprocesar-lote")
    );
  }

  async function ejecutarReprocesarLoteInterno() {
    const modoRadio = document.querySelector('input[name="reproc-lote-modo"]:checked');
    const modo = modoRadio ? modoRadio.value : "todos";
    const minimo = leerMinimoDeInputs("reproc-lote-horas", "reproc-lote-minutos");
    if (minimo < 1) {
      showToast("El tiempo mínimo debe ser de al menos 1 minuto.", "error");
      return;
    }

    const body = { modo, minimo };
    if (modo === "rango") {
      const desdeIso = document.getElementById("reproc-lote-desde").value;
      const hastaIso = document.getElementById("reproc-lote-hasta").value;
      if (desdeIso) body.desde = isoToDmy(desdeIso);
      if (hastaIso) body.hasta = isoToDmy(hastaIso);

      const rawsFiltrados = state.raws.filter((r) => {
        if (desdeIso && r.fecha_iso < desdeIso) return false;
        if (hastaIso && r.fecha_iso > hastaIso) return false;
        return true;
      });
      const faltantes = calcularFaltantesEnRango(desdeIso, hastaIso);
      if (faltantes.dias.length > 0) {
        const decision = await pedirConfirmacionFaltantesRango({
          faltantes: faltantes.dias,
          disponiblesCount: rawsFiltrados.length,
          minimo,
          truncado: faltantes.truncado,
        });
        if (decision === "cancelar") {
          return;
        }
        if (decision === "rechazar") {
          irASubirInformesFaltantes({
            dias: faltantes.dias,
            desdeIso,
            hastaIso,
            minimo,
          });
          return;
        }
      }
    }

    try {
      const res = await apiJson("/api/reprocesar/lote", {
        method: "POST",
        body,
      });
      cerrarModal("modal-reprocesar-lote");

      const banner = document.getElementById("lista-banner-reprocesar");
      if (banner) banner.classList.add("is-hidden");

      const extraOmit = res.omitidos_sin_raw && res.omitidos_sin_raw.length
        ? ` · ${res.omitidos_sin_raw.length} sin raw omitido(s)`
        : "";
      const extraPres = res.preservados_inactivos_total
        ? ` · ${res.preservados_inactivos_total} registro(s) históricos de inactivos preservados`
        : "";
      const extraJust = res.preservados_justificados_total
        ? ` · ${res.preservados_justificados_total} justificado(s) conservado(s)`
        : "";
      showToast(
        `Se reprocesaron ${res.procesados} de ${res.total_encontrados} día(s) con mínimo de ${fmtMinutos(minimo)}${extraOmit}${extraPres}${extraJust}.`,
        res.errores_count ? "warning" : "success",
        6000
      );

      await actualizarBadgeDias();
      if (state.activeTab === "dia") {
        await cargarDiasYReporte();
      } else if (state.activeTab === "estudiante") {
        await cargarEstudiantesSidebar();
        if (state.estudianteSeleccionadoCorreo) {
          await seleccionarEstudiante(state.estudianteSeleccionadoCorreo);
        }
      } else if (state.activeTab === "matriz") {
        await cargarResumenYMatriz();
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // -------------------------------------------------------------------------
  // Pestaña 3: Por estudiante
  // -------------------------------------------------------------------------
  function obtenerEstudiantesSidebarFiltrados() {
    if (!state.estSoloFaltas) return state.estudiantesLista;
    return state.estudiantesLista.filter((est) => Number(est.faltas) > 0);
  }

  function ubicarPaginaEstudiante(correo) {
    if (!correo) return;
    const filtrados = obtenerEstudiantesSidebarFiltrados();
    const idx = filtrados.findIndex(
      (est) => normTexto(est.correo) === normTexto(correo)
    );
    if (idx >= 0) {
      state.estPagina = Math.floor(idx / state.estPorPagina) + 1;
    }
  }

  async function cargarEstudiantesSidebar() {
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

  function renderEstudiantesSidebar() {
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

  async function seleccionarEstudiante(correo) {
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

  function renderEstudianteDetalle() {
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

  // -------------------------------------------------------------------------
  // Pestaña 4: Resumen y Matriz
  // -------------------------------------------------------------------------
  async function cargarResumenYMatriz() {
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

  function renderGraficoTendencia(tendencia) {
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

  function renderVistaResumenOMatriz() {
    const ordenWrapper = document.getElementById("matriz-orden-wrapper");
    ordenWrapper.classList.toggle("is-hidden", state.matrizVista !== "resumen");

    if (state.matrizVista === "resumen") {
      renderTablaResumenEstudiantes();
    } else {
      renderMatrizVisual();
    }
  }

  function renderTablaResumenEstudiantes() {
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

  function renderMatrizVisual() {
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

  async function abrirConsolidado() {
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

  // -------------------------------------------------------------------------
  // Pestaña 5: Lista base
  // -------------------------------------------------------------------------
  async function seleccionarArchivoListaCsv(fileList) {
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

  function renderListaImportPreview() {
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

  function renderTablaPreviewCombinar(lista, vacioTexto) {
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

  function pedirConfirmacionCombinar(preview, nombreArchivo) {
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

  async function importarListaCsv() {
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
      await Promise.all([cargarConfig(), cargarListaBase(), actualizarBadgeDias()]);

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

  async function cargarListaBase() {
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

  function renderListaBase(listaExiste = true) {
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

  function abrirModalParticipante(modo, participante = null) {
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
    abrirModal("modal-participante");
    document.getElementById("part-apellidos").focus();
  }

  async function guardarParticipante(e) {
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
      cargarConfig();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      if (btnGuardarPart) btnGuardarPart.disabled = false;
    }
  }

  async function eliminarParticipante(idx) {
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
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      state.eliminandoParticipante = false;
    }
  }

  // -------------------------------------------------------------------------
  // Modal Editar / Justificar registro
  // -------------------------------------------------------------------------
  function abrirModalJustificar(dataset) {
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

  async function guardarJustificacion(e) {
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

  // -------------------------------------------------------------------------
  // Enlace de eventos
  // -------------------------------------------------------------------------
  function registrarEventos() {
    // Barra superior
    document.getElementById("btn-abrir-carpeta-reportes").addEventListener("click", () => {
      abrirEnSistema("carpeta_reportes");
    });
    document.getElementById("btn-apagar-servidor").addEventListener("click", apagarServidor);

    // Pestañas
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => cambiarTab(btn.dataset.tab));
    });

    // Cerrar modales
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.closeModal;
        if (id === "modal-confirmar" && state.confirmCallback) {
          state.confirmCallback(false);
        } else if (id === "modal-confirmar-combinar" && state.combinarResolve) {
          state.combinarResolve(false);
        } else if (id === "modal-faltantes-rango" && state.faltantesRangoResolve) {
          state.faltantesRangoResolve("cancelar");
        } else {
          cerrarModal(id);
        }
      });
    });

    document.getElementById("btn-confirmar-aceptar").addEventListener("click", () => {
      if (state.confirmCallback) state.confirmCallback(true);
    });
    document.getElementById("btn-confirmar-combinar-aceptar").addEventListener("click", () => {
      if (state.combinarResolve) state.combinarResolve(true);
    });
    document.getElementById("btn-faltantes-aceptar").addEventListener("click", () => {
      if (state.faltantesRangoResolve) state.faltantesRangoResolve("aceptar");
    });
    document.getElementById("btn-faltantes-rechazar").addEventListener("click", () => {
      if (state.faltantesRangoResolve) state.faltantesRangoResolve("rechazar");
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!document.getElementById("modal-confirmar").classList.contains("is-hidden")) {
          if (state.confirmCallback) state.confirmCallback(false);
          else cerrarModal("modal-confirmar");
        } else if (!document.getElementById("modal-confirmar-combinar").classList.contains("is-hidden")) {
          if (state.combinarResolve) state.combinarResolve(false);
          else cerrarModal("modal-confirmar-combinar");
        } else if (!document.getElementById("modal-faltantes-rango").classList.contains("is-hidden")) {
          if (state.faltantesRangoResolve) state.faltantesRangoResolve("cancelar");
          else cerrarModal("modal-faltantes-rango");
        } else if (!document.getElementById("modal-reprocesar-lote").classList.contains("is-hidden")) {
          cerrarModal("modal-reprocesar-lote");
        } else if (!document.getElementById("modal-justificar").classList.contains("is-hidden")) {
          cerrarModal("modal-justificar");
        } else if (!document.getElementById("modal-participante").classList.contains("is-hidden")) {
          cerrarModal("modal-participante");
        }
      }
    });

    // Pestaña 1: Subir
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

    // Pestaña 2: Por día
    document.getElementById("dia-mes-selector").addEventListener("change", (e) => {
      const mesClave = e.target.value;
      const diasMes = state.dias.filter((d) => mesClaveDeDia(d) === mesClave);
      if (diasMes.length) {
        state.diaMesSeleccionado = mesClave;
        state.diaSeleccionado = diasMes[diasMes.length - 1].fecha;
        state.diaPagina = 1;
        state.diaAuditPagina = 1;
        poblarSelectoresDia();
        cargarReporteDia({ recargarTodos: true });
      }
    });
    document.getElementById("dia-selector").addEventListener("change", (e) => {
      state.diaSeleccionado = e.target.value;
      state.diaPagina = 1;
      state.diaAuditPagina = 1;
      poblarSelectoresDia();
      cargarReporteDia({ recargarTodos: true });
    });
    document.getElementById("btn-dia-anterior").addEventListener("click", () => {
      const idx = state.dias.findIndex((d) => d.fecha === state.diaSeleccionado);
      if (idx > 0) {
        state.diaSeleccionado = state.dias[idx - 1].fecha;
        state.diaPagina = 1;
        state.diaAuditPagina = 1;
        poblarSelectoresDia();
        cargarReporteDia({ recargarTodos: true });
      }
    });
    document.getElementById("btn-dia-siguiente").addEventListener("click", () => {
      const idx = state.dias.findIndex((d) => d.fecha === state.diaSeleccionado);
      if (idx >= 0 && idx < state.dias.length - 1) {
        state.diaSeleccionado = state.dias[idx + 1].fecha;
        state.diaPagina = 1;
        state.diaAuditPagina = 1;
        poblarSelectoresDia();
        cargarReporteDia({ recargarTodos: true });
      }
    });
    document.getElementById("dia-ir-fecha").addEventListener("change", (e) => {
      const iso = e.target.value;
      if (!iso) return;
      const dmy = isoToDmy(iso);
      const encontrado = state.dias.find((d) => d.fecha === dmy);
      if (encontrado) {
        state.diaSeleccionado = encontrado.fecha;
        state.diaPagina = 1;
        state.diaAuditPagina = 1;
        poblarSelectoresDia();
        cargarReporteDia({ recargarTodos: true });
      } else {
        showToast(`No hay reporte registrado para el ${fmtFechaConDia(dmy)}.`, "warning");
        e.target.value = dmyToIso(state.diaSeleccionado);
      }
    });
    document.getElementById("btn-dia-abrir-reporte").addEventListener("click", () => {
      if (state.diaSeleccionado) abrirEnSistema("reporte", state.diaSeleccionado);
    });
    document.getElementById("btn-dia-abrir-raw").addEventListener("click", () => {
      if (state.diaSeleccionado) abrirEnSistema("raw", state.diaSeleccionado);
    });
    document.getElementById("btn-dia-copiar-af").addEventListener("click", () => {
      const regs = state.diaTodosRegistros;
      if (!regs.length) return;
      const texto = regs.map((r) => r.asistencia).join("\n");
      copiarAlPortapapeles(texto, `Columna A/F copiada (${regs.length} filas).`);
    });
    document.getElementById("btn-dia-copiar-ausentes").addEventListener("click", () => {
      const aus = state.diaTodosRegistros.filter((r) => r.asistencia === "F");
      if (!aus.length) {
        showToast("No hay estudiantes ausentes en este día.", "info");
        return;
      }
      const texto = aus
        .map((r) => `${r.apellidos}, ${r.nombres} — ${r.correo} (${r.permanencia})`)
        .join("\n");
      copiarAlPortapapeles(texto, `${aus.length} ausente(s) copiado(s).`);
    });
    document.getElementById("btn-dia-ir-fuera-lista").addEventListener("click", irAFueraDeListaDia);
    document.getElementById("btn-dia-toggle-reprocesar").addEventListener("click", () => {
      const bar = document.getElementById("dia-reprocesar-bar");
      const btn = document.getElementById("btn-dia-toggle-reprocesar");
      if (!bar || !btn) return;
      const oculto = bar.classList.toggle("is-hidden");
      btn.setAttribute("aria-expanded", oculto ? "false" : "true");
      actualizarStickyDia();
    });
    document.getElementById("dia-reprocesar-horas").addEventListener("input", actualizarResumenMinimoReprocesar);
    document.getElementById("dia-reprocesar-minutos").addEventListener("input", actualizarResumenMinimoReprocesar);
    document.getElementById("btn-dia-reprocesar").addEventListener("click", reprocesarDiaActual);

    // Reprocesar por lote (modal y disparadores)
    document.getElementById("btn-abrir-reprocesar-lote").addEventListener("click", () => {
      abrirModalReprocesarLote();
    });
    document.getElementById("btn-matriz-reprocesar-lote").addEventListener("click", () => {
      abrirModalReprocesarLote({
        desdeIso: document.getElementById("matriz-desde").value,
        hastaIso: document.getElementById("matriz-hasta").value,
      });
    });
    document.getElementById("btn-lista-reprocesar-lote").addEventListener("click", () => {
      abrirModalReprocesarLote();
    });
    document.getElementById("btn-banner-reprocesar-lote").addEventListener("click", () => {
      abrirModalReprocesarLote();
    });
    document.getElementById("btn-cerrar-banner-reprocesar").addEventListener("click", () => {
      document.getElementById("lista-banner-reprocesar").classList.add("is-hidden");
    });
    document.querySelectorAll('input[name="reproc-lote-modo"]').forEach((r) => {
      r.addEventListener("change", actualizarResumenReprocesarLote);
    });
    document.getElementById("reproc-lote-desde").addEventListener("change", actualizarResumenReprocesarLote);
    document.getElementById("reproc-lote-hasta").addEventListener("change", actualizarResumenReprocesarLote);
    document.getElementById("reproc-lote-horas").addEventListener("input", actualizarResumenReprocesarLote);
    document.getElementById("reproc-lote-minutos").addEventListener("input", actualizarResumenReprocesarLote);
    document.querySelectorAll(".btn-reproc-lote-preset[data-minimo]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mins = Number(btn.dataset.minimo);
        if (Number.isFinite(mins) && mins >= 1) {
          document.getElementById("reproc-lote-horas").value = String(Math.floor(mins / 60));
          document.getElementById("reproc-lote-minutos").value = String(mins % 60);
          actualizarResumenReprocesarLote();
        }
      });
    });
    document.getElementById("form-reprocesar-lote").addEventListener("submit", ejecutarReprocesarLote);
    document.getElementById("reproc-lote-faltantes-box").addEventListener("click", (e) => {
      const btn = e.target.closest(".btn-ir-subir-desde-lote");
      if (!btn) return;
      const desdeIso = document.getElementById("reproc-lote-desde").value;
      const hastaIso = document.getElementById("reproc-lote-hasta").value;
      const minimo = leerMinimoDeInputs("reproc-lote-horas", "reproc-lote-minutos");
      const faltantes = calcularFaltantesEnRango(desdeIso, hastaIso);
      irASubirInformesFaltantes({
        dias: faltantes.dias,
        desdeIso,
        hastaIso,
        minimo,
      });
    });

    document.getElementById("dia-contenido").addEventListener("click", (e) => {
      const pill = e.target.closest(".pill-btn[data-estado]");
      if (pill) {
        state.diaEstadoFiltro = pill.dataset.estado;
        state.diaPagina = 1;
        cargarReporteDia();
        return;
      }
      const pageBtn = e.target.closest(".page-btn[data-page-scope='dia-tabla']");
      if (pageBtn && !pageBtn.disabled) {
        const page = Number(pageBtn.dataset.page);
        if (Number.isFinite(page) && page >= 1) {
          state.diaPagina = page;
          renderDiaTablaRegion();
          desplazarAlInicioDe(document.getElementById("dia-tabla-region"), true);
        }
        return;
      }
      const auditPageBtn = e.target.closest(".page-btn[data-page-scope='dia-audit']");
      if (auditPageBtn && !auditPageBtn.disabled) {
        const page = Number(auditPageBtn.dataset.page);
        if (Number.isFinite(page) && page >= 1) {
          state.diaAuditPagina = page;
          const auditRegion = document.getElementById("dia-audit-region");
          const rep = state.diaReporteActual;
          if (auditRegion && rep && rep.tiene_raw) {
            auditRegion.innerHTML = renderAuditFueraDeLista(
              rep.fuera_de_lista,
              state.diaOcultarMonitores,
              "switch-monitores-dia",
              "dia-audit-fuera-lista",
              { pagina: state.diaAuditPagina, porPagina: state.diaAuditPorPagina, scope: "dia-audit" }
            );
            const nuevoDetails = document.getElementById("dia-audit-fuera-lista");
            if (nuevoDetails) nuevoDetails.open = true;
            desplazarAlInicioDe(nuevoDetails, true);
          }
        }
      }
    });
    document.getElementById("dia-contenido").addEventListener("change", (e) => {
      if (e.target.id === "dia-por-pagina") {
        const val = Number(e.target.value);
        if ([0, 10, 25, 50, 100].includes(val)) {
          state.diaPorPagina = val;
          state.diaPagina = 1;
          renderDiaTablaRegion();
        }
        return;
      }
      if (e.target.classList.contains("switch-monitores-dia")) {
        state.diaOcultarMonitores = e.target.checked;
        state.diaAuditPagina = 1;
        const auditRegion = document.getElementById("dia-audit-region");
        const rep = state.diaReporteActual;
        if (auditRegion && rep && rep.tiene_raw) {
          const prevDetails = document.getElementById("dia-audit-fuera-lista");
          const estabaAbierto = Boolean(prevDetails && prevDetails.open);
          auditRegion.innerHTML = renderAuditFueraDeLista(
            rep.fuera_de_lista,
            state.diaOcultarMonitores,
            "switch-monitores-dia",
            "dia-audit-fuera-lista",
            { pagina: state.diaAuditPagina, porPagina: state.diaAuditPorPagina, scope: "dia-audit" }
          );
          const nuevoDetails = document.getElementById("dia-audit-fuera-lista");
          if (nuevoDetails && estabaAbierto) {
            nuevoDetails.open = true;
          }
        }
      }
    });

    // Pestaña 3: Por estudiante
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

    // Pestaña 4: Resumen y Matriz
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

    // Pestaña 5: Lista base e importación CSV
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
    document.getElementById("form-participante").addEventListener("submit", guardarParticipante);

    // Delegación global para botones "Editar / Justificar" en cualquier pestaña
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

  // -------------------------------------------------------------------------
  // Inicialización
  // -------------------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", async () => {
    aplicarTema(obtenerTemaInicial(), false);
    registrarEventos();
    iniciarStickyDia();
    await cargarConfig();
    await Promise.all([cargarDescargas(), cargarDiasYReporteSilencioso()]);
  });

  async function cargarDiasYReporteSilencioso() {
    await actualizarBadgeDias();
  }

  async function actualizarBadgeDias() {
    try {
      const data = await apiJson("/api/dias");
      const dias = data.dias || [];
      state.dias = dias;
      state.raws = data.raws || [];
      actualizarBotonesReprocesarLote();
      const badgeDias = document.getElementById("tab-badge-dias");
      if (badgeDias) {
        badgeDias.textContent = String(dias.length);
        badgeDias.classList.toggle("is-hidden", dias.length === 0);
      }
    } catch (_e) {
      // Ignorar en precarga silenciosa
    }
  }
})();
