// /a/{token}: aporte a un fondo o sobre entre varios, en la moneda de cada persona. Funciona dentro del simulador
// (?actor=valentina&embed=1) y suelto (link compartido o QR escaneado con un celular real).

const TOKEN = location.pathname.split("/").filter(Boolean).pop();
const A = {
  sobre: null, perfil: null, moneda: null, monto: null, nombre: "", identificador: "", cot: null, cotHasta: 0, recibo: null,
  tokBelo: null, login: null, error: "", enviando: false, mas: false, hablando: false,
};
const raiz = document.getElementById("raiz");

document.body.classList.remove("tema-web");
document.body.classList.add(`tema-${ACTOR || "web"}`);
if (EMBEBIDO) document.body.classList.add("embebido");

const rielActual = () => RIEL_POR_MONEDA[A.moneda];
const tuParte = () => (A.sobre?.participantes || []).find((p) => ACTOR && p.slug === ACTOR) || null;
const pendienteTuParte = () => { const p = tuParte(); return p && p.cuota_usd != null ? Math.max(0, Math.round((p.cuota_usd - p.aportado_usd) * 100) / 100) : null; };
const todasMonedas = () => [...MONEDAS_UI, ...MAS_MONEDAS];
const nombreMoneda = (c) => todasMonedas().find((m) => m.codigo === c)?.nombre || c;

// Cada persona demo solo tiene saldo en su propia moneda. Quien llega por un link suelto puede probar cualquier medio simulado.
function monedaPermitida(c) {
  const p = A.perfil;
  if (!p) return c !== "USD" || !!A.tokBelo;
  if (c === "USD") return !!p.tiene_cuenta_belo;
  return p.moneda_local === c && !(p.tiene_cuenta_belo && p.riel_preferido === "BELOTAG");
}
function motivoBloqueo(c) {
  const p = A.perfil;
  if (!p) return c === "USD" ? "Entra con tu cuenta Belo" : "";
  if (c === "USD") return "Necesitas una cuenta Belo";
  return p.tiene_cuenta_belo && p.riel_preferido === "BELOTAG" ? "Tu saldo está en dólares" : `Tu billetera es en ${nombreMoneda(p.moneda_local).toLowerCase()}`;
}

async function cargar() {
  try {
    if (ACTOR) A.perfil = await perfilDemo(ACTOR);
    A.tokBelo = Sesion.get("belo");
    A.sobre = await api(`/sobres/${TOKEN}`);
    if (!A.moneda) {
      const p = A.perfil;
      A.moneda = p ? (p.tiene_cuenta_belo && p.riel_preferido === "BELOTAG" ? "USD" : p.moneda_local) : "COP";
      A.nombre = p?.nombre || "";
      A.identificador = A.moneda === "USD" ? p?.belotag || "" : p?.identificador_riel || "";
    }
    if (A.monto === null) A.monto = pendienteTuParte() ?? (A.sobre.reparto === "ABIERTO" ? Math.min(A.sobre.faltante_usd, 20) : A.sobre.monto_sugerido_usd || A.sobre.faltante_usd);
    pintar();
    cotizar();
  } catch (e) {
    raiz.innerHTML = `<div class="seccion"><div class="aviso peligro">${esc(e.message)}</div></div>`;
  }
}

function etiquetaTipo(s) {
  if (s.destino_fondos === "BOVEDA_RECEPTOR") return "un sobre entre varios";
  return s.tipo_reunion === "DIVIDIR" ? "dividir una cuenta" : "un fondo";
}

function bannerParte() {
  const s = A.sobre, p = tuParte();
  const mon = A.perfil?.moneda_local;
  const loc = (usd) => (mon && mon !== "USD" ? ` <span class="chico" style="color:var(--t-muted)">≈ ${fmtLocal(aLocal(usd, mon), mon)}</span>` : "");
  if (p && p.cuota_usd != null) {
    const pend = pendienteTuParte();
    if (pend <= 0) return `<div class="tu-parte"><b>Tu parte ya está paga</b><span class="chico">Gracias. Los demás todavía están poniendo la suya.</span></div>`;
    return `<div class="tu-parte"><span class="chico">Te toca</span><b>${fmtUSD(pend)} USD₮${loc(pend)}</b><span class="chico">${pct(p.porcentaje || 0)} del total · el fondo es de ${fmtUSD(s.meta_usd)}</span></div>`;
  }
  if (s.reparto === "ABIERTO") {
    return `<div class="tu-parte"><span class="chico">Aporte abierto</span><b>Pon lo que quieras</b><span class="chico">Van ${fmtUSD(s.total_recaudado_usd)} de ${fmtUSD(s.meta_usd)} (${pct(s.porcentaje_reunido)}). Faltan ${fmtUSD(s.faltante_usd)}.</span></div>`;
  }
  return "";
}

function pintar() {
  const s = A.sobre;
  const abierta = s.estado === "FONDEANDO";
  const vence = abierta ? `Vence el ${fmtDia(s.vence_fondeo_en)} (en ${fmtDuracion(s.segundos_para_vencer_fondeo)})` : s.estado === "DEVUELTO_TOTAL" ? `Venció el ${fmtDia(s.vence_fondeo_en)}` : "";
  const cabecera = `
    <div class="tarjeta">
      <div class="chico" style="color:var(--t-muted)">${esc(s.creador.nombre)} te invita a ${etiquetaTipo(s)}</div>
      <div class="titulo-pag">${esc(s.titulo || "Fondo")}</div>
      ${s.origen_gasto ? `<div class="chico" style="color:var(--t-muted)">Gasto: ${esc(s.origen_gasto)}${s.monto_gasto_usd ? ` · ${fmtUSD(s.monto_gasto_usd)} en total` : ""}</div>` : ""}
      ${s.mensaje ? `<div class="chico" style="margin-top:2px">“${esc(s.mensaje)}”</div>` : ""}
      <div style="margin-top:12px">${progreso(s.total_recaudado_usd, s.meta_usd)}</div>
      <div class="fila entre" style="margin-top:6px"><span><b>${fmtUSD(s.total_recaudado_usd)}</b> <span class="chico" style="color:var(--t-muted)">de ${fmtUSD(s.meta_usd)} USD₮ · ${pct(s.porcentaje_reunido)}</span></span>
        ${abierta ? `<span class="chico" style="color:var(--t-muted)">Faltan ${fmtUSD(s.faltante_usd)}</span>` : ""}</div>
      ${vence ? `<div class="fila chico" style="margin-top:10px;color:var(--t-muted)">${ico("calendar", "mini")}<span>${esc(vence)}</span></div>` : ""}
    </div>`;
  let cuerpo;
  if (A.recibo) cuerpo = htmlRecibo();
  else if (!abierta) cuerpo = htmlCerrada();
  else cuerpo = bannerParte() + htmlFormulario();
  raiz.innerHTML = `<div class="seccion">${cabecera}${cuerpo}${htmlQuienes()}</div>`;
  conectar();
}

function htmlQuienes() {
  const s = A.sobre;
  const partes = s.participantes || [];
  const aportes = (s.aportes || []).filter((a) => !a.es_host);
  const host = (s.aportes || []).find((a) => a.es_host);
  if (!partes.length && !aportes.length && !host) return "";
  const filas = [];
  if (host) filas.push(`<li>${avatarNombre(s.creador.nombre, 34)}<div><span>${esc(s.creador.nombre)}</span><small>Puso al crear</small></div><b>${fmtUSD(host.monto_neto_usd)}</b></li>`);
  for (const a of aportes) {
    const detalle = a.riel === "BELOTAG" ? "Con $belotag, sin comisión" : `${fmtLocal(a.monto_local_pagado, a.moneda_origen)} · costo de cambio ${fmtUSD(a.spread_usd)}`;
    filas.push(`<li>${avatarNombre(a.nombre_pagador, 34)}<div><span>${esc(a.nombre_pagador)}</span><small>${esc(detalle)}</small></div><b>${fmtUSD(a.monto_neto_usd)}${a.reembolsado_usd > 0 ? `<small>Devuelto ${fmtUSD(a.reembolsado_usd)}</small>` : ""}</b></li>`);
  }
  const pendientes = partes.filter((p) => p.aportado_usd <= 0).map((p) => `<li>${p.slug ? avatar(p.slug, 34) : avatarNombre(p.nombre, 34)}<div><span>${esc(p.nombre)}</span><small>Pendiente${p.cuota_usd != null ? ` · le toca ${fmtUSD(p.cuota_usd)}` : ""}</small></div></li>`);
  return `<div class="tarjeta"><b class="chico" style="color:var(--t-muted);font-weight:500">Quiénes participan</b><ul class="aportes-pag">${filas.join("")}${pendientes.join("")}</ul></div>`;
}

function htmlCerrada() {
  const s = A.sobre;
  const primero = esc(s.creador.nombre.split(" ")[0]);
  const txt = {
    LIQUIDADO: `Completo. ${primero} ya recibió ${fmtUSD(s.boveda.total_liquidado_host_usd)}.`,
    ACTIVO: `Completo. El dinero ya está guardado para ${esc(s.destinatario_nombre || "quien lo recibe")}.`,
    FINALIZADO: "Esto ya terminó.",
    DEVUELTO_TOTAL: `Se canceló o venció sin llegar a la meta. A cada persona se le devolvió lo que puso. Ya no se puede aportar.`,
  }[s.estado] || "Esto ya no recibe aportes.";
  return `<div class="aviso ${s.estado === "DEVUELTO_TOTAL" ? "alerta" : "ok"}">${txt}</div>`;
}

function htmlMoneda(m) {
  const ok = monedaPermitida(m.codigo);
  const act = A.moneda === m.codigo;
  const rail = RIELES[RIEL_POR_MONEDA[m.codigo]];
  const sub = ok ? (m.codigo === "USD" ? "Dólares digitales, sin comisión" : `${rail.nombre}${rail.sub.includes("simulado") ? " (simulado)" : ""}`) : motivoBloqueo(m.codigo);
  return `<button type="button" class="moneda-fila ${act ? "activo" : ""}" data-moneda="${m.codigo}" ${ok ? "" : "disabled"}>${bandera(m.pais, 34)}<span><b>${m.nombre}</b><small>${esc(sub)}</small></span><span class="marca-sel">${act ? ico("check") : ""}</span></button>`;
}

function htmlFormulario() {
  const p = A.perfil;
  const fijo = pendienteTuParte();
  const necesitaLogin = A.moneda === "USD" && !p && !A.tokBelo;
  const saldoTxt = p
    ? A.moneda === "USD" ? `Tu saldo en Belo: <b>${fmtUSDT(p.saldo_usd)}</b>` : `Tu billetera: <b>${fmtLocal(p.saldo_local, p.moneda_local)}</b>`
    : "";
  const abierto = A.sobre.reparto === "ABIERTO";
  const nuevoPct = abierto && Number(A.monto) > 0 && A.sobre.meta_usd ? Math.min(100, ((A.sobre.total_recaudado_usd + Number(A.monto)) / A.sobre.meta_usd) * 100) : null;
  return `
  <form class="tarjeta" id="form-aporte" autocomplete="off">
    <h3>Pagar en</h3>
    <div class="lista-moneda" style="margin-top:8px">
      ${MONEDAS_UI.map(htmlMoneda).join("")}
      ${A.mas ? MAS_MONEDAS.map(htmlMoneda).join("") : ""}
    </div>
    <button type="button" class="mas-monedas" id="btn-mas">${A.mas ? "Menos monedas" : "Más monedas"} ${ico("chevDown", "mini")}</button>
    <div class="etiqueta" style="margin:10px 0 6px">${fijo != null ? "Tu parte" : "Cuánto llega al fondo"}</div>
    ${fijo != null
      ? `<div class="mediano">${fmtUSD(fijo)} <span class="chico" style="color:var(--t-muted)">USD₮</span></div>`
      : `<label class="campo">USD₮ que llegan<input id="monto" type="number" min="0.01" step="0.01" value="${A.monto ?? ""}"></label>
         ${nuevoPct != null ? `<div class="chico" style="color:var(--t-muted);margin-top:6px">Con tu aporte el fondo pasa a ${pct(nuevoPct)} de la meta.</div>` : ""}`}
    <div id="ruta" style="margin-top:12px"></div>
    ${saldoTxt ? `<div class="chico" style="margin-top:8px;color:var(--t-muted)">${saldoTxt}</div>` : ""}
    ${!p ? `
      <div class="fila" style="margin-top:12px;align-items:flex-start">
        <label class="campo" style="flex:1">Tu nombre<input id="nombre" maxlength="80" value="${esc(A.nombre)}" placeholder="Como te conocen"></label>
        ${A.moneda !== "USD" ? `<label class="campo" style="flex:1">Tu cuenta de origen<input id="ident" maxlength="64" value="${esc(A.identificador)}" placeholder="Llave, clave o cuenta"></label>` : ""}
      </div>` : ""}
    ${necesitaLogin ? htmlLoginBelo() : ""}
    ${A.error ? `<p class="error" style="margin-top:10px">${esc(A.error)}</p>` : ""}
    ${necesitaLogin ? "" : `<button class="btn bloque grande-btn" id="btn-pagar" style="margin-top:14px" ${A.enviando || !A.cot ? "disabled" : ""}>${textoBotonPagar()}</button>`}
    <p class="chico" style="margin:10px 0 0;text-align:center;color:var(--t-muted)">Pago simulado. El precio queda fijo 15 minutos.</p>
  </form>`;
}

function textoBotonPagar() {
  const c = A.cot;
  if (!c) return "Pagar";
  return A.moneda === "USD" ? `Pagar ${fmtUSD(c.monto_neto_usd)}` : `Pagar ${fmtLocal(c.monto_local_pagado, c.moneda_origen)}`;
}

function htmlLoginBelo() {
  const L = A.login || { paso: 1, belotag: "" };
  if (L.paso === 1) {
    return `<div class="aviso info" style="margin-top:12px"><b style="font-weight:500">Entra con tu cuenta Belo</b>
      <div class="fila" style="margin-top:8px"><input class="entrada" id="login-belotag" placeholder="$tu.belotag o celular" value="${esc(L.belotag)}">
      <button type="button" class="btn chico" id="btn-login-otp">Enviar código</button></div></div>`;
  }
  return `<div class="aviso info" style="margin-top:12px">Te enviamos un código al celular de tu cuenta (${esc(L.mascara)}).
    <div class="fila" style="margin-top:8px"><input class="entrada codigo-otp" id="login-codigo" maxlength="6" inputmode="numeric" placeholder="······">
    <button type="button" class="btn chico" id="btn-login-verificar">Entrar</button></div></div>`;
}

// Costos a la vista: qué pagas, cuánto cuesta el cambio y cuánto llega. El precio queda fijo con cuenta regresiva.
function resumenAporte(c) {
  if (!c) return `<div class="aviso info chico">Escribe un monto para ver el costo.</div>`;
  const cuenta = `<div class="sesion-barra" style="margin:10px 0 0"><span>Precio fijo por</span><b id="cuenta-atras">${mmss(Math.max(0, Math.round((A.cotHasta - Date.now()) / 1000)))}</b></div>`;
  const explicacion = c.explicacion ? `<div class="explicacion" style="margin-top:10px"><p>${esc(c.explicacion)}</p><button type="button" class="btn-icono suave" id="btn-escuchar" aria-label="Escuchar">${ico("speaker")}</button></div>` : "";
  if (A.moneda === "USD") {
    return `<div class="resumen">
      <div class="linea neg"><span>Pagas desde tu cuenta Belo</span><b>${fmtUSD(c.monto_neto_usd)}</b></div>
      <div class="linea"><span>Costo de cambio</span><b>$0.00</b></div>
      <div class="linea pos"><span>Llega al fondo</span><b>${fmtUSD(c.monto_neto_usd)} USD₮</b></div></div>${explicacion}`;
  }
  const porc = c.usd_bruto > 0 ? (c.spread_usd / c.usd_bruto) * 100 : 0;
  return `<div class="resumen">
    <div class="linea neg"><span>Pagas</span><b>${fmtLocal(c.monto_local_pagado, c.moneda_origen)}</b></div>
    <div class="linea"><span>Precio de 1 USD₮</span><b>${fmtLocal(c.tasa_aplicada, c.moneda_origen)}</b></div>
    <div class="linea"><span>Equivale a</span><b>${fmtUSD(c.usd_bruto)} USD₮</b></div>
    <div class="linea aviso-fila"><span>Costo de cambio (${pct(Math.round(porc * 10) / 10)})</span><b>−${fmtUSD(c.spread_usd)}</b></div>
    <div class="linea pos"><span>Llega al fondo</span><b>${fmtUSD(c.monto_neto_usd)} USD₮</b></div></div>${cuenta}${explicacion}`;
}

let temporizador = null, reloj = null;
function cotizar() {
  clearTimeout(temporizador);
  temporizador = setTimeout(async () => {
    const fijo = pendienteTuParte();
    const monto = fijo != null ? fijo : Number(A.monto);
    const ruta = document.getElementById("ruta");
    if (!ruta) return;
    if (!monto || monto <= 0) { A.cot = null; ruta.innerHTML = resumenAporte(null); return; }
    try {
      const destino = esc(A.sobre.destinatario_nombre || A.sobre.creador.nombre.split(" ")[0]);
      A.cot = await api(`/cotizar/aporte?riel=${rielActual()}&modo_monto=USD_EXACTO&monto=${monto}&destino=${encodeURIComponent(destino)}`);
      A.cotHasta = Date.now() + (A.cot.valida_seg || 900) * 1000;
      ruta.innerHTML = resumenAporte(A.cot);
      const btn = document.getElementById("btn-pagar");
      if (btn) { btn.textContent = textoBotonPagar(); btn.disabled = A.enviando; }
      const esc_ = document.getElementById("btn-escuchar");
      if (esc_) esc_.onclick = () => hablar(A.cot.explicacion);
    } catch (e) { ruta.innerHTML = `<div class="aviso peligro chico">${esc(e.message)}</div>`; }
  }, 180);
}

function tic() {
  const el = document.getElementById("cuenta-atras");
  if (!el || !A.cot) return;
  const resta = Math.round((A.cotHasta - Date.now()) / 1000);
  if (resta <= 0) { cotizar(); return; }
  el.textContent = mmss(resta);
}
reloj = setInterval(tic, 1000);

function conectar() {
  raiz.querySelectorAll("[data-moneda]").forEach((b) => (b.onclick = () => {
    A.moneda = b.dataset.moneda;
    A.error = "";
    A.identificador = A.moneda === "USD" ? A.perfil?.belotag || "" : A.perfil?.identificador_riel || A.identificador;
    pintar(); cotizar();
  }));
  const mas = document.getElementById("btn-mas");
  if (mas) mas.onclick = () => { A.mas = !A.mas; pintar(); cotizar(); };
  const m = document.getElementById("monto");
  if (m) m.oninput = () => { A.monto = m.value; cotizar(); };
  const n = document.getElementById("nombre");
  if (n) n.oninput = () => (A.nombre = n.value);
  const i = document.getElementById("ident");
  if (i) i.oninput = () => (A.identificador = i.value);
  const f = document.getElementById("form-aporte");
  if (f) f.onsubmit = (ev) => { ev.preventDefault(); pagar(); };
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  on("btn-login-otp", pedirLogin);
  on("btn-login-verificar", verificarLogin);
  on("btn-belotag", crearBelotag);
  on("btn-volver", () => { A.recibo = null; A.monto = null; cargar(); });
  on("btn-mensajes", () => avisarSimulador("abrir-mensajes"));
}

async function pedirLogin() {
  const belotag = document.getElementById("login-belotag").value.trim();
  try {
    const r = await api("/auth/otp", { method: "POST", body: { belotag_o_telefono: belotag } });
    A.login = { paso: 2, belotag, mascara: r.telefono_mask };
    A.error = "";
  } catch (e) { A.error = e.message; }
  pintar(); cotizar();
}

async function verificarLogin() {
  try {
    const r = await api("/auth/verificar", { method: "POST", body: { belotag_o_telefono: A.login.belotag, codigo: document.getElementById("login-codigo").value.trim() } });
    Sesion.guardar(r.token, "belo");
    A.tokBelo = r.token;
    A.nombre = r.usuario.nombre;
    A.login = null;
    A.error = "";
  } catch (e) { A.error = e.message; }
  pintar(); cotizar();
}

async function pagar() {
  if (!A.cot) return;
  if (Date.now() >= A.cotHasta) { await cotizar(); return; }
  A.enviando = true;
  A.error = "";
  const fijo = pendienteTuParte();
  const body = {
    riel: rielActual(), modo_monto: "USD_EXACTO", monto: fijo != null ? fijo : Number(A.monto), cotizacion: A.cot.cotizacion,
    nombre_pagador: A.perfil?.nombre || A.nombre || null,
    identificador_origen: A.moneda === "USD" ? null : (A.identificador || null),
  };
  if (ACTOR) body.actor_slug_demo = ACTOR;
  try {
    const r = await api(`/sobres/${TOKEN}/aportes`, { method: "POST", body, token: ACTOR ? null : A.tokBelo });
    A.recibo = r;
    A.sobre = r.sobre;
    if (r.pagador) A.perfil = A.perfil ? { ...A.perfil, ...r.pagador } : null;
    const a = r.aporte;
    const ruta = a.riel === "BELOTAG" ? `${a.identificador_origen}, sin comisión` : `${fmtLocal(a.monto_local_pagado, a.moneda_origen)} por ${(RIELES[a.riel] || { nombre: a.riel }).nombre}`;
    avisarSimulador("aporte", { riel: a.riel, neto: a.monto_neto_usd, ruta });
  } catch (e) {
    A.error = e.message;
  }
  A.enviando = false;
  pintar();
  if (!A.recibo) cotizar();
}

function sugerirBelotag(nombre, pais) {
  const base = (nombre || "yo").split(" ")[0].normalize("NFD").replace(/[^a-zA-Z0-9]/g, "").toLowerCase();
  return `$${base.length > 6 ? base.slice(0, 4) : base}.${(pais || "co").toLowerCase()}`;
}

function htmlRecibo() {
  const r = A.recibo, a = r.aporte, s = A.sobre;
  const conv = r.claim_belotag_token && !a.convirtio_a_belotag && !(A.perfil?.tiene_cuenta_belo);
  const pais = A.perfil?.pais_iso || { BRL: "BR", ARS: "AR", EUR: "ES" }[a.moneda_origen] || "CO";
  const rail = RIELES[a.riel] || { nombre: a.riel };
  return `
  <div class="recibo">
    <div class="fila entre" style="margin-bottom:6px"><b>Aporte enviado</b><span class="chico mono" style="color:var(--t-muted)">${esc(a.referencia)}</span></div>
    <div class="linea"><span>Pagaste</span><b>${a.riel === "BELOTAG" ? fmtUSDT(a.monto_neto_usd) : fmtLocal(a.monto_local_pagado, a.moneda_origen)}</b></div>
    <div class="linea"><span>Con</span><b>${esc(rail.nombre)}, ${esc(a.identificador_origen || "")}</b></div>
    <div class="linea"><span>Costo de cambio</span><b>${a.riel === "BELOTAG" ? "$0.00" : fmtUSD(a.spread_usd)}</b></div>
    <div class="linea"><span>Llegó al fondo</span><b>${fmtUSDT(a.monto_neto_usd)}</b></div>
    <div class="linea"><span>El fondo lleva</span><b>${fmtUSD(s.total_recaudado_usd)} de ${fmtUSD(s.meta_usd)}</b></div>
    ${r.pagador ? `<div class="linea"><span>Tu saldo ahora</span><b>${a.riel === "BELOTAG" ? fmtUSDT(r.pagador.saldo_usd) : fmtLocal(r.pagador.saldo_local, r.pagador.moneda_local)}</b></div>` : ""}
  </div>
  ${s.estado !== "FONDEANDO" ? `<div style="margin-top:12px">${htmlCerrada()}</div>` : ""}
  ${conv ? `
  <div class="cta-belotag" style="margin-top:12px">
    <b>Crea tu $belotag gratis</b>
    <p>Con Belo te habrías ahorrado ${fmtUSD(r.ahorro_con_belotag_usd)} en este aporte: entre cuentas Belo no hay costo de cambio.</p>
    <div class="fila"><input class="entrada" id="input-belotag" value="${esc(sugerirBelotag(A.perfil?.nombre || a.nombre_pagador, pais))}">
    ${A.perfil ? "" : `<input class="entrada" id="input-tel" placeholder="Tu celular" style="max-width:130px">`}
    <button type="button" class="btn chico" id="btn-belotag">Crear</button></div>
  </div>` : ""}
  ${A.belotagCreado ? `<div class="aviso ok" style="margin-top:12px">Ya tienes cuenta Belo: <b>${esc(A.belotagCreado)}</b>. Tu saldo empieza en $0 y tus próximos aportes no pagan costo de cambio.</div>` : ""}
  ${A.error ? `<p class="error" style="margin-top:10px">${esc(A.error)}</p>` : ""}
  <div class="fila" style="margin-top:12px">
    ${s.estado === "FONDEANDO" ? `<button class="btn bloque suave" id="btn-volver">Volver al fondo</button>` : ""}
    ${EMBEBIDO ? `<button class="btn bloque suave" id="btn-mensajes">Ir a mensajes</button>` : ""}
  </div>`;
}

async function crearBelotag() {
  const a = A.recibo.aporte;
  const body = { claim_token: A.recibo.claim_belotag_token, belotag_deseado: document.getElementById("input-belotag").value.trim() };
  const tel = document.getElementById("input-tel");
  if (tel) body.telefono = tel.value.trim();
  try {
    const r = await api(`/aportes/${a.id}/crear-belotag`, { method: "POST", body });
    A.recibo.aporte.convirtio_a_belotag = true;
    A.belotagCreado = r.belotag;
    A.error = "";
    avisarSimulador("belotag", { belotag: r.belotag });
  } catch (e) { A.error = e.message; }
  pintar();
}

alMensajeSimulador(async (msg) => {
  if (msg.tipo !== "refrescar") return;
  try {
    const s = await api(`/sobres/${TOKEN}`);
    const firma = (x) => JSON.stringify([x?.total_recaudado_usd, x?.estado, (x?.aportes || []).length, (x?.participantes || []).map((p) => p.aportado_usd)]);
    const cambio = firma(s) !== firma(A.sobre);
    A.sobre = s;
    if (ACTOR) A.perfil = await perfilDemo(ACTOR);
    if (cambio && !document.activeElement?.matches("input")) { pintar(); if (!A.recibo) cotizar(); }
  } catch {}
});

cargar();
