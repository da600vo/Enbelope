// La app Belo del celular de Carlos: inicio, «Enviar sobre», «Reunir fondos», perfil verificado y hojas.

const formularioBase = () => ({
  quien: "SOLO", modo: "SOLICITAR", titulo: "", mensaje: "", monto: 100, meta: 90, inicial: 0,
  dest: "gladys", destOtro: "", entrega: "INMEDIATO", semanas: 4, gracia: 14, cancelable: true,
  invitar: [], reparto: "EQUITATIVO", valores: {}, pago: null, venceDias: 3, recordatorio: true,
});
const F = formularioBase();
function reiniciarFormularios() { Object.assign(F, formularioBase()); S.infoDest = {}; S.pagos = null; }
S.infoDest = {};
S.pagos = null;

const esSobreVista = () => S.vistaIzq === "sobre";

// ═════════════════════ pantalla principal del celular izquierdo ═════════════════════

function pintarIzq() {
  if (!S.izq) return;
  const cont = $("#app-izq");
  let vista;
  if (S.appIzq === "mensajes") vista = htmlMensajes("carlos", false);
  else if (S.vistaIzq === "fondo") vista = { vista: "form-fondo", html: vistaFormFondo() };
  else if (S.vistaIzq === "sobre") vista = { vista: "form-sobre", html: vistaFormSobre() };
  else if (S.vistaIzq === "perfil") vista = { vista: "perfil", html: vistaPerfil() };
  else vista = { vista: "belo-inicio", html: vistaBeloInicio() };
  const foco = document.activeElement?.closest?.(".compositor") ? document.activeElement : null;
  pintarConScroll("izq", cont, vista);
  $("#dock-izq").innerHTML = htmlDock("carlos", S.appIzq);
  $("#overlay-izq").innerHTML = htmlHoja("izq");
  restaurarFoco(foco, "carlos");
  if (S.appIzq === "mensajes") marcarLeidosAbiertos("carlos");
  if (S.appIzq === "belo" && S.vistaIzq === "inicio" && noLeidosApp("carlos", "belo")) marcarBeloLeido();
  if (S.vistaIzq === "sobre") consultarDestino();
}

function marcarBeloLeido() {
  if (S.leyendoBelo) return;
  S.leyendoBelo = true;
  setTimeout(async () => {
    try {
      await api("/demo/leer", { method: "POST", body: { slug: "carlos", sistema: "Belo" } });
      for (const est of [S.E, S.izq, S.der]) for (const m of est?.perfiles?.carlos?.mensajes || []) if (m.canal === "BELO_PUSH") m.leido = true;
      pintarIzq();
    } catch {} finally { S.leyendoBelo = false; }
  }, 900);
}

function vistaBeloInicio() {
  const c = perfil("carlos");
  const sobres = S.izq.sobres.filter((s) => s.creador.slug_demo === "carlos").slice().reverse();
  const actividad = c.mensajes.filter((m) => m.canal === "BELO_PUSH").slice(0, 6);
  const cab = `
    <div class="cab-belo">
      <div class="fila entre"><span class="tenue">Hola, Carlos</span>
        <button class="perfil-btn" data-acc="perfil" data-tour="perfil">${avatar("carlos", 22)}<span>Perfil verificado</span>${ico("chev", "mini")}</button></div>
      <div class="saldo">${fmtUSD(c.saldo_usd)}<small>USD₮</small></div>
      <div class="tenue">${esc(c.belotag)}</div>
      <div class="mini-saldos"><div><small>En sobres y fondos</small><b>${fmtUSD(c.reservado_en_sobres_usd)}</b></div><div><small>Recuperado</small><b>${fmtUSD(c.recuperado_vencidos_usd)}</b></div></div>
    </div>`;
  const cuerpo = `
    <button class="accion-grande" data-acc="nuevo-sobre" data-tour="btn-sobre">
      <span class="acc-ico">${ico("envelope")}</span><span><b>Enviar sobre</b><span class="sub">Manda dólares a alguien, aunque no tenga banco ni app.</span></span></button>
    <button class="accion-fila" data-acc="nuevo-fondo" data-tour="btn-fondo">
      ${ico("users")}<span><b>Reunir fondos</b><small>Pide plata a varios o divide una cuenta.</small></span></button>
    <div class="seccion-t">Tus sobres y fondos</div>
    ${sobres.length ? sobres.map(htmlTarjetaSobre).join("") : `<div class="vacio chico">Todavía no creaste ninguno.</div>`}
    <div class="seccion-t">Actividad</div>
    ${actividad.length ? `<ul class="actividad">${actividad.map((m) => `<li><span>${esc(m.texto)}</span><small>${fmtDiaCorto(m.creado_en)} · ${fmtHora(m.creado_en)}</small></li>`).join("")}</ul>` : `<div class="vacio chico">Aquí llegan los avisos de aportes y devoluciones.</div>`}`;
  return pantallaApp(cab, cuerpo);
}

function tipoDeSobre(s) {
  if (s.modo_fondeo === "INDIVIDUAL") return "Sobre";
  if (s.destino_fondos === "BOVEDA_RECEPTOR") return "Sobre entre varios";
  return s.tipo_reunion === "DIVIDIR" ? "Cuenta dividida" : "Fondo reunido";
}

function htmlTarjetaSobre(s) {
  const b = s.boveda, boveda = s.destino_fondos === "BOVEDA_RECEPTOR";
  const tokenLink = s.estado === "FONDEANDO" ? s.token_aporte : s.token_reclamo || s.token_aporte;
  const ruta = s.estado === "FONDEANDO" ? `/a/${s.token_aporte}` : s.token_reclamo ? `/s/${s.token_reclamo}` : null;
  let cuerpo = "";
  const partes = (s.participantes || []).length
    ? `<div>${s.participantes.map((x) => {
        const quedo = x.cuota_usd != null ? Math.max(0, x.cuota_usd - x.aportado_usd) : 0;
        const est = x.aportado_usd > 0 ? (x.cuota_usd != null && quedo > 0.004 ? `Puso ${fmtUSD(x.aportado_usd)}` : "Ya pagó") : "Pendiente";
        return `<div class="reparto-estado"><span>${esc(x.nombre)}${x.cuota_usd != null ? ` <small>${fmtUSD(x.cuota_usd)}${x.porcentaje != null ? ` · ${pct(x.porcentaje)}` : ""}</small>` : ""}</span><span class="pill ${x.aportado_usd > 0 && quedo <= 0.004 ? "pill-verde" : "pill-gris"}">${est}</span></div>`;
      }).join("")}</div>` : "";
  const aportes = (s.aportes || []).filter((a) => !a.es_host).length ? `<ul class="aportes">${s.aportes.filter((a) => !a.es_host).map(htmlAporteFila).join("")}</ul>` : "";
  if (s.estado === "FONDEANDO") {
    cuerpo = `${progreso(s.total_recaudado_usd, s.meta_usd)}
      <div class="fila entre"><span>${fmtUSD(s.total_recaudado_usd)} <span class="tenue">de ${fmtUSD(s.meta_usd)} · ${pct(s.porcentaje_reunido)}</span></span></div>
      <div class="tenue chico">Vence el ${fmtDia(s.vence_fondeo_en)}${s.reparto === "ABIERTO" ? " · cada quien pone lo que quiera" : ""}</div>${partes}${aportes}`;
  } else if (boveda && s.tramos.length && s.estado === "ACTIVO") {
    const nombre = s.destinatario_nombre || "El destinatario";
    cuerpo = `<ul class="semanas-lista">${s.tramos.map((t) => `<li class="${t.estado}"><span>Cuota ${t.indice_semana}</span><span class="tenue">${t.estado === "PROGRAMADO" ? "Se libera el " + fmtDiaCorto(t.habilitado_en) : TRAMO[t.estado][0]}</span><b>${fmtUSD(t.monto_usd)}</b></li>`).join("")}</ul>
      <div class="tenue chico">${s.abierto ? `${esc(nombre)} ya abrió el sobre. Tiene guardado ${fmtUSD(b.saldo_boveda_usd)} y ya usó ${fmtUSD(b.total_retirado_usd)}.` : `${esc(nombre)} todavía no lo abre. Si no lo abre, vuelve a ti el ${fmtDia(s.vence_reclamo_en)}.`}</div>
      <div class="tenue chico">${s.cancelable ? "Puedes cancelar lo que aún no se libera." : "Sobre garantizado: no se puede cancelar."}</div>${partes}`;
  } else if (s.estado === "LIQUIDADO") {
    cuerpo = `<div class="aviso ok">Completo. ${fmtUSD(b.total_liquidado_host_usd)} entraron a tu saldo.</div>${partes}${aportes}`;
  } else if (s.estado === "DEVUELTO_TOTAL") {
    cuerpo = `<div class="aviso alerta">Cancelado. ${b.devuelto_a_creador_usd > 0 ? `${fmtUSD(b.devuelto_a_creador_usd)} volvieron a tu saldo.` : ""} ${s.modo_fondeo === "VACA" ? "A cada persona le devolvimos lo que puso." : ""}</div>${aportes}`;
  } else if (s.estado === "FINALIZADO") {
    cuerpo = `<div class="aviso info">Terminado. ${fmtUSD(b.total_retirado_usd)} se usaron${b.devuelto_a_creador_usd > 0 ? ` y ${fmtUSD(b.devuelto_a_creador_usd)} volvieron a ti` : ""}.</div>`;
  }
  const acciones = [];
  if (ruta) acciones.push(`<button class="btn-icono suave" data-acc="qr" data-ruta="${ruta}" title="Código QR" aria-label="Código QR">${ico("qr")}</button>`);
  if (ruta) acciones.push(`<button class="btn-icono suave" data-acc="reenviar-abrir" data-token="${tokenLink}" data-tipo="${s.estado === "FONDEANDO" ? "aporte" : "reclamo"}" title="Reenviar" aria-label="Reenviar">${ico("share")}</button>`);
  if (s.estado === "ACTIVO" && boveda && !s.abierto) acciones.push(`<button class="btn-icono suave" data-acc="recordar" data-token="${s.token_reclamo}" title="Recordar" aria-label="Recordar">${ico("bell")}</button>`);
  if (s.estado === "FONDEANDO" && s.total_recaudado_usd > 0) acciones.push(`<button class="btn chico suave" data-acc="cerrar" data-token="${s.token_aporte}">Cerrar con lo reunido</button>`);
  if (s.puede_cancelar) acciones.push(`<button class="btn chico suave" data-acc="cancelar-abrir" data-id="${s.id}" data-tour="cancelar">Cancelar</button>`);
  return `<div class="tarjeta-sobre" data-sobre="${s.id}">
    <div class="fila entre"><b>${esc(s.titulo || tipoDeSobre(s))}</b>${badgeEstado(s.estado)}</div>
    <div class="tenue chico">${tipoDeSobre(s)}${s.destinatario_nombre ? ` · para ${esc(s.destinatario_nombre)}` : ""}${s.origen_gasto ? ` · ${esc(s.origen_gasto)}` : ""}</div>
    ${cuerpo}
    ${acciones.length ? `<div class="fila acciones-fila">${acciones.join("")}</div>` : ""}
  </div>`;
}

function htmlAporteFila(a) {
  const quien = a.nombre_pagador || "Alguien";
  const via = a.riel === "BELOTAG" ? "Con $belotag, sin comisión" : `${fmtLocal(a.monto_local_pagado, a.moneda_origen)} por ${(RIELES[a.riel] || { nombre: a.riel }).nombre}${a.spread_usd > 0 ? ` · costo de cambio ${fmtUSD(a.spread_usd)}` : ""}`;
  const dev = a.reembolsado_usd > 0 ? `<small>Devuelto ${fmtUSD(a.reembolsado_usd)}</small>` : "";
  return `<li><div><span>${esc(quien)}</span><small>${esc(via)}</small></div><b>${fmtUSD(a.monto_neto_usd)}${dev}</b></li>`;
}

// ═════════════════════ formularios ═════════════════════

const grupo = (rotulo, html, ayuda = "") => `<div class="grupo"><div class="etiqueta">${rotulo}</div>${html}${ayuda ? `<p class="ayuda">${ayuda}</p>` : ""}</div>`;
const chips = (campo, opciones, num = true) => `<div class="chips">${opciones.map(([v, t]) => `<button type="button" class="chip ${String(F[campo]) === String(v) ? "activo" : ""}" data-set="${campo}" data-valor="${v}" ${num ? "data-num=1" : ""}>${t}</button>`).join("")}</div>`;
const segmentos = (campo, opciones, extra = "") => `<div class="segmentos ${extra}">${opciones.map(([v, t, tour]) => `<button type="button" class="${F[campo] === v ? "activo" : ""}" data-set="${campo}" data-valor="${v}" ${tour ? `data-tour="${tour}"` : ""}>${t}</button>`).join("")}</div>`;

function cabForm(titulo, sub) {
  return `<div class="cab-form"><div><b>${titulo}</b><span class="tenue">${sub}</span></div><button class="btn-icono" data-acc="cerrar-form" aria-label="Cerrar">${ico("close")}</button></div>`;
}

function contactoInfo(slug) {
  const p = S.E.perfiles[slug];
  return { slug, nombre: slug === "intruso" ? fmtTel(p.telefono) : slug === "gladys" ? "Mamá" : PERSONAS[slug].nombre, sub: slug === "intruso" ? "Número nuevo, no guardado" : fmtTel(p.telefono) };
}

function selectorDestino() {
  const c = F.dest === "otro" ? { nombre: F.destOtro ? fmtTel(F.destOtro) : "Otro número", sub: "Número nuevo" } : contactoInfo(F.dest);
  return `<button type="button" class="selector" data-acc="elegir" data-campo="dest" data-tour="destino"><span class="avs">${avatar(F.dest === "otro" ? "intruso" : F.dest, 30)}</span><span class="valor"><b>${esc(c.nombre)}</b><small>${esc(c.sub)}</small></span>${ico("chevDown", "mini")}</button>`;
}

function selectorInvitados(texto) {
  const l = F.invitar;
  return `<button type="button" class="selector" data-acc="elegir" data-campo="invitar" data-tour="invitados"><span class="avs">${l.slice(0, 4).map((s) => avatar(s, 26)).join("") || avatar("intruso", 26)}</span><span class="valor"><b>${l.length ? l.map((s) => contactoInfo(s).nombre).join(", ") : texto}</b><small>${l.length ? `${l.length} persona${l.length === 1 ? "" : "s"}` : "Les llega el link por WhatsApp"}</small></span>${ico("chevDown", "mini")}</button>`;
}

function telDestino() { return F.dest === "otro" ? F.destOtro.replace(/\s/g, "") : S.E.perfiles[F.dest]?.telefono || ""; }
function nombreDestino() { return F.dest === "otro" ? null : PERSONAS[F.dest]?.completo || null; }

async function consultarDestino() {
  const tel = telDestino();
  if (!tel || S.infoDest[tel] !== undefined) return;
  S.infoDest[tel] = null;
  try { S.infoDest[tel] = await api(`/destinatarios/consultar?telefono=${encodeURIComponent(tel)}`, { token: tokCarlos() }); } catch { S.infoDest[tel] = { error: true }; }
  if (esSobreVista() && !escribiendoEn("#pantalla-izq")) pintarIzq();
}

function htmlInfoDestino() {
  const i = S.infoDest[telDestino()];
  if (!i || i.error) return "";
  const quien = i.nombre_enmascarado ? `<b>${esc(i.nombre_enmascarado)}</b>` : "un número nuevo";
  return `<div class="aviso ${i.primer_envio ? "alerta" : "ok"}">Vas a enviar a ${quien}. ${i.primer_envio
    ? `Es el primer envío a este número: máximo ${fmtUSD(i.limite_usd)}. El tope sube cuando abra su primer sobre.`
    : `Ya le enviaste ${i.envios_previos} vez(veces) y abrió ${i.reclamos_previos}. Sin tope de primer envío.`}</div>`;
}

// ───── reparto exacto en centavos ─────

function partirCentavos(total, k) {
  const base = Math.floor(total / k), resto = total - base * k;
  return Array.from({ length: k }, (_, i) => base + (i < resto ? 1 : 0));
}

// Reparte por partes iguales los campos de porcentaje o monto (lo que se ve apenas se elige el modo).
function igualar() {
  const r = calcularReparto();
  const n = F.invitar.length;
  F.valores = {};
  if (!n || !r.total || !["PORCENTAJE", "MONTO"].includes(F.reparto)) return;
  const MC = Math.round(r.total * 100);
  const dividir = !esSobreVista() && F.modo === "DIVIDIR";
  const pool = dividir ? MC : MC - Math.round(Number(F.inicial || 0) * 100);
  const partes = partirCentavos(pool, dividir ? n + 1 : n);
  F.invitar.forEach((sl, i) => {
    F.valores[sl] = F.reparto === "MONTO" ? (partes[i] / 100).toFixed(2) : String(Math.round((partes[i] / MC) * 10000) / 100);
  });
}

function pagoElegido() { return (S.pagos || []).find((p) => p.id === F.pago) || null; }

function calcularReparto() {
  const sobre = esSobreVista();
  const solo = sobre && F.quien === "SOLO";
  const dividir = !sobre && F.modo === "DIVIDIR";
  const r = { cuotas: {}, porcentajes: {}, meta: 0, inicial: 0, yo: 0, total: 0, error: null, solo, dividir };
  const MC = Math.round(Number(solo ? F.monto : sobre ? F.monto : dividir ? pagoElegido()?.monto_usd || 0 : F.meta) * 100) || 0;
  r.total = MC / 100;
  if (MC <= 0) { r.error = dividir ? "Elige el pago que quieres dividir" : "Indica el monto"; return r; }
  if (solo) { r.meta = r.inicial = MC / 100; return r; }
  const inv = F.invitar, n = inv.length;
  const reparto = !sobre && F.modo === "SOLICITAR" || sobre ? F.reparto : (F.reparto === "ABIERTO" ? "EQUITATIVO" : F.reparto);
  r.reparto = reparto;
  let cuotasC = {}, inicialC = 0;
  if (reparto === "ABIERTO") {
    inicialC = Math.round(Number(F.inicial || 0) * 100);
  } else if (!n) {
    r.error = "Elige a quiénes les toca aportar";
    return r;
  } else if (reparto === "EQUITATIVO") {
    if (dividir) {
      const partes = partirCentavos(MC, n + 1);
      inv.forEach((s, i) => (cuotasC[s] = partes[i]));
    } else {
      inicialC = Math.round(Number(F.inicial || 0) * 100);
      const partes = partirCentavos(MC - inicialC, n);
      inv.forEach((s, i) => (cuotasC[s] = partes[i]));
    }
  } else {
    inv.forEach((s) => {
      const v = Number(F.valores[s] || 0);
      cuotasC[s] = reparto === "PORCENTAJE" ? Math.round((MC * v) / 100) : Math.round(v * 100);
    });
  }
  const suma = Object.values(cuotasC).reduce((a, b) => a + b, 0);
  if (dividir) {
    r.yo = (MC - suma) / 100;
    r.meta = suma / 100;
    r.inicial = 0;
    if (suma >= MC && n) r.error = "Las partes de los demás suman más que el gasto";
  } else if (reparto === "PORCENTAJE" || reparto === "MONTO") {
    inicialC = MC - suma;
    r.inicial = inicialC / 100; r.meta = MC / 100; r.yo = inicialC / 100;
    if (inicialC < 0) r.error = `Las partes suman ${fmtUSD(suma / 100)} y el total es ${fmtUSD(MC / 100)}`;
    else if (inicialC >= MC) r.error = "Tu parte debe ser menor que el total";
  } else {
    r.inicial = inicialC / 100; r.meta = MC / 100; r.yo = inicialC / 100;
    if (inicialC < 0) r.error = "Tu parte no puede ser negativa";
    else if (inicialC >= MC) r.error = "Tu parte debe ser menor que el total";
  }
  for (const s of Object.keys(cuotasC)) {
    r.cuotas[s] = cuotasC[s] / 100;
    r.porcentajes[s] = r.meta > 0 ? Math.round((cuotasC[s] / (r.meta * 100)) * 10000) / 100 : 0;
    if (cuotasC[s] <= 0 && !r.error) r.error = "Cada parte debe ser mayor a 0";
  }
  return r;
}

const monedaDe = (slug) => (S.E.perfiles[slug]?.moneda_local || "COP");
const equivLocal = (slug, usd) => { const m = monedaDe(slug); return m === "USD" ? "" : `≈ ${fmtLocal(aLocal(usd, m), m)}`; };

function htmlReparto(r) {
  if (r.solo) return "";
  const dividir = r.dividir;
  const modos = dividir ? [["EQUITATIVO", "Por igual"], ["PORCENTAJE", "Por %"], ["MONTO", "Por monto"]] : [["EQUITATIVO", "Por igual"], ["PORCENTAJE", "Por %"], ["MONTO", "Por monto"], ...(esSobreVista() ? [] : [["ABIERTO", "Abierto"]])];
  const filas = F.invitar.map((s) => {
    const c = contactoInfo(s);
    let ctrl;
    if (r.reparto === "PORCENTAJE") ctrl = `<input type="text" inputmode="decimal" data-v="${s}" value="${F.valores[s] ?? ""}" placeholder="%" aria-label="Porcentaje de ${esc(c.nombre)}">`;
    else if (r.reparto === "MONTO") ctrl = `<input type="text" inputmode="decimal" data-v="${s}" value="${F.valores[s] ?? ""}" placeholder="USD₮" aria-label="Monto de ${esc(c.nombre)}">`;
    else if (r.reparto === "ABIERTO") ctrl = `<span class="fijo tenue chico">Libre</span>`;
    else ctrl = `<span class="fijo" data-calc="${s}">${fmtUSD(r.cuotas[s] || 0)}</span>`;
    return `<div class="persona-reparto">${avatar(s, 30)}<div class="quien">${esc(c.nombre)}<small data-eq="${s}">${r.reparto === "ABIERTO" ? "Pone lo que quiera" : equivLocal(s, r.cuotas[s] || 0)}</small></div>${r.reparto === "PORCENTAJE" || r.reparto === "MONTO" ? `<span class="calculado" data-calc="${s}">${fmtUSD(r.cuotas[s] || 0)}</span>` : ""}${ctrl}</div>`;
  }).join("");
  const yo = `<div class="persona-reparto" id="yo-fila">${avatar("carlos", 30)}<div class="quien">Tú<small>${dividir ? "Tu parte del gasto" : "Lo que pones ahora"}</small></div>${!dividir && (r.reparto === "EQUITATIVO" || r.reparto === "ABIERTO") ? `<input type="number" min="0" step="0.01" data-f="inicial" value="${F.inicial}" aria-label="Lo que pones tú">` : `<span class="fijo">${fmtUSD(r.yo)}</span>`}</div>`;
  return `${grupo("Cómo se reparte", segmentos("reparto", modos, modos.length > 3 ? "" : "tres"))}
    <div class="personas-reparto" id="personas-reparto">${filas}${yo}</div>
    <div class="nota-reparto ${r.error ? "error" : "ok"}" id="nota-reparto">${r.error ? esc(r.error) : (r.reparto === "ABIERTO" ? "Cualquiera aporta lo que quiera hasta llegar a la meta." : `Todo cuadra: ${fmtUSD(r.total)}.`)}</div>`;
}

function htmlResumen(r) {
  const L = [];
  const sobre = esSobreVista();
  if (r.solo || sobre) {
    L.push(`<div class="linea neg"><span>Sale de tu saldo ahora</span><b>−${fmtUSD(r.inicial)}</b></div>`);
    if (!r.solo) L.push(`<div class="linea"><span>Total del sobre</span><b>${fmtUSD(r.meta || r.total)}${F.invitar.length && r.meta > r.inicial ? ` <small>(faltan ${fmtUSD(r.meta - r.inicial)})</small>` : ""}</b></div>`);
    const n = F.entrega === "SEMANAL" ? F.semanas : 1;
    const dest = nombreDestino() || fmtTel(telDestino()) || "quien lo recibe";
    L.push(`<div class="linea pos"><span>Se guarda en USD₮ para ${esc(dest)}</span><b>${fmtUSD(r.meta || r.total)}</b></div>`);
    if (n > 1) L.push(`<div class="linea"><span>Se libera</span><b>${n} cuotas, una por semana</b></div>`);
    L.push(`<div class="linea"><span>${F.cancelable ? "Lo no liberado puedes cancelarlo" : "Garantizado: no se cancela"}</span><b>${F.cancelable ? "Cancelable" : "Garantizado"}</b></div>`);
  } else {
    L.push(`<div class="linea ${r.inicial > 0 ? "neg" : ""}"><span>Sale de tu saldo ahora</span><b>${r.inicial > 0 ? "−" : ""}${fmtUSD(r.inicial)}</b></div>`);
    L.push(`<div class="linea"><span>${r.dividir ? "Se recupera de los demás" : "Meta"}</span><b>${fmtUSD(r.meta)}</b></div>`);
    if (r.dividir) L.push(`<div class="linea"><span>Tu parte del gasto</span><b>${fmtUSD(r.yo)}</b></div>`);
    L.push(`<div class="linea pos"><span>Al completarse entra a tu saldo</span><b>${fmtUSD(r.meta)}</b></div>`);
    L.push(`<div class="linea"><span>Vence</span><b>${fmtDia(sumarDias(fechaSim(), F.venceDias))}</b></div>`);
  }
  L.push(`<div class="linea"><span>Comisión para ti</span><b>$0.00</b></div>`);
  return `<div class="resumen" id="resumen-crear">${L.join("")}</div>`;
}

function bloqueEntrega() {
  const n = F.entrega === "SEMANAL" ? F.semanas : 1;
  const total = Number(F.monto || 0);
  const cuota = Math.floor((total / n) * 100) / 100;
  return `${grupo("Cuándo lo recibe", `<div class="chips"><button type="button" class="chip ${F.entrega === "INMEDIATO" ? "activo" : ""}" data-set="entrega" data-valor="INMEDIATO">Todo hoy</button>${[2, 4, 8].map((k) => `<button type="button" class="chip ${F.entrega === "SEMANAL" && F.semanas === k ? "activo" : ""}" data-semanas="${k}">${k} semanas</button>`).join("")}</div>`,
      n > 1 ? `${n} cuotas de ${fmtUSD(cuota)}, una cada semana. Lo liberado es suyo y no vence.` : "Todo queda disponible apenas abra el sobre.")}
    ${grupo("Tipo de sobre", segmentos("cancelable", [[true, "Cancelable"], [false, "Garantizado"]]).replace(/data-valor="true"/g, 'data-valor="1" data-bool=1').replace(/data-valor="false"/g, 'data-valor="0" data-bool=1'),
      (F.cancelable ? "Si cambias de idea, lo que todavía no llegó a la otra persona vuelve a ti." : "Nadie puede quitarle nada: ni tú. Se entrega tal como lo programaste.") + ` <button type="button" class="link-btn" data-acc="ver-mini">¿Cómo funciona?</button>`)}
    ${grupo("Si nadie lo abre, vuelve a ti en", chips("gracia", [[7, "7 días"], [14, "14 días"], [30, "30 días"]]))}`;
}

function miniCancelar() {
  return `<div class="mini-pagina" id="mini-cancel"><b>Cancelable o garantizado</b>
    <p><b>Cancelable.</b> Tú mandas las cuotas en el tiempo. Mientras una cuota no se haya liberado, puedes cancelarla y vuelve a tu saldo. Si el sobre aún no lo abren, vuelve todo.</p>
    <p><b>Lo ya liberado es de la otra persona.</b> Cuando una cuota se libera, pasa a ser suya y no puedes quitarla, aunque ella no la saque todavía. Tampoco vence.</p>
    <p><b>Garantizado.</b> Ni tú puedes cancelar: la otra persona tiene la certeza de que recibirá todo en las fechas acordadas.</p></div>`;
}

function vistaFormSobre() {
  const r = calcularReparto();
  const varios = F.quien === "VARIOS";
  const cuerpo = `<form id="form-crear" class="form" autocomplete="off" data-tour="form">
    ${grupo("¿Quién pone la plata?", segmentos("quien", [["SOLO", "Solo yo", "toggle-solo"], ["VARIOS", "Entre varios", "toggle-varios"]]), varios ? "Tú y otras personas ponen para una sola persona que lo recibe." : "Lo pones tú y se guarda para quien lo recibe.")}
    ${grupo("Para quién", selectorDestino(), "El código de seguridad le llega solo a ese celular.")}
    ${htmlInfoDestino()}
    <label class="campo">Título<input data-f="titulo" maxlength="80" value="${esc(F.titulo)}" placeholder="Mercado de mamá"></label>
    <label class="campo">${varios ? "Total del sobre (USD₮)" : "Monto (USD₮)"}<input data-f="monto" type="number" min="1" step="0.01" value="${F.monto}"></label>
    ${varios ? grupo("Quiénes aportan", selectorInvitados("Elige quiénes ponen")) + htmlReparto(r) : ""}
    ${bloqueEntrega()}
    <label class="campo">Mensaje (opcional)<input data-f="mensaje" maxlength="280" value="${esc(F.mensaje)}" placeholder="Para la plaza de cada semana"></label>
    <label class="switch">Recordarle cada semana<input type="checkbox" data-f="recordatorio" ${F.recordatorio ? "checked" : ""}></label>
    ${htmlResumen(r)}
    <p class="error oculto" id="error-crear"></p>
    <button class="btn bloque grande-btn" id="btn-crear" data-tour="crear" ${r.error ? "disabled" : ""}>Enviar sobre</button>
    ${miniCancelar()}
  </form>`;
  return pantallaApp(cabForm("Enviar sobre", "Dólares para alguien"), cuerpo);
}

function listaPagos() {
  if (S.pagos === null) { cargarPagos(); return `<div class="vacio chico">Buscando tus pagos...</div>`; }
  if (!S.pagos.length) return `<div class="vacio chico">Todavía no tienes pagos para dividir.</div>`;
  return `<div class="pagos-previos" data-tour="pagos">${S.pagos.map((p) => `<button type="button" class="pago-previo ${F.pago === p.id ? "activo" : ""}" data-acc="elegir-pago" data-id="${p.id}" ${p.ya_dividido ? "disabled" : ""}><span><b>${esc(p.descripcion)}</b><small>${fmtDia(p.creado_en)}${p.ya_dividido ? " · ya lo dividiste" : ""}</small></span><b>${fmtUSD(p.monto_usd)}</b></button>`).join("")}</div>`;
}

async function cargarPagos() {
  if (S.cargandoPagos) return;
  S.cargandoPagos = true;
  try { S.pagos = await api("/me/pagos", { token: tokCarlos() }); } catch { S.pagos = []; }
  S.cargandoPagos = false;
  if (S.vistaIzq === "fondo") pintarIzq();
}

function vistaFormFondo() {
  const r = calcularReparto();
  const dividir = F.modo === "DIVIDIR";
  const cuerpo = `<form id="form-crear" class="form" autocomplete="off" data-tour="form">
    ${grupo("¿Qué quieres hacer?", segmentos("modo", [["SOLICITAR", "Solicitar plata", "modo-solicitar"], ["DIVIDIR", "Dividir cuenta", "modo-dividir"]]),
      dividir ? "Elige un pago que ya hiciste y cobra a cada persona su parte." : "Pides una cantidad entre varias personas. Al completarse, la plata entra a tu saldo.")}
    ${dividir ? grupo("¿Qué pago dividimos?", listaPagos()) : `<label class="campo">Título<input data-f="titulo" maxlength="80" value="${esc(F.titulo)}" placeholder="Regalo del grupo"></label>
      <label class="campo">${F.reparto === "ABIERTO" ? "Meta (USD₮)" : "Cuánto necesitas (USD₮)"}<input data-f="meta" type="number" min="1" step="0.01" value="${F.meta}"></label>`}
    ${grupo(dividir ? "Con quién lo dividimos" : "A quiénes les pides", selectorInvitados("Elige a quiénes"))}
    ${htmlReparto(r)}
    ${grupo("Plazo para juntar", chips("venceDias", [[1, "1 día"], [3, "3 días"], [7, "7 días"]]))}
    <label class="campo">Mensaje (opcional)<input data-f="mensaje" maxlength="280" value="${esc(F.mensaje)}" placeholder="Escribe algo corto"></label>
    ${htmlResumen(r)}
    <p class="error oculto" id="error-crear"></p>
    <button class="btn bloque grande-btn" id="btn-crear" data-tour="crear" ${r.error ? "disabled" : ""}>${dividir ? "Cobrar a cada uno" : "Pedir plata"}</button>
  </form>`;
  return pantallaApp(cabForm("Reunir fondos", "Entre varios, sin enredos"), cuerpo);
}

// Actualiza solo lo calculado para no perder el foco mientras se escribe.
function actualizarResumen() {
  const r = calcularReparto();
  const res = $("#resumen-crear"); if (res) res.outerHTML = htmlResumen(r);
  const yo = $("#yo-fila .fijo"); if (yo) yo.textContent = fmtUSD(r.yo);
  $$("#personas-reparto [data-calc]").forEach((e) => (e.textContent = fmtUSD(r.cuotas[e.dataset.calc] || 0)));
  $$("#personas-reparto [data-eq]").forEach((e) => { if (r.reparto !== "ABIERTO") e.textContent = equivLocal(e.dataset.eq, r.cuotas[e.dataset.eq] || 0); });
  const nota = $("#nota-reparto");
  if (nota) { nota.className = `nota-reparto ${r.error ? "error" : "ok"}`; nota.textContent = r.error || `Todo cuadra: ${fmtUSD(r.total)}.`; }
  const btn = $("#btn-crear"); if (btn) btn.disabled = !!r.error;
}

function vistaPerfil() {
  const p = perfil("carlos");
  const campo = (rotulo, valor) => `<div class="campo-flotante"><small>${rotulo}</small><b>${esc(valor || "—")}</b><span class="marca-ok">${ico("checkc")}</span></div>`;
  const tipo = { CC: "Cédula de ciudadanía", CE: "Cédula de extranjería", PASAPORTE: "Pasaporte", DNI: "DNI", CPF: "CPF" }[p.tipo_documento] || p.tipo_documento;
  const cab = `<div class="cab-form"><div><b>Perfil verificado</b><span class="tenue">Lo completas una sola vez</span></div><button class="btn-icono" data-acc="cerrar-form" aria-label="Cerrar">${ico("close")}</button></div>`;
  return pantallaApp(cab, `
    <div class="perfil-campos">
      <div class="aviso ok">Tus datos ya están confirmados. Con ellos puedes enviar y recibir dinero sin repetir nada.</div>
      ${campo("Nombres", p.nombres)}${campo("Apellidos", p.apellidos)}${campo("Tipo de documento", tipo)}${campo("Número de documento", p.documento)}
      ${campo("Celular", fmtTel(p.telefono))}${campo("Correo electrónico", p.correo)}${campo("País", p.pais_iso === "CO" ? "Colombia" : p.pais_iso)}
      <div class="proxima-vez" style="--t-border:#444">${ico("face")}<div><b>La próxima vez entra con tu rostro</b>Sin códigos ni contraseñas. Próximamente.</div></div>
    </div>`);
}

// ═════════════════════ hojas dentro del celular ═════════════════════

function htmlHoja(lado) {
  const h = S.hoja;
  if (!h || h.lado !== lado) return "";
  const envoltura = (titulo, cuerpo, pie = "", centrada = false) => `<div class="hoja-fondo" data-acc="cerrar-hoja"><div class="hoja ${centrada ? "centrada" : ""}" data-stop><div class="hoja-cab"><b>${titulo}</b><button class="btn-icono" data-acc="cerrar-hoja" aria-label="Cerrar">${ico("close")}</button></div><div class="hoja-cuerpo">${cuerpo}</div>${pie}</div></div>`;
  if (h.tipo === "qr") {
    const url = BASE_PUBLICA + h.ruta;
    return envoltura(h.ruta.startsWith("/a/") ? "Link para aportar" : "Link del sobre", `
      <div class="qr-caja">${QR.svg(url, { tam: 190 })}</div><div class="url-caja">${esc(url)}</div>
      <p class="ayuda" style="padding:8px 16px 0">${/localhost|127\.0\.0\.1/.test(url) ? "Para escanearlo desde otro celular, abre el servidor en la red local." : "Escanéalo con la cámara de otro celular."}</p>
      <div class="fila" style="padding:10px 16px 16px"><button class="btn bloque suave" data-acc="copiar-url" data-url="${esc(url)}">${ico("copy")} Copiar</button><a class="btn bloque" href="${esc(url)}" target="_blank" rel="noopener">${ico("external")} Abrir</a></div>`, "", true);
  }
  if (h.tipo === "reenviar") {
    return envoltura("Reenviar a", CONTACTOS.carlos.map((slug) => {
      const c = contactoInfo(slug);
      return `<button class="fila-contacto" data-acc="reenviar-a" data-slug="${slug}">${avatar(slug, 38)}<span><b>${esc(c.nombre)}</b><small>${esc(c.sub)}</small></span>${ico("send", "mini")}</button>`;
    }).join(""));
  }
  if (h.tipo === "nuevo-chat") {
    const lista = CONTACTOS[h.slug];
    return envoltura("Nuevo mensaje", lista.length ? lista.map((slug) => {
      const nombre = h.slug === "carlos" ? contactoInfo(slug).nombre : nombreDe(h.slug, slug);
      const sub = fmtTel(S.E.perfiles[slug].telefono);
      return `<button class="fila-contacto" data-acc="chat-con" data-slug="${slug}">${avatar(slug, 38)}<span><b>${esc(nombre)}</b><small>${esc(sub)}</small></span></button>`;
    }).join("") : `<div class="vacio chico">No tienes contactos guardados.</div>`);
  }
  if (h.tipo === "contactos") {
    const multi = h.campo === "invitar";
    const filas = CONTACTOS.carlos.map((slug) => {
      const c = contactoInfo(slug);
      const sel = multi ? F.invitar.includes(slug) : F.dest === slug;
      return `<button class="fila-contacto ${sel ? "sel" : ""}" data-acc="contacto" data-campo="${h.campo}" data-slug="${slug}">${avatar(slug, 38)}<span><b>${esc(c.nombre)}</b><small>${esc(c.sub)}</small></span><span class="marca-sel">${sel ? ico("check") : ""}</span></button>`;
    }).join("");
    const otro = multi ? "" : `<div class="fila-otro"><input id="otro-tel" placeholder="Otro número, ej. +57 300 123 4567" value="${esc(F.dest === "otro" ? F.destOtro : "")}"><button class="btn chico" data-acc="usar-otro">Usar</button></div>`;
    return envoltura(multi ? "Quiénes aportan" : "Para quién", filas + otro, multi ? `<div class="hoja-pie"><button class="btn bloque" data-acc="cerrar-hoja" id="btn-contactos-listo">Listo</button></div>` : "");
  }
  if (h.tipo === "confirmar-envio") {
    const i = S.infoDest[telDestino()];
    const r = calcularReparto();
    const n = F.entrega === "SEMANAL" ? F.semanas : 1;
    return envoltura("Confirma a quién envías", `
      <div class="confirmar-txt">Vas a guardar <b>${fmtUSD(r.meta || r.total)}</b> para <b>${esc(i?.nombre_enmascarado || nombreDestino() || "un número nuevo")}</b><br><span class="tenue">${esc(fmtTel(telDestino()))}</span>.<br><br>
      ${n > 1 ? `Se liberan en ${n} cuotas semanales. ` : ""}${F.cancelable ? "Puedes cancelar lo que no se haya liberado." : "Es garantizado: no se puede cancelar."}<br>
      ${i?.primer_envio ? `<br>Es el primer envío a este número, por eso el máximo es ${fmtUSD(i.limite_usd)}.` : ""}</div>
      <div class="hoja-pie"><button class="btn bloque" id="btn-confirmar-envio" data-acc="enviar-confirmado" data-tour="confirmar-envio">Sí, enviar</button><button class="btn bloque suave" style="margin-top:8px" data-acc="cerrar-hoja">Revisar</button></div>`, "", true);
  }
  if (h.tipo === "confirmar-cancelar") {
    const s = S.izq.sobres.find((x) => x.id === h.id);
    if (!s) return "";
    const vaca = s.modo_fondeo === "VACA";
    const futuro = s.estado === "ACTIVO" && s.abierto ? s.boveda.programado_futuro_usd : null;
    const texto = s.estado === "FONDEANDO"
      ? `Se cancela y cada persona recibe de vuelta lo que puso, por el mismo medio con el que pagó. Lo tuyo vuelve a tu saldo.`
      : futuro !== null
        ? `Se cancelan las cuotas que todavía no se liberan (${fmtUSD(futuro)}) y vuelven a ti. Lo que ya se liberó es de ${esc(s.destinatario_nombre || "la otra persona")}.`
        : vaca ? `Como todavía no lo abren, se devuelve todo: a ti lo tuyo y a cada persona lo que puso.` : `Como todavía no lo abren, vuelve todo a tu saldo.`;
    return envoltura("¿Cancelar «" + esc(s.titulo || tipoDeSobre(s)) + "»?", `<div class="confirmar-txt">${texto}</div>
      <div class="hoja-pie"><button class="btn bloque peligro" id="btn-confirmar-cancelar" data-acc="cancelar-confirmado" data-id="${s.id}">Sí, cancelar</button><button class="btn bloque suave" style="margin-top:8px" data-acc="cerrar-hoja">No, volver</button></div>`, "", true);
  }
  return "";
}

// ═════════════════════ eventos del celular izquierdo ═════════════════════

function conectarIzq() {
  const pant = $("#pantalla-izq");
  pant.addEventListener("click", async (ev) => {
    if (ev.target.closest("[data-stop]") && !ev.target.closest("[data-acc]")) return;
    const el = ev.target.closest("[data-acc],[data-set],[data-semanas]");
    if (!el) return;
    if (el.dataset.set) {
      const k = el.dataset.set, v = el.dataset.valor;
      F[k] = el.dataset.bool ? v === "1" : el.dataset.num ? Number(v) : v;
      if (k === "entrega" && v === "INMEDIATO") F.semanas = 1;
      if (k === "modo") { F.reparto = "EQUITATIVO"; F.valores = {}; if (v === "DIVIDIR" && !S.pagos) cargarPagos(); }
      if (k === "reparto") { F.reparto = v; igualar(); }
      if (k === "quien" && v === "VARIOS" && Number(F.monto) < 1) F.monto = 100;
      return pintarIzq();
    }
    if (el.dataset.semanas) { F.entrega = "SEMANAL"; F.semanas = Number(el.dataset.semanas); return pintarIzq(); }
    const acc = el.dataset.acc;
    switch (acc) {
      case "dock": S.appIzq = el.dataset.app; S.vistaIzq = "inicio"; return pintarIzq();
      case "nuevo-sobre": S.vistaIzq = "sobre"; return pintarIzq();
      case "nuevo-fondo": S.vistaIzq = "fondo"; F.reparto = "EQUITATIVO"; F.valores = {}; return pintarIzq();
      case "ver-mini": { const m = $("#mini-cancel"); if (m) { m.scrollIntoView({ behavior: "smooth", block: "start" }); m.classList.add("resalta"); } return; }
      case "perfil": S.vistaIzq = "perfil"; return pintarIzq();
      case "cerrar-form": S.vistaIzq = "inicio"; return pintarIzq();
      case "hilo": S.hilo.carlos = el.dataset.hilo; return pintarIzq();
      case "hilo-volver": S.hilo.carlos = null; return pintarIzq();
      case "chat-nuevo": S.hoja = { lado: "izq", tipo: "nuevo-chat", slug: "carlos" }; return pintarIzq();
      case "chat-con": S.hoja = null; S.hilo.carlos = `p:${el.dataset.slug}`; return pintarIzq();
      case "verificar-msg": return verificarMensaje(el.dataset.id);
      case "elegir": S.hoja = { lado: "izq", tipo: "contactos", campo: el.dataset.campo }; return pintarIzq();
      case "elegir-pago": F.pago = Number(el.dataset.id); igualar(); return pintarIzq();
      case "contacto": {
        const slug = el.dataset.slug;
        if (el.dataset.campo === "invitar") { F.invitar = F.invitar.includes(slug) ? F.invitar.filter((x) => x !== slug) : [...F.invitar, slug]; igualar(); }
        else { F.dest = slug; S.hoja = null; }
        return pintarIzq();
      }
      case "usar-otro": { const v = $("#otro-tel").value.trim(); if (v) { F.dest = "otro"; F.destOtro = v; S.hoja = null; pintarIzq(); } return; }
      case "cerrar-hoja": if (ev.target.closest("[data-stop]") && !el.matches(".btn-icono, .btn")) return; S.hoja = null; return pintarIzq();
      case "qr": S.hoja = { lado: "izq", tipo: "qr", ruta: el.dataset.ruta }; return pintarIzq();
      case "copiar-url": return copiar(el.dataset.url);
      case "reenviar-abrir": S.hoja = { lado: "izq", tipo: "reenviar", token: el.dataset.token, tipoLink: el.dataset.tipo }; return pintarIzq();
      case "reenviar-a": {
        const h = S.hoja; S.hoja = null; pintarIzq();
        return accion(() => api("/demo/compartir", { method: "POST", body: { sobre_token: h.token, tipo_link: h.tipoLink, destinatarios_slugs: [el.dataset.slug] } }), "carlos");
      }
      case "cerrar": return accion(() => api(`/sobres/${el.dataset.token}/cerrar`, { method: "POST", token: tokCarlos() }), "carlos");
      case "recordar": return accion(() => api(`/sobres/${el.dataset.token}/recordatorios`, { method: "POST", token: tokCarlos(), body: { actor: "HOST", enviar_ahora: true } }), "carlos");
      case "cancelar-abrir": S.hoja = { lado: "izq", tipo: "confirmar-cancelar", id: Number(el.dataset.id) }; return pintarIzq();
      case "cancelar-confirmado": return cancelarSobre(Number(el.dataset.id));
      case "enviar-confirmado": S.hoja = null; return crearDesdeFormulario(true);
    }
  });
  pant.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.closest(".compositor")) { S.borrador[`carlos|${S.hilo.carlos}`] = t.value; return; }
    if (t.dataset?.v) { F.valores[t.dataset.v] = t.value.replace(",", "."); return actualizarResumen(); }
    const k = t.dataset?.f;
    if (!k) return;
    F[k] = t.type === "checkbox" ? t.checked : t.value;
    if (t.type === "checkbox") return;
    if (["monto", "meta", "inicial"].includes(k)) actualizarResumen();
  });
  pant.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (ev.target.classList.contains("compositor")) return enviarChat(ev.target);
    if (ev.target.id === "form-crear") {
      if (esSobreVista()) { S.hoja = { lado: "izq", tipo: "confirmar-envio" }; return pintarIzq(); }
      await crearDesdeFormulario(true);
    }
  });
}

async function cancelarSobre(id) {
  const s = S.izq.sobres.find((x) => x.id === id);
  S.hoja = null;
  pintarIzq();
  if (!s) return;
  try {
    const r = await api(`/sobres/${s.token_reclamo || s.token_aporte}/cancelar`, { method: "POST", token: tokCarlos() });
    toast(r.devuelto_usd > 0 ? `Cancelado: ${fmtUSD(r.devuelto_usd)} volvieron a tu saldo` : "Cancelado", "ok");
    await refrescar({ actor: "carlos" });
  } catch (e) { toast(e.message, "error"); }
}

async function crearDesdeFormulario() {
  const sobre = esSobreVista();
  const r = calcularReparto();
  if (r.error) return toast(r.error, "error");
  const solo = r.solo;
  const dividir = !sobre && F.modo === "DIVIDIR";
  const pago = dividir ? pagoElegido() : null;
  const tel = sobre ? telDestino() : null;
  const reparto = solo ? "EQUITATIVO" : r.reparto;
  const body = {
    modo_fondeo: solo ? "INDIVIDUAL" : "VACA",
    destino_fondos: sobre ? "BOVEDA_RECEPTOR" : "COBRO_HOST",
    modo_entrega: sobre && F.entrega === "SEMANAL" ? "SEMANAL" : "INMEDIATO",
    titulo: dividir ? `Dividir: ${pago.descripcion}` : F.titulo || (sobre ? "Sobre de dinero" : "Fondo del grupo"),
    mensaje: F.mensaje || null,
    monto_inicial_usd: r.inicial,
    meta_usd: solo ? null : r.meta,
    num_semanas: sobre && F.entrega === "SEMANAL" ? F.semanas : 1,
    dias_gracia_reclamo: F.gracia,
    vence_fondeo_minutos: F.venceDias * 24 * 60,
    cancelable: sobre ? F.cancelable : true,
    reparto,
    tipo_reunion: sobre ? null : F.modo,
    origen_pago_id: dividir ? F.pago : null,
    participantes: solo ? [] : F.invitar.map((slug) => ({ slug, cuota_usd: reparto === "ABIERTO" ? null : r.cuotas[slug] })),
    destinatario_slug: sobre && F.dest !== "otro" ? F.dest : null,
    destinatario_nombre: sobre && F.dest === "otro" ? null : null,
    destinatario_telefono: sobre && F.dest === "otro" ? tel : null,
    recordatorio_host_activo: !!F.recordatorio,
    compartir_con_slugs: solo ? [] : F.invitar,
  };
  const err = $("#error-crear"), btn = $("#btn-crear");
  if (btn) btn.disabled = true;
  try {
    const s = await api("/sobres", { method: "POST", token: tokCarlos(), body });
    S.vistaIzq = "inicio";
    const quienes = solo || sobre && !F.invitar.length ? nombreDestino() || fmtTel(tel) : F.invitar.map((x) => nombreDe("carlos", x)).join(", ");
    const etiqueta = sobre && solo
      ? { icono: "envelope", titulo: `Sobre de ${fmtUSD(s.total_recaudado_usd)} a ${quienes}`, detalle: `Código ${s.codigo_seguridad}` }
      : { icono: "users", titulo: `Link a ${quienes}`, detalle: `${tipoDeSobre(s)} · ${fmtUSD(s.meta_usd)}` };
    Object.assign(F, formularioBase());
    S.pagos = null;
    await refrescar({ actor: "carlos", etiquetas: { der: etiqueta } });
  } catch (e) {
    if (err) { err.textContent = e.message; err.classList.remove("oculto"); }
    if (btn) btn.disabled = false;
    toast(e.message, "error");
  }
}

async function accion(fn, actor) {
  try { await fn(); await refrescar({ actor }); } catch (e) { toast(e.message, "error"); }
}
