// /s/{token}: cobro seguro de un sobre. Paso 1: código SMS al celular fijado por quien envía (más la palabra de la familia
// si algo se ve raro). Paso 2: confirmar identidad. Recién ahí se ven los montos. Luego, retiros parciales sin vencimiento.

const TOKEN = location.pathname.split("/").filter(Boolean).pop();
const R = {
  sobre: null, yo: null, tok: Sesion.get(`s_${TOKEN}`),
  paso: "inicio", // inicio | codigo | identidad | boveda
  mascara: null, codigo: "", palabra: "", requierePalabra: false,
  ident: null, captcha: false, sesionHasta: 0,
  salida: null, monto: null, cot: null, cotHasta: 0, confirmando: false, recibo: null,
  ayuda: null, ayudaLibre: "", error: "", ocupado: false,
};
const raiz = document.getElementById("raiz");

if (EMBEBIDO) document.body.classList.add("embebido");

const monedaReceptor = () => ({ BRL: "BRL", ARS: "ARS" }[R.yo?.moneda_local] || "COP");
const nombreHost = () => R.sobre.creador.nombre.split(" ")[0];

async function cargar() {
  try {
    R.sobre = await api(`/sobres/${TOKEN}`, { token: R.tok });
    if (R.tok && R.sobre.es_receptor) {
      if (!R.yo) R.yo = (await api("/me", { token: R.tok })).usuario;
      R.paso = "boveda";
      fijarSesion();
    } else if (R.tok && R.sobre.protegido && R.sobre.necesita_identidad) {
      R.paso = "identidad";
      fijarSesion();
      await cargarIdentidad();
    } else if (R.tok) {
      Sesion.cerrar(`s_${TOKEN}`);
      R.tok = null;
      R.paso = "inicio";
    }
    pintar();
  } catch (e) {
    raiz.innerHTML = `<div class="seccion"><div class="aviso peligro">${esc(e.message)}</div></div>`;
  }
  avisarSimulador("listo");
}

function fijarSesion() {
  const seg = R.sobre.sesion_segundos;
  if (seg) R.sesionHasta = Date.now() + seg * 1000;
}

async function cargarIdentidad() {
  try { R.ident = await api(`/sobres/${TOKEN}/identidad`, { token: R.tok }); } catch (e) { R.error = e.message; }
}

// ═════════════════════ pantalla ═════════════════════

function cabecera() {
  const s = R.sobre;
  const host = esc(s.creador.nombre);
  if (s.protegido) {
    return `<div class="tarjeta">
      <div class="chico" style="color:var(--t-muted)">${host} te quiere enviar dinero</div>
      <div class="titulo-pag">Un sobre Belo para ti</div>
      <div class="chico" style="margin-top:4px;color:var(--t-muted)">Por tu seguridad, el monto y los detalles se muestran después de confirmar quién eres.</div>
      ${s.codigo_seguridad
        ? `<div class="aviso info chico" style="margin-top:12px"><div class="fila entre"><span>Código de seguridad</span><span class="codigo-seguridad">${esc(s.codigo_seguridad)}</span></div><div style="margin-top:6px">Debe ser igual al que te dijo ${esc(nombreHost())}. Si no coincide, no sigas.</div></div>`
        : `<div class="aviso alerta chico" style="margin-top:12px">Algo se ve raro, por eso no mostramos el código de seguridad. Pídele a ${esc(nombreHost())} la palabra de la familia.</div>`}
    </div>`;
  }
  const mon = R.yo ? monedaReceptor() : "COP";
  const semanal = s.num_semanas > 1;
  return `<div class="tarjeta">
    <div class="chico" style="color:var(--t-muted)">${host} te envió</div>
    <div class="titulo-pag">${esc(s.titulo || "Un sobre Belo")}</div>
    ${s.mensaje ? `<div class="chico" style="margin-top:2px">“${esc(s.mensaje)}”</div>` : ""}
    <div class="mediano" style="margin-top:10px">${fmtUSDT(s.total_recaudado_usd)}</div>
    <div class="equiv">Aprox. ${fmtLocal(aLocal(s.total_recaudado_usd, mon), mon)} · ${semanal ? `en ${s.num_semanas} cuotas semanales` : "disponible hoy"} · en dólares digitales</div>
    <div class="aviso info chico" style="margin-top:12px"><div class="fila entre"><span>Código de seguridad</span><span class="codigo-seguridad">${esc(s.codigo_seguridad)}</span></div></div>
  </div>`;
}

function pintar() {
  const s = R.sobre;
  let cuerpo = "";
  if (s.estado === "CREADO" || s.estado === "FONDEANDO") {
    cuerpo = `<div class="aviso info">Este sobre todavía se está llenando. Te avisaremos por WhatsApp cuando esté listo.</div>`;
  } else if (s.estado === "DEVUELTO_TOTAL" || s.estado === "FINALIZADO") {
    cuerpo = `<div class="aviso alerta">Este sobre ya no está disponible: ${s.estado === "DEVUELTO_TOTAL" ? "se canceló o nadie lo abrió a tiempo y volvió a quien lo envió" : "ya se usó por completo"}.</div>`;
  } else if (R.paso === "boveda") cuerpo = htmlBoveda();
  else if (R.paso === "identidad") cuerpo = htmlIdentidad();
  else if (R.paso === "codigo") cuerpo = htmlCodigo();
  else cuerpo = htmlInicio();
  raiz.innerHTML = `<div class="seccion">${cabecera()}${cuerpo}</div>`;
  conectar();
}

const barraSesion = () => `<div class="sesion-barra"><span>${ico("lock", "mini")} Sesión segura</span><span>Termina en <b id="sesion-t">${mmss(Math.max(0, Math.round((R.sesionHasta - Date.now()) / 1000)))}</b></span></div>`;

function htmlInicio() {
  const s = R.sobre;
  return `
    <div class="tarjeta pila">
      <b style="font-weight:600;font-size:16px">Para abrirlo no necesitas banco ni app</b>
      <div class="chico" style="color:var(--t-muted)">Te enviamos un código al celular que dejó ${esc(nombreHost())}${s.destinatario_telefono_mask ? `, el que termina en <b>${esc(s.destinatario_telefono_mask)}</b>` : ""}.</div>
      <div class="chips"><span class="chip activo">SMS</span><span class="chip" style="opacity:.5" title="Próximamente">Correo · próximamente</span></div>
      ${R.error ? `<p class="error">${esc(R.error)}</p>` : ""}
      <button class="btn bloque grande-btn" id="btn-otp" ${R.ocupado ? "disabled" : ""}>Enviar código por SMS</button>
    </div>
    <div class="aviso-seguro">${ico("shield")}<span>Belo nunca te pide códigos por llamada ni por mensaje. Solo escríbelo aquí.</span></div>`;
}

function htmlCodigo() {
  return `
    <div class="tarjeta pila">
      <b style="font-weight:600;font-size:16px">Escribe el código</b>
      <div class="chico" style="color:var(--t-muted)">Te llegó por SMS al celular que termina en <b>${esc(R.mascara || "")}</b>.</div>
      <input class="entrada codigo-otp" id="codigo" maxlength="6" inputmode="numeric" autocomplete="one-time-code" placeholder="······" value="${esc(R.codigo)}">
      ${R.requierePalabra ? `<label class="campo">La palabra de tu familia<input id="palabra" maxlength="40" autocomplete="off" placeholder="Por ejemplo, una fruta" value="${esc(R.palabra)}"></label>
        <div class="chico" style="color:var(--t-muted)">Pedimos este dato extra porque algo se ve raro. Solo lo conocen ${esc(nombreHost())} y tú.</div>` : ""}
      ${R.error ? `<p class="error">${esc(R.error)}</p>` : ""}
      <button class="btn bloque grande-btn" id="btn-verificar" ${R.ocupado ? "disabled" : ""}>Continuar</button>
      <button class="link-btn" id="btn-reenviar" type="button">Enviar otro código</button>
    </div>`;
}

const TIPOS_DOC = [["CC", "Cédula de ciudadanía"], ["CE", "Cédula de extranjería"], ["PASAPORTE", "Pasaporte"], ["DNI", "DNI"], ["CPF", "CPF"]];

function htmlIdentidad() {
  const d = R.ident || {};
  const ok = (v) => (v && String(v).trim().length >= 1);
  const campo = (id, rotulo, valor, extra = "") => `<div class="campo-flotante ${R.errorCampo === id ? "invalido" : ""}"><small>${rotulo}</small><input id="${id}" value="${esc(valor || "")}" ${extra}>${ok(valor) ? `<span class="marca-ok">${ico("checkc")}</span>` : ""}</div>`;
  const seg = Math.max(0, Math.round((R.sesionHasta - Date.now()) / 1000));
  return `
    <div class="tarjeta pila">
      <b style="font-weight:600;font-size:17px">Completa los siguientes datos</b>
      <div class="chico" style="color:var(--t-muted)">Debemos confirmar que eres tú antes de mostrarte el monto. Tus datos ya están guardados: solo revísalos.</div>
      ${campo("f-nombres", "Nombres", d.nombres)}
      ${campo("f-apellidos", "Apellidos", d.apellidos)}
      <div class="campo-flotante"><small>Tipo de documento</small><select id="f-tipo">${TIPOS_DOC.map(([v, t]) => `<option value="${v}" ${d.tipo_documento === v ? "selected" : ""}>${t}</option>`).join("")}</select><span class="flecha">${ico("chevDown", "mini")}</span></div>
      ${campo("f-documento", "Número de documento", d.documento, 'inputmode="numeric"')}
      ${campo("f-correo", "Correo electrónico (opcional)", d.correo, 'type="email"')}
      <div class="captcha"><button type="button" id="captcha-check" aria-pressed="${R.captcha}">${R.captcha ? ico("check") : ""}</button><span>No soy un robot</span></div>
      ${R.error ? `<p class="error">${esc(R.error)}</p>` : ""}
      <button class="btn bloque grande-btn btn-timer" id="btn-identidad" ${R.captcha && !R.ocupado ? "" : "disabled"}><span>Confirmar mi identidad</span><small>Tiempo restante <span id="sesion-t">${mmss(seg)}</span></small></button>
    </div>
    <div class="aviso-seguro">${ico("shield")}<span>El documento debe ser el que ${esc(nombreHost())} indicó al enviarte el sobre. Si no coincide, no se abre.</span></div>`;
}

// ═════════════════════ la bóveda ═════════════════════

function htmlBoveda() {
  const s = R.sobre, b = s.boveda, mon = monedaReceptor();
  const liberado = s.tramos.filter((t) => t.estado === "LIBERADO").reduce((a, t) => a + t.monto_usd, 0);
  const filas = s.tramos.map((t) => `<div class="semana-fila ${t.estado}"><span>Cuota ${t.indice_semana}</span><b>${fmtUSD(t.monto_usd)}</b><small>${t.estado === "LIBERADO" ? `Liberada el ${fmtDiaCorto(t.procesado_en || t.habilitado_en)}. Es tuya.` : t.estado === "PROGRAMADO" ? `Se libera el ${fmtDia(t.habilitado_en)}` : "Cancelada por quien la envió"}</small></div>`).join("");
  return `
    ${barraSesion()}
    <div class="bloque-boveda guardado">
      <h4>Disponible para ti ahora</h4>
      <div class="grande">${fmtUSD(b.saldo_boveda_usd)} <span class="chico" style="color:var(--t-muted)">USD₮</span></div>
      <div class="equiv">Aprox. ${fmtLocal(aLocal(b.saldo_boveda_usd, mon), mon)} · lo liberado no vence${b.programado_futuro_usd > 0 ? ` · faltan ${fmtUSD(b.programado_futuro_usd)} por liberarse` : ""}</div>
    </div>
    ${s.tramos.length > 1 || b.programado_futuro_usd > 0 ? `<div class="tarjeta"><h3>Tus cuotas</h3>${filas}
      <div class="chico" style="margin-top:8px;color:var(--t-muted)">${s.cancelable ? `Las cuotas que aún no se liberan podrían cancelarse. Lo ya liberado es tuyo.` : "Este sobre es garantizado: nadie puede quitarte nada."} <a href="#como-cancelar" id="ver-cancelar">¿Cómo funciona?</a></div></div>` : ""}
    ${R.recibo ? htmlReciboRetiro() : htmlRetiro()}
    ${htmlAyuda()}
    <div class="tarjeta"><label class="switch">Recordarme cada semana<input type="checkbox" id="sw-recordar" ${s.recordatorio_receptor_activo ? "checked" : ""}></label></div>
    <div class="proxima-vez">${ico("face")}<div><b>La próxima vez entra con tu rostro</b>Sin códigos ni contraseñas. Próximamente.</div></div>
    <div class="tarjeta" id="como-cancelar"><h3>¿Qué pasa si ${esc(nombreHost())} cancela?</h3>
      <div class="chico" style="color:var(--t-muted);line-height:1.55;margin-top:6px">
        <p style="margin:0 0 8px"><b style="color:var(--t-text)">Lo que ya se liberó es tuyo.</b> Está en tu sobre, no vence y nadie puede quitarlo, aunque todavía no lo hayas sacado.</p>
        <p style="margin:0 0 8px"><b style="color:var(--t-text)">Las cuotas futuras</b> (las que dicen «Se libera el…») solo se pueden cancelar si el sobre es <i>cancelable</i>. Si se cancelan, vuelven a quien las puso.</p>
        <p style="margin:0"><b style="color:var(--t-text)">Si el sobre es garantizado</b>, nadie puede cancelarlo: recibirás todas las cuotas en sus fechas.</p></div></div>`;
}

function htmlRetiro() {
  const s = R.sobre, b = s.boveda;
  const opciones = s.opciones_retiro || [];
  if (b.saldo_boveda_usd <= 0) return `<div class="aviso info">Todavía no hay nada liberado para sacar. Cuando se libere la próxima cuota te avisamos.</div>`;
  const sel = R.salida && opciones.includes(R.salida) ? R.salida : null;
  const filas = opciones.map((k) => {
    const o = SALIDAS[k];
    return `<button type="button" class="opcion-riel ${sel === k ? "activo" : ""}" data-salida="${k}">${marcaRiel(o.marca)}<span><b>${o.nombre}</b><small>${o.sub}</small></span></button>`;
  }).join("");
  const necesitaCuenta = sel === "A_MI_BELOTAG" && !R.yo?.tiene_cuenta_belo;
  const sugerencia = necesitaCuenta
    ? `<div class="sugerencia"><b>Crea tu $belotag, gratis</b><div class="chico">Para dejar tus dólares en tu propia cuenta Belo, ábrela con un toque. No cuesta nada y no tienes que descargar nada.</div>
        <button type="button" class="btn bloque" id="btn-abrir-belo" style="margin-top:10px">Crear mi cuenta Belo</button></div>`
    : sel === "EFECTIVO_CORRESPONSAL" && !R.yo?.tiene_cuenta_belo
    ? `<div class="sugerencia"><b>Abre tu cuenta Belo, gratis</b><div class="chico">Con una cuenta puedes sacar a tu llave Bre-B sin comisión y guardar tus dólares donde quieras. No cuesta nada y toma un toque.</div>
        <button type="button" class="btn bloque" id="btn-abrir-belo" style="margin-top:10px">Abrir mi cuenta Belo</button></div>` : "";
  const cuenta = sel && !necesitaCuenta ? htmlRetiroDetalle(sel) : "";
  return `<div class="tarjeta">
    <h3>Sacar plata</h3>
    <div class="chico" style="color:var(--t-muted);margin-bottom:8px">Elige a dónde quieres sacarla.</div>
    <div class="opciones-riel">${filas}</div>
    ${sugerencia}${cuenta}
  </div>`;
}

function htmlRetiroDetalle(sel) {
  const b = R.sobre.boveda;
  const monto = R.monto ?? b.saldo_boveda_usd;
  const c = R.cot;
  const cuenta = c ? `<div class="sesion-barra" style="margin:8px 0 0"><span>Precio fijo por</span><b id="cuenta-atras">${mmss(Math.max(0, Math.round((R.cotHasta - Date.now()) / 1000)))}</b></div>` : "";
  const resumen = c ? `<div class="resumen" style="margin-top:10px">
      <div class="linea neg"><span>Sale de tu sobre</span><b>−${fmtUSD(c.monto_usd_descontado)}</b></div>
      ${c.comision_usd > 0 ? `<div class="linea aviso-fila"><span>Comisión del corresponsal (1 %)</span><b>−${fmtUSD(c.comision_usd)}</b></div>` : `<div class="linea"><span>Comisión</span><b>$0.00</b></div>`}
      <div class="linea pos"><span>${sel === "EFECTIVO_CORRESPONSAL" ? "Recibes en efectivo" : "Recibes"}</span><b>${c.moneda_destino === "USD" ? fmtUSD(c.monto_local_entregado) : fmtLocal(c.monto_local_entregado, c.moneda_destino)}</b></div></div>${cuenta}` : "";
  const confirmar = R.confirmando && c
    ? `<div class="aviso alerta" style="margin-top:10px">Vas a sacar ${fmtUSD(c.monto_usd_descontado)}. ${sel === "EFECTIVO_CORRESPONSAL" ? "Te damos un PIN para cobrarlo en un corresponsal." : "Se envía ahora."} ¿Confirmas?</div>
       <div class="fila" style="margin-top:10px"><button class="btn bloque suave" type="button" id="btn-cancelar-sacar">Volver</button><button class="btn bloque" type="button" id="btn-confirmar-sacar" ${R.ocupado ? "disabled" : ""}>Sí, sacar</button></div>`
    : `<button class="btn bloque grande-btn" type="button" id="btn-sacar" style="margin-top:12px" ${c && !R.ocupado ? "" : "disabled"}>Sacar ${c ? fmtUSD(c.monto_usd_descontado) : ""}</button>`;
  return `<label class="campo" style="margin-top:12px">Cuánto sacas (USD₮, máximo ${fmtUSD(b.saldo_boveda_usd)})<input id="monto-retiro" type="number" min="0.01" max="${b.saldo_boveda_usd}" step="0.01" value="${monto}"></label>
    <div id="detalle-retiro">${resumen}</div>${R.error ? `<p class="error" style="margin-top:8px">${esc(R.error)}</p>` : ""}${confirmar}`;
}

function htmlReciboRetiro() {
  const r = R.recibo.retiro;
  const efectivo = r.riel_salida === "EFECTIVO_CORRESPONSAL";
  return `<div class="recibo">
    <div class="fila entre" style="margin-bottom:6px"><b>${efectivo ? "Listo para cobrar" : "Retiro enviado"}</b><span class="chico" style="color:var(--t-muted)">${SALIDAS[r.riel_salida].nombre}</span></div>
    ${efectivo ? `<div style="text-align:center;margin:8px 0"><div class="chico" style="color:var(--t-muted)">Tu PIN de cobro</div><span class="codigo-seguridad" style="font-size:22px;letter-spacing:.2em">${esc(r.pin_efectivo)}</span><div class="chico" style="margin-top:6px;color:var(--t-muted)">Muéstralo en un corresponsal con tu documento.</div></div>` : ""}
    <div class="linea"><span>Sacaste</span><b>${fmtUSD(r.monto_usd_descontado)}</b></div>
    <div class="linea"><span>Comisión</span><b>${fmtUSD(r.comision_usd)}</b></div>
    <div class="linea"><span>${efectivo ? "Recibes en efectivo" : "Recibiste"}</span><b>${r.moneda_destino === "USD" ? fmtUSD(r.monto_local_entregado) : fmtLocal(r.monto_local_entregado, r.moneda_destino)}</b></div>
    <button class="btn bloque suave" type="button" id="btn-otro-retiro" style="margin-top:10px">Hacer otro retiro</button>
  </div>`;
}

const PREGUNTAS = ["¿Qué son los dólares digitales?", "¿Cuánto me llega en pesos?", "¿Cómo saco la plata?", "¿Es seguro?", "¿Me cobran algo?"];

function htmlAyuda() {
  return `<div class="tarjeta"><h3>Pregúntale a Belo</h3>
    <div class="pregunta-chips">${PREGUNTAS.map((q) => `<button type="button" class="chip" data-pregunta="${esc(q)}">${esc(q)}</button>`).join("")}</div>
    <form class="fila" id="form-ayuda"><input class="entrada" id="ayuda-libre" placeholder="Escribe tu pregunta" maxlength="300" value="${esc(R.ayudaLibre)}"><button class="btn chico" type="submit">Preguntar</button></form>
    ${R.ayuda ? `<div class="respuesta-belo">${esc(R.ayuda.respuesta)}<div style="margin-top:8px"><button type="button" class="btn chico suave" id="btn-escuchar">${ico("speaker", "mini")} Escuchar</button></div></div>` : ""}</div>`;
}

// ═════════════════════ acciones ═════════════════════

async function accion(fn) {
  R.ocupado = true; R.error = "";
  try { await fn(); } catch (e) { R.error = e.message; if (e.datos?.requiere_palabra) R.requierePalabra = true; }
  R.ocupado = false;
  pintar();
}

async function pedirCodigo() {
  await accion(async () => {
    const r = await api(`/sobres/${TOKEN}/otp`, { method: "POST" });
    R.mascara = r.telefono_mask; R.requierePalabra = R.requierePalabra || r.requiere_palabra; R.paso = "codigo"; R.error = "";
    avisarSimulador("otp", { mascara: r.telefono_mask, ajeno: !!ACTOR && !!r.slug_destino_demo && r.slug_destino_demo !== ACTOR });
  });
}

async function verificarCodigo() {
  R.codigo = document.getElementById("codigo").value.trim();
  const p = document.getElementById("palabra");
  if (p) R.palabra = p.value.trim();
  await accion(async () => {
    const r = await api(`/sobres/${TOKEN}/verificar`, { method: "POST", body: { codigo: R.codigo, palabra: R.palabra || null } });
    R.tok = r.token; Sesion.guardar(r.token, `s_${TOKEN}`);
    R.sobre = r.sobre;
    R.codigo = ""; R.palabra = "";
    if (r.sobre.es_receptor) { R.yo = (await api("/me", { token: R.tok })).usuario; R.paso = "boveda"; }
    else { R.paso = "identidad"; await cargarIdentidad(); }
    fijarSesion();
  });
}

async function confirmarIdentidad() {
  const v = (id) => document.getElementById(id).value.trim();
  const body = { nombres: v("f-nombres"), apellidos: v("f-apellidos"), tipo_documento: document.getElementById("f-tipo").value, documento: v("f-documento"), correo: v("f-correo") || null };
  if (!body.nombres || !body.apellidos || !body.documento) { R.error = "Completa nombres, apellidos y documento"; return pintar(); }
  await accion(async () => {
    const r = await api(`/sobres/${TOKEN}/identidad`, { method: "POST", body, token: R.tok });
    R.sobre = r.sobre; R.yo = r.usuario; R.paso = "boveda"; R.captcha = false; fijarSesion();
    avisarSimulador("identidad");
  });
}

async function cotizarRetiro() {
  const s = R.sobre;
  if (!R.salida) return;
  const monto = Number(R.monto ?? s.boveda.saldo_boveda_usd);
  const zona = document.getElementById("detalle-retiro");
  if (!monto || monto <= 0 || monto > s.boveda.saldo_boveda_usd + 0.0001) { R.cot = null; if (zona) zona.innerHTML = `<div class="aviso info chico" style="margin-top:10px">Escribe un monto hasta ${fmtUSD(s.boveda.saldo_boveda_usd)}.</div>`; actualizarBotonSacar(); return; }
  try {
    R.cot = await api(`/cotizar/retiro?riel_salida=${R.salida}&monto_usd=${monto}`);
    R.cotHasta = Date.now() + (R.cot.valida_seg || 900) * 1000;
    R.error = "";
    pintarDetalleRetiro();
  } catch (e) { R.cot = null; if (zona) zona.innerHTML = `<div class="aviso peligro chico" style="margin-top:10px">${esc(e.message)}</div>`; }
  actualizarBotonSacar();
}

function pintarDetalleRetiro() {
  const zona = document.getElementById("detalle-retiro");
  if (!zona) return;
  const tmp = document.createElement("div");
  tmp.innerHTML = htmlRetiroDetalle(R.salida);
  zona.innerHTML = tmp.querySelector("#detalle-retiro").innerHTML;
}

function actualizarBotonSacar() {
  const b = document.getElementById("btn-sacar");
  if (b) { b.disabled = !R.cot || R.ocupado; b.textContent = `Sacar ${R.cot ? fmtUSD(R.cot.monto_usd_descontado) : ""}`; }
}

async function sacar() {
  if (Date.now() >= R.cotHasta) { await cotizarRetiro(); R.confirmando = false; return pintar(); }
  const detalle = R.salida === "LLAVE_BRE_B" ? (R.yo.identificador_riel || R.yo.telefono) : R.salida === "PIX" ? (R.yo.identificador_riel || R.yo.telefono) : null;
  await accion(async () => {
    const r = await api(`/sobres/${TOKEN}/retirar`, { method: "POST", token: R.tok, body: { monto_usd: R.cot.monto_usd_descontado, riel_salida: R.salida, destino_detalle: detalle, cotizacion: R.cot.cotizacion } });
    R.recibo = r; R.sobre = r.sobre; R.yo = r.usuario; R.confirmando = false; R.cot = null; R.monto = null;
    const ruta = `${SALIDAS[r.retiro.riel_salida].nombre}`;
    avisarSimulador("retiro", { monto: r.retiro.monto_usd_descontado, ruta });
  });
}

async function abrirCuenta() {
  const seguirConBelotag = R.salida === "A_MI_BELOTAG"; // eligió $belotag sin cuenta: al abrirla sigue directo al retiro
  await accion(async () => {
    const r = await api(`/sobres/${TOKEN}/abrir-cuenta-belo`, { method: "POST", token: R.tok });
    R.sobre = r.sobre; R.yo = r.usuario; R.salida = seguirConBelotag ? "A_MI_BELOTAG" : null; R.cot = null; R.confirmando = false;
    toast(`Listo, tu cuenta Belo es ${r.belotag}`, "ok");
    avisarSimulador("cuenta-belo", { belotag: r.belotag });
  });
  if (seguirConBelotag && R.yo?.tiene_cuenta_belo) cotizarRetiro();
}

async function preguntar(texto) {
  if (!texto.trim()) return;
  try { R.ayuda = await api("/asistente/preguntar", { method: "POST", token: R.tok, body: { token: TOKEN, pregunta: texto } }); } catch (e) { R.ayuda = { respuesta: e.message }; }
  R.ayudaLibre = "";
  pintar();
}

function conectar() {
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  on("btn-otp", pedirCodigo);
  on("btn-reenviar", () => { R.codigo = ""; pedirCodigo(); });
  on("btn-verificar", verificarCodigo);
  on("btn-identidad", confirmarIdentidad);
  on("captcha-check", () => { R.captcha = !R.captcha; pintar(); });
  on("btn-abrir-belo", abrirCuenta);
  const vc = document.getElementById("ver-cancelar"); if (vc) vc.onclick = (ev) => { ev.preventDefault(); document.getElementById("como-cancelar").scrollIntoView({ behavior: "smooth" }); };
  on("btn-sacar", () => { R.confirmando = true; pintar(); });
  on("btn-cancelar-sacar", () => { R.confirmando = false; pintar(); });
  on("btn-confirmar-sacar", sacar);
  on("btn-otro-retiro", () => { R.recibo = null; R.salida = null; pintar(); });
  on("btn-escuchar", () => hablar(R.ayuda?.respuesta || ""));
  raiz.querySelectorAll("[data-salida]").forEach((b) => (b.onclick = () => {
    R.salida = b.dataset.salida; R.cot = null; R.confirmando = false; R.error = ""; pintar();
    if (!(R.salida === "A_MI_BELOTAG" && !R.yo?.tiene_cuenta_belo)) cotizarRetiro(); // sin cuenta: primero se abre
  }));
  raiz.querySelectorAll("[data-pregunta]").forEach((b) => (b.onclick = () => preguntar(b.dataset.pregunta)));
  const fa = document.getElementById("form-ayuda");
  if (fa) fa.onsubmit = (ev) => { ev.preventDefault(); preguntar(document.getElementById("ayuda-libre").value); };
  const m = document.getElementById("monto-retiro");
  if (m) m.oninput = () => { R.monto = m.value; R.confirmando = false; clearTimeout(R.tm); R.tm = setTimeout(cotizarRetiro, 250); };
  const c = document.getElementById("codigo");
  if (c) { c.oninput = () => (R.codigo = c.value); c.onkeydown = (ev) => { if (ev.key === "Enter") verificarCodigo(); }; }
  const sw = document.getElementById("sw-recordar");
  if (sw) sw.onchange = async () => { try { const r = await api(`/sobres/${TOKEN}/recordatorios`, { method: "POST", token: R.tok, body: { actor: "RECEPTOR", activo: sw.checked } }); R.sobre = r.sobre; } catch (e) { toast(e.message, "error"); } };
}

// Cuentas regresivas: sesión de 15 minutos y precio fijo de cada retiro.
setInterval(() => {
  const t = document.getElementById("sesion-t");
  if (t && R.tok) {
    const resta = Math.round((R.sesionHasta - Date.now()) / 1000);
    if (resta <= 0) {
      Sesion.cerrar(`s_${TOKEN}`); R.tok = null; R.yo = null; R.paso = "inicio"; R.recibo = null;
      R.error = "Tu sesión terminó por seguridad. Pide un código nuevo para seguir.";
      cargar();
      return;
    }
    t.textContent = mmss(resta);
  }
  const ca = document.getElementById("cuenta-atras");
  if (ca && R.cot) {
    const resta = Math.round((R.cotHasta - Date.now()) / 1000);
    if (resta <= 0) { R.confirmando = false; cotizarRetiro().then(pintar); } else ca.textContent = mmss(resta);
  }
}, 1000);

alMensajeSimulador(async (msg) => {
  if (msg.tipo === "autocompletar-otp") {
    if (msg.token && msg.token !== TOKEN) return;
    R.codigo = msg.codigo;
    if (R.paso !== "codigo") { R.paso = "codigo"; R.mascara = R.mascara || R.sobre?.destinatario_telefono_mask; }
    pintar();
    const c = document.getElementById("codigo");
    if (c) c.value = msg.codigo;
  } else if (msg.tipo === "refrescar") {
    if (document.activeElement?.matches("input, select")) return;
    try {
      const s = await api(`/sobres/${TOKEN}`, { token: R.tok });
      const firma = (x) => JSON.stringify([x?.estado, x?.boveda, (x?.tramos || []).map((t) => t.estado), x?.protegido]);
      const cambio = firma(s) !== firma(R.sobre);
      R.sobre = s;
      if (cambio && !R.confirmando) pintar();
    } catch {}
  }
});

cargar();
