// Orquestador del escenario: celular de Carlos (izquierda, con la app Belo), red con 1,5 s de retraso y los celulares
// de los contactos (derecha). La plata vive en el backend: aquí solo se pinta /demo/estado y se anima lo que cambió.
// Archivos hermanos: sim-belo.js (app Belo de Carlos) y sim-tours.js (laboratorio de ataques y recorridos guiados).

const DELAY_RED_MS = 1500;
const $ = (sel, raiz = document) => raiz.querySelector(sel);
const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];
const espera = (ms) => new Promise((r) => setTimeout(r, ms));
const ALTO_NATURAL = 734, ANCHO_NATURAL = 1440;

// ───────── cómo es cada celular ─────────

const PERFIL_UI = {
  carlos: { op: "Belo Móvil", bateria: 84, modelo: "isla", apps: ["mensajes", "belo"], marco: "#2a2a2a",
    rol: "Vive en Estados Unidos y usa la app de Belo.", empieza: "$500.00 USD₮ en su cuenta" },
  gladys: { op: "Tigo", bateria: 23, modelo: "viejo", apps: ["mensajes", "navegador", "billetera"], marco: "#cfc7b2", banco: "Mi dinero",
    rol: "Mamá de Carlos, en Colombia. No tiene banco ni app: solo puede sacar en efectivo.", empieza: "sin saldo" },
  valentina: { op: "Claro", bateria: 91, modelo: "punch", apps: ["mensajes", "navegador", "billetera"], marco: "#3a2b2b", banco: "Billetera Bre-B",
    rol: "Amiga en Bogotá. No usa Belo: paga con su llave Bre-B @vale310.", empieza: "$800.000 COP en su billetera" },
  joao: { op: "Vivo", bateria: 62, modelo: "notch", apps: ["mensajes", "navegador", "billetera"], marco: "#1b2b24", banco: "MeuBanco",
    rol: "Amigo en São Paulo. No usa Belo: paga con Pix desde su banco.", empieza: "R$ 1.500,00 en su banco" },
  thiago: { op: "Personal", bateria: 47, modelo: "punch-izq", apps: ["mensajes", "navegador", "billetera"], marco: "#202044", banco: "Belo",
    rol: "Amigo en Buenos Aires. Ya tiene cuenta Belo ($thiago.ar).", empieza: "$150.00 USD₮ en su cuenta" },
  intruso: { op: "", bateria: 15, modelo: "notch", apps: ["mensajes", "navegador", "laboratorio"], marco: "#3a3d44",
    rol: "Un número que Carlos no tiene guardado. Desde aquí se prueban ataques.", empieza: "sin saldo ni cuentas" },
};
const ORDEN_DER = ["gladys", "valentina", "joao", "thiago", "intruso"];
const CONTACTOS = {
  carlos: ["gladys", "valentina", "joao", "thiago", "intruso"],
  gladys: ["carlos"], valentina: ["carlos", "joao", "thiago"], joao: ["carlos", "valentina"], thiago: ["carlos", "valentina"], intruso: [],
};
const APPS = {
  mensajes: { nombre: "Mensajes", icono: "chat", color: "#1fa855" },
  belo: { nombre: "Belo", icono: null, color: "#2df5b0", texto: "#0b0b0b" },
  navegador: { nombre: "Navegador", icono: "globe", color: "#2f6fed" },
  billetera: { nombre: "Billetera", icono: "wallet", color: "#e08a1e" },
  laboratorio: { nombre: "Laboratorio", icono: "bug", color: "#d64545" },
};

const S = {
  E: null, izq: null, der: null,
  activo: "valentina",
  appIzq: "belo", vistaIzq: "inicio",
  appDer: { gladys: "mensajes", valentina: "mensajes", joao: "mensajes", thiago: "mensajes", intruso: "mensajes" },
  hilo: {}, borrador: {}, url: {}, otpPendiente: {}, hoja: null,
  visto: 0, ocupado: false, avanzando: false, firma: "", prev: {}, abiertos: new Set(["carlos"]),
  panelTab: "belo", red: [], claveVista: {}, verif: {}, lab: { pasos: {}, corriendo: null },
};

const estadoDe = (slug) => (slug === "carlos" ? S.izq : S.der) || S.E;
const perfil = (slug) => estadoDe(slug).perfiles[slug];
const tokCarlos = () => S.E?.perfiles?.carlos?.token_sesion_demo;
const fechaSim = () => S.E?.reloj?.ahora_iso || new Date().toISOString();
const sumarDias = (iso, d) => new Date(new Date(iso).getTime() + d * 86400000).toISOString();

function nombreDe(duenio, otro) {
  if (otro === "carlos") return duenio === "carlos" ? "Tú" : "Carlos";
  if (otro === "intruso") return fmtTel(S.E.perfiles.intruso.telefono);
  if (otro === "gladys" && duenio === "carlos") return "Mamá";
  return PERSONAS[otro]?.nombre || otro;
}

// ═════════════════════ ajuste a pantalla: el celular siempre se ve completo ═════════════════════

function ajustar() {
  const stage = $("#stage"), wrap = $("#stage-wrap");
  const top = $("#topbar").offsetHeight;
  const panel = $("#panel").classList.contains("abierto");
  const disponibleAncho = window.innerWidth - (panel ? 430 : 0);
  const disponibleAlto = window.innerHeight - top;
  const k = Math.min(1, disponibleAncho / ANCHO_NATURAL, disponibleAlto / ALTO_NATURAL);
  stage.style.transform = `scale(${k})`;
  stage.style.left = `${Math.max(0, (disponibleAncho - ANCHO_NATURAL * k) / 2)}px`;
  wrap.style.width = `${disponibleAncho}px`;
  wrap.style.height = `${disponibleAlto}px`;
  $("#panel").style.top = `${top}px`;
  S.escala = k;
  if (TOUR.activo) tourReposicionar();
}

// ═════════════════════ sincronización con retraso de red ═════════════════════

function todosMensajes(E) {
  const out = [];
  for (const [slug, p] of Object.entries(E.perfiles)) for (const m of p.mensajes) out.push({ ...m, slug });
  return out.sort((a, b) => a.id - b.id);
}

function firmaEstado(E) {
  return JSON.stringify([
    E.ultimo_mensaje_id, E.reloj.dias_avanzados, E.metricas_belo,
    Object.values(E.perfiles).map((p) => [p.saldo_usd, p.saldo_local, p.saldo_efectivo_cop, p.saldo_en_bovedas_usd, p.no_leidos,
      p.tiene_cuenta_belo, p.movimientos[0]?.id, p.mensajes.filter((m) => m.leido).length, p.enviados.length]),
    E.sobres.map((s) => [s.id, s.estado, s.total_recaudado_usd, s.boveda, s.tramos.map((t) => t.estado), (s.participantes || []).map((x) => x.estado)]),
  ]);
}

function etiquetaMensajes(msgs) {
  const m = msgs[msgs.length - 1];
  const destinos = [...new Set(msgs.map((x) => nombreDe("carlos", x.slug)))].join(", ");
  const corto = m.texto.length > 64 ? m.texto.slice(0, 62) + "…" : m.texto;
  const icono = m.canal === "SMS_OTP" ? "lock" : m.canal === "BANCO_PUSH" ? "bank" : m.canal === "BELO_PUSH" ? "bell" : "chat";
  return { icono, titulo: destinos, detalle: corto };
}

async function refrescar({ actor = null, etiquetas = {} } = {}) {
  S.ocupado = true;
  try {
    const E = await api("/demo/estado");
    const primeraVez = !S.E;
    S.E = E;
    pintarBarraSuperior(E);
    const nuevos = primeraVez ? [] : todosMensajes(E).filter((m) => m.id > S.visto);
    S.visto = Math.max(S.visto, E.ultimo_mensaje_id);

    // ¿Cruza la red? Entre personas del mismo lado no; los avisos de Belo sí (salvo los que provoca la misma persona).
    const vuelaIzq = [], vuelaDer = [], inmIzq = [], inmDer = [];
    for (const m of nuevos) {
      const destIzq = m.slug === "carlos";
      if (m.de) {
        if ((m.de === "carlos") === destIzq) (destIzq ? inmIzq : inmDer).push(m);
        else (destIzq ? vuelaIzq : vuelaDer).push(m);
      } else if (destIzq) (actor === "carlos" ? inmIzq : vuelaIzq).push(m);
      else vuelaDer.push(m);
    }
    const firma = firmaEstado(E);
    const sinCambios = !actor && !Object.keys(etiquetas).length && firma === S.firma;
    S.firma = firma;
    const tareas = [];

    if (vuelaIzq.length || etiquetas.izq) {
      tareas.push(viaje("der-izq", etiquetas.izq || etiquetaMensajes(vuelaIzq)).then(() => llegar("izq", vuelaIzq)));
    } else if (!sinCambios) {
      S.izq = S.E;
      if (!escribiendoEn("#pantalla-izq")) pintarIzq();
      inmIzq.slice(-2).forEach((m) => banner("izq", m));
    }
    if (vuelaDer.length || etiquetas.der) {
      tareas.push(viaje("izq-der", etiquetas.der || etiquetaMensajes(vuelaDer)).then(() => llegar("der", vuelaDer)));
    } else if (!sinCambios) {
      S.der = S.E;
      if (!escribiendoEn("#pantalla-der")) pintarDer();
      inmDer.slice(-3).forEach((m) => banner("der", m));
    }
    if (primeraVez) { S.izq = S.E; S.der = S.E; pintarIzq(); pintarDer(); }
    pintarPanel();
    avisarIframes();
    await Promise.all(tareas);
  } catch (e) {
    toast(e.message, "error");
  } finally {
    S.ocupado = false;
  }
}

function escribiendoEn(sel) {
  const a = document.activeElement;
  return !!(a && a.closest(sel) && a.matches("input, textarea, select") && !a.closest(".compositor"));
}

function llegar(lado, msgs) {
  S[lado] = S.E;
  if (!escribiendoEn("#pantalla-izq")) pintarIzq();
  if (!escribiendoEn("#pantalla-der")) pintarDer();
  const tel = $(lado === "izq" ? "#tel-izq" : "#tel-der");
  tel.classList.remove("vibra");
  void tel.offsetWidth;
  tel.classList.add("vibra");
  setTimeout(() => tel.classList.remove("vibra"), 600);
  msgs.slice(-3).forEach((m) => banner(lado, m));
  avisarIframes();
}

function viaje(direccion, { icono, titulo, detalle }) {
  const cap = document.createElement("div");
  cap.className = `capsula ${direccion}`;
  cap.innerHTML = `<div class="cap-cab">${ico(icono || "chat")}<span>${esc(titulo)}</span></div>${detalle ? `<div class="det">${esc(detalle)}</div>` : ""}`;
  $("#conducto").appendChild(cap);
  S.red.unshift({ direccion, icono, titulo, detalle, hora: fechaSim() });
  S.red.length = Math.min(S.red.length, 30);
  return new Promise((res) => setTimeout(() => { cap.remove(); res(); }, DELAY_RED_MS));
}

function avisarIframes() {
  $$("iframe.marco-web").forEach((f) => {
    try { f.contentWindow.postMessage({ fuente: "simulador", tipo: "refrescar" }, location.origin); } catch {}
  });
}

// ═════════════════════ avisos push sobre el celular ═════════════════════

const ICONO_CANAL = { WHATSAPP: "chat", SMS_OTP: "lock", BELO_PUSH: "bell", BANCO_PUSH: "bank" };
const NOMBRE_CANAL = { WHATSAPP: "WhatsApp", SMS_OTP: "SMS", BELO_PUSH: "Belo", BANCO_PUSH: "Mi dinero" };

function banner(lado, m) {
  const cont = $(lado === "izq" ? "#banners-izq" : "#banners-der");
  const ajeno = lado === "der" && m.slug !== S.activo;
  const b = document.createElement("div");
  b.className = "banner-push";
  const quien = m.de ? nombreDe(m.slug, m.de) : m.remitente_nombre;
  const accion = ajeno ? `Ver el celular de ${nombreDe("carlos", m.slug)}` : m.codigo_otp ? "Tocar para usar el código" : m.url_accion ? "Tocar para abrir el link" : "";
  b.innerHTML = `
    <span class="ico-banner ${m.canal}">${ico(ICONO_CANAL[m.canal] || "chat")}</span>
    <div class="cuerpo-banner">
      <div class="cab"><span>${esc(ajeno ? `Para ${nombreDe("carlos", m.slug)}` : quien)}</span><span>${NOMBRE_CANAL[m.canal]}</span></div>
      <div class="txt">${m.codigo_otp && !ajeno ? `Código ${esc(m.codigo_otp)}. ` : ""}${esc(m.texto)}</div>
      ${accion ? `<div class="accion">${accion}</div>` : ""}
    </div>`;
  b.onclick = async () => {
    cerrarBanner(b);
    if (lado === "izq") {
      if (m.canal === "BELO_PUSH") { S.appIzq = "belo"; S.vistaIzq = "inicio"; } else { S.appIzq = "mensajes"; S.hilo.carlos = claveHilo(m); }
      return pintarIzq();
    }
    if (ajeno) await cambiarPerfil(m.slug);
    if (m.codigo_otp) return usarCodigo(m.slug, m.sobre_token, m.codigo_otp);
    S.appDer[m.slug] = "mensajes";
    S.hilo[m.slug] = claveHilo(m);
    pintarDer();
  };
  cont.prepend(b);
  while (cont.children.length > 3) cont.lastChild.remove();
  setTimeout(() => cerrarBanner(b), 6500);
}

function cerrarBanner(b) {
  if (!b.isConnected) return;
  b.classList.add("saliendo");
  setTimeout(() => b.remove(), 300);
}

const claveHilo = (m) => (m.de ? `p:${m.de}` : `s:${m.remitente_nombre}`);

// ═════════════════════ línea de tiempo absoluta ═════════════════════
// Nunca se reinicia: la barra se llena con los días que ya pasaron y crece cuando se acerca al final.

const ventanaDias = (d) => Math.max(30, Math.ceil((d + 14) / 7) * 7);

function pintarTimeline(r = S.E.reloj) {
  const d = r.dias_avanzados, v = ventanaDias(d);
  const inicio = sumarDias(r.ahora_iso, -d);
  $("#fecha-hoy").textContent = fmtDia(r.ahora_iso);
  $("#fecha-dia").textContent = `Día ${r.dia} · Semana ${r.semana}`;
  const pct = (d / v) * 100;
  $("#tl-fill").style.width = `${pct}%`;
  $("#tl-punto").style.left = `${pct}%`;
  $("#tl-pista").setAttribute("aria-valuemax", v);
  $("#tl-pista").setAttribute("aria-valuenow", d);
  $("#tl-marcas").innerHTML = [0, 2, 4].map((i) => {
    const dd = Math.round((v * i) / 4);
    const estilo = i === 0 ? "left:0;transform:none" : i === 4 ? "right:0;left:auto;transform:none" : `left:${i * 25}%`;
    return `<span style="${estilo}">${i === 0 ? "Inicio" : fmtDiaCorto(sumarDias(inicio, dd))}</span>`;
  }).join("");
}

function pintarBarraSuperior(E) {
  if (!S.avanzando) pintarTimeline(E.reloj);
  pintarEstado("izq", "carlos");
  pintarEstado("der", S.activo);
}

function conectarTimeline() {
  const pista = $("#tl-pista"), ghost = $("#tl-ghost");
  let arrastrando = false, objetivo = 0;
  const calcular = (ev) => {
    const r = pista.getBoundingClientRect();
    const dias = S.E.reloj.dias_avanzados, v = ventanaDias(dias);
    const frac = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
    objetivo = Math.round(frac * v);
    const pct = (objetivo / v) * 100, base = (dias / v) * 100;
    if (objetivo > dias) {
      ghost.style.display = "block";
      ghost.style.left = `${base}%`;
      ghost.style.width = `${pct - base}%`;
      $("#fecha-dia").textContent = `Saltar a ${fmtDia(sumarDias(S.E.reloj.ahora_iso, objetivo - dias))}`;
    } else { ghost.style.display = "none"; pintarTimeline(); }
  };
  pista.addEventListener("pointerdown", (ev) => { if (S.avanzando) return; arrastrando = true; pista.setPointerCapture(ev.pointerId); calcular(ev); });
  pista.addEventListener("pointermove", (ev) => { if (arrastrando) calcular(ev); });
  const soltar = () => {
    if (!arrastrando) return;
    arrastrando = false;
    ghost.style.display = "none"; pintarTimeline();
    const n = objetivo - S.E.reloj.dias_avanzados;
    if (n > 0) avanzarTiempo(n);
  };
  pista.addEventListener("pointerup", soltar);
  pista.addEventListener("pointercancel", soltar);
  $$(".tl-botones button").forEach((b) => (b.onclick = () => avanzarTiempo(Number(b.dataset.dias))));
}

// Avanza día por día para que se vea el paso del tiempo; al final se pinta todo lo que pasó.
async function avanzarTiempo(n) {
  if (!n || S.avanzando) return;
  while (S.ocupado) await espera(100);
  S.avanzando = true;
  const tl = $("#timeline");
  tl.classList.add("avanzando");
  $$(".tl-botones button").forEach((b) => (b.disabled = true));
  let eventos = [], ultimo = null;
  try {
    for (let i = 0; i < n; i++) {
      const r = await api("/demo/avanzar-tiempo", { method: "POST", body: { dias: 1 } });
      eventos = eventos.concat(r.eventos_disparados || []);
      ultimo = r.reloj;
      pintarTimeline(r.reloj);
      await espera(i < 20 ? 170 : 60);
    }
  } catch (e) { toast(e.message, "error"); }
  S.avanzando = false;
  tl.classList.remove("avanzando");
  $$(".tl-botones button").forEach((b) => (b.disabled = false));
  if (ultimo) toast(eventos.length ? `${fmtDia(ultimo.ahora_iso)}: ${eventos.length} cosa${eventos.length === 1 ? "" : "s"} pasaron con el tiempo` : `${fmtDia(ultimo.ahora_iso)}: no venció nada todavía`, eventos.length ? "ok" : "info");
  await refrescar();
}

// ═════════════════════ barra de estado, panel ═════════════════════

function pintarEstado(lado, slug) {
  const ui = PERFIL_UI[slug];
  const hora = fmtHora(fechaSim());
  $(`#estado-${lado}`).innerHTML = `
    <span class="hora">${hora}</span>
    <span class="der-estado">${ui.op ? `<span class="op">${esc(ui.op)}</span>` : ""}${ico("signal", "mini")}<span class="bat"><i style="width:${ui.bateria}%" class="${ui.bateria <= 20 ? "bajo" : ""}"></i></span><span class="pct">${ui.bateria}%</span></span>`;
}

function pintarPanel() {
  const cuerpo = $("#panel-cuerpo");
  if (!S.E || !$("#panel").classList.contains("abierto")) return;
  $$("#tabs-panel button").forEach((b) => b.classList.toggle("activo", b.dataset.tab === S.panelTab));
  const E = S.E, m = E.metricas_belo;
  if (S.panelTab === "belo") {
    const tarj = (titulo, valor, nota, clase = "") => `<div class="kpi ${clase}"><small>${titulo}</small><b>${valor}</b><span>${nota}</span></div>`;
    cuerpo.innerHTML = `
      <p class="panel-intro">Lo que esta demo significa para Belo, en vivo.</p>
      <div class="kpis">
        ${tarj("Guardado en sobres", fmtUSD(m.tvl_en_bovedas_usd), "Dólares digitales que se quedan dentro de Belo", "grande")}
        ${tarj("Guardado por personas sin cuenta", fmtUSD(m.guardado_por_receptores_usd), `${m.receptores_por_link} persona${m.receptores_por_link === 1 ? "" : "s"} recibieron por link`, "grande")}
        ${tarj("Dinero que pasó por el sistema", fmtUSD(m.volumen_total_usd), "Suma de todos los aportes y sobres")}
        ${tarj("Ingresos de Belo", fmtUSD(m.ingresos_belo_usd), `${m.comision_promedio_pct.toFixed(2)} % de lo movido`)}
        ${tarj("Por cambio de moneda", fmtUSD(m.ingresos_spread_usd), "Costo de cambio de cada pago")}
        ${tarj("Por efectivo", fmtUSD(m.ingresos_comisiones_usd), "Comisión de 1 % en corresponsales")}
        ${tarj("Pasado a moneda local", fmtUSD(m.total_retirado_usd), "Retiros a Bre-B, Pix y efectivo")}
        ${tarj("Devuelto", fmtUSD(m.total_clawback_usd), "Sobres cancelados o que nadie abrió")}
        ${tarj("Cuentas Belo nuevas", String(m.nuevos_belotags), "Creadas con un toque, sin costo de adquisición")}
        ${tarj("Sobres activos", String(m.sobres_activos), "Con dinero todavía por entregar")}
      </div>
      <p class="nota">Sin costos ocultos: antes de pagar, cada persona ve cuánto paga, el costo de cambio y cuánto llega.</p>`;
  } else if (S.panelTab === "libros") {
    const filas = Object.entries(E.perfiles).map(([slug, p]) => {
      const bols = bolsillosDe(slug, p);
      const principal = bols[0];
      const nuevoPrev = {};
      const celdas = bols.map(([nombre, valor, moneda]) => {
        nuevoPrev[nombre] = valor;
        const antes = S.prev[slug]?.[nombre];
        const cambio = antes === undefined ? "" : valor > antes ? "sube" : valor < antes ? "baja" : "";
        return `<div class="bc ${cambio}"><small>${nombre}</small><b>${moneda === "USD" ? fmtUSD(valor) : fmtLocal(valor, moneda)}</b></div>`;
      }).join("");
      S.prev[slug] = nuevoPrev;
      const movs = p.movimientos.map((x) => {
        const pos = x.monto >= 0, cero = x.monto === 0;
        const monto = x.moneda === "USD" ? fmtUSD(Math.abs(x.monto)) : fmtLocal(Math.abs(x.monto), x.moneda);
        return `<li><div><span>${esc(x.descripcion)}</span><small>${fmtDiaCorto(x.creado_en)} · ${fmtHora(x.creado_en)}</small></div><b class="${cero ? "" : pos ? "pos" : "neg"}">${cero ? "" : pos ? "+" : "−"}${monto}</b></li>`;
      }).join("");
      return `<details class="libro" data-slug="${slug}" ${S.abiertos.has(slug) ? "open" : ""}>
        <summary>${avatar(slug, 28)}<span class="nom">${esc(PERSONAS[slug].nombre)}</span><span class="tot">${principal[2] === "USD" ? fmtUSD(principal[1]) : fmtLocal(principal[1], principal[2])}</span>${ico("chevDown", "mini")}</summary>
        <div class="libro-cuerpo"><div class="bolsillos-libro">${celdas}</div><ul class="movs">${movs}</ul></div></details>`;
    }).join("");
    cuerpo.innerHTML = `<p class="panel-intro">Cada persona tiene su propio libro. Ningún peso, real o dólar aparece de la nada.</p>${filas}`;
  } else if (S.panelTab === "tasas") {
    const monedas = [...MONEDAS_UI, ...MAS_MONEDAS].filter((x) => x.codigo !== "USD");
    cuerpo.innerHTML = `<ul class="tasas-lista">${monedas.map((x) => { const t = (E.tasas || {})[x.codigo]; return `<li>${bandera(x.pais, 30)}<div><b>${x.nombre}</b><small>${t ? (t.fuente === "Belo" ? "Precio de Belo" : "Simulado") : ""}</small></div><span class="num">${t ? fmtLocal(t.mid, x.codigo) : "—"}<small>por 1 USD₮</small></span></li>`; }).join("")}</ul>
      <p class="nota">Cada pago congela su precio 15 minutos. El costo de cambio es la diferencia entre el precio de compra y el de venta.</p>`;
  } else {
    cuerpo.innerHTML = `<p class="panel-intro">Lo que ha cruzado entre los dos celulares.</p>
      <ul class="red-log">${S.red.map((r) => `<li>${ico(r.direccion === "izq-der" ? "arrow" : "back", "mini")}<div><b>${esc(r.titulo)}</b>${r.detalle ? `<span>${esc(r.detalle)}</span>` : ""}<small>${fmtDiaCorto(r.hora)} · ${fmtHora(r.hora)}</small></div></li>`).join("") || `<li class="vacio-li">Todavía no ha viajado nada.</li>`}</ul>`;
  }
}

function bolsillosDe(slug, p) {
  const b = [];
  if (slug === "carlos") b.push(["Saldo Belo", p.saldo_usd, "USD"], ["En sobres y fondos", p.reservado_en_sobres_usd, "USD"], ["Recuperado", p.recuperado_vencidos_usd, "USD"]);
  else if (slug === "gladys") {
    b.push(["Sobre en USD₮", p.saldo_en_bovedas_usd, "USD"], ["Efectivo", p.saldo_efectivo_cop, "COP"]);
    if (p.tiene_cuenta_belo) b.push(["Cuenta Belo", p.saldo_usd, "USD"], ["Llave Bre-B", p.saldo_local, "COP"]);
  } else if (slug === "thiago") b.push(["Saldo Belo", p.saldo_usd, "USD"]);
  else if (slug === "intruso") b.push(["Saldo", 0, "USD"]);
  else {
    b.push([slug === "joao" ? "Banco (Pix)" : "Llave Bre-B", p.saldo_local, p.moneda_local]);
    if (p.tiene_cuenta_belo || p.saldo_usd > 0) b.push(["Cuenta Belo", p.saldo_usd, "USD"]);
  }
  return b;
}

// ═════════════════════ cabeceras de las columnas ═════════════════════

function pintarCabeceras() {
  const c = PERFIL_UI.carlos;
  $("#cab-izq").innerHTML = `
    <div class="info-card">
      <span class="tag-tu">Tu celular</span>
      <div class="cab-persona">${avatar("carlos", 64)}<div class="cab-texto"><b class="cab-nombre">Carlos</b><span class="cab-sub">$carlos.us</span></div></div>
      <p class="info-texto">${esc(c.rol)} Empieza con <b>${esc(c.empieza)}</b>.</p>
      <div class="info-sub">Qué puede hacer</div>
      <ul class="lista-info">
        <li>${ico("envelope")}<span><b>Enviar sobre</b>Manda dólares a quien sea, con o sin banco.</span></li>
        <li>${ico("users")}<span><b>Reunir fondos</b>Pide plata entre varios o divide una cuenta.</span></li>
        <li>${ico("chat")}<span><b>Mensajes</b>Habla con sus contactos y recibe avisos.</span></li>
      </ul>
    </div>`;
  pintarCabDer();
}

const ROL_CORTO = { gladys: "Mamá · sin banco ni app", valentina: "Bogotá · paga con Bre-B", joao: "Brasil · paga con Pix", thiago: "Argentina · tiene Belo", intruso: "Número desconocido" };

function pintarCabDer() {
  const ui = PERFIL_UI[S.activo];
  const filas = ORDEN_DER.map((slug) => {
    const n = S.der?.perfiles?.[slug]?.no_leidos || 0;
    const peligro = slug === "intruso";
    return `<button class="sel-contacto ${S.activo === slug ? "activo" : ""} ${peligro ? "peligro" : ""}" data-slug="${slug}" role="tab" aria-selected="${S.activo === slug}">
      <span class="av-wrap">${avatar(slug, 46)}${n ? `<i class="globo">${n}</i>` : ""}</span>
      <span class="sel-txt"><b>${esc(PERSONAS[slug].nombre)}</b><small>${esc(ROL_CORTO[slug])}</small></span>
      ${peligro ? `<span class="pill-peligro">${ico("warn", "mini")} Peligro</span>` : ""}</button>`;
  }).join("");
  $("#cab-der").innerHTML = `
    <div class="info-card">
      <div class="info-sub" style="margin-top:0">Contactos de Carlos</div>
      <p class="info-texto" style="margin-top:2px">Toca uno para ver su celular.</p>
      <div class="selector-contactos" id="panel-contactos" role="tablist" data-tour="contactos">${filas}</div>
      <div class="info-sub">${esc(PERSONAS[S.activo].completo)}</div>
      <p class="info-texto">${esc(ui.rol)} Empieza con <b>${esc(ui.empieza)}</b>.</p>
    </div>`;
}

// ═════════════════════ dock y vistas comunes ═════════════════════

function noLeidosApp(slug, app) {
  const p = perfil(slug);
  if (app === "mensajes") return p.mensajes.filter((m) => !m.leido && !(slug === "carlos" && m.canal === "BELO_PUSH")).length;
  if (app === "belo" && slug === "carlos") return p.mensajes.filter((m) => !m.leido && m.canal === "BELO_PUSH").length;
  return 0;
}

function htmlDock(slug, activa) {
  return PERFIL_UI[slug].apps.map((a) => {
    const d = APPS[a];
    const n = noLeidosApp(slug, a);
    return `<button class="dock-app ${activa === a ? "activo" : ""}" data-acc="dock" data-app="${a}" data-tour="app-${a}" aria-label="${d.nombre}">
      <span class="icono-app" style="background:${d.color};${d.texto ? `color:${d.texto}` : ""}">${d.icono ? ico(d.icono) : "<em>b</em>"}${n ? `<i class="globo">${n}</i>` : ""}</span><span class="rotulo-app">${d.nombre}</span></button>`;
  }).join("");
}

const pantallaApp = (cab, cuerpo, extra = "") => `<div class="app"><div class="app-cab">${cab}</div><div class="app-cuerpo">${cuerpo}</div>${extra}</div>`;

function pintarConScroll(clave, cont, vista) {
  const previo = S.claveVista[clave];
  const cuerpo = $(".app-cuerpo", cont);
  const scrollAntes = cuerpo ? cuerpo.scrollTop : 0;
  const mismo = previo && previo.id === vista.vista;
  cont.innerHTML = vista.html;
  const nuevo = $(".app-cuerpo", cont);
  if (nuevo) {
    if (vista.abajo) nuevo.scrollTop = nuevo.scrollHeight;
    else if (mismo) nuevo.scrollTop = scrollAntes;
  }
  S.claveVista[clave] = { id: vista.vista };
}

// ═════════════════════ MENSAJES (los dos lados) ═════════════════════

function construirHilos(slug) {
  const p = perfil(slug);
  const hilos = new Map();
  const get = (key, base) => { if (!hilos.has(key)) hilos.set(key, { key, items: [], ...base }); return hilos.get(key); };
  for (const m of p.mensajes) {
    if (slug === "carlos" && m.canal === "BELO_PUSH") continue;
    get(m.de ? `p:${m.de}` : `s:${m.remitente_nombre}`, m.de ? { tipo: "persona", con: m.de } : { tipo: "sistema", nombre: m.remitente_nombre }).items.push({ ...m, mio: false });
  }
  for (const m of p.enviados) get(`p:${m.para}`, { tipo: "persona", con: m.para }).items.push({ ...m, mio: true });
  if (slug === "intruso" && S.lab.sim) {
    const nom = "Interceptado · SMS de Doña Gladys";
    for (const m of S.E.perfiles.gladys.mensajes.filter((x) => x.canal === "SMS_OTP")) get(`s:${nom}`, { tipo: "sistema", nombre: nom }).items.push({ ...m, mio: false, leido: true });
  }
  const abierto = S.hilo[slug];
  if (abierto && !hilos.has(abierto) && abierto.startsWith("p:")) get(abierto, { tipo: "persona", con: abierto.slice(2) });
  for (const h of hilos.values()) {
    h.items.sort((a, b) => a.id - b.id);
    h.ultimo = h.items[h.items.length - 1] || null;
    h.noLeidos = h.items.filter((x) => !x.mio && !x.leido).length;
  }
  return [...hilos.values()].sort((a, b) => (b.ultimo?.id ?? Infinity) - (a.ultimo?.id ?? Infinity));
}

const nombreHilo = (slug, h) => (h.tipo === "persona" ? nombreDe(slug, h.con) : h.nombre);
function avatarHilo(h, px = 40) {
  if (h.tipo === "persona") return avatar(h.con, px);
  if (h.nombre === "Belo") return avatarBelo(px);
  return `<span class="avatar" style="width:${px}px;height:${px}px;background:#0f766e">${ico("bank")}</span>`;
}

function ticks(m) {
  const dest = estadoDe(m.para).perfiles[m.para];
  const enDestino = dest?.mensajes.find((x) => x.id === m.id);
  if (!enDestino) return `<span class="ticks">${ico("check")}</span>`;
  return `<span class="ticks ${enDestino.leido ? "leido" : ""}">${ico("checks")}</span>`;
}

function etiquetaLink(url) {
  return url.startsWith("/a/") ? ["Aportar", "users"] : ["Abrir el sobre", "envelope"];
}

function htmlBurbuja(slug, m, puedeAbrir) {
  const [tit, icono] = m.url_accion ? etiquetaLink(m.url_accion) : ["", ""];
  const v = S.verif[m.id];
  const verificable = !m.mio && m.de === "intruso";
  return `<div class="burbuja ${m.mio ? "mio" : "otro"}">
    ${m.codigo_otp ? `<div class="codigo-sms">${esc(m.codigo_otp)}</div>` : ""}
    <div class="txt">${esc(m.texto)}</div>
    ${m.codigo_otp && puedeAbrir ? `<button class="tarjeta-link" data-acc="usar-codigo" data-token="${esc(m.sobre_token || "")}" data-codigo="${esc(m.codigo_otp)}">${ico("lock")}<span><b>Usar este código</b></span>${ico("chev", "mini")}</button>` : ""}
    ${m.url_accion ? `<button class="tarjeta-link ${puedeAbrir ? "" : "sin-accion"}" ${puedeAbrir ? `data-acc="abrir" data-url="${esc(m.url_accion)}"` : "tabindex=\"-1\""}>${ico(icono)}<span><b>${tit}</b><small>${esc(location.host + m.url_accion)}</small></span>${puedeAbrir ? ico("chev", "mini") : ""}</button>` : ""}
    ${verificable ? `<button class="verificar-msg" data-acc="verificar-msg" data-id="${m.id}">${ico("shield", "mini")} Verificar este mensaje</button>` : ""}
    ${v ? htmlResultadoEstafa(v) : ""}
    <div class="meta">${fmtHora(m.creado_en)}${m.mio ? ticks(m) : ""}</div>
  </div>`;
}

function htmlResultadoEstafa(v) {
  const titulo = { alto: "Muy probable estafa", medio: "Ten cuidado", bajo: "Sin señales claras" }[v.nivel];
  return `<div class="resultado-estafa ${v.nivel}"><b>${titulo}</b>${v.razones.length ? `<ul>${v.razones.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}<div>${esc(v.consejo)}</div></div>`;
}

async function verificarMensaje(id) {
  const m = todosMensajes(S.E).find((x) => x.id === Number(id));
  if (!m) return;
  try { S.verif[m.id] = await api("/asistente/estafa", { method: "POST", body: { texto: m.texto } }); } catch (e) { toast(e.message, "error"); }
  pintarIzq(); pintarDer();
}

function htmlMensajes(slug, puedeAbrir) {
  const hilos = construirHilos(slug);
  const abierto = S.hilo[slug];
  if (abierto) {
    const h = hilos.find((x) => x.key === abierto) || { key: abierto, tipo: "persona", con: abierto.slice(2), items: [] };
    return { vista: `msg:${slug}:${abierto}`, abajo: true, html: vistaConversacion(slug, h, puedeAbrir) };
  }
  const filas = hilos.map((h) => {
    const u = h.ultimo;
    const hoy = u && claveDia(u.creado_en) === claveDia(fechaSim());
    return `<button class="hilo ${h.noLeidos ? "con-nuevos" : ""}" data-acc="hilo" data-hilo="${esc(h.key)}">
      ${avatarHilo(h, 44)}
      <div class="hilo-medio"><div class="hilo-fila"><b>${esc(nombreHilo(slug, h))}</b><small>${u ? (hoy ? fmtHora(u.creado_en) : fmtDiaCorto(u.creado_en)) : ""}</small></div>
        <div class="hilo-fila"><span class="previa">${u?.mio ? `<span class="ticks-mini">${ico("check", "mini")}</span>` : ""}${esc(u ? u.texto : "Sin mensajes")}</span>${h.noLeidos ? `<i class="globo">${h.noLeidos}</i>` : ""}</div></div></button>`;
  }).join("");
  const cab = `<div class="cab-app"><b>Mensajes</b><button class="btn-icono" data-acc="chat-nuevo" aria-label="Nuevo mensaje">${ico("plus")}</button></div>`;
  return { vista: `msg:${slug}:lista`, abajo: false, html: pantallaApp(cab, filas ? `<div class="lista-hilos">${filas}</div>` : `<div class="vacio">Sin mensajes todavía.<br>Cuando alguien te escriba, aparece aquí.</div>`) };
}

function vistaConversacion(slug, h, puedeAbrir) {
  let dia = "";
  const cuerpo = h.items.map((m) => {
    const d = claveDia(m.creado_en);
    const sep = d !== dia ? `<div class="sep-dia"><span>${d === claveDia(fechaSim()) ? "Hoy" : fmtDia(m.creado_en)}</span></div>` : "";
    dia = d;
    return sep + htmlBurbuja(slug, m, puedeAbrir);
  }).join("");
  const tel = h.tipo === "persona" ? fmtTel((S.E.perfiles[h.con] || {}).telefono) : "Mensajes automáticos";
  const cab = `<div class="cab-app cab-chat"><button class="btn-icono" data-acc="hilo-volver" aria-label="Volver">${ico("back")}</button>${avatarHilo(h, 34)}<div class="cab-chat-txt"><b>${esc(nombreHilo(slug, h))}</b><small>${esc(tel)}</small></div></div>`;
  const clave = `${slug}|${h.key}`;
  const pie = h.tipo === "persona"
    ? `<form class="compositor" data-slug="${slug}" data-para="${esc(h.con)}"><input name="texto" autocomplete="off" placeholder="Escribe un mensaje" value="${esc(S.borrador[clave] || "")}"><button class="btn-icono enviar" type="submit" aria-label="Enviar">${ico("send")}</button></form>`
    : `<div class="solo-lectura">No puedes responder a este número</div>`;
  return pantallaApp(cab, `<div class="chat">${cuerpo || `<div class="vacio chico">Escribe el primer mensaje.</div>`}</div>`, pie);
}

function marcarLeidosAbiertos(slug) {
  const h = construirHilos(slug).find((x) => x.key === S.hilo[slug]);
  if (!h || !h.noLeidos) return;
  const clave = `${slug}|${h.key}`;
  if (S.leyendo === clave) return;
  S.leyendo = clave;
  setTimeout(async () => {
    try {
      await api("/demo/leer", { method: "POST", body: h.tipo === "persona" ? { slug, de_slug: h.con } : { slug, sistema: h.nombre } });
      for (const est of [S.E, S.izq, S.der]) {
        for (const m of est?.perfiles?.[slug]?.mensajes || []) {
          if (h.tipo === "persona" ? m.de === h.con : !m.de && m.remitente_nombre === h.nombre) m.leido = true;
        }
        const p = est?.perfiles?.[slug];
        if (p) p.no_leidos = p.mensajes.filter((m) => !m.leido).length;
      }
      S.firma = "";
      pintarIzq(); pintarDer(); pintarCabDer();
    } catch {} finally { S.leyendo = null; }
  }, 700);
}

async function enviarChat(form) {
  const slug = form.dataset.slug, para = form.dataset.para;
  const texto = form.texto.value.trim();
  if (!texto) return;
  delete S.borrador[`${slug}|p:${para}`];
  form.texto.value = "";
  try {
    await api("/demo/chat", { method: "POST", body: { de: slug, a: para, texto } });
    await refrescar({ actor: slug });
  } catch (e) { toast(e.message, "error"); }
}

function restaurarFoco(previo, slug) {
  const input = $(`#pantalla-${slug === "carlos" ? "izq" : "der"} .compositor input`);
  if (input && previo) { input.focus(); const n = input.value.length; input.setSelectionRange(n, n); }
}

// ═════════════════════ celular derecho ═════════════════════

function pintarDer() {
  if (!S.der) return;
  const slug = S.activo;
  const ui = PERFIL_UI[slug], p = perfil(slug);
  const tel = $("#tel-der");
  tel.dataset.modelo = ui.modelo;
  tel.style.setProperty("--marco", ui.marco);
  $("#pantalla-der").className = `pantalla tema-${slug}`;
  pintarCabDer();
  pintarEstado("der", slug);
  const app = S.appDer[slug];
  $("#dock-der").innerHTML = htmlDock(slug, app);
  const vista = $("#vista-der"), marcos = $("#marcos-der");
  $$(".navegador-perfil", marcos).forEach((n) => (n.style.display = "none"));
  if (app === "navegador" && S.url[slug]) {
    vista.style.display = "none";
    marcos.style.display = "flex";
    let nav = $(`#nav-${slug}`);
    if (!nav) {
      nav = document.createElement("div");
      nav.id = `nav-${slug}`;
      nav.className = "navegador-perfil";
      nav.innerHTML = `<div class="barra-url"><button data-acc="recargar" aria-label="Recargar">${ico("refresh")}</button><span class="url"></span></div>`;
      const iframe = document.createElement("iframe");
      iframe.className = "marco-web";
      iframe.title = `Navegador de ${PERSONAS[slug].nombre}`;
      nav.appendChild(iframe);
      marcos.appendChild(nav);
      $("[data-acc=recargar]", nav).onclick = () => { iframe.src = iframe.src; };
    }
    const iframe = $("iframe", nav);
    const destino = `${S.url[slug]}?actor=${slug}&embed=1`;
    if (iframe.dataset.ruta !== destino) { iframe.dataset.ruta = destino; iframe.src = destino; }
    $(".url", nav).textContent = `${location.host}${S.url[slug]}`;
    nav.style.display = "flex";
  } else {
    marcos.style.display = "none";
    vista.style.display = "";
    const foco = document.activeElement?.closest?.("#pantalla-der .compositor") ? document.activeElement : null;
    let html;
    if (app === "mensajes") html = htmlMensajes(slug, true);
    else if (app === "navegador") html = { vista: `nav:${slug}`, html: vistaNavegadorVacio(slug, p) };
    else if (app === "laboratorio") html = { vista: `lab:${slug}`, html: vistaLaboratorio() };
    else html = { vista: `bill:${slug}`, html: vistaBilletera(slug, p) };
    pintarConScroll(`der:${slug}`, vista, html);
    restaurarFoco(foco, slug);
    if (app === "mensajes") marcarLeidosAbiertos(slug);
  }
  $("#overlay-der").innerHTML = htmlHoja("der");
}

function listaLinks(p) {
  const sobres = (p.sobres_para_mi || []).map((l) => `<button class="tarjeta-link suelta" data-acc="abrir" data-url="/s/${l.token_reclamo}">${ico("envelope")}<span><b>${esc(l.titulo || "Sobre")}</b><small>de ${esc(l.remitente)} · ${(ESTADOS[l.estado] || [l.estado])[0]}</small></span>${ico("chev", "mini")}</button>`);
  const fondos = (p.fondos_para_mi || []).map((l) => `<button class="tarjeta-link suelta" data-acc="abrir" data-url="/a/${l.token_aporte}">${ico("users")}<span><b>${esc(l.titulo || "Fondo")}</b><small>de ${esc(l.remitente)}${l.cuota_usd != null ? ` · te toca ${fmtUSD(l.cuota_usd)}` : ""}</small></span>${ico("chev", "mini")}</button>`);
  return sobres.length || fondos.length ? `<div class="seccion-t">A mi nombre</div>${sobres.join("")}${fondos.join("")}` : "";
}

function vistaNavegadorVacio(slug, p) {
  return pantallaApp(`<div class="cab-app"><b>Navegador</b></div>`, `<div class="vacio">No hay ninguna página abierta.<br>Toca un link en tus mensajes.</div>${listaLinks(p)}`);
}

function vistaBilletera(slug, p) {
  const ui = PERFIL_UI[slug];
  const tarj = [];
  const belo = p.tiene_cuenta_belo ? `<div class="cuenta"><div class="fila entre"><b>Belo</b><span class="pill pill-violeta">${esc(p.belotag)}</span></div><div class="monto">${fmtUSD(p.saldo_usd)}<small>USD₮</small></div><div class="tenue chico">Entre cuentas Belo no hay comisión.</div></div>` : "";
  if (slug === "joao") tarj.push(`<div class="cuenta"><div class="fila entre"><b>${ui.banco}</b><span class="pill pill-verde">BRL</span></div><div class="monto">${fmtLocal(p.saldo_local, "BRL")}</div><div class="tenue chico">Chave Pix ${esc(p.identificador_riel || "")}</div></div>`, belo);
  else if (slug === "valentina") tarj.push(`<div class="cuenta"><div class="fila entre"><b>${ui.banco}</b><span class="pill pill-naranja">COP</span></div><div class="monto">${fmtLocal(p.saldo_local, "COP")}</div><div class="tenue chico">Llave ${esc(p.identificador_riel || "")}</div></div>`, belo);
  else if (slug === "thiago") tarj.push(belo);
  else if (slug === "gladys") {
    tarj.push(`<div class="cuenta destaca"><div class="fila entre"><b>Mi sobre en dólares</b><span class="pill pill-verde">USD₮</span></div><div class="monto">${fmtUSD(p.saldo_en_bovedas_usd)}<small>USD₮</small></div><div class="tenue chico">Aprox. ${fmtLocal(aLocal(p.saldo_en_bovedas_usd, "COP"), "COP")}. Lo liberado no vence.</div></div>`,
      `<div class="cuenta"><div class="fila entre"><b>Efectivo retirado</b><span class="pill pill-amarillo">COP</span></div><div class="monto">${fmtLocal(p.saldo_efectivo_cop, "COP")}</div>${(p.pines_efectivo || []).map((r) => `<div class="fila entre chico" style="margin-top:6px"><span class="codigo-seguridad">${esc(r.pin_efectivo)}</span><span>${fmtLocal(r.monto_local_entregado, "COP")}</span></div>`).join("")}</div>`);
    if (belo) tarj.push(belo, `<div class="cuenta"><div class="fila entre"><b>Mi llave Bre-B</b><span class="pill pill-naranja">COP</span></div><div class="monto">${fmtLocal(p.saldo_local, "COP")}</div><div class="tenue chico">${esc(p.identificador_riel || "")}</div></div>`);
  } else tarj.push(`<div class="cuenta"><b>Sin cuentas</b><div class="monto">$0</div><div class="tenue chico">Si le reenvían un link, el código de seguridad no le llega a esta persona.</div></div>`);
  return pantallaApp(`<div class="cab-app"><b>${esc(ui.banco || "Billetera")}</b></div>`, `<div class="cuentas">${tarj.join("")}</div>${listaLinks(p)}`);
}

function conectarDer() {
  $("#cab-der").addEventListener("click", (ev) => {
    const t = ev.target.closest("[data-slug]");
    if (t) cambiarPerfil(t.dataset.slug);
  });
  const pant = $("#pantalla-der");
  pant.addEventListener("click", (ev) => {
    const el = ev.target.closest("[data-acc]");
    if (!el) return;
    const slug = S.activo;
    switch (el.dataset.acc) {
      case "dock": S.appDer[slug] = el.dataset.app; return pintarDer();
      case "hilo": S.hilo[slug] = el.dataset.hilo; return pintarDer();
      case "hilo-volver": S.hilo[slug] = null; return pintarDer();
      case "chat-nuevo": S.hoja = { lado: "der", tipo: "nuevo-chat", slug }; return pintarDer();
      case "chat-con": S.hoja = null; S.hilo[slug] = `p:${el.dataset.slug}`; return pintarDer();
      case "cerrar-hoja": S.hoja = null; return pintarDer();
      case "abrir": return abrirLink(slug, el.dataset.url);
      case "usar-codigo": return usarCodigo(slug, el.dataset.token, el.dataset.codigo);
      case "verificar-msg": return verificarMensaje(el.dataset.id);
      default: if (el.dataset.acc.startsWith("lab-")) return accionLab(el);
    }
  });
  pant.addEventListener("input", (ev) => {
    if (ev.target.closest(".compositor")) S.borrador[`${S.activo}|${S.hilo[S.activo]}`] = ev.target.value;
  });
  pant.addEventListener("submit", (ev) => {
    if (ev.target.classList.contains("compositor")) { ev.preventDefault(); enviarChat(ev.target); }
  });
}

// El celular gira y aparece el otro.
async function cambiarPerfil(slug) {
  if (slug === S.activo) { pintarDer(); return; }
  S.activo = slug;
  S.hoja = null;
  pintarCabDer();
  const tel = $("#tel-der");
  const giro = tel.animate([
    { transform: "perspective(1100px) rotateY(0) translateX(0) scale(1)", opacity: 1, offset: 0 },
    { transform: "perspective(1100px) rotateY(-80deg) translateX(40px) scale(.96)", opacity: 0, offset: 0.42 },
    { transform: "perspective(1100px) rotateY(80deg) translateX(-40px) scale(.96)", opacity: 0, offset: 0.43 },
    { transform: "perspective(1100px) rotateY(0) translateX(0) scale(1)", opacity: 1, offset: 1 },
  ], { duration: 520, easing: "ease-in-out" });
  await espera(225);
  pintarDer();
  await giro.finished.catch(() => {});
}

function abrirLink(slug, url) {
  S.url[slug] = url;
  S.appDer[slug] = "navegador";
  pintarDer();
}

function usarCodigo(slug, token, codigo) {
  S.otpPendiente[slug] = { token, codigo };
  if (token) {
    const ruta = `/s/${token}`;
    if (S.url[slug] !== ruta) return abrirLink(slug, ruta);
    S.appDer[slug] = "navegador";
    pintarDer();
  }
  entregarOtp(slug);
}

function entregarOtp(slug) {
  const pend = S.otpPendiente[slug];
  const iframe = $(`#nav-${slug} iframe`);
  if (!pend || !iframe) return;
  iframe.contentWindow.postMessage({ fuente: "simulador", tipo: "autocompletar-otp", codigo: pend.codigo, token: pend.token }, location.origin);
  delete S.otpPendiente[slug];
}

async function reiniciarDemo() {
  try {
    await api("/demo/reset", { method: "POST" });
    for (const k of Object.keys(S.url)) delete S.url[k];
    $$(".navegador-perfil").forEach((n) => n.remove());
    ORDEN_DER.forEach((x) => { S.appDer[x] = "mensajes"; });
    Object.assign(S, { E: null, visto: 0, prev: {}, firma: "", vistaIzq: "inicio", appIzq: "belo", hilo: {}, borrador: {}, hoja: null, red: [], claveVista: {}, verif: {}, lab: { pasos: {}, corriendo: null }, activo: "valentina" });
    reiniciarFormularios();
    await refrescar();
  } catch (e) { toast(e.message, "error"); }
}

async function reiniciar() {
  if (!confirm("¿Reiniciar la demo? Se borran sobres y mensajes y todos vuelven a sus saldos iniciales (día 1).")) return;
  await reiniciarDemo();
  toast("Demo reiniciada: día 1", "ok");
}

// ═════════════════════ mensajes desde las páginas dentro de los celulares ═════════════════════

const ETIQUETA_ACCION = {
  aporte: (d) => ({ icono: "users", titulo: `Aporte de ${fmtUSD(d.neto)}`, detalle: d.ruta }),
  retiro: (d) => ({ icono: "wallet", titulo: `Retiro de ${fmtUSD(d.monto)}`, detalle: d.ruta }),
  otp: (d) => ({ icono: "lock", titulo: `SMS con código a ${d.mascara}`, detalle: d.ajeno ? "No le llega a quien lo pidió" : "Solo al celular que fijó quien envió" }),
};

window.addEventListener("message", async (ev) => {
  if (ev.origin !== location.origin || ev.data?.fuente !== "belo-sobre") return;
  const { accion: acc, actor } = ev.data;
  if (acc === "listo") return entregarOtp(actor);
  if (acc === "abrir-mensajes") { S.appDer[actor] = "mensajes"; return pintarDer(); }
  const etq = ETIQUETA_ACCION[acc]?.(ev.data);
  const etiquetas = {};
  if (etq) { if (acc === "otp") etiquetas.der = etq; else etiquetas.izq = etq; }
  await refrescar({ actor, etiquetas });
});

// ═════════════════════ menús y arranque ═════════════════════

async function iniciar() {
  $("#btn-panel").innerHTML = `${ico("chart")}<span>Panel</span>`;
  $("#btn-recorridos").innerHTML = `${ico("play")}<span>¡Pruébame!</span>${ico("chevDown", "mini")}`;
  $("#reiniciar").innerHTML = `${ico("refresh")}<span>Reiniciar</span>`;
  $("#cerrar-panel").innerHTML = ico("close");
  pintarCabeceras();
  conectarIzq();
  conectarDer();
  conectarTimeline();
  conectarTours();
  $("#reiniciar").onclick = reiniciar;

  const panel = $("#panel");
  const alternar = (abrir) => {
    panel.classList.toggle("abierto", abrir);
    panel.setAttribute("aria-hidden", String(!abrir));
    $("#btn-panel").setAttribute("aria-expanded", String(abrir));
    $("#btn-panel").classList.toggle("activo", abrir);
    ajustar();
    if (abrir) pintarPanel();
  };
  $("#btn-panel").onclick = () => alternar(!panel.classList.contains("abierto"));
  $("#cerrar-panel").onclick = () => alternar(false);
  $("#tabs-panel").addEventListener("click", (ev) => { const t = ev.target.closest("[data-tab]"); if (t) { S.panelTab = t.dataset.tab; pintarPanel(); } });
  $("#panel-cuerpo").addEventListener("toggle", (ev) => {
    const d = ev.target.closest?.("details.libro");
    if (d) d.open ? S.abiertos.add(d.dataset.slug) : S.abiertos.delete(d.dataset.slug);
  }, true);

  window.addEventListener("resize", ajustar);
  ajustar();
  cargarBasePublica();
  await refrescar();
  ajustar();
  try { if (!sessionStorage.getItem("enbelope_intro")) { sessionStorage.setItem("enbelope_intro", "1"); setTimeout(() => iniciarTour("intro"), 500); } } catch {}
  setInterval(() => { if (!S.ocupado && !S.avanzando && !document.hidden && !TOUR.activo) refrescar(); }, 3000);
}
