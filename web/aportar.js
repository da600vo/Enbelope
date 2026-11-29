// /a/{token}: aporte multimoneda a una vaca. Funciona dentro del simulador (?actor=valentina&embed=1)
// y suelta (link compartido o QR escaneado con un celular real).

const TOKEN = location.pathname.split("/").filter(Boolean).pop();
const A = {
  sobre: null,
  perfil: null, // perfil demo cuando vive dentro del simulador
  riel: null,
  modo: "USD_EXACTO",
  monto: null,
  nombre: "",
  identificador: "",
  cot: null,
  recibo: null,
  tokBelo: null, // sesión Belo para pagar con $belotag fuera del simulador
  login: null,
  error: "",
  enviando: false,
};
const raiz = document.getElementById("raiz");

document.body.classList.remove("tema-web");
document.body.classList.add(`tema-${ACTOR || "web"}`);
if (EMBEBIDO) document.body.classList.add("embebido");

const iniciales = (n) => (n || "?").split(" ").filter(Boolean).slice(0, 2).map((x) => x[0]).join("").toUpperCase();
const avatarNombre = (n) => `<span class="avatar" style="--av:#6b7280;width:34px;height:34px;font-size:13px">${esc(iniciales(n))}</span>`;

function rielesPermitidos() {
  const p = A.perfil;
  return { PIX: !p || p.moneda_local === "BRL", BRE_B: !p || p.moneda_local === "COP", BELOTAG: !p || p.tiene_cuenta_belo };
}

function rielInicial() {
  const p = A.perfil;
  if (!p) return "BRE_B";
  if (p.tiene_cuenta_belo && p.riel_preferido === "BELOTAG") return "BELOTAG";
  if (p.moneda_local === "BRL") return "PIX";
  if (p.moneda_local === "COP") return "BRE_B";
  return "BELOTAG";
}

async function cargar() {
  try {
    if (ACTOR) A.perfil = await perfilDemo(ACTOR);
    A.tokBelo = Sesion.get("belo");
    A.sobre = await api(`/sobres/${TOKEN}`);
    if (!A.riel) {
      A.riel = rielInicial();
      A.nombre = A.perfil?.nombre || "";
      A.identificador = A.riel === "BELOTAG" ? A.perfil?.belotag || "" : A.perfil?.identificador_riel || "";
    }
    if (A.monto === null) A.monto = A.sobre.monto_sugerido_usd || A.sobre.faltante_usd;
    pintar();
    cotizar();
  } catch (e) {
    raiz.innerHTML = `<div class="seccion"><div class="aviso peligro">${esc(e.message)}</div></div>`;
  }
}

function pintar() {
  const s = A.sobre;
  const abierta = s.estado === "FONDEANDO";
  const vence = abierta
    ? `Vence el ${fmtDia(s.vence_fondeo_en)} (en ${fmtDuracion(s.segundos_para_vencer_fondeo)})`
    : s.estado === "DEVUELTO_TOTAL" ? `Venció el ${fmtDia(s.vence_fondeo_en)}` : "";
  const mon = A.perfil?.moneda_local === "BRL" ? "BRL" : "COP";
  const cabecera = `
    <div class="tarjeta">
      <div class="chico" style="color:var(--t-muted)">${esc(s.creador.nombre)} te invitó a una vaca</div>
      <div class="titulo-pag">${esc(s.titulo || "Vaca")}</div>
      ${s.mensaje ? `<div class="chico" style="margin-top:2px">“${esc(s.mensaje)}”</div>` : ""}
      <div style="margin-top:12px">${progreso(s.total_recaudado_usd, s.meta_usd)}</div>
      <div class="fila entre" style="margin-top:6px"><span><b>${fmtUSD(s.total_recaudado_usd)}</b> <span class="chico" style="color:var(--t-muted)">de ${fmtUSD(s.meta_usd)} USD₮</span></span>
        ${abierta ? `<span class="chico" style="color:var(--t-muted)">Faltan ${fmtUSD(s.faltante_usd)}</span>` : ""}</div>
      ${abierta ? `<div class="chico" style="color:var(--t-muted);margin-top:2px">Aprox. ${fmtLocal(aLocal(s.faltante_usd, mon), mon)}</div>` : ""}
      ${vence ? `<div class="fila chico" style="margin-top:10px;color:var(--t-muted)">${ico("calendar", "mini")}<span>${esc(vence)}</span></div>` : ""}
    </div>`;
  let cuerpo;
  if (A.recibo) cuerpo = htmlRecibo();
  else if (!abierta) cuerpo = htmlCerrada();
  else cuerpo = htmlFormulario();
  const aportes = (s.aportes || []).length
    ? `<div class="tarjeta"><b class="chico" style="color:var(--t-muted);font-weight:500">Quiénes han aportado</b><ul class="aportes-pag">${s.aportes.map((a) => {
        const detalle = a.es_host ? "Puso al crear la vaca" : a.riel === "BELOTAG" ? "Con $belotag, sin comisión" : `${fmtLocal(a.monto_local_pagado, a.moneda_origen)} por ${RIELES[a.riel].nombre} · comisión ${fmtUSD(a.spread_usd)}`;
        return `<li>${avatarNombre(a.es_host ? s.creador.nombre : a.nombre_pagador)}<div><span>${esc(a.es_host ? s.creador.nombre : a.nombre_pagador)}</span><small>${esc(detalle)}</small></div><b>${fmtUSD(a.monto_neto_usd)}</b></li>`;
      }).join("")}</ul></div>`
    : "";
  raiz.innerHTML = `<div class="seccion">${cabecera}${cuerpo}${aportes}</div>`;
  conectar();
}

function htmlCerrada() {
  const s = A.sobre;
  const primero = esc(s.creador.nombre.split(" ")[0]);
  const txt = {
    LIQUIDADO: `La vaca se completó. ${primero} ya recibió ${fmtUSD(s.boveda.total_liquidado_host_usd)}.`,
    ACTIVO: `La vaca se completó. El dinero ya está guardado para ${esc(s.destinatario_nombre || "su destinatario")}.`,
    FINALIZADO: "Esta vaca ya terminó.",
    DEVUELTO_TOTAL: `La vaca venció el ${fmtDia(s.vence_fondeo_en)} sin llegar a la meta. Lo que se juntó volvió a ${primero}. Ya no se puede aportar.`,
  }[s.estado] || "Esta vaca ya no recibe aportes.";
  return `<div class="aviso ${s.estado === "DEVUELTO_TOTAL" ? "alerta" : "ok"}">${txt}</div>`;
}

function htmlFormulario() {
  const ok = rielesPermitidos();
  const p = A.perfil;
  const op = (riel, titulo, sub) => `
    <button type="button" class="opcion-riel ${A.riel === riel ? "activo" : ""}" data-riel="${riel}" ${ok[riel] ? "" : "disabled"}>
      ${marcaRiel(RIELES[riel].marca)}<span><b>${titulo}</b><small>${sub}</small></span></button>`;
  const moneda = RIELES[A.riel].moneda;
  const saldoTxt = p
    ? A.riel === "BELOTAG"
      ? `Tu saldo en Belo: <b>${fmtUSDT(p.saldo_usd)}</b>`
      : `Tu ${A.riel === "PIX" ? "banco" : "billetera Bre-B"}: <b>${fmtLocal(p.saldo_local, p.moneda_local)}</b>`
    : "";
  const necesitaLogin = A.riel === "BELOTAG" && !p && !A.tokBelo;
  return `
  <form class="tarjeta" id="form-aporte" autocomplete="off">
    <h3>Cómo vas a pagar</h3>
    <div class="opciones-riel" style="margin-top:8px">
      ${op("PIX", "Pix", "Pagas en reales. Comisión de cambio 0,8 %")}
      ${op("BRE_B", "Llave Bre-B", "Pagas en pesos colombianos. Comisión de cambio 0,8 %")}
      ${op("BELOTAG", "Mi $belotag", "Pagas en dólares digitales. Sin comisión")}
    </div>
    ${p && !ok.BELOTAG ? `<div class="chico" style="margin-top:8px;color:var(--t-muted)">Para pagar con $belotag necesitas una cuenta Belo. La puedes crear gratis después de aportar.</div>` : ""}
    <div class="etiqueta" style="margin:16px 0 6px">Cuánto</div>
    ${A.riel !== "BELOTAG" ? `<div class="chips" style="margin-bottom:8px">
      <button type="button" class="chip ${A.modo === "USD_EXACTO" ? "activo" : ""}" data-modo="USD_EXACTO">Dólares exactos para la vaca</button>
      <button type="button" class="chip ${A.modo === "MONEDA_LOCAL" ? "activo" : ""}" data-modo="MONEDA_LOCAL">En mi moneda (${moneda})</button></div>` : ""}
    <label class="campo">${A.modo === "MONEDA_LOCAL" && A.riel !== "BELOTAG" ? `Monto en ${moneda}` : "USD₮ que llegan a la vaca"}
      <input id="monto" type="number" min="0.01" step="0.01" value="${A.monto ?? ""}"></label>
    <div id="ruta" style="margin-top:12px"></div>
    ${saldoTxt ? `<div class="chico" style="margin-top:8px;color:var(--t-muted)">${saldoTxt}</div>` : ""}
    ${!p ? `
      <div class="fila" style="margin-top:12px;align-items:flex-start">
        <label class="campo" style="flex:1">Tu nombre<input id="nombre" maxlength="80" value="${esc(A.nombre)}" placeholder="Como te conocen"></label>
        ${A.riel !== "BELOTAG" ? `<label class="campo" style="flex:1">${A.riel === "PIX" ? "Tu clave Pix" : "Tu llave Bre-B"}<input id="ident" maxlength="64" value="${esc(A.identificador)}" placeholder="${A.riel === "PIX" ? "CPF o celular" : "@llave o celular"}"></label>` : ""}
      </div>` : ""}
    ${necesitaLogin ? htmlLoginBelo() : ""}
    ${A.error ? `<p class="error" style="margin-top:10px">${esc(A.error)}</p>` : ""}
    ${necesitaLogin ? "" : `<button class="btn bloque grande-btn" id="btn-pagar" style="margin-top:14px" ${A.enviando ? "disabled" : ""}>${textoBotonPagar()}</button>`}
    <p class="chico" style="margin:10px 0 0;text-align:center;color:var(--t-muted)">Pago simulado. Tasas de demostración: 1 USD₮ = 4.150 COP = 5,80 BRL.</p>
  </form>`;
}

function textoBotonPagar() {
  const c = A.cot;
  if (!c) return "Pagar";
  if (A.riel === "BELOTAG") return `Pagar ${fmtUSD(c.monto_neto_usd)}`;
  return `Pagar ${fmtLocal(c.monto_local_pagado, c.moneda_origen)}`;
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

// Resumen de costos: qué pagas, cuánto se descuenta por cambio de moneda y cuánto llega.
function resumenAporte(c) {
  if (!c) return `<div class="aviso info chico">Escribe un monto para ver el costo.</div>`;
  if (A.riel === "BELOTAG") {
    return `<div class="resumen">
      <div class="linea neg"><span>Pagas desde tu cuenta Belo</span><b>${fmtUSD(c.monto_neto_usd)}</b></div>
      <div class="linea"><span>Comisión</span><b>$0.00</b></div>
      <div class="linea pos"><span>Llega a la vaca (se guarda en USD₮)</span><b>${fmtUSD(c.monto_neto_usd)}</b></div></div>`;
  }
  return `<div class="resumen">
    <div class="linea neg"><span>Pagas por ${RIELES[A.riel].nombre}</span><b>${fmtLocal(c.monto_local_pagado, c.moneda_origen)}</b></div>
    <div class="linea"><span>Equivale a</span><b>${fmtUSD(c.usd_bruto)} USD₮</b></div>
    <div class="linea aviso-fila"><span>Comisión de cambio (0,8 %)</span><b>-${fmtUSD(c.spread_usd)}</b></div>
    <div class="linea pos"><span>Llega a la vaca (se guarda en USD₮)</span><b>${fmtUSD(c.monto_neto_usd)}</b></div></div>`;
}

let temporizador = null;
function cotizar() {
  clearTimeout(temporizador);
  temporizador = setTimeout(async () => {
    const monto = Number(A.monto);
    const ruta = document.getElementById("ruta");
    if (!ruta) return;
    if (!monto || monto <= 0) { A.cot = null; ruta.innerHTML = resumenAporte(null); return; }
    try {
      const modo = A.riel === "BELOTAG" ? "USD_EXACTO" : A.modo;
      A.cot = await api(`/cotizar/aporte?riel=${A.riel}&modo_monto=${modo}&monto=${monto}`);
      ruta.innerHTML = resumenAporte(A.cot);
      const btn = document.getElementById("btn-pagar");
      if (btn) btn.textContent = textoBotonPagar();
    } catch (e) { ruta.innerHTML = `<div class="aviso peligro chico">${esc(e.message)}</div>`; }
  }, 180);
}

function conectar() {
  raiz.querySelectorAll("[data-riel]").forEach((b) => (b.onclick = () => {
    A.riel = b.dataset.riel;
    A.error = "";
    if (A.riel === "BELOTAG") { A.modo = "USD_EXACTO"; A.identificador = A.perfil?.belotag || ""; }
    else A.identificador = A.perfil?.identificador_riel || A.identificador;
    if (A.modo === "MONEDA_LOCAL" && A.cot) A.monto = A.cot.monto_neto_usd;
    pintar(); cotizar();
  }));
  raiz.querySelectorAll("[data-modo]").forEach((b) => (b.onclick = () => {
    const nuevo = b.dataset.modo;
    if (nuevo !== A.modo && A.cot) A.monto = nuevo === "MONEDA_LOCAL" ? Math.round(A.cot.monto_local_pagado) : A.cot.monto_neto_usd;
    A.modo = nuevo;
    pintar(); cotizar();
  }));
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
  A.enviando = true;
  A.error = "";
  const body = {
    riel: A.riel,
    modo_monto: A.riel === "BELOTAG" ? "USD_EXACTO" : A.modo,
    monto: Number(A.monto),
    nombre_pagador: A.perfil?.nombre || A.nombre || null,
    identificador_origen: A.riel === "BELOTAG" ? null : (A.identificador || null),
  };
  if (ACTOR) body.actor_slug_demo = ACTOR;
  try {
    const r = await api(`/sobres/${TOKEN}/aportes`, { method: "POST", body, token: ACTOR ? null : A.tokBelo });
    A.recibo = r;
    A.sobre = r.sobre;
    if (r.pagador) A.perfil = A.perfil ? { ...A.perfil, ...r.pagador } : null;
    const a = r.aporte;
    const ruta = a.riel === "BELOTAG" ? `${a.identificador_origen}, sin comisión` : `${fmtLocal(a.monto_local_pagado, a.moneda_origen)} por ${RIELES[a.riel].nombre}`;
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
  const r = A.recibo;
  const a = r.aporte;
  const s = A.sobre;
  const conv = r.claim_belotag_token && !a.convirtio_a_belotag;
  const pais = A.perfil?.pais_iso || (a.moneda_origen === "BRL" ? "BR" : "CO");
  return `
  <div class="recibo">
    <div class="fila entre" style="margin-bottom:6px"><b>Aporte enviado</b><span class="chico mono" style="color:var(--t-muted)">${esc(a.referencia)}</span></div>
    <div class="linea"><span>Pagaste</span><b>${a.riel === "BELOTAG" ? fmtUSDT(a.monto_neto_usd) : fmtLocal(a.monto_local_pagado, a.moneda_origen)}</b></div>
    <div class="linea"><span>Con</span><b>${RIELES[a.riel].nombre}, ${esc(a.identificador_origen)}</b></div>
    <div class="linea"><span>Comisión</span><b>${a.riel === "BELOTAG" ? "$0.00" : `${fmtUSD(a.spread_usd)} (0,8 %)`}</b></div>
    <div class="linea"><span>Llegó a la vaca</span><b>${fmtUSDT(a.monto_neto_usd)}</b></div>
    <div class="linea"><span>La vaca lleva</span><b>${fmtUSD(s.total_recaudado_usd)} de ${fmtUSD(s.meta_usd)}</b></div>
    ${r.pagador ? `<div class="linea"><span>Tu saldo ahora</span><b>${a.riel === "BELOTAG" ? fmtUSDT(r.pagador.saldo_usd) : fmtLocal(r.pagador.saldo_local, r.pagador.moneda_local)}</b></div>` : ""}
  </div>
  ${s.estado !== "FONDEANDO" ? `<div style="margin-top:12px">${htmlCerrada()}</div>` : ""}
  ${conv ? `
  <div class="cta-belotag" style="margin-top:12px">
    <b>Crea tu $belotag gratis</b>
    <p>Con Belo te habrías ahorrado ${fmtUSD(r.ahorro_con_belotag_usd)} en este aporte: entre $belotags no hay comisión.</p>
    <div class="fila"><input class="entrada" id="input-belotag" value="${esc(sugerirBelotag(A.perfil?.nombre || a.nombre_pagador, pais))}">
    ${A.perfil ? "" : `<input class="entrada" id="input-tel" placeholder="Tu celular" style="max-width:130px">`}
    <button type="button" class="btn chico" id="btn-belotag">Crear</button></div>
  </div>` : ""}
  ${A.belotagCreado ? `<div class="aviso ok" style="margin-top:12px">Ya tienes cuenta Belo: <b>${esc(A.belotagCreado)}</b>. Tu saldo empieza en $0 y tus próximos aportes no pagan comisión de cambio.</div>` : ""}
  ${A.error ? `<p class="error" style="margin-top:10px">${esc(A.error)}</p>` : ""}
  <div class="fila" style="margin-top:12px">
    ${s.estado === "FONDEANDO" ? `<button class="btn bloque suave" id="btn-volver">Volver a la vaca</button>` : ""}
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
    const firma = (x) => JSON.stringify([x?.total_recaudado_usd, x?.estado, (x?.aportes || []).length]);
    const cambio = firma(s) !== firma(A.sobre);
    A.sobre = s;
    if (ACTOR) A.perfil = await perfilDemo(ACTOR);
    if (cambio && !document.activeElement?.matches("input")) { pintar(); if (!A.recibo) cotizar(); }
  } catch {}
});

cargar();
