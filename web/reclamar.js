// /s/{token}: bóveda persistente en USD₮ ("el link es la billetera").
// OTP solo al celular que fijó el Host, cuotas semanales, ahorro en dólares, retiros parciales y recordatorios.

const TOKEN = location.pathname.split("/").filter(Boolean).pop();
const R = {
  sobre: null,
  yo: null, // usuario receptor (tras validar el código)
  tok: Sesion.get(`s_${TOKEN}`),
  paso: "inicio", // inicio | codigo | boveda
  otp: null,
  codigo: "",
  documento: "",
  sacar: false,
  rielSalida: null,
  montoSalida: null,
  cotSalida: null,
  recibo: null,
  error: "",
  ocupado: false,
};
const raiz = document.getElementById("raiz");

document.body.classList.remove("tema-web");
document.body.classList.add(`tema-${ACTOR || "web"}`);
if (EMBEBIDO) document.body.classList.add("embebido");

async function cargar() {
  try {
    R.sobre = await api(`/sobres/${TOKEN}`, { token: R.tok });
    if (R.tok && R.sobre.es_receptor) {
      if (!R.yo) R.yo = (await api("/me", { token: R.tok })).usuario;
      R.paso = "boveda";
    } else if (R.tok && !R.sobre.es_receptor) {
      Sesion.cerrar(`s_${TOKEN}`);
      R.tok = null;
    }
    pintar();
  } catch (e) {
    raiz.innerHTML = `<div class="seccion"><div class="aviso peligro">${esc(e.message)}</div></div>`;
  }
}

const monedaReceptor = () => (R.yo?.moneda_local === "BRL" ? "BRL" : "COP");

function pintar() {
  const s = R.sobre;
  const nombreHost = s.creador.nombre.split(" ")[0];
  const semanal = s.num_semanas > 1;
  const mon = R.yo ? monedaReceptor() : "COP";
  const cab = `
    <div class="tarjeta">
      <div class="chico" style="color:var(--t-muted)">${esc(s.creador.nombre)} te envió</div>
      <div class="titulo-pag">${esc(s.titulo || "Un sobre Belo")}</div>
      ${s.mensaje ? `<div class="chico" style="margin-top:2px">“${esc(s.mensaje)}”</div>` : ""}
      <div class="mediano" style="margin-top:10px">${fmtUSDT(s.total_recaudado_usd)}</div>
      <div class="equiv">Aprox. ${fmtLocal(aLocal(s.total_recaudado_usd, mon), mon)} · ${semanal ? `en ${s.num_semanas} cuotas semanales` : "disponible hoy"} · se guarda en dólares digitales</div>
      <div class="aviso info chico" style="margin-top:12px">
        <div class="fila entre"><span>Código de seguridad</span><span class="codigo-seguridad">${esc(s.codigo_seguridad)}</span></div>
        <div style="margin-top:6px">Debe ser igual al que te mostró ${esc(nombreHost)}. Si no coincide, no sigas.</div>
      </div>
    </div>`;
  let cuerpo = "";
  if (s.estado === "CREADO" || s.estado === "FONDEANDO") {
    cuerpo = `<div class="aviso info">Este sobre todavía se está llenando entre la familia (${fmtUSD(s.total_recaudado_usd)} de ${fmtUSD(s.meta_usd)}). Te avisaremos por WhatsApp cuando esté listo.</div>`;
  } else if (R.paso === "boveda") cuerpo = htmlBoveda();
  else if (R.paso === "codigo") cuerpo = htmlCodigo();
  else cuerpo = htmlInicio();
  raiz.innerHTML = `<div class="seccion">${cab}${cuerpo}</div>`;
  conectar();
}

function htmlInicio() {
  const s = R.sobre;
  if (s.estado === "DEVUELTO_TOTAL") return `<div class="aviso alerta">Este sobre venció sin reclamarse y volvió a quien lo envió.</div>`;
  return `
    <div class="tarjeta pila">
      <b style="font-weight:600;font-size:16px">Para abrirlo no necesitas banco ni app</b>
      <div class="chico" style="color:var(--t-muted)">Te mandamos un código por SMS al celular que indicó ${esc(s.creador.nombre.split(" ")[0])}, el que termina en <b>${esc(s.destinatario_telefono_mask)}</b>.</div>
      ${R.error ? `<p class="error">${esc(R.error)}</p>` : ""}
      <button class="btn bloque grande-btn" id="btn-otp" ${R.ocupado ? "disabled" : ""}>Enviar código SMS</button>
      <div class="chico" style="color:var(--t-muted)">Si alguien te reenvió este link, el código no te llega a ti: solo al dueño del sobre.</div>
    </div>`;
}

function htmlCodigo() {
  const s = R.sobre;
  const ajeno = R.otp && ACTOR && R.otp.slug_destino_demo && R.otp.slug_destino_demo !== ACTOR;
  return `
    <form class="tarjeta pila" id="form-codigo" autocomplete="off">
      <div>Enviamos un código al teléfono que termina en <b>${esc(s.destinatario_telefono_mask)}</b>.</div>
      ${ajeno ? `<div class="aviso peligro"><b>Este no es el celular del destinatario.</b> El código llegó al teléfono que termina en ${esc(s.destinatario_telefono_mask)}, no aquí. Un link reenviado no sirve sin ese código.</div>` : ""}
      <label class="campo">Código de 6 dígitos<input class="codigo-otp" id="codigo" maxlength="6" inputmode="numeric" autocomplete="one-time-code" value="${esc(R.codigo)}" placeholder="······"></label>
      ${s.requiere_documento ? `<label class="campo">Tu documento<input id="documento" value="${esc(R.documento)}" placeholder="Número de cédula"></label>` : ""}
      ${R.error ? `<p class="error">${esc(R.error)}</p>` : ""}
      <button class="btn bloque grande-btn ${R.codigo.length === 6 ? "pulso" : ""}" id="btn-verificar" ${R.ocupado ? "disabled" : ""}>Abrir mi sobre</button>
      <button type="button" class="link-btn" id="btn-reenviar">Enviar otro código</button>
    </form>`;
}

function htmlBoveda() {
  const s = R.sobre;
  const b = s.boveda;
  const mon = monedaReceptor();
  const disp = s.tramos.filter((t) => t.estado === "DISPONIBLE");
  const venceDisp = disp.length ? disp.reduce((a, t) => (t.vence_en < a ? t.vence_en : a), disp[0].vence_en) : null;
  const nombreHost = s.creador.nombre.split(" ")[0];
  const estadoFinal = s.estado === "FINALIZADO"
    ? `<div class="aviso ok" style="margin-bottom:12px">Usaste todo tu sobre. Gracias por confiar en Belo.</div>`
    : s.estado === "DEVUELTO_TOTAL" ? `<div class="aviso alerta" style="margin-bottom:12px">Las cuotas vencieron sin guardarse y volvieron a ${esc(nombreHost)}.</div>` : "";
  const semanas = s.tramos.map((t) => {
    const detalle = {
      ACEPTADO: `Guardada el ${fmtDiaCorto(t.procesado_en || t.habilitado_en)}`,
      DISPONIBLE: `<span class="est">Lista para guardar</span> hasta el ${fmtDiaCorto(t.vence_en)}`,
      PROGRAMADO: `Se libera el ${fmtDiaCorto(t.habilitado_en)}`,
      DEVUELTO: `Venció el ${fmtDiaCorto(t.vence_en)} y volvió a ${esc(nombreHost)}`,
    }[t.estado];
    return `<div class="semana-fila ${t.estado}"><span>Semana ${t.indice_semana}</span><small>${detalle}</small><b>${fmtUSD(t.monto_usd)}</b></div>`;
  }).join("");
  const listo = b.disponible_hoy_usd > 0 ? `
    <div class="bloque-boveda listo">
      <h4>Lista para guardar esta semana</h4>
      <div class="mediano">${fmtUSDT(b.disponible_hoy_usd)}</div>
      <div class="equiv">Aprox. ${fmtLocal(aLocal(b.disponible_hoy_usd, mon), mon)}. Guárdala antes del ${fmtDia(venceDisp)} o vuelve a ${esc(nombreHost)}.</div>
      <button class="btn bloque grande-btn exito" id="btn-aceptar" style="margin-top:12px" ${R.ocupado ? "disabled" : ""}>Guardar ${fmtUSD(b.disponible_hoy_usd)} en mi sobre</button>
    </div>` : "";
  return `
    ${estadoFinal}
    ${listo}
    <div class="bloque-boveda guardado">
      <h4>Guardado en tu sobre, en dólares digitales (USD₮)</h4>
      <div class="grande">${fmtUSD(b.saldo_boveda_usd)}<span class="chico" style="color:var(--t-muted);font-weight:400;margin-left:6px">USD₮</span></div>
      <div class="equiv">Aprox. ${fmtLocal(aLocal(b.saldo_boveda_usd, mon), mon)}. No vence y no pierde valor frente al peso.</div>
      <button class="btn bloque grande-btn" id="btn-sacar" style="margin-top:12px" ${b.saldo_boveda_usd > 0 ? "" : "disabled"}>Sacar plata</button>
    </div>
    ${R.sacar ? htmlSacar() : ""}
    ${R.recibo ? htmlRecibo() : ""}
    <div class="bloque-boveda linea-t">
      <h4>Tus cuotas</h4>
      ${semanas}
      <label class="switch" style="margin-top:12px">Avisarme por WhatsApp cada semana<input type="checkbox" id="sw-recordatorio" ${s.recordatorio_receptor_activo ? "checked" : ""}></label>
    </div>
    ${(s.retiros || []).length ? `<div class="tarjeta"><b class="chico" style="color:var(--t-muted);font-weight:500">Lo que has sacado</b>${s.retiros.map((r) => `
      <div class="fila entre" style="padding:8px 0;border-top:1px solid var(--t-border)">
        <div><div style="font-size:13.5px">${SALIDAS[r.riel_salida].nombre}</div><div class="chico" style="color:var(--t-muted)">${esc(r.destino_detalle)}</div></div>
        <div style="text-align:right"><div style="font-size:13.5px">${fmtLocal(r.monto_local_entregado, r.moneda_destino)}</div><div class="chico" style="color:var(--t-muted)">salieron ${fmtUSD(r.monto_usd_descontado)}</div></div></div>`).join("")}</div>` : ""}
    ${R.error ? `<p class="error">${esc(R.error)}</p>` : ""}
    <div class="chico" style="text-align:center;margin-top:6px;color:var(--t-muted)">Vuelve a este mismo link cuando quieras: tu plata sigue aquí.</div>`;
}

// Todas las formas de sacar que Belo soporta. Las que no sirven para tu billetera se ven apagadas, con el motivo.
function salidasDisponibles() {
  const moneda = R.yo?.moneda_local || "COP";
  return Object.keys(SALIDAS).map((k) => {
    let motivo = "";
    if (k === "LLAVE_BRE_B" && moneda !== "COP") motivo = "Bre-B paga en pesos colombianos";
    if (k === "PIX" && moneda !== "BRL") motivo = "Pix paga en reales; tu billetera es en pesos";
    return { k, motivo };
  });
}

function htmlSacar() {
  const b = R.sobre.boveda;
  const op = salidasDisponibles();
  const validas = op.filter((o) => !o.motivo).map((o) => o.k);
  if (!R.rielSalida || !validas.includes(R.rielSalida)) R.rielSalida = validas[0];
  if (R.montoSalida === null) R.montoSalida = Math.min(b.saldo_boveda_usd, 10);
  const sub = {
    LLAVE_BRE_B: `A tu llave ${esc(R.yo?.identificador_riel || "Bre-B")}. Sin comisión`,
    PIX: "A tu clave Pix. Sin comisión",
    EFECTIVO_CORRESPONSAL: "Recibes un PIN para cobrar en un corresponsal. Comisión de 1 %",
    A_MI_BELOTAG: R.yo?.tiene_cuenta_belo ? `A tu cuenta ${esc(R.yo.belotag)}. Sin comisión` : "Se crea tu cuenta Belo gratis. Sin comisión",
  };
  return `
    <form class="tarjeta pila" id="form-sacar" autocomplete="off" style="border-color:var(--t-primary)">
      <div class="fila entre"><b style="font-size:16px;font-weight:600">Sacar plata</b><button type="button" class="btn-icono" id="btn-cerrar-sacar" aria-label="Cerrar">${ico("close")}</button></div>
      <label class="campo">Cuántos dólares quieres sacar (tienes ${fmtUSD(b.saldo_boveda_usd)})
        <input id="monto-salida" type="number" min="0.01" step="0.01" max="${b.saldo_boveda_usd}" value="${R.montoSalida}"></label>
      <div class="chips">${[5, 10, 20].filter((v) => v <= b.saldo_boveda_usd).map((v) => `<button type="button" class="chip" data-rapido="${v}">$${v}</button>`).join("")}<button type="button" class="chip" data-rapido="${b.saldo_boveda_usd}">Todo</button></div>
      <div class="etiqueta" style="margin-top:4px">A dónde</div>
      <div class="opciones-riel">${op.map(({ k, motivo }) => `
        <button type="button" class="opcion-riel ${R.rielSalida === k ? "activo" : ""}" data-salida="${k}" ${motivo ? "disabled" : ""}>
          ${marcaRiel(SALIDAS[k].marca)}<span><b>${SALIDAS[k].nombre}</b><small>${motivo || sub[k]}</small></span></button>`).join("")}</div>
      <div id="cot-salida"></div>
      <button class="btn bloque grande-btn" id="btn-confirmar-sacar" ${R.ocupado ? "disabled" : ""}>Confirmar</button>
    </form>`;
}

function htmlRecibo() {
  const r = R.recibo;
  const efectivo = r.riel_salida === "EFECTIVO_CORRESPONSAL";
  return `
    <div class="recibo" style="margin-bottom:12px">
      <div class="fila entre"><b>Listo</b><button type="button" class="link-btn" id="btn-cerrar-recibo">Cerrar</button></div>
      <div class="linea"><span>Salió de tu sobre</span><b>${fmtUSDT(r.monto_usd_descontado)}</b></div>
      ${r.comision_usd > 0 ? `<div class="linea"><span>Comisión del corresponsal</span><b>${fmtUSD(r.comision_usd)}</b></div>` : ""}
      <div class="linea"><span>Recibes</span><b>${fmtLocal(r.monto_local_entregado, r.moneda_destino)}</b></div>
      <div class="linea"><span>Destino</span><b>${esc(r.destino_detalle)}</b></div>
      ${efectivo ? `<div style="text-align:center;margin-top:10px">
        <div class="chico" style="color:var(--t-muted)">Muestra este PIN en cualquier corresponsal</div>
        <div class="codigo-seguridad" style="font-size:22px;margin:8px 0">${esc(r.pin_efectivo)}</div>
        <div style="display:grid;place-items:center">${QR.svg(r.pin_efectivo, { tam: 130 })}</div></div>` : ""}
    </div>`;
}

let tCot = null;
function cotizarSalida() {
  clearTimeout(tCot);
  tCot = setTimeout(async () => {
    const el = document.getElementById("cot-salida");
    if (!el) return;
    const m = Number(R.montoSalida);
    if (!m || m <= 0) { el.innerHTML = `<div class="aviso info chico">Escribe cuánto quieres sacar.</div>`; return; }
    try {
      const c = await api(`/cotizar/retiro?riel_salida=${R.rielSalida}&monto_usd=${m}`);
      R.cotSalida = c;
      const quedan = Math.max(0, R.sobre.boveda.saldo_boveda_usd - m);
      el.innerHTML = `<div class="resumen">
        <div class="linea neg"><span>Salen de tu sobre</span><b>-${fmtUSD(c.monto_usd_descontado)}</b></div>
        <div class="linea"><span>Comisión</span><b>${c.comision_usd > 0 ? fmtUSD(c.comision_usd) : "$0.00"}</b></div>
        <div class="linea pos"><span>Recibes</span><b>${fmtLocal(c.monto_local_entregado, c.moneda_destino)}</b></div>
        <div class="linea"><span>Te quedan guardados en USD₮</span><b>${fmtUSD(quedan)}</b></div></div>`;
    } catch (e) { el.innerHTML = `<div class="aviso peligro chico">${esc(e.message)}</div>`; }
  }, 150);
}

function conectar() {
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  on("btn-otp", pedirOtp);
  on("btn-reenviar", pedirOtp);
  const fc = document.getElementById("form-codigo");
  if (fc) fc.onsubmit = (ev) => { ev.preventDefault(); verificar(); };
  const c = document.getElementById("codigo");
  if (c) { c.oninput = () => (R.codigo = c.value.trim()); if (!R.codigo) c.focus({ preventScroll: true }); }
  const d = document.getElementById("documento");
  if (d) d.oninput = () => (R.documento = d.value);
  on("btn-aceptar", aceptar);
  on("btn-sacar", () => { R.sacar = true; R.recibo = null; R.montoSalida = null; pintar(); cotizarSalida(); });
  on("btn-cerrar-sacar", () => { R.sacar = false; pintar(); });
  on("btn-cerrar-recibo", () => { R.recibo = null; pintar(); });
  document.querySelectorAll("[data-salida]").forEach((b) => (b.onclick = () => { R.rielSalida = b.dataset.salida; pintar(); cotizarSalida(); }));
  document.querySelectorAll("[data-rapido]").forEach((b) => (b.onclick = () => { R.montoSalida = Number(b.dataset.rapido); pintar(); cotizarSalida(); }));
  const ms = document.getElementById("monto-salida");
  if (ms) ms.oninput = () => { R.montoSalida = ms.value; cotizarSalida(); };
  const fs = document.getElementById("form-sacar");
  if (fs) { fs.onsubmit = (ev) => { ev.preventDefault(); sacar(); }; cotizarSalida(); }
  const sw = document.getElementById("sw-recordatorio");
  if (sw) sw.onchange = () => recordatorio(sw.checked);
}

async function pedirOtp() {
  R.ocupado = true; R.error = "";
  try {
    R.otp = await api(`/sobres/${TOKEN}/otp`, { method: "POST" });
    R.paso = "codigo";
    R.codigo = "";
    avisarSimulador("otp", { mascara: R.otp.telefono_mask, ajeno: !!(ACTOR && R.otp.slug_destino_demo && R.otp.slug_destino_demo !== ACTOR) });
  } catch (e) { R.error = e.message; }
  R.ocupado = false;
  pintar();
}

async function verificar() {
  R.ocupado = true; R.error = "";
  try {
    const r = await api(`/sobres/${TOKEN}/verificar`, { method: "POST", body: { codigo: R.codigo, documento: R.documento || null } });
    R.tok = r.token;
    Sesion.guardar(r.token, `s_${TOKEN}`);
    R.yo = r.usuario;
    R.sobre = r.sobre;
    R.paso = "boveda";
    avisarSimulador("verificado", {});
  } catch (e) { R.error = e.message; }
  R.ocupado = false;
  pintar();
}

async function aceptar() {
  R.ocupado = true; R.error = "";
  try {
    const r = await api(`/sobres/${TOKEN}/aceptar-tramo`, { method: "POST", token: R.tok, body: {} });
    R.sobre = r.sobre;
    avisarSimulador("aceptar", { monto: r.aceptado_usd });
  } catch (e) { R.error = e.message; }
  R.ocupado = false;
  pintar();
}

async function sacar() {
  R.ocupado = true; R.error = "";
  try {
    const r = await api(`/sobres/${TOKEN}/retirar`, { method: "POST", token: R.tok, body: { monto_usd: Number(R.montoSalida), riel_salida: R.rielSalida } });
    R.sobre = r.sobre;
    R.yo = r.usuario;
    R.recibo = r.retiro;
    R.sacar = false;
    const x = r.retiro;
    const ruta = x.moneda_destino === "USD" ? `a ${R.yo.belotag}` : `recibe ${fmtLocal(x.monto_local_entregado, x.moneda_destino)}`;
    avisarSimulador("retiro", { riel: x.riel_salida, monto: x.monto_usd_descontado, ruta });
  } catch (e) { R.error = e.message; }
  R.ocupado = false;
  pintar();
}

async function recordatorio(activo) {
  try {
    const r = await api(`/sobres/${TOKEN}/recordatorios`, { method: "POST", token: R.tok, body: { actor: "RECEPTOR", activo } });
    R.sobre = r.sobre;
    toast(activo ? "Te avisaremos por WhatsApp cada semana" : "Avisos pausados");
  } catch (e) { toast(e.message, "error"); }
}

alMensajeSimulador(async (msg) => {
  if (msg.tipo === "autocompletar-otp" && (!msg.token || msg.token === TOKEN)) {
    if (R.paso !== "boveda") {
      R.paso = "codigo";
      R.codigo = msg.codigo;
      R.error = "";
      pintar();
    }
    return;
  }
  if (msg.tipo === "refrescar") {
    const enEdicion = document.activeElement?.matches("input") || R.sacar;
    try {
      const s = await api(`/sobres/${TOKEN}`, { token: R.tok });
      const firma = (x) => JSON.stringify([x.estado, x.boveda, x.tramos.map((t) => [t.estado, Math.round(t.segundos_para_habilitar / 3600), Math.round(t.segundos_para_vencer / 3600)]), x.recordatorio_receptor_activo]);
      const cambio = firma(s) !== firma(R.sobre);
      R.sobre = s;
      if (R.tok && !s.es_receptor) { Sesion.cerrar(`s_${TOKEN}`); R.tok = null; R.paso = "inicio"; }
      if (cambio && !enEdicion) pintar();
    } catch {}
  }
});

cargar().then(() => avisarSimulador("listo"));
