// Utilidades compartidas por las tres páginas.
// La sesión vive en sessionStorage: cada pestaña es "una persona" distinta,
// así se puede probar el flujo con varios usuarios en el mismo navegador.

const API = window.API_BASE || "";

const Sesion = {
  get token() { try { return sessionStorage.getItem("sb_token"); } catch { return null; } },
  guardar(token) { try { sessionStorage.setItem("sb_token", token); } catch {} },
  cerrar() { try { sessionStorage.removeItem("sb_token"); } catch {} },
};

async function api(path, { method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (Sesion.token) headers.Authorization = "Bearer " + Sesion.token;
  const r = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await r.json(); } catch {}
  if (!r.ok) {
    let msg = `Error ${r.status}`;
    if (typeof data?.detail === "string") msg = data.detail;
    else if (Array.isArray(data?.detail)) msg = data.detail.map((d) => d.msg).join(". ");
    if (r.status === 401) Sesion.cerrar();
    const e = new Error(msg);
    e.status = r.status;
    throw e;
  }
  return data;
}

// ───────── formato ─────────

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const fmtNum = (n, dec = 2) => Number(n).toLocaleString("es-CO", { minimumFractionDigits: dec, maximumFractionDigits: dec });
const fmtUSD = (n) => "USD " + fmtNum(n);
const fmtUSDT = (n) => fmtNum(n) + " USDT";

const ESTADOS = {
  CREADO: "Creado",
  RECIBIENDO_APORTES: "Recibiendo aportes",
  LISTO: "Listo para reclamar",
  RECLAMADO: "Reclamado",
  VENCIDO: "Vencido",
  DEVUELTO: "Devuelto",
};
const badge = (estado) => `<span class="badge e-${estado}">${ESTADOS[estado] || estado}</span>`;

function tiempoRestante(iso) {
  const ms = new Date(iso) - Date.now();
  if (ms <= 0) return "vencido";
  const s = Math.floor(ms / 1000);
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  if (d) return `${d} d ${h} h`;
  if (h) return `${h} h ${m} min`;
  return `${m}:${String(ss).padStart(2, "0")}`;
}

// Actualiza cada segundo los elementos con data-vence="ISO".
setInterval(() => {
  document.querySelectorAll("[data-vence]").forEach((el) => {
    el.textContent = "⏳ vence en " + tiempoRestante(el.dataset.vence);
  });
}, 1000);

function progreso(total, meta) {
  if (!meta) return "";
  const pct = Math.min(100, (total / meta) * 100);
  return `<div class="progress"><div style="width:${pct}%"></div></div>
          <div class="muted small">${fmtUSD(total)} de ${fmtUSD(meta)} · ${Math.floor((total / meta) * 100)}%</div>`;
}

// ───────── tasas (simuladas, "en vivo") ─────────

let TASAS = null;
const alCambiarTasas = [];
async function cargarTasas() {
  try {
    TASAS = await api("/tasas");
    alCambiarTasas.forEach((fn) => fn(TASAS));
  } catch {}
}
function iniciarTasas(cadaMs = 5000) {
  cargarTasas();
  setInterval(cargarTasas, cadaMs);
}
const usdA = (usd, moneda) => (TASAS ? usd * TASAS.monedas[moneda].por_usdt : null);
const aUSD = (monto, moneda) => (TASAS ? Math.floor((monto / TASAS.monedas[moneda].por_usdt) * 100) / 100 : null);

function opcionesMonedas(seleccionada) {
  if (!TASAS) return "";
  return Object.entries(TASAS.monedas)
    .map(([c, m]) => `<option value="${c}" ${c === seleccionada ? "selected" : ""}>${c} · ${esc(m.pais)}</option>`)
    .join("");
}

function prefMoneda(valor) {
  try {
    if (valor) localStorage.setItem("sb_moneda", valor);
    return localStorage.getItem("sb_moneda") || "COP";
  } catch { return valor || "COP"; }
}

// ───────── UI ─────────

function toast(msg, tipo = "info") {
  let cont = document.getElementById("toasts");
  if (!cont) {
    cont = document.createElement("div");
    cont.id = "toasts";
    document.body.appendChild(cont);
  }
  const t = document.createElement("div");
  t.className = "toast " + tipo;
  t.textContent = msg;
  cont.appendChild(t);
  setTimeout(() => t.remove(), 6000);
}

async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    toast("Link copiado 📋");
  } catch {
    prompt("Copia el link:", texto);
  }
}

const linkReclamo = (token) => `${location.origin}/s/${token}`;
const linkAporte = (token) => `${location.origin}/a/${token}`;

// ───────── login / registro con OTP simulado ─────────
// contexto: "registro" (cuenta nueva arranca con el bono) | "reclamo" (arranca en 0 + el sobre)

function montarLogin(cont, { contexto = "registro", intro = "", onLogin }) {
  const estado = { documento: "", telefono: "", nombre: "", nuevo: false };

  function paso1(error = "") {
    cont.innerHTML = `
      <form class="stack" id="f1">
        ${intro}
        <label>Documento de identidad
          <input name="documento" required minlength="4" maxlength="32" autocomplete="off" value="${esc(estado.documento)}" placeholder="Ej. 1020304050">
        </label>
        ${error ? `<p class="error">${esc(error)}</p>` : ""}
        <button>Continuar</button>
      </form>`;
    cont.querySelector("#f1").onsubmit = async (e) => {
      e.preventDefault();
      estado.documento = e.target.documento.value.trim();
      try {
        const r = await api("/auth/otp", { method: "POST", body: { documento: estado.documento } });
        if (r.nuevo && !r.enviado) return pasoDatos();
        estado.nuevo = r.nuevo;
        paso2(r);
      } catch (err) { paso1(err.message); }
    };
  }

  function pasoDatos(error = "") {
    cont.innerHTML = `
      <form class="stack" id="f1b">
        <p><b>Es tu primera vez 👋</b> Creamos tu cuenta Belo con tu documento <b>${esc(estado.documento)}</b>.</p>
        <label>Tu nombre <input name="nombre" required maxlength="80" value="${esc(estado.nombre)}"></label>
        <label>Celular (te llega el código) <input name="telefono" required minlength="7" maxlength="32" value="${esc(estado.telefono)}" placeholder="+57 300 123 4567"></label>
        ${error ? `<p class="error">${esc(error)}</p>` : ""}
        <button>Enviar código</button>
        <button type="button" class="link-btn" id="volver">← Cambiar documento</button>
      </form>`;
    cont.querySelector("#volver").onclick = () => paso1();
    cont.querySelector("#f1b").onsubmit = async (e) => {
      e.preventDefault();
      estado.nombre = e.target.nombre.value.trim();
      estado.telefono = e.target.telefono.value.trim();
      try {
        const r = await api("/auth/otp", { method: "POST", body: { documento: estado.documento, telefono: estado.telefono } });
        if (!r.enviado) return pasoDatos("Revisa el número de celular");
        estado.nuevo = true;
        paso2(r);
      } catch (err) { pasoDatos(err.message); }
    };
  }

  function paso2(otp, error = "") {
    cont.innerHTML = `
      <form class="stack" id="f2">
        <p>Te enviamos un código por SMS al <b>${esc(otp.telefono_mask)}</b>.</p>
        ${otp.codigo_demo ? `<div class="sms">📱 <b>SMS simulado</b> — Belo: tu código es <b class="mono">${otp.codigo_demo}</b>
            <button type="button" class="link-btn" id="usar">usarlo</button></div>` : ""}
        <label>Código de 6 dígitos <input name="codigo" required inputmode="numeric" pattern="\\d{6}" maxlength="6" autocomplete="one-time-code" class="mono"></label>
        ${error ? `<p class="error">${esc(error)}</p>` : ""}
        <button>Verificar</button>
        <button type="button" class="link-btn" id="volver">← Volver</button>
      </form>`;
    const f = cont.querySelector("#f2");
    cont.querySelector("#volver").onclick = () => paso1();
    const usar = cont.querySelector("#usar");
    if (usar) usar.onclick = () => (f.codigo.value = otp.codigo_demo);
    f.codigo.focus();
    f.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const r = await api("/auth/verificar", {
          method: "POST",
          body: { documento: estado.documento, codigo: f.codigo.value.trim(), nombre: estado.nombre || null, contexto },
        });
        Sesion.guardar(r.token);
        onLogin(r);
      } catch (err) { paso2(otp, err.message); }
    };
  }

  paso1();
}
