// Utilidades compartidas: cliente HTTP con sesión por actor, formato multimoneda y de fechas, íconos y banderas SVG,
// puente con el simulador (postMessage) y un generador de QR en SVG sin dependencias.

const API = window.API_BASE || "";
const PARAMS = new URLSearchParams(location.search);
const ACTOR = PARAMS.get("actor"); // perfil demo cuando la página vive dentro de un celular simulado
const EMBEBIDO = PARAMS.get("embed") === "1" && window.parent !== window;

// ───────── sesión (una por actor: cada celular simulado es una persona distinta) ─────────

const Sesion = {
  clave(extra = "") { return `sb_tok_${ACTOR || "self"}${extra ? "_" + extra : ""}`; },
  get(extra) { try { return sessionStorage.getItem(this.clave(extra)); } catch { return null; } },
  guardar(token, extra) { try { sessionStorage.setItem(this.clave(extra), token); } catch {} },
  cerrar(extra) { try { sessionStorage.removeItem(this.clave(extra)); } catch {} },
};

async function api(path, { method = "GET", body, token } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const r = await fetch(API + path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await r.json(); } catch {}
  if (!r.ok) {
    let msg = `Error ${r.status}`;
    if (typeof data?.detail === "string") msg = data.detail;
    else if (Array.isArray(data?.detail)) msg = data.detail.map((d) => d.msg).join(". ");
    const e = new Error(msg);
    e.status = r.status;
    e.datos = data;
    throw e;
  }
  return data;
}

// ───────── íconos (trazo uniforme, heredan el color del tema) ─────────

const ICONOS = {
  qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v3M14 20h3M20 20h1"/>',
  share: '<circle cx="18" cy="5.5" r="2.6"/><circle cx="6" cy="12" r="2.6"/><circle cx="18" cy="18.5" r="2.6"/><path d="M8.3 10.7l7.4-3.9M8.3 13.3l7.4 3.9"/>',
  bell: '<path d="M6 16v-5a6 6 0 1 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  checkc: '<circle cx="12" cy="12" r="9.5"/><path d="M7.8 12.4l3 3 5.4-6"/>',
  checks: '<path d="M2.5 12.5L7 17l9-9.5"/><path d="M10.2 15.2l1.8 1.8 9-9.5"/>',
  send: '<path d="M4 12l16-8-5 16-3.5-6.5z"/><path d="M11.5 13.5L20 4"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  chev: '<path d="M9 5l7 7-7 7"/>',
  chevDown: '<path d="M5 9l7 7 7-7"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17.5" cy="9" r="2.5"/><path d="M17 14.2c2.5.3 4.5 2.4 4.5 5.8"/>',
  envelope: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 6.5L12 13l8.5-6.5"/>',
  wallet: '<path d="M4 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h11"/><circle cx="16.5" cy="13.5" r="1.2"/>',
  chat: '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H9l-5 4V5.5z"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.5 5.7 3.5 9s-1 6.3-3.5 9c-2.5-2.7-3.5-5.7-3.5-9S9.5 5.7 12 3z"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  play: '<path d="M8 5.5v13l11-6.5-11-6.5z"/>',
  warn: '<path d="M12 3.5l9.5 16.5h-19L12 3.5z"/><path d="M12 10v4.5M12 17.5v.01"/>',
  book: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4z"/><path d="M8 17h11"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14-4M4 4v4h4M4 13a8 8 0 0 0 14 4M20 20v-4h-4"/>',
  lock: '<rect x="5" y="10.5" width="14" height="9.5" rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  shield: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
  cash: '<rect x="3" y="7" width="18" height="10" rx="2"/><circle cx="12" cy="12" r="2.3"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-3.9 3.1-7 7-7s7 3.1 7 7"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
  bank: '<path d="M3 10l9-6 9 6M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18"/>',
  signal: '<path d="M4 20v-3M9 20v-6M14 20v-9M19 20V6"/>',
  speaker: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  face: '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2"/><path d="M9 10v1M15 10v1M9.5 15c1.4 1.2 3.6 1.2 5 0"/>',
  bug: '<rect x="8" y="8" width="8" height="11" rx="4"/><path d="M12 8V5M8 12H4M16 12h4M8.5 16l-3 2M15.5 16l3 2M9 5l1.5 2M15 5l-1.5 2"/>',
  receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
};
const ico = (nombre, cls = "") => `<svg class="ico ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONOS[nombre] || ""}</svg>`;

// ───────── banderas (círculos SVG propios; las banderas emoji no se ven en Windows) ─────────

const BANDERAS = {
  CO: '<rect width="24" height="12" fill="#FCD116"/><rect y="12" width="24" height="6" fill="#003893"/><rect y="18" width="24" height="6" fill="#CE1126"/>',
  BR: '<rect width="24" height="24" fill="#009C3B"/><path d="M12 3.5L22 12 12 20.5 2 12z" fill="#FFDF00"/><circle cx="12" cy="12" r="4.3" fill="#002776"/><path d="M8 11.2c2.6-.8 5.6-.3 8 1.3" stroke="#fff" stroke-width=".8" fill="none"/>',
  AR: '<rect width="24" height="24" fill="#74ACDF"/><rect y="8" width="24" height="8" fill="#fff"/><circle cx="12" cy="12" r="2.4" fill="#F6B40E"/>',
  US: '<rect width="24" height="24" fill="#fff"/><g fill="#B22234"><rect y="0" width="24" height="3.4"/><rect y="6.9" width="24" height="3.4"/><rect y="13.7" width="24" height="3.4"/><rect y="20.6" width="24" height="3.4"/></g><rect width="12" height="13.7" fill="#3C3B6E"/><g fill="#fff"><circle cx="3" cy="3" r=".9"/><circle cx="7" cy="3" r=".9"/><circle cx="3" cy="7" r=".9"/><circle cx="7" cy="7" r=".9"/><circle cx="5" cy="5" r=".9"/><circle cx="9" cy="5" r=".9"/><circle cx="5" cy="9.5" r=".9"/><circle cx="9" cy="9.5" r=".9"/></g>',
  EU: '<rect width="24" height="24" fill="#003399"/><g fill="#FFCC00">' + Array.from({ length: 12 }, (_, i) => `<circle cx="${(12 + 7 * Math.sin((i * Math.PI) / 6)).toFixed(2)}" cy="${(12 - 7 * Math.cos((i * Math.PI) / 6)).toFixed(2)}" r="1.1"/>`).join("") + "</g>",
  MX: '<rect width="24" height="24" fill="#fff"/><rect width="8" height="24" fill="#006847"/><rect x="16" width="8" height="24" fill="#CE1126"/><circle cx="12" cy="12" r="2.2" fill="#8B5E3C"/>',
  CL: '<rect width="24" height="24" fill="#fff"/><rect y="12" width="24" height="12" fill="#D52B1E"/><rect width="10" height="12" fill="#0039A6"/><circle cx="5" cy="6" r="2" fill="#fff"/>',
  PE: '<rect width="24" height="24" fill="#fff"/><rect width="8" height="24" fill="#D91023"/><rect x="16" width="8" height="24" fill="#D91023"/>',
  BO: '<rect width="24" height="8" fill="#D52B1E"/><rect y="8" width="24" height="8" fill="#F9E300"/><rect y="16" width="24" height="8" fill="#007934"/>',
};
const bandera = (pais, px = 28) =>
  `<span class="bandera" style="width:${px}px;height:${px}px"><svg viewBox="0 0 24 24" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${BANDERAS[pais] || '<rect width="24" height="24" fill="#6b7280"/>'}</svg></span>`;

// ───────── personas: la foto de cada una es la bandera de su país ─────────

const PERSONAS = {
  carlos: { nombre: "Carlos", completo: "Carlos", pais: "US" },
  joao: { nombre: "João", completo: "João Silva", pais: "BR" },
  valentina: { nombre: "Valentina", completo: "Valentina Gómez", pais: "CO" },
  thiago: { nombre: "Thiago", completo: "Thiago Pérez", pais: "AR" },
  gladys: { nombre: "Doña Gladys", completo: "Doña Gladys", pais: "CO" },
  intruso: { nombre: "Desconocido", completo: "Desconocido", pais: "" },
};
const avatar = (slug, px = 36) => {
  const p = PERSONAS[slug];
  if (!p || !p.pais) return `<span class="avatar anonimo" style="width:${px}px;height:${px}px">${ico("user")}</span>`;
  return bandera(p.pais, px);
};
const avatarBelo = (px = 36) => `<span class="avatar belo" style="width:${px}px;height:${px}px;font-size:${Math.round(px * 0.5)}px">b</span>`;
const iniciales = (n) => (n || "?").split(" ").filter(Boolean).slice(0, 2).map((x) => x[0]).join("").toUpperCase();
const avatarNombre = (n, px = 34) => `<span class="avatar anonimo" style="width:${px}px;height:${px}px;font-size:${Math.round(px * 0.38)}px">${esc(iniciales(n))}</span>`;

// ───────── formato ─────────

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const TASAS_FIJAS = { USD: 1, COP: 3480, BRL: 5.67, EUR: 0.92, ARS: 1740, MXN: 19.5, CLP: 940, PEN: 3.72, BOB: 6.96 };
let TASAS_VIVAS = null; // se llena con /tasas; si falla, quedan las de referencia de arriba
async function cargarTasasVivas() {
  try {
    const r = await api("/tasas");
    TASAS_VIVAS = r;
    for (const m of r.monedas) TASAS_FIJAS[m.codigo] = m.mid;
  } catch {}
  return TASAS_VIVAS;
}

function numES(n, dec) {
  const v = Number(n || 0);
  const ent = Math.trunc(Math.abs(v));
  const miles = ent.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const signo = v < 0 ? "-" : "";
  if (!dec) return signo + miles;
  const cent = Math.round((Math.abs(v) - ent) * 100);
  return `${signo}${miles},${String(cent).padStart(2, "0")}`;
}

const fmtUSD = (n) => {
  const v = Number(n || 0);
  return `${v < 0 ? "-" : ""}$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};
const fmtUSDT = (n) => fmtUSD(n) + " USD₮";

function fmtLocal(n, moneda) {
  const v = Number(n || 0);
  if (moneda === "USD") return fmtUSDT(v);
  if (moneda === "BRL") return `R$ ${numES(v, true)}`;
  if (moneda === "EUR") return `€ ${numES(v, true)}`;
  const conDec = Math.round(v * 100) % 100 !== 0;
  return `$${numES(v, conDec)} ${moneda}`;
}

const aLocal = (usd, moneda) => Number(usd || 0) * (TASAS_FIJAS[moneda] || 1);
const pct = (n) => `${Number(n || 0).toFixed(Number(n) % 1 === 0 ? 0 : 1).replace(".", ",")} %`;

// "+573504024984" -> "+57 350 402 4984"
function fmtTel(tel) {
  const t = String(tel || "").replace(/[^\d+]/g, "");
  if (!t.startsWith("+")) return t.replace(/(\d{3})(?=\d)/g, "$1 ").trim();
  const grupos = { "57": [3, 3, 4], "55": [2, 5, 4], "54": [1, 2, 4, 4], "34": [3, 3, 3], "1": [3, 3, 4] };
  for (const cc of ["57", "55", "54", "34", "1"]) {
    if (t.slice(1).startsWith(cc)) {
      let resto = t.slice(1 + cc.length);
      const partes = [];
      for (const g of grupos[cc]) { if (!resto) break; partes.push(resto.slice(0, g)); resto = resto.slice(g); }
      if (resto) partes.push(resto);
      return `+${cc} ${partes.join(" ")}`;
    }
  }
  return t.replace(/(\d{3})(?=\d)/g, "$1 ");
}

const TZ = "America/Bogota";
const limpiarFecha = (t) => t.replace(/[.,]/g, "").replace(/ de /g, " ");
const fmtDia = (iso) => limpiarFecha(new Date(iso).toLocaleDateString("es-CO", { weekday: "short", day: "numeric", month: "short", timeZone: TZ }));
const fmtDiaCorto = (iso) => limpiarFecha(new Date(iso).toLocaleDateString("es-CO", { day: "numeric", month: "short", timeZone: TZ }));
const fmtHora = (iso) => new Date(iso).toLocaleTimeString("es-CO", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: TZ }).replace(/\s/g, " ");
const claveDia = (iso) => new Date(iso).toLocaleDateString("es-CO", { timeZone: TZ });
const mmss = (seg) => `${String(Math.floor(Math.max(0, seg) / 60)).padStart(2, "0")}:${String(Math.max(0, Math.floor(seg)) % 60).padStart(2, "0")}`;

function fmtDuracion(seg) {
  seg = Math.max(0, Math.round(seg));
  const d = Math.floor(seg / 86400), h = Math.floor((seg % 86400) / 3600), m = Math.floor((seg % 3600) / 60);
  if (d >= 1) return `${d} día${d === 1 ? "" : "s"}${h && d < 3 ? ` ${h} h` : ""}`;
  if (h >= 1) return `${h} h ${m} min`;
  return `${Math.max(1, m)} min`;
}

// ───────── monedas y medios de pago ─────────

const MONEDAS_UI = [
  { codigo: "USD", nombre: "Dólares", pais: "US" },
  { codigo: "COP", nombre: "Pesos colombianos", pais: "CO" },
  { codigo: "BRL", nombre: "Reales", pais: "BR" },
  { codigo: "EUR", nombre: "Euros", pais: "EU" },
  { codigo: "ARS", nombre: "Pesos argentinos", pais: "AR" },
];
const MAS_MONEDAS = [
  { codigo: "MXN", nombre: "Pesos mexicanos", pais: "MX" },
  { codigo: "CLP", nombre: "Pesos chilenos", pais: "CL" },
  { codigo: "PEN", nombre: "Soles", pais: "PE" },
  { codigo: "BOB", nombre: "Bolivianos", pais: "BO" },
];
const RIEL_POR_MONEDA = { USD: "BELOTAG", COP: "BRE_B", BRL: "PIX", EUR: "SEPA_EUR", ARS: "TRANSF_ARS", MXN: "SPEI_MXN", CLP: "TRANSF_CLP", PEN: "TRANSF_PEN", BOB: "TRANSF_BOB" };
const RIELES = {
  BELOTAG: { marca: "BELO", nombre: "$belotag", moneda: "USD", sub: "Dólares digitales entre cuentas Belo. Sin comisión." },
  BRE_B: { marca: "BRE-B", nombre: "Llave Bre-B", moneda: "COP", sub: "Pesos colombianos." },
  PIX: { marca: "PIX", nombre: "Pix", moneda: "BRL", sub: "Reales." },
  TRANSF_ARS: { marca: "TRANSF", nombre: "Transferencia en pesos argentinos", moneda: "ARS", sub: "Medio simulado." },
  SEPA_EUR: { marca: "SEPA", nombre: "Transferencia en euros", moneda: "EUR", sub: "Medio simulado." },
  SPEI_MXN: { marca: "SPEI", nombre: "Transferencia en pesos mexicanos", moneda: "MXN", sub: "Medio simulado." },
  TRANSF_CLP: { marca: "TRANSF", nombre: "Transferencia en pesos chilenos", moneda: "CLP", sub: "Medio simulado." },
  TRANSF_PEN: { marca: "TRANSF", nombre: "Transferencia en soles", moneda: "PEN", sub: "Medio simulado." },
  TRANSF_BOB: { marca: "TRANSF", nombre: "Transferencia en bolivianos", moneda: "BOB", sub: "Medio simulado." },
};
const SALIDAS = {
  LLAVE_BRE_B: { marca: "BRE-B", nombre: "Llave Bre-B", moneda: "COP", icono: "key", sub: "A tu llave. Sin comisión." },
  PIX: { marca: "PIX", nombre: "Pix", moneda: "BRL", icono: "arrow", sub: "A tu clave Pix. Sin comisión." },
  EFECTIVO_CORRESPONSAL: { marca: "EFECTIVO", nombre: "Efectivo en corresponsal", moneda: "COP", icono: "cash", sub: "Un PIN para cobrar en ventanilla. Comisión de 1 %." },
  A_MI_BELOTAG: { marca: "BELO", nombre: "Mi $belotag", moneda: "USD", icono: "wallet", sub: "A tu cuenta Belo. Sin comisión." },
};
const marcaRiel = (m) => `<span class="marca-riel">${esc(m)}</span>`;

// Lenguaje simple para los estados.
const ESTADOS = {
  CREADO: ["Nuevo", "gris"],
  FONDEANDO: ["Reuniendo", "azul"],
  ACTIVO: ["Activo", "verde"],
  LIQUIDADO: ["Completo", "verde"],
  DEVUELTO_TOTAL: ["Devuelto", "naranja"],
  FINALIZADO: ["Terminado", "gris"],
};
const badgeEstado = (e) => `<span class="pill pill-${(ESTADOS[e] || [e, "gris"])[1]}">${(ESTADOS[e] || [e])[0]}</span>`;

const TRAMO = {
  LIBERADO: ["Liberada", "verde"],
  PROGRAMADO: ["Programada", "gris"],
  DEVUELTO: ["Cancelada", "naranja"],
};

function progreso(total, meta) {
  const p = meta > 0 ? Math.min(100, (total / meta) * 100) : 0;
  return `<div class="barra"><div style="width:${p}%"></div></div>`;
}

// ───────── UI mínima ─────────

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
  setTimeout(() => t.remove(), 5000);
}

async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    toast("Link copiado");
  } catch {
    prompt("Copia el link:", texto);
  }
}

// Lee en voz alta (voz del navegador, en español) para quien no lee con facilidad.
function hablar(texto) {
  if (!("speechSynthesis" in window)) return toast("Tu navegador no puede leer en voz alta", "error");
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(texto);
  u.lang = "es-CO";
  u.rate = 0.95;
  const voz = window.speechSynthesis.getVoices().find((v) => v.lang?.startsWith("es"));
  if (voz) u.voice = voz;
  window.speechSynthesis.speak(u);
}

// Avisa al simulador (si esta página vive dentro de un celular simulado).
function avisarSimulador(accion, detalle = {}) {
  if (EMBEBIDO) window.parent.postMessage({ fuente: "belo-sobre", accion, actor: ACTOR, ...detalle }, location.origin);
}

function alMensajeSimulador(fn) {
  window.addEventListener("message", (ev) => {
    if (ev.origin !== location.origin || !ev.data || ev.data.fuente !== "simulador") return;
    fn(ev.data);
  });
}

async function perfilDemo(slug) {
  if (!slug) return null;
  try {
    const e = await api("/demo/estado");
    return e.perfiles[slug] || null;
  } catch { return null; }
}

// ───────── QR en SVG (byte mode, corrección M, versiones 1–10) ─────────
// Implementación propia siguiendo ISO/IEC 18004: Reed-Solomon sobre GF(256), patrones de función,
// intercalado de bloques y elección de máscara por penalización.

const QR = (() => {
  const ECC_M = { porBloque: [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26], bloques: [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5], formato: 0 };

  function modulosCrudos(ver) {
    let r = (16 * ver + 128) * ver + 64;
    if (ver >= 2) {
      const n = Math.floor(ver / 7) + 2;
      r -= (25 * n - 10) * n - 55;
      if (ver >= 7) r -= 36;
    }
    return r;
  }
  const codewordsDatos = (ver) => Math.floor(modulosCrudos(ver) / 8) - ECC_M.porBloque[ver] * ECC_M.bloques[ver];

  function gfMul(x, y) {
    let z = 0;
    for (let i = 7; i >= 0; i--) {
      z = (z << 1) ^ ((z >>> 7) * 0x11d);
      z ^= ((y >>> i) & 1) * x;
    }
    return z & 0xff;
  }
  function divisorRS(grado) {
    const r = new Array(grado).fill(0);
    r[grado - 1] = 1;
    let raiz = 1;
    for (let i = 0; i < grado; i++) {
      for (let j = 0; j < r.length; j++) {
        r[j] = gfMul(r[j], raiz);
        if (j + 1 < r.length) r[j] ^= r[j + 1];
      }
      raiz = gfMul(raiz, 0x02);
    }
    return r;
  }
  function restoRS(datos, div) {
    const r = div.map(() => 0);
    for (const b of datos) {
      const f = b ^ r.shift();
      r.push(0);
      div.forEach((c, i) => (r[i] ^= gfMul(c, f)));
    }
    return r;
  }

  function codificar(texto) {
    const bytes = Array.from(new TextEncoder().encode(texto));
    let ver = 1;
    for (; ver <= 10; ver++) {
      const bitsCont = ver < 10 ? 8 : 16;
      if (4 + bitsCont + bytes.length * 8 <= codewordsDatos(ver) * 8) break;
    }
    if (ver > 10) throw new Error("Texto demasiado largo para el QR");
    const cap = codewordsDatos(ver) * 8;
    const bits = [];
    const poner = (val, n) => { for (let i = n - 1; i >= 0; i--) bits.push((val >>> i) & 1); };
    poner(0b0100, 4);
    poner(bytes.length, ver < 10 ? 8 : 16);
    bytes.forEach((b) => poner(b, 8));
    poner(0, Math.min(4, cap - bits.length));
    poner(0, (8 - (bits.length % 8)) % 8);
    for (let pad = 0xec; bits.length < cap; pad ^= 0xec ^ 0x11) poner(pad, 8);
    const datos = [];
    for (let i = 0; i < bits.length; i += 8) datos.push(parseInt(bits.slice(i, i + 8).join(""), 2));

    // bloques + ECC + intercalado
    const nBloques = ECC_M.bloques[ver], eccLen = ECC_M.porBloque[ver];
    const crudos = Math.floor(modulosCrudos(ver) / 8);
    const nCortos = nBloques - (crudos % nBloques);
    const largoCorto = Math.floor(crudos / nBloques);
    const div = divisorRS(eccLen);
    const bloques = [];
    for (let i = 0, k = 0; i < nBloques; i++) {
      const dat = datos.slice(k, k + largoCorto - eccLen + (i < nCortos ? 0 : 1));
      k += dat.length;
      const ecc = restoRS(dat, div);
      if (i < nCortos) dat.push(0);
      bloques.push(dat.concat(ecc));
    }
    const final = [];
    for (let i = 0; i < bloques[0].length; i++) {
      bloques.forEach((b, j) => { if (i !== largoCorto - eccLen || j >= nCortos) final.push(b[i]); });
    }
    return { ver, codewords: final };
  }

  function matriz(texto) {
    const { ver, codewords } = codificar(texto);
    const n = ver * 4 + 17;
    const m = Array.from({ length: n }, () => new Array(n).fill(false));
    const fn = Array.from({ length: n }, () => new Array(n).fill(false));
    const set = (x, y, v) => { m[y][x] = v; fn[y][x] = true; };

    for (let i = 0; i < n; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
    const finder = (cx, cy) => {
      for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
        const d = Math.max(Math.abs(dx), Math.abs(dy)), x = cx + dx, y = cy + dy;
        if (x >= 0 && x < n && y >= 0 && y < n) set(x, y, d !== 2 && d !== 4);
      }
    };
    finder(3, 3); finder(n - 4, 3); finder(3, n - 4);
    const pos = [];
    if (ver > 1) {
      const nA = Math.floor(ver / 7) + 2;
      const paso = Math.ceil((ver * 4 + 4) / (nA * 2 - 2)) * 2;
      pos.push(6);
      for (let p = n - 7; pos.length < nA; p -= paso) pos.splice(1, 0, p);
    }
    pos.forEach((a, i) => pos.forEach((b, j) => {
      if ((i === 0 && j === 0) || (i === 0 && j === pos.length - 1) || (i === pos.length - 1 && j === 0)) return;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(a + dx, b + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }));
    const formato = (mask) => {
      const dato = (ECC_M.formato << 3) | mask;
      let r = dato;
      for (let i = 0; i < 10; i++) r = (r << 1) ^ ((r >>> 9) * 0x537);
      const bits = ((dato << 10) | r) ^ 0x5412;
      const b = (i) => ((bits >>> i) & 1) !== 0;
      for (let i = 0; i <= 5; i++) set(8, i, b(i));
      set(8, 7, b(6)); set(8, 8, b(7)); set(7, 8, b(8));
      for (let i = 9; i < 15; i++) set(14 - i, 8, b(i));
      for (let i = 0; i < 8; i++) set(n - 1 - i, 8, b(i));
      for (let i = 8; i < 15; i++) set(8, n - 15 + i, b(i));
      set(8, n - 8, true);
    };
    formato(0);
    if (ver >= 7) {
      let r = ver;
      for (let i = 0; i < 12; i++) r = (r << 1) ^ ((r >>> 11) * 0x1f25);
      const bits = (ver << 12) | r;
      for (let i = 0; i < 18; i++) {
        const v = ((bits >>> i) & 1) !== 0, a = n - 11 + (i % 3), b = Math.floor(i / 3);
        set(a, b, v); set(b, a, v);
      }
    }
    let i = 0;
    for (let der = n - 1; der >= 1; der -= 2) {
      if (der === 6) der = 5;
      for (let v = 0; v < n; v++) for (let j = 0; j < 2; j++) {
        const x = der - j, arriba = ((der + 1) & 2) === 0, y = arriba ? n - 1 - v : v;
        if (!fn[y][x] && i < codewords.length * 8) {
          m[y][x] = ((codewords[i >>> 3] >>> (7 - (i & 7))) & 1) !== 0;
          i++;
        }
      }
    }
    const invierte = [
      (x, y) => (x + y) % 2 === 0, (x, y) => y % 2 === 0, (x) => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
      (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0, (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
      (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0, (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
    ];
    const aplicar = (k) => { for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (!fn[y][x] && invierte[k](x, y)) m[y][x] = !m[y][x]; };
    let mejor = 0, menor = Infinity;
    for (let k = 0; k < 8; k++) {
      aplicar(k); formato(k);
      const p = penalizacion(m, n);
      if (p < menor) { menor = p; mejor = k; }
      aplicar(k);
    }
    aplicar(mejor); formato(mejor);
    return m;
  }

  function penalizacion(m, n) {
    let p = 0;
    const linea = (get) => {
      for (let a = 0; a < n; a++) {
        let run = 1;
        for (let b = 1; b <= n; b++) {
          if (b < n && get(a, b) === get(a, b - 1)) run++;
          else { if (run >= 5) p += run - 2; run = 1; }
        }
        for (let b = 0; b + 10 < n + 1; b++) {
          const s = [];
          for (let k = 0; k < 11 && b + k < n; k++) s.push(get(a, b + k) ? 1 : 0);
          const t = s.join("");
          if (t === "10111010000" || t === "00001011101") p += 40;
        }
      }
    };
    linea((y, x) => m[y][x]);
    linea((x, y) => m[y][x]);
    let oscuros = 0;
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      if (m[y][x]) oscuros++;
      if (x < n - 1 && y < n - 1 && m[y][x] === m[y][x + 1] && m[y][x] === m[y + 1][x] && m[y][x] === m[y + 1][x + 1]) p += 3;
    }
    const total = n * n;
    p += Math.floor(Math.abs(oscuros * 20 - total * 10) / total) * 10;
    return p;
  }

  function svg(texto, { tam = 200, margen = 4 } = {}) {
    const m = matriz(texto), n = m.length, lado = n + margen * 2;
    let d = "";
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (m[y][x]) d += `M${x + margen},${y + margen}h1v1h-1z`;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${lado} ${lado}" width="${tam}" height="${tam}" shape-rendering="crispEdges" role="img" aria-label="Código QR"><rect width="100%" height="100%" fill="#fff"/><path d="${d}" fill="#000"/></svg>`;
  }

  return { svg, matriz };
})();

// Base pública para los QR: si la API detecta la IP de la red local, el QR apunta ahí
// (así un celular real en el mismo Wi-Fi puede escanearlo).
let BASE_PUBLICA = location.origin;
async function cargarBasePublica() {
  try {
    const r = await api("/demo/red");
    if (r.base_url_lan && /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname)) BASE_PUBLICA = r.base_url_lan;
  } catch {}
  return BASE_PUBLICA;
}
