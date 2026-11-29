// Orquestador del escenario: celular de Carlos (izquierda, un celular normal con la app Belo instalada),
// red entre los dos con un retraso de 1,4 s y los celulares de los contactos (derecha).
// Toda la plata vive en el backend: aquí solo se pinta /demo/estado y se anima lo que cambió.

const DELAY_RED_MS = 1400;
const $ = (sel, raiz = document) => raiz.querySelector(sel);
const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];
const espera = (ms) => new Promise((r) => setTimeout(r, ms));

// ───────── cómo es cada celular ─────────

const PERFIL_UI = {
  carlos: {
    op: "Belo Móvil", bateria: 84, modelo: "isla", apps: ["mensajes", "belo"],
    rol: "Vive fuera de Colombia. Tiene la app de Belo instalada.", empieza: "$500.00 USD₮ en su cuenta Belo",
  },
  thiago: {
    op: "Vivo", bateria: 62, modelo: "notch", apps: ["mensajes", "navegador", "billetera"], banco: "MeuBanco",
    rol: "Amigo en São Paulo. No tiene cuenta Belo: paga con Pix desde su banco.", empieza: "R$ 1.500,00 en su banco",
  },
  valentina: {
    op: "Claro", bateria: 91, modelo: "punch", apps: ["mensajes", "navegador", "billetera"], banco: "Billetera Bre-B",
    rol: "Amiga en Bogotá. No tiene cuenta Belo: paga con su llave Bre-B @vale310.", empieza: "$800.000 COP en su billetera",
  },
  martin: {
    op: "Personal", bateria: 47, modelo: "punch-izq", apps: ["mensajes", "navegador", "billetera"], banco: "Belo",
    rol: "Amigo en Buenos Aires. Ya tiene cuenta Belo ($martin.ar).", empieza: "$150.00 USD₮ en su cuenta Belo",
  },
  mama_rosa: {
    op: "Tigo", bateria: 23, modelo: "viejo", apps: ["mensajes", "navegador", "billetera"], banco: "Mi dinero",
    rol: "Mamá de Carlos, en Cali. Nunca tuvo banco ni app: usa WhatsApp y el navegador.", empieza: "$20.000 COP en su llave Bre-B",
  },
  intruso: {
    op: "", bateria: 15, modelo: "notch", apps: ["mensajes", "navegador", "billetera"], banco: "Sin cuentas",
    rol: "Un número que no está en los contactos de Carlos.", empieza: "Sin saldo ni cuentas",
  },
};
const ORDEN_DER = ["thiago", "valentina", "martin", "mama_rosa", "intruso"];
const CONTACTOS = {
  carlos: ["mama_rosa", "valentina", "thiago", "martin", "intruso"],
  thiago: ["carlos", "valentina", "mama_rosa"],
  valentina: ["carlos", "thiago", "mama_rosa", "martin"],
  martin: ["carlos"],
  mama_rosa: ["carlos", "valentina", "thiago"],
  intruso: [],
};
const APPS = {
  mensajes: { nombre: "Mensajes", icono: "chat", color: "#1fa855" },
  belo: { nombre: "Belo", icono: null, color: "linear-gradient(135deg,#7c3aed,#00b37a)" },
  navegador: { nombre: "Navegador", icono: "globe", color: "#2f6fed" },
  billetera: { nombre: "Billetera", icono: "wallet", color: "#e08a1e" },
};
const DESCRIPCIONES = {
  DIVIDIR: "Pagos conjuntos. Por ejemplo, dividir los gastos de una comida o comprar algo entre todos. Al llegar a la meta, la plata entra a tu saldo.",
  JUNTAR: "Varios ponen y el dinero queda guardado en dólares (USD₮) para otra persona. Por ejemplo, un regalo o ayuda para la familia.",
};

const S = {
  E: null, // último /demo/estado
  izq: null, // lo que muestra el celular izquierdo (llega con retraso de red)
  der: null,
  activo: "valentina",
  appIzq: "belo",
  appDer: { thiago: "mensajes", valentina: "mensajes", martin: "mensajes", mama_rosa: "mensajes", intruso: "mensajes" },
  vistaIzq: "inicio", // inicio | vaca | sobre
  hilo: {}, // slug -> clave del hilo abierto
  borrador: {}, // "slug|hilo" -> texto sin enviar
  foco: null, // "slug|hilo" si el compositor tenía el foco
  url: {}, // slug -> ruta abierta en su navegador
  otpPendiente: {},
  hoja: null, // { lado, tipo, ... } hoja inferior dentro de un celular
  visto: 0,
  ocupado: false,
  firma: "",
  prev: {},
  abiertos: new Set(["carlos"]),
  panelTab: "belo",
  red: [],
  claveVista: {},
};
const F = formularioBase();

function formularioBase() {
  return {
    proposito: "DIVIDIR", titulo: "", mensaje: "", meta: 90, inicial: 30, monto: 100,
    invitar: ["thiago", "valentina", "martin"], venceDias: 3,
    dest: "mama_rosa", destOtro: "", entrega: "SEMANAL", semanas: 4, gracia: 7, recordatorio: true,
  };
}

const estadoDe = (slug) => (slug === "carlos" ? S.izq : S.der) || S.E;
const perfil = (slug) => estadoDe(slug).perfiles[slug];
const tokCarlos = () => S.E?.perfiles?.carlos?.token_sesion_demo;
const fechaSim = () => S.E?.reloj?.ahora_iso || new Date().toISOString();
const sumarDias = (iso, d) => new Date(new Date(iso).getTime() + d * 86400000).toISOString();

function nombreDe(duenio, otro) {
  if (otro === "carlos") return duenio === "carlos" ? "Tú" : "Carlos";
  if (duenio === "carlos" && otro === "intruso") return fmtTel(S.E.perfiles.intruso.telefono);
  return PERSONAS[otro]?.nombre || otro;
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
    E.sobres.map((s) => [s.id, s.estado, s.total_recaudado_usd, s.boveda, s.tramos.map((t) => t.estado)]),
  ]);
}

function etiquetaMensajes(msgs) {
  const m = msgs[msgs.length - 1];
  const destinos = [...new Set(msgs.map((x) => nombreDe("carlos", x.slug)))].join(", ");
  const corto = m.texto.length > 64 ? m.texto.slice(0, 62) + "…" : m.texto;
  const icono = m.canal === "SMS_OTP" ? "lock" : m.canal === "BANCO_PUSH" ? "bank" : m.canal === "BELO_PUSH" ? "bell" : "chat";
  return { icono, titulo: `${destinos}`, detalle: corto };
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

    // ¿Cruza la red? Un mensaje entre personas del mismo lado no cruza; los avisos de Belo sí (salvo los que Carlos provoca él mismo).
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

// ═════════════════════ barra superior, reloj y panel ═════════════════════

function pintarBarraSuperior(E) {
  $("#fecha-hoy").textContent = fmtDia(E.reloj.ahora_iso);
  $("#fecha-dia").textContent = `Día ${E.reloj.dia} · Semana ${E.reloj.semana}`;
  actualizarSlider();
  pintarEstado("izq", "carlos");
  pintarEstado("der", S.activo);
}

function actualizarSlider() {
  const sl = $("#slider-dias");
  const n = Number(sl.value);
  const base = fechaSim();
  $("#slider-txt").textContent = n === 0 ? "Hoy" : n === 1 ? `Mañana · ${fmtDia(sumarDias(base, 1))}` : `${fmtDia(sumarDias(base, n))} · en ${n} días`;
  $("#ir").disabled = n === 0;
  sl.style.setProperty("--p", `${(n / Number(sl.max)) * 100}%`);
}

function pintarEstado(lado, slug) {
  const ui = PERFIL_UI[slug];
  const hora = fmtHora(fechaSim());
  $(`#estado-${lado}`).innerHTML = `
    <span class="hora">${hora}</span>
    <span class="der-estado">${ui.op ? `<span class="op">${esc(ui.op)}</span>` : ""}${ico("signal", "mini")}<span class="bat"><i style="width:${ui.bateria}%" class="${ui.bateria <= 20 ? "bajo" : ""}"></i></span><span class="pct">${ui.bateria}%</span></span>`;
}

function pintarPanel() {
  const cuerpo = $("#panel-cuerpo");
  if (!S.E) return;
  $$("#tabs-panel button").forEach((b) => b.classList.toggle("activo", b.dataset.tab === S.panelTab));
  const E = S.E, m = E.metricas_belo;
  if (S.panelTab === "belo") {
    const tarj = (titulo, valor, nota, clase = "") => `<div class="kpi ${clase}"><small>${titulo}</small><b>${valor}</b><span>${nota}</span></div>`;
    cuerpo.innerHTML = `
      <p class="panel-intro">Lo que esta demo significa para Belo, en vivo.</p>
      <div class="kpis">
        ${tarj("Guardado en bóvedas", fmtUSD(m.tvl_en_bovedas_usd), "Dólares digitales que se quedan dentro de Belo", "grande")}
        ${tarj("Guardado por personas sin cuenta", fmtUSD(m.guardado_por_receptores_usd), `${m.receptores_por_link} persona${m.receptores_por_link === 1 ? "" : "s"} recibieron por link`, "grande")}
        ${tarj("Dinero que pasó por el sistema", fmtUSD(m.volumen_total_usd), "Suma de todos los aportes y sobres")}
        ${tarj("Ingresos de Belo", fmtUSD(m.ingresos_belo_usd), `${m.comision_promedio_pct.toFixed(2)} % de lo movido`)}
        ${tarj("Por cambio de moneda", fmtUSD(m.ingresos_spread_usd), "Spread de 0,8 % en Bre-B y Pix")}
        ${tarj("Por efectivo", fmtUSD(m.ingresos_comisiones_usd), "Comisión de 1 % en corresponsales")}
        ${tarj("Pasado a moneda local", fmtUSD(m.total_retirado_usd), "Retiros a Bre-B, Pix y efectivo")}
        ${tarj("Devuelto a quienes enviaron", fmtUSD(m.total_clawback_usd), "Cuotas y vacas que vencieron")}
        ${tarj("Nuevas cuentas Belo", String(m.nuevos_belotags), "Creadas con un toque, sin costo de adquisición")}
        ${tarj("Sobres activos", String(m.sobres_activos), "Con dinero todavía por entregar")}
      </div>
      <p class="nota">Sin costos ocultos: antes de pagar, cada persona ve cuánto paga, la comisión y cuánto llega.</p>`;
  } else if (S.panelTab === "libros") {
    const prevTodos = S.prev;
    const filas = Object.entries(E.perfiles).map(([slug, p]) => {
      const bols = bolsillosDe(slug, p);
      const principal = bols[0];
      const nuevoPrev = {};
      const celdas = bols.map(([nombre, valor, moneda]) => {
        nuevoPrev[nombre] = valor;
        const antes = prevTodos[slug]?.[nombre];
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
        <summary>${avatar(slug, 28)}<span class="nom">${esc(slug === "carlos" ? "Carlos" : PERSONAS[slug].nombre)}</span><span class="tot">${principal[2] === "USD" ? fmtUSD(principal[1]) : fmtLocal(principal[1], principal[2])}</span>${ico("chevDown", "mini")}</summary>
        <div class="libro-cuerpo"><div class="bolsillos-libro">${celdas}</div><ul class="movs">${movs}</ul></div></details>`;
    }).join("");
    cuerpo.innerHTML = `<p class="panel-intro">Cada persona tiene su propio libro. Ningún peso, real o dólar aparece de la nada.</p>${filas}`;
  } else {
    cuerpo.innerHTML = `<p class="panel-intro">Lo que ha cruzado entre los dos celulares.</p>
      <ul class="red-log">${S.red.map((r) => `<li>${ico(r.direccion === "izq-der" ? "arrow" : "back", "mini")}<div><b>${esc(r.titulo)}</b>${r.detalle ? `<span>${esc(r.detalle)}</span>` : ""}<small>${fmtDiaCorto(r.hora)} · ${fmtHora(r.hora)}</small></div></li>`).join("") || `<li class="vacio-li">Todavía no ha viajado nada.</li>`}</ul>`;
  }
}

function bolsillosDe(slug, p) {
  const b = [];
  if (slug === "carlos") b.push(["Saldo Belo", p.saldo_usd, "USD"], ["En sobres y vacas", p.reservado_en_sobres_usd, "USD"], ["Recuperado", p.recuperado_vencidos_usd, "USD"]);
  else if (slug === "mama_rosa") {
    b.push(["Sobre en USD₮", p.saldo_en_bovedas_usd, "USD"], ["Llave Bre-B", p.saldo_local, "COP"], ["Efectivo", p.saldo_efectivo_cop, "COP"]);
    if (p.tiene_cuenta_belo) b.push(["Cuenta Belo", p.saldo_usd, "USD"]);
  } else if (slug === "martin") b.push(["Saldo Belo", p.saldo_usd, "USD"]);
  else if (slug === "intruso") b.push(["Saldo", 0, "USD"]);
  else {
    b.push([slug === "thiago" ? "Banco (Pix)" : "Llave Bre-B", p.saldo_local, p.moneda_local]);
    if (p.tiene_cuenta_belo || p.saldo_usd > 0) b.push(["Cuenta Belo", p.saldo_usd, "USD"]);
  }
  return b;
}

// ═════════════════════ cabeceras de las columnas ═════════════════════

function pintarCabeceras() {
  const c = PERFIL_UI.carlos;
  $("#cab-izq").innerHTML = `
    <div class="cab-persona">
      ${avatar("carlos", 54)}
      <div class="cab-texto">
        <div class="fila"><span class="tag-tu">Tu celular</span></div>
        <b class="cab-nombre">Carlos Castro</b>
        <span class="cab-sub">$carlos.co</span>
      </div>
    </div>
    <p class="cab-contexto">${esc(c.rol)} Empieza con ${esc(c.empieza)}.</p>`;
  pintarCabDer();
}

function pintarCabDer() {
  const ui = PERFIL_UI[S.activo];
  const tabs = ORDEN_DER.map((slug) => {
    const n = S.der?.perfiles?.[slug]?.no_leidos || 0;
    return `<button class="sel-contacto ${S.activo === slug ? "activo" : ""}" data-slug="${slug}" role="tab" aria-selected="${S.activo === slug}">
      ${avatar(slug, 46)}<span>${esc(PERSONAS[slug].nombre)}</span>${n ? `<i class="globo">${n}</i>` : ""}</button>`;
  }).join("");
  $("#cab-der").innerHTML = `
    <div class="selector-contactos" id="panel-contactos" role="tablist" data-tour="contactos">${tabs}</div>
    <p class="cab-contexto"><b>${esc(PERSONAS[S.activo].completo)}.</b> ${esc(ui.rol)} Empieza con ${esc(ui.empieza)}.</p>`;
}

// ═════════════════════ dock y apps ═════════════════════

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
    return `<button class="dock-app ${activa === a ? "activo" : ""}" data-acc="dock" data-app="${a}" aria-label="${d.nombre}">
      <span class="icono-app" style="background:${d.color}">${d.icono ? ico(d.icono) : "<em>b</em>"}${n ? `<i class="globo">${n}</i>` : ""}</span><span class="rotulo-app">${d.nombre}</span></button>`;
  }).join("");
}

const pantallaApp = (cab, cuerpo, extra = "") => `<div class="app"><div class="app-cab">${cab}</div><div class="app-cuerpo">${cuerpo}</div>${extra}</div>`;

function pintarConScroll(clave, cont, html, abajo = false) {
  const previo = S.claveVista[clave];
  const cuerpo = $(".app-cuerpo", cont);
  const scrollAntes = cuerpo ? cuerpo.scrollTop : 0;
  const mismo = previo && previo.id === html.vista;
  cont.innerHTML = html.html;
  const nuevo = $(".app-cuerpo", cont);
  if (nuevo) {
    if (mismo && !html.abajo) nuevo.scrollTop = scrollAntes;
    else if (html.abajo) nuevo.scrollTop = nuevo.scrollHeight;
  }
  S.claveVista[clave] = { id: html.vista };
}

// ═════════════════════ MENSAJES (los dos celulares) ═════════════════════

function construirHilos(slug) {
  const p = perfil(slug);
  const hilos = new Map();
  const get = (key, base) => { if (!hilos.has(key)) hilos.set(key, { key, items: [], ...base }); return hilos.get(key); };
  for (const m of p.mensajes) {
    if (slug === "carlos" && m.canal === "BELO_PUSH") continue;
    get(m.de ? `p:${m.de}` : `s:${m.remitente_nombre}`, m.de ? { tipo: "persona", con: m.de } : { tipo: "sistema", nombre: m.remitente_nombre }).items.push({ ...m, mio: false });
  }
  for (const m of p.enviados) get(`p:${m.para}`, { tipo: "persona", con: m.para }).items.push({ ...m, mio: true });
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
  return `<span class="avatar" style="--av:#0f766e;width:${px}px;height:${px}px">${ico("bank")}</span>`;
}

function ticks(slug, m) {
  const dest = estadoDe(m.para).perfiles[m.para];
  const enDestino = dest?.mensajes.find((x) => x.id === m.id);
  if (!enDestino) return `<span class="ticks">${ico("check")}</span>`;
  return `<span class="ticks ${enDestino.leido ? "leido" : ""}">${ico("checks")}</span>`;
}

function etiquetaLink(url) {
  return url.startsWith("/a/") ? ["Aportar a la vaca", "users"] : ["Abrir el sobre", "envelope"];
}

function htmlBurbuja(slug, m, puedeAbrir) {
  const [tit, icono] = m.url_accion ? etiquetaLink(m.url_accion) : ["", ""];
  return `<div class="burbuja ${m.mio ? "mio" : "otro"} ${m.canal === "SMS_OTP" ? "sms" : ""}">
    ${m.codigo_otp ? `<div class="codigo-sms">${esc(m.codigo_otp)}</div>` : ""}
    <div class="txt">${esc(m.texto)}</div>
    ${m.codigo_otp && puedeAbrir ? `<button class="tarjeta-link" data-acc="usar-codigo" data-token="${esc(m.sobre_token || "")}" data-codigo="${esc(m.codigo_otp)}">${ico("lock")}<span><b>Usar este código</b></span>${ico("chev", "mini")}</button>` : ""}
    ${m.url_accion ? `<button class="tarjeta-link ${puedeAbrir ? "" : "sin-accion"}" ${puedeAbrir ? `data-acc="abrir" data-url="${esc(m.url_accion)}"` : "tabindex=\"-1\""}>${ico(icono)}<span><b>${tit}</b><small>${esc(location.host + m.url_accion)}</small></span>${puedeAbrir ? ico("chev", "mini") : ""}</button>` : ""}
    <div class="meta">${fmtHora(m.creado_en)}${m.mio ? ticks(slug, m) : ""}</div>
  </div>`;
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

// ═════════════════════ celular izquierdo: Carlos ═════════════════════

function pintarIzq() {
  if (!S.izq) return;
  const slug = "carlos";
  const cont = $("#app-izq");
  let vista;
  if (S.appIzq === "mensajes") vista = htmlMensajes(slug, false);
  else if (S.vistaIzq === "vaca") vista = { vista: "form-vaca", html: vistaFormVaca() };
  else if (S.vistaIzq === "sobre") vista = { vista: "form-sobre", html: vistaFormSobre() };
  else vista = { vista: "belo-inicio", html: vistaBeloInicio() };
  const foco = document.activeElement?.closest?.(".compositor") ? document.activeElement : null;
  pintarConScroll("izq", cont, vista);
  $("#dock-izq").innerHTML = htmlDock(slug, S.appIzq);
  $("#overlay-izq").innerHTML = htmlHoja("izq");
  restaurarFoco(foco, slug);
  if (S.appIzq === "mensajes") marcarLeidosAbiertos(slug);
  if (S.appIzq === "belo" && S.vistaIzq === "inicio" && noLeidosApp(slug, "belo")) marcarBeloLeido();
}

function restaurarFoco(previo, slug) {
  const input = $(`#pantalla-${slug === "carlos" ? "izq" : "der"} .compositor input`);
  if (input && previo) { input.focus(); const n = input.value.length; input.setSelectionRange(n, n); }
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
  const sobres = S.izq.sobres.filter((s) => s.creador.slug_demo === "carlos");
  const actividad = c.mensajes.filter((m) => m.canal === "BELO_PUSH").slice(0, 6);
  const cab = `
    <div class="cab-belo">
      <div class="fila entre"><span class="tenue">Hola, Carlos</span><span class="tenue">${fmtDia(fechaSim())}</span></div>
      <div class="saldo">${fmtUSD(c.saldo_usd)}<small>USD₮</small></div>
      <div class="tenue">Aprox. ${fmtLocal(aLocal(c.saldo_usd, "COP"), "COP")} · ${esc(c.belotag)}</div>
      <div class="mini-saldos"><div><small>En sobres y vacas</small><b>${fmtUSD(c.reservado_en_sobres_usd)}</b></div><div><small>Recuperado</small><b>${fmtUSD(c.recuperado_vencidos_usd)}</b></div></div>
    </div>`;
  const cuerpo = `
    <div class="acciones-belo">
      <button class="accion vaca" data-acc="nueva-vaca" data-tour="btn-vaca">
        <span class="acc-ico">${ico("users")}</span><b>Armar vaca</b><span>Junta plata entre varios para un gasto o un regalo.</span></button>
      <button class="accion sobre" data-acc="nuevo-sobre" data-tour="btn-sobre">
        <span class="acc-ico">${ico("envelope")}</span><b>Enviar sobre</b><span>Manda dólares a alguien, aunque no tenga banco ni app.</span></button>
    </div>
    <div class="seccion-t">Tus vacas y sobres</div>
    ${sobres.length ? sobres.map(htmlTarjetaSobre).join("") : `<div class="vacio chico">Todavía no creaste ninguno.</div>`}
    <div class="seccion-t">Actividad</div>
    ${actividad.length ? `<ul class="actividad">${actividad.map((m) => `<li><span>${esc(m.texto)}</span><small>${fmtDiaCorto(m.creado_en)} · ${fmtHora(m.creado_en)}</small></li>`).join("")}</ul>` : `<div class="vacio chico">Aquí llegan los avisos de aportes y devoluciones.</div>`}`;
  return pantallaApp(cab, cuerpo);
}

function htmlTarjetaSobre(s) {
  const esVaca = s.modo_fondeo === "VACA", esBoveda = s.destino_fondos === "BOVEDA_RECEPTOR";
  const tipo = !esVaca ? "Sobre" : esBoveda ? "Vaca para alguien" : "Vaca para dividir gastos";
  const b = s.boveda;
  const ruta = s.estado === "FONDEANDO" ? `/a/${s.token_aporte}` : s.token_reclamo ? `/s/${s.token_reclamo}` : null;
  const tokenLink = s.estado === "FONDEANDO" ? s.token_aporte : s.token_reclamo;
  let cuerpo = "";
  if (s.estado === "FONDEANDO") {
    cuerpo = `${progreso(s.total_recaudado_usd, s.meta_usd)}
      <div class="fila entre"><span>${fmtUSD(s.total_recaudado_usd)} <span class="tenue">de ${fmtUSD(s.meta_usd)}</span></span><span class="tenue">Vence el ${fmtDia(s.vence_fondeo_en)}</span></div>
      ${(s.aportes || []).length ? `<ul class="aportes">${s.aportes.map(htmlAporteFila).join("")}</ul>` : ""}`;
  } else if (esBoveda && s.tramos.length) {
    cuerpo = `<ul class="semanas-lista">${s.tramos.map((t) => `<li class="${t.estado}"><span>Semana ${t.indice_semana}</span><span class="tenue">${t.estado === "PROGRAMADO" ? "Se libera el " + fmtDiaCorto(t.habilitado_en) : t.estado === "DISPONIBLE" ? "Vence el " + fmtDiaCorto(t.vence_en) : TRAMO[t.estado][0]}</span><b>${fmtUSD(t.monto_usd)}</b></li>`).join("")}</ul>
      <div class="tenue chico">${esc(s.destinatario_nombre || "El destinatario")} tiene guardado ${fmtUSD(b.saldo_boveda_usd)} · ya usó ${fmtUSD(b.total_retirado_usd)}${b.total_devuelto_host_usd > 0 ? ` · volvieron a ti ${fmtUSD(b.total_devuelto_host_usd)}` : ""}</div>`;
  } else if (s.estado === "LIQUIDADO") {
    cuerpo = `<div class="aviso ok">La vaca se completó. ${fmtUSD(b.total_liquidado_host_usd)} ya están en tu saldo.</div>${(s.aportes || []).length ? `<ul class="aportes">${s.aportes.map(htmlAporteFila).join("")}</ul>` : ""}`;
  } else if (s.estado === "DEVUELTO_TOTAL") {
    cuerpo = `<div class="aviso alerta">${fmtUSD(b.total_devuelto_host_usd)} volvieron a tu saldo.</div>`;
  }
  const acciones = [];
  if (ruta) acciones.push(`<button class="btn-icono suave" data-acc="qr" data-ruta="${ruta}" title="Código QR" aria-label="Código QR">${ico("qr")}</button>`);
  if (ruta) acciones.push(`<button class="btn-icono suave" data-acc="reenviar-abrir" data-token="${tokenLink}" data-tipo="${s.estado === "FONDEANDO" ? "aporte" : "reclamo"}" title="Reenviar" aria-label="Reenviar">${ico("share")}</button>`);
  if (s.estado === "ACTIVO" && esBoveda) acciones.push(`<button class="btn-icono suave" data-acc="recordar" data-token="${s.token_reclamo}" title="Recordar" aria-label="Recordar">${ico("bell")}</button>`);
  if (s.estado === "FONDEANDO" && s.total_recaudado_usd > 0) acciones.push(`<button class="btn chico suave" data-acc="cerrar" data-token="${s.token_aporte}">Cerrar vaca</button>`);
  return `<div class="tarjeta-sobre">
    <div class="fila entre"><b>${esc(s.titulo || tipo)}</b>${badgeEstado(s.estado)}</div>
    <div class="tenue chico">${tipo}${s.destinatario_nombre ? ` para ${esc(s.destinatario_nombre)}` : ""}</div>
    ${cuerpo}
    ${acciones.length ? `<div class="fila acciones-fila">${acciones.join("")}</div>` : ""}
  </div>`;
}

function htmlAporteFila(a) {
  const quien = a.es_host ? "Tú" : a.nombre_pagador;
  const via = a.es_host ? "Pusiste al crear" : a.riel === "BELOTAG" ? "Con $belotag, sin comisión" : `${fmtLocal(a.monto_local_pagado, a.moneda_origen)} por ${RIELES[a.riel].nombre}, comisión ${fmtUSD(a.spread_usd)}`;
  return `<li><div><span>${esc(quien)}</span><small>${esc(via)}</small></div><b>${fmtUSD(a.monto_neto_usd)}</b></li>`;
}

// ───── formularios ─────

const grupo = (rotulo, html, ayuda = "") => `<div class="grupo"><div class="etiqueta">${rotulo}</div>${html}${ayuda ? `<p class="ayuda">${ayuda}</p>` : ""}</div>`;
const chipsDe = (campo, opciones) => `<div class="chips">${opciones.map(([v, t]) => `<button type="button" class="chip ${String(F[campo]) === String(v) ? "activo" : ""}" data-chip="${campo}" data-valor="${v}">${t}</button>`).join("")}</div>`;

function contactoInfo(slug) {
  const p = S.E.perfiles[slug];
  return { slug, nombre: slug === "intruso" ? fmtTel(p.telefono) : PERSONAS[slug].nombre, sub: slug === "intruso" ? "Número nuevo, no guardado" : fmtTel(p.telefono) };
}

function campoContactos(campo) {
  if (campo === "invitar") {
    const lista = F.invitar;
    return `<button type="button" class="selector" data-acc="elegir" data-campo="invitar">
      <span class="avs">${lista.slice(0, 4).map((s) => avatar(s, 26)).join("")}</span>
      <span class="valor">${lista.length ? lista.map((s) => contactoInfo(s).nombre).join(", ") : "Elige a quién invitar"}</span>${ico("chevDown", "mini")}</button>`;
  }
  const c = F.dest === "otro" ? { nombre: F.destOtro ? fmtTel(F.destOtro) : "Otro número", sub: "Número nuevo" } : contactoInfo(F.dest);
  return `<button type="button" class="selector" data-acc="elegir" data-campo="dest">
    <span class="avs">${F.dest === "otro" ? avatar("intruso", 30) : avatar(F.dest, 30)}</span>
    <span class="valor"><b>${esc(c.nombre)}</b><small>${esc(c.sub)}</small></span>${ico("chevDown", "mini")}</button>`;
}

function telDestino() {
  if (F.dest === "otro") return F.destOtro.replace(/\s/g, "");
  return S.E.perfiles[F.dest]?.telefono || "";
}
function nombreDestino() { return F.dest === "otro" ? null : F.dest === "mama_rosa" ? "Doña Rosa" : PERSONAS[F.dest]?.completo || null; }

function bloqueBoveda(total) {
  const n = F.entrega === "SEMANAL" ? F.semanas : 1;
  const mon = S.E.perfiles[F.dest]?.moneda_local === "BRL" ? "BRL" : "COP";
  return `
    ${grupo("Para quién", campoContactos("dest"), "El código de seguridad le llega solo a este número.")}
    ${grupo("Cómo lo recibe", chipsDe("entrega", [["INMEDIATO", "Todo hoy"]]).replace("</div>", "") + [2, 4, 8].map((k) => `<button type="button" class="chip ${F.entrega === "SEMANAL" && F.semanas === k ? "activo" : ""}" data-semanas="${k}">${k} semanas</button>`).join("") + "</div>",
      n > 1 ? `${n} cuotas de ${fmtUSD(Math.floor((total / n) * 100) / 100)} (aprox. ${fmtLocal(aLocal(Math.floor((total / n) * 100) / 100, mon), mon)} cada una).` : "")}
    ${grupo("Si no la guarda a tiempo, vuelve a ti en", chipsDe("gracia", [[7, "7 días"], [14, "14 días"]]))}
    <label class="switch">Recordarle por WhatsApp cada semana<input type="checkbox" data-f="recordatorio" ${F.recordatorio ? "checked" : ""}></label>`;
}

function resumenHTML(esVaca, esBoveda) {
  const total = esVaca ? Number(F.meta || 0) : Number(F.monto || 0);
  const sale = esVaca ? Number(F.inicial || 0) : total;
  const lineas = [`<div class="linea neg"><span>Sale de tu saldo ahora</span><b>-${fmtUSD(sale)}</b></div>`];
  if (esVaca) {
    const n = F.invitar.length;
    const falta = Math.max(0, total - sale);
    lineas.push(`<div class="linea"><span>Meta de la vaca</span><b>${fmtUSD(total)}</b></div>`);
    lineas.push(`<div class="linea"><span>Faltan</span><b>${fmtUSD(falta)}${n ? ` <small>(${fmtUSD(falta / n)} por persona)</small>` : ""}</b></div>`);
    lineas.push(`<div class="linea"><span>Vence</span><b>${fmtDia(sumarDias(fechaSim(), F.venceDias))}</b></div>`);
  }
  if (esBoveda) {
    const n = F.entrega === "SEMANAL" ? F.semanas : 1;
    lineas.push(`<div class="linea pos"><span>Se guarda en USD₮ para ${esc(nombreDestino() || fmtTel(telDestino()) || "el destinatario")}</span><b>${fmtUSD(total)}</b></div>`);
    if (n > 1) lineas.push(`<div class="linea"><span>Se libera</span><b>${n} cuotas, una por semana</b></div>`);
  } else if (esVaca) {
    lineas.push(`<div class="linea pos"><span>Al llegar a la meta entra a tu saldo</span><b>${fmtUSD(total)}</b></div>`);
  }
  lineas.push(`<div class="linea"><span>Comisión para ti</span><b>$0.00</b></div>`);
  return `<div class="resumen" id="resumen-crear">${lineas.join("")}</div>`;
}

function cabForm(titulo, sub) {
  return `<div class="cab-form"><div><b>${titulo}</b><span class="tenue">${sub}</span></div><button class="btn-icono" data-acc="cerrar-form" aria-label="Cerrar">${ico("close")}</button></div>`;
}

function vistaFormVaca() {
  const juntar = F.proposito === "JUNTAR";
  const cuerpo = `<form id="form-crear" class="form" autocomplete="off" data-tour="form">
    ${grupo("Para qué", `<div class="segmentos"><button type="button" class="${!juntar ? "activo" : ""}" data-prop="DIVIDIR">Dividir gastos</button><button type="button" class="${juntar ? "activo" : ""}" data-prop="JUNTAR">Juntar para alguien</button></div>`, DESCRIPCIONES[F.proposito])}
    <label class="campo">Título<input data-f="titulo" maxlength="80" value="${esc(F.titulo)}" placeholder="${juntar ? "Regalo de mamá" : "Cena del sábado"}"></label>
    <div class="fila dos"><label class="campo">Meta (USD₮)<input data-f="meta" type="number" min="1" step="0.01" value="${F.meta}"></label>
      <label class="campo">Tú pones (USD₮)<input data-f="inicial" type="number" min="0" step="0.01" value="${F.inicial}"></label></div>
    ${grupo("Quiénes aportan", campoContactos("invitar"), "Les llega el link por WhatsApp. No necesitan cuenta Belo.")}
    ${grupo("Plazo para juntar", chipsDe("venceDias", [[1, "1 día"], [3, "3 días"], [7, "7 días"]]))}
    ${juntar ? bloqueBoveda(Number(F.meta || 0)) : ""}
    <label class="campo">Mensaje (opcional)<input data-f="mensaje" maxlength="280" value="${esc(F.mensaje)}" placeholder="Escribe algo corto"></label>
    ${resumenHTML(true, juntar)}
    <p class="error oculto" id="error-crear"></p>
    <button class="btn bloque grande-btn" id="btn-crear" data-tour="crear">Crear vaca</button>
  </form>`;
  return pantallaApp(cabForm("Armar vaca", "Junta plata entre varios"), cuerpo);
}

function vistaFormSobre() {
  const cuerpo = `<form id="form-crear" class="form" autocomplete="off" data-tour="form">
    <p class="ayuda sola">Manda dólares a alguien. Se guardan en USD₮ dentro de un link, aunque no tenga banco ni app.</p>
    <label class="campo">Título<input data-f="titulo" maxlength="80" value="${esc(F.titulo)}" placeholder="Mercado de mamá"></label>
    <label class="campo">Monto (USD₮)<input data-f="monto" type="number" min="1" step="0.01" value="${F.monto}"></label>
    ${bloqueBoveda(Number(F.monto || 0))}
    <label class="campo">Mensaje (opcional)<input data-f="mensaje" maxlength="280" value="${esc(F.mensaje)}" placeholder="Para la plaza de cada semana"></label>
    ${resumenHTML(false, true)}
    <p class="error oculto" id="error-crear"></p>
    <button class="btn bloque grande-btn" id="btn-crear" data-tour="crear">Enviar sobre</button>
  </form>`;
  return pantallaApp(cabForm("Enviar sobre", "Dólares para alguien"), cuerpo);
}

// ───── hojas dentro del celular (contactos, reenviar, QR) ─────

function htmlHoja(lado) {
  const h = S.hoja;
  if (!h || h.lado !== lado) return "";
  const envoltura = (titulo, cuerpo, pie = "") => `<div class="hoja-fondo" data-acc="cerrar-hoja"><div class="hoja" data-stop><div class="hoja-cab"><b>${titulo}</b><button class="btn-icono" data-acc="cerrar-hoja" aria-label="Cerrar">${ico("close")}</button></div><div class="hoja-cuerpo">${cuerpo}</div>${pie}</div></div>`;
  if (h.tipo === "qr") {
    const url = BASE_PUBLICA + h.ruta;
    return `<div class="hoja-fondo" data-acc="cerrar-hoja"><div class="hoja centrada" data-stop>
      <div class="hoja-cab"><b>${h.ruta.startsWith("/a/") ? "Link para aportar" : "Link del sobre"}</b><button class="btn-icono" data-acc="cerrar-hoja" aria-label="Cerrar">${ico("close")}</button></div>
      <div class="qr-caja">${QR.svg(url, { tam: 200 })}</div>
      <div class="url-caja">${esc(url)}</div>
      ${/localhost|127\.0\.0\.1/.test(url) ? `<p class="ayuda">Para escanearlo desde otro celular, abre el servidor en la red local (<code>--host 0.0.0.0</code>).</p>` : `<p class="ayuda">Escanéalo con la cámara de otro celular.</p>`}
      <div class="fila"><button class="btn bloque suave" data-acc="copiar-url" data-url="${esc(url)}">${ico("copy")} Copiar</button><a class="btn bloque" href="${esc(url)}" target="_blank" rel="noopener">${ico("external")} Abrir</a></div></div></div>`;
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
      const c = slug === "carlos" ? { nombre: "Carlos Castro", sub: fmtTel(S.E.perfiles.carlos.telefono) } : contactoInfo(slug);
      return `<button class="fila-contacto" data-acc="chat-con" data-slug="${slug}">${avatar(slug, 38)}<span><b>${esc(h.slug !== "carlos" && slug === "carlos" ? c.nombre : c.nombre)}</b><small>${esc(c.sub)}</small></span></button>`;
    }).join("") : `<div class="vacio chico">No tienes contactos guardados.</div>`);
  }
  if (h.tipo === "contactos") {
    const multi = h.campo === "invitar";
    const lista = CONTACTOS.carlos;
    const filas = lista.map((slug) => {
      const c = contactoInfo(slug);
      const sel = multi ? F.invitar.includes(slug) : F.dest === slug;
      return `<button class="fila-contacto ${sel ? "sel" : ""}" data-acc="contacto" data-campo="${h.campo}" data-slug="${slug}">${avatar(slug, 38)}<span><b>${esc(c.nombre)}</b><small>${esc(c.sub)}</small></span><span class="marca-sel">${sel ? ico("check") : ""}</span></button>`;
    }).join("");
    const otro = multi ? "" : `<div class="fila-otro"><input id="otro-tel" placeholder="Otro número, por ejemplo +57 300 123 4567" value="${esc(F.dest === "otro" ? F.destOtro : "")}"><button class="btn chico" data-acc="usar-otro">Usar</button></div>`;
    return envoltura(multi ? "Quiénes aportan" : "Para quién", filas + otro, multi ? `<div class="hoja-pie"><button class="btn bloque" data-acc="cerrar-hoja">Listo</button></div>` : "");
  }
  return "";
}

// ───── eventos del celular izquierdo ─────

function conectarIzq() {
  const pant = $("#pantalla-izq");
  pant.addEventListener("click", async (ev) => {
    if (ev.target.closest("[data-stop]") && !ev.target.closest("[data-acc]")) return;
    const el = ev.target.closest("[data-acc],[data-chip],[data-semanas],[data-prop]");
    if (!el) return;
    if (el.dataset.chip) {
      const g = el.dataset.chip;
      F[g] = ["gracia", "venceDias"].includes(g) ? Number(el.dataset.valor) : el.dataset.valor;
      if (g === "entrega" && el.dataset.valor === "INMEDIATO") F.semanas = 1;
      return pintarIzq();
    }
    if (el.dataset.semanas) { F.entrega = "SEMANAL"; F.semanas = Number(el.dataset.semanas); return pintarIzq(); }
    if (el.dataset.prop) { F.proposito = el.dataset.prop; return pintarIzq(); }
    const acc = el.dataset.acc;
    switch (acc) {
      case "dock": S.appIzq = el.dataset.app; S.vistaIzq = "inicio"; return pintarIzq();
      case "nueva-vaca": S.vistaIzq = "vaca"; return pintarIzq();
      case "nuevo-sobre": S.vistaIzq = "sobre"; F.titulo = F.titulo || ""; return pintarIzq();
      case "cerrar-form": S.vistaIzq = "inicio"; return pintarIzq();
      case "hilo": S.hilo.carlos = el.dataset.hilo; return pintarIzq();
      case "hilo-volver": S.hilo.carlos = null; return pintarIzq();
      case "chat-nuevo": S.hoja = { lado: "izq", tipo: "nuevo-chat", slug: "carlos" }; return pintarIzq();
      case "chat-con": S.hoja = null; S.hilo.carlos = `p:${el.dataset.slug}`; return pintarIzq();
      case "elegir": S.hoja = { lado: "izq", tipo: "contactos", campo: el.dataset.campo }; return pintarIzq();
      case "contacto": {
        const slug = el.dataset.slug;
        if (el.dataset.campo === "invitar") F.invitar = F.invitar.includes(slug) ? F.invitar.filter((x) => x !== slug) : [...F.invitar, slug];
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
    }
  });
  pant.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.closest(".compositor")) { S.borrador[`carlos|${S.hilo.carlos}`] = t.value; return; }
    const k = t.dataset?.f;
    if (!k) return;
    F[k] = t.type === "checkbox" ? t.checked : t.value;
    const r = $("#resumen-crear");
    if (r && t.type !== "checkbox") r.outerHTML = resumenHTML(S.vistaIzq === "vaca", S.vistaIzq === "sobre" || F.proposito === "JUNTAR");
    else if (t.type === "checkbox") pintarIzq();
  });
  pant.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (ev.target.classList.contains("compositor")) return enviarChat(ev.target);
    if (ev.target.id === "form-crear") await crearDesdeFormulario();
  });
}

async function crearDesdeFormulario() {
  const esVaca = S.vistaIzq === "vaca";
  const esBoveda = !esVaca || F.proposito === "JUNTAR";
  const tel = esBoveda ? telDestino() : null;
  const body = {
    modo_fondeo: esVaca ? "VACA" : "INDIVIDUAL",
    destino_fondos: esBoveda ? "BOVEDA_RECEPTOR" : "COBRO_HOST",
    modo_entrega: esBoveda ? F.entrega : "INMEDIATO",
    titulo: F.titulo || (esVaca ? (esBoveda ? "Regalo familiar" : "Gasto compartido") : "Sobre de dinero"),
    mensaje: F.mensaje || null,
    monto_inicial_usd: esVaca ? Number(F.inicial || 0) : Number(F.monto || 0),
    meta_usd: esVaca ? Number(F.meta || 0) : null,
    num_semanas: esBoveda && F.entrega === "SEMANAL" ? F.semanas : 1,
    dias_gracia_reclamo: F.gracia,
    vence_fondeo_minutos: F.venceDias * 24 * 60,
    destinatario_nombre: esBoveda ? nombreDestino() : null,
    destinatario_telefono: tel,
    recordatorio_host_activo: !!F.recordatorio,
    compartir_con_slugs: esVaca ? F.invitar : [],
  };
  const err = $("#error-crear"), btn = $("#btn-crear");
  btn.disabled = true;
  try {
    const s = await api("/sobres", { method: "POST", token: tokCarlos(), body });
    S.vistaIzq = "inicio";
    const quienes = esVaca ? F.invitar.map((x) => nombreDe("carlos", x)).join(", ") : nombreDestino() || fmtTel(tel);
    const etiqueta = esVaca
      ? { icono: "users", titulo: `Link de la vaca a ${quienes}`, detalle: `Meta ${fmtUSD(s.meta_usd)}` }
      : { icono: "envelope", titulo: `Sobre de ${fmtUSD(s.total_recaudado_usd)} a ${quienes}`, detalle: `Código ${s.codigo_seguridad}` };
    Object.assign(F, formularioBase());
    await refrescar({ actor: "carlos", etiquetas: { der: etiqueta } });
  } catch (e) {
    err.textContent = e.message;
    err.classList.remove("oculto");
    btn.disabled = false;
  }
}

async function accion(fn, actor) {
  try { await fn(); await refrescar({ actor }); } catch (e) { toast(e.message, "error"); }
}

// ═════════════════════ celular derecho: contactos ═════════════════════

const MODELOS_MARCO = { carlos: "#2b2f45", thiago: "#1b1e2b", valentina: "#3a2b2b", martin: "#202a44", mama_rosa: "#d9d2c0", intruso: "#3a3d44" };

function pintarDer() {
  if (!S.der) return;
  const slug = S.activo;
  const ui = PERFIL_UI[slug], p = perfil(slug);
  const tel = $("#tel-der");
  tel.dataset.modelo = ui.modelo;
  tel.style.setProperty("--marco", MODELOS_MARCO[slug]);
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
    else html = { vista: `bill:${slug}`, html: vistaBilletera(slug, p) };
    pintarConScroll(`der:${slug}`, vista, html);
    restaurarFoco(foco, slug);
    if (app === "mensajes") marcarLeidosAbiertos(slug);
  }
  $("#overlay-der").innerHTML = htmlHoja("der");
}

function vistaNavegadorVacio(slug, p) {
  const links = p.sobres_para_mi || [];
  const cab = `<div class="cab-app"><b>Navegador</b></div>`;
  return pantallaApp(cab, `<div class="vacio">No hay ninguna página abierta.<br>Toca un link en tus mensajes.</div>${links.length ? `<div class="seccion-t">Sobres a mi nombre</div>${links.map((l) => `<button class="tarjeta-link suelta" data-acc="abrir" data-url="/s/${l.token_reclamo}">${ico("envelope")}<span><b>${esc(l.titulo || "Sobre")}</b><small>de ${esc(l.remitente)}</small></span>${ico("chev", "mini")}</button>`).join("")}` : ""}`);
}

function vistaBilletera(slug, p) {
  const ui = PERFIL_UI[slug];
  const tarj = [];
  const belo = (p.tiene_cuenta_belo ? `<div class="cuenta"><div class="fila entre"><b>Belo</b><span class="pill pill-violeta">${esc(p.belotag)}</span></div><div class="monto">${fmtUSD(p.saldo_usd)}<small>USD₮</small></div><div class="tenue chico">Entre $belotags no hay comisión.</div></div>` : "");
  if (slug === "thiago") tarj.push(`<div class="cuenta"><div class="fila entre"><b>${ui.banco}</b><span class="pill pill-verde">BRL</span></div><div class="monto">${fmtLocal(p.saldo_local, "BRL")}</div><div class="tenue chico">Chave Pix ${esc(p.identificador_riel)}</div></div>`, belo || `<div class="aviso info">Sin cuenta Belo, un pago por Pix a una vaca lleva una comisión de cambio de 0,8 %.</div>`);
  else if (slug === "valentina") tarj.push(`<div class="cuenta"><div class="fila entre"><b>${ui.banco}</b><span class="pill pill-naranja">COP</span></div><div class="monto">${fmtLocal(p.saldo_local, "COP")}</div><div class="tenue chico">Llave ${esc(p.identificador_riel)}</div></div>`, belo || `<div class="aviso info">Sin cuenta Belo. Al aportar por Bre-B verás cuánto te habrías ahorrado con un $belotag.</div>`);
  else if (slug === "martin") tarj.push(belo);
  else if (slug === "mama_rosa") {
    tarj.push(`<div class="cuenta destaca"><div class="fila entre"><b>Mi sobre en dólares</b><span class="pill pill-verde">USD₮</span></div><div class="monto">${fmtUSD(p.saldo_en_bovedas_usd)}<small>USD₮</small></div><div class="tenue chico">Aprox. ${fmtLocal(aLocal(p.saldo_en_bovedas_usd, "COP"), "COP")}. No vence.</div></div>`,
      `<div class="cuenta"><div class="fila entre"><b>Mi llave Bre-B</b><span class="pill pill-naranja">COP</span></div><div class="monto">${fmtLocal(p.saldo_local, "COP")}</div><div class="tenue chico">${esc(p.identificador_riel)}</div></div>`,
      `<div class="cuenta"><div class="fila entre"><b>Efectivo retirado</b><span class="pill pill-amarillo">COP</span></div><div class="monto">${fmtLocal(p.saldo_efectivo_cop, "COP")}</div>${(p.pines_efectivo || []).map((r) => `<div class="fila entre chico" style="margin-top:6px"><span class="codigo-seguridad">${esc(r.pin_efectivo)}</span><span>${fmtLocal(r.monto_local_entregado, "COP")}</span></div>`).join("")}</div>`);
    if (belo) tarj.push(belo);
  } else tarj.push(`<div class="cuenta"><b>Sin cuentas</b><div class="monto">$0</div><div class="tenue chico">Si le reenvían un link, el código de seguridad no le llega a esta persona.</div></div>`);
  const links = p.sobres_para_mi || [];
  if (links.length) tarj.push(`<div class="seccion-t">Sobres a mi nombre</div>${links.map((l) => `<button class="tarjeta-link suelta" data-acc="abrir" data-url="/s/${l.token_reclamo}">${ico("envelope")}<span><b>${esc(l.titulo || "Sobre")}</b><small>de ${esc(l.remitente)} · ${(ESTADOS[l.estado] || [l.estado])[0]}</small></span>${ico("chev", "mini")}</button>`).join("")}`);
  return pantallaApp(`<div class="cab-app"><b>${esc(ui.banco)}</b></div>`, `<div class="cuentas">${tarj.join("")}</div>`);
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
    }
  });
  pant.addEventListener("input", (ev) => {
    if (ev.target.closest(".compositor")) S.borrador[`${S.activo}|${S.hilo[S.activo]}`] = ev.target.value;
  });
  pant.addEventListener("submit", (ev) => {
    if (ev.target.classList.contains("compositor")) { ev.preventDefault(); enviarChat(ev.target); }
  });
}

// Cambiar de celular con una animación visible: el celular gira y aparece el otro.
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

// ═════════════════════ máquina del tiempo ═════════════════════

async function avanzarTiempo(dias) {
  if (!dias) return;
  while (S.ocupado) await espera(100);
  try {
    const r = await api("/demo/avanzar-tiempo", { method: "POST", body: { dias } });
    const ev = r.eventos_disparados;
    const claw = ev.filter((e) => e.tipo === "clawback_tramo" || e.tipo === "devolucion_vaca");
    const lib = ev.filter((e) => ["tramo_habilitado", "recordatorio", "alerta_48h"].includes(e.tipo));
    const etiquetas = {};
    if (claw.length) {
      const total = claw.reduce((a, e) => a + e.monto_usd, 0);
      etiquetas.izq = { icono: "bell", titulo: `Vuelven ${fmtUSD(total)} a Carlos`, detalle: claw.map((e) => (e.indice_semana ? `Semana ${e.indice_semana} de «${e.titulo}»` : `«${e.titulo}» venció`)).join(", ") };
    }
    if (lib.length) {
      const h = lib.find((e) => e.tipo === "tramo_habilitado") || lib[0];
      etiquetas.der = { icono: "bell", titulo: h.indice_semana ? `Semana ${h.indice_semana} lista` : "Aviso de Belo", detalle: h.texto };
    }
    $("#slider-dias").value = 0;
    toast(ev.length ? `${fmtDia(r.reloj.ahora_iso)}: ${ev.length} cosa${ev.length === 1 ? "" : "s"} pasaron con el tiempo` : `${fmtDia(r.reloj.ahora_iso)}: no venció nada todavía`, ev.length ? "ok" : "info");
    await refrescar({ etiquetas });
  } catch (e) { toast(e.message, "error"); }
}

async function reiniciar() {
  if (!confirm("¿Reiniciar la demo? Se borran sobres y mensajes y todos vuelven a sus saldos iniciales (día 1).")) return;
  try {
    await api("/demo/reset", { method: "POST" });
    for (const k of Object.keys(S.url)) delete S.url[k];
    $$(".navegador-perfil").forEach((n) => n.remove());
    ORDEN_DER.forEach((s) => { S.appDer[s] = "mensajes"; });
    Object.assign(S, { E: null, visto: 0, prev: {}, firma: "", vistaIzq: "inicio", appIzq: "belo", hilo: {}, borrador: {}, hoja: null, red: [], claveVista: {} });
    try { sessionStorage.clear(); } catch {}
    Object.assign(F, formularioBase());
    await refrescar();
    toast("Demo reiniciada: día 1", "ok");
  } catch (e) { toast(e.message, "error"); }
}

// ═════════════════════ mensajes desde los iframes ═════════════════════

const ETIQUETA_ACCION = {
  aporte: (d) => ({ icono: "users", titulo: `Aporte de ${fmtUSD(d.neto)}`, detalle: d.ruta }),
  retiro: (d) => ({ icono: "wallet", titulo: `Retiro de ${fmtUSD(d.monto)}`, detalle: d.ruta }),
  aceptar: (d) => ({ icono: "check", titulo: `Guardó ${fmtUSD(d.monto)} en su sobre`, detalle: "Aviso a Carlos" }),
  otp: (d) => ({ icono: "lock", titulo: `SMS con código a ${d.mascara}`, detalle: d.ajeno ? "No le llega a quien lo pidió" : "Solo al celular que fijó Carlos" }),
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

// ═════════════════════ recorridos guiados (tutorial) ═════════════════════

const TOUR = { pasos: [], i: 0, caso: null, activo: false };

function enlaceDe(slug, prefijo) {
  const ms = perfil(slug).mensajes.filter((m) => m.url_accion && m.url_accion.startsWith(prefijo));
  return ms.length ? ms[0].url_accion : null;
}

async function esperarEn(slug, selector, ms = 7000) {
  const fin = Date.now() + ms;
  while (Date.now() < fin) {
    const d = $(`#nav-${slug} iframe`)?.contentDocument;
    const el = d?.querySelector(selector);
    if (el) return el;
    await espera(150);
  }
  return null;
}

async function pagarVaca(slug) {
  await cambiarPerfil(slug);
  const url = enlaceDe(slug, "/a/");
  if (!url) return;
  abrirLink(slug, url);
  const btn = await esperarEn(slug, "#btn-pagar");
  await espera(900);
  btn?.click();
  await espera(2600);
}

async function crearCaso(vista, datos) {
  S.appIzq = "belo";
  S.vistaIzq = vista;
  Object.assign(F, formularioBase(), datos);
  pintarIzq();
}

async function enviarCaso() {
  await crearDesdeFormulario();
  await espera(1700);
}

const PASOS = {
  1: [
    { sel: "#cab-izq", titulo: "Este eres tú", texto: "Carlos tiene un celular normal con la app de Belo instalada y $500.00 USD₮ de saldo.", antes: async () => { S.appIzq = "belo"; S.vistaIzq = "inicio"; pintarIzq(); } },
    { sel: "[data-tour=btn-vaca]", titulo: "Armar vaca", texto: "Sirve para juntar plata entre varios. Hoy vamos a dividir una cena de $90." },
    { sel: "[data-tour=form]", titulo: "Dividir gastos", texto: "La meta es $90, tú pones $30 y la invitación va por WhatsApp a tres amigos.", antes: () => crearCaso("vaca", { proposito: "DIVIDIR", titulo: "Cena de cumpleaños", meta: 90, inicial: 30, invitar: ["thiago", "valentina", "martin"] }) },
    { sel: "[data-tour=crear]", titulo: "Crear la vaca", texto: "Salen $30 de tu saldo y el link viaja a sus celulares.", siguiente: "Crear vaca", alSiguiente: enviarCaso },
    { sel: "#puente", titulo: "El link cruza la red", texto: "Cada mensaje tarda un momento en llegar, como pasaría entre dos países.", antes: async () => { S.appIzq = "belo"; pintarIzq(); } },
    { sel: "#tel-der", titulo: "Martín paga con $belotag", texto: "Aporta $20.00 y no paga ninguna comisión.", antes: () => pagarVaca("martin") },
    { sel: "#tel-der", titulo: "Valentina paga con Bre-B", texto: "Paga $83.664 COP. Ve la comisión de cambio (0,8 %) antes de confirmar.", antes: () => pagarVaca("valentina") },
    { sel: "#tel-der", titulo: "Thiago paga con Pix", texto: "Paga R$ 116,93. La vaca ya tiene $90.", antes: () => pagarVaca("thiago") },
    { sel: "#tel-izq", titulo: "Vaca completa", texto: "El dinero entró solo a tu saldo: ahora tienes $560.00 USD₮.", antes: async () => { S.appIzq = "belo"; S.vistaIzq = "inicio"; pintarIzq(); await espera(300); } },
    { sel: "#btn-panel", titulo: "Mira el detalle", texto: "El panel muestra el libro contable de cada persona y lo que esto significa para Belo." },
  ],
  2: [
    { sel: "#cab-izq", titulo: "Una remesa a mamá", texto: "Carlos quiere mandarle dólares a su mamá, que nunca tuvo banco.", antes: async () => { S.appIzq = "belo"; S.vistaIzq = "inicio"; pintarIzq(); } },
    { sel: "[data-tour=btn-sobre]", titulo: "Enviar sobre", texto: "Manda dólares a alguien, aunque no tenga cuenta ni app." },
    { sel: "[data-tour=form]", titulo: "Cuatro cuotas semanales", texto: "$100 divididos en 4 cuotas de $25. Si una no se guarda en 7 días, vuelve a ti.", antes: () => crearCaso("sobre", { titulo: "Mercado de mamá", monto: 100, dest: "mama_rosa", entrega: "SEMANAL", semanas: 4, gracia: 7, recordatorio: true, mensaje: "Para la plaza de cada semana" }) },
    { sel: "[data-tour=crear]", titulo: "Enviar", texto: "El sobre sale de tu saldo y le llega a Doña Rosa por WhatsApp.", siguiente: "Enviar sobre", alSiguiente: enviarCaso },
    { sel: "#tel-der", titulo: "Le llega por WhatsApp", texto: "Con el link y un código de seguridad que debe coincidir.", antes: async () => { await cambiarPerfil("mama_rosa"); S.appDer.mama_rosa = "mensajes"; S.hilo.mama_rosa = "p:carlos"; pintarDer(); } },
    { sel: "#tel-der", titulo: "Pide su código", texto: "Abre el link en el navegador. No necesita app.", antes: async () => { abrirLink("mama_rosa", enlaceDe("mama_rosa", "/s/")); (await esperarEn("mama_rosa", "#btn-otp"))?.click(); await espera(2300); } },
    { sel: "#tel-der", titulo: "Entra con el SMS", texto: "El código llega solo al celular de ella.", antes: async () => {
        const sms = perfil("mama_rosa").mensajes.find((m) => m.codigo_otp);
        if (sms) usarCodigo("mama_rosa", sms.sobre_token, sms.codigo_otp);
        await espera(900); (await esperarEn("mama_rosa", "#btn-verificar"))?.click(); await espera(1800); } },
    { sel: "#tel-der", titulo: "Guarda la primera cuota", texto: "Son $25.00 USD₮ en dólares digitales que no pierden valor.", antes: async () => { (await esperarEn("mama_rosa", "#btn-aceptar"))?.click(); await espera(2300); } },
    { sel: "#tel-der", titulo: "Saca solo lo que necesita", texto: "Retira $10 a su llave Bre-B y recibe $41.500 COP. El resto sigue guardado.", antes: async () => {
        (await esperarEn("mama_rosa", "#btn-sacar"))?.click(); await espera(500);
        (await esperarEn("mama_rosa", "#btn-confirmar-sacar"))?.click(); await espera(2500); } },
    { sel: "#tel-der", titulo: "Un link reenviado no sirve", texto: "Si Carlos lo reenvía a otro número, el código sigue llegando a Doña Rosa.", antes: async () => {
        const sobre = S.E.sobres.find((s) => s.titulo === "Mercado de mamá");
        if (sobre) await accion(() => api("/demo/compartir", { method: "POST", body: { sobre_token: sobre.token_reclamo, tipo_link: "reclamo", destinatarios_slugs: ["intruso"] } }), "carlos");
        await espera(1700);
        await cambiarPerfil("intruso");
        abrirLink("intruso", enlaceDe("intruso", "/s/"));
        (await esperarEn("intruso", "#btn-otp"))?.click(); await espera(2300); } },
    { sel: "#reloj", titulo: "Que pase el tiempo", texto: "Con +7 días se libera la segunda cuota y Doña Rosa recibe un recordatorio.", siguiente: "Avanzar 7 días", alSiguiente: async () => { await avanzarTiempo(7); await espera(1700); } },
  ],
  3: [
    { sel: "#cab-izq", titulo: "Una vaca para alguien", texto: "Carlos y sus hermanos juntan para un regalo de mamá.", antes: async () => { S.appIzq = "belo"; S.vistaIzq = "inicio"; pintarIzq(); } },
    { sel: "[data-tour=form]", titulo: "Juntar para alguien", texto: "Meta $60, Carlos pone $20. Lo juntado queda guardado en dólares para Doña Rosa, en 2 cuotas.", antes: () => crearCaso("vaca", { proposito: "JUNTAR", titulo: "Regalo de mamá", meta: 60, inicial: 20, invitar: ["thiago", "valentina"], dest: "mama_rosa", entrega: "SEMANAL", semanas: 2, gracia: 7, recordatorio: true, mensaje: "De tus tres hijos" }) },
    { sel: "[data-tour=crear]", titulo: "Crear la vaca", texto: "Se mandan los links a Valentina y Thiago.", siguiente: "Crear vaca", alSiguiente: enviarCaso },
    { sel: "#tel-der", titulo: "Valentina aporta $20", texto: "Paga desde Colombia con su llave Bre-B.", antes: () => pagarVaca("valentina") },
    { sel: "#tel-der", titulo: "Thiago aporta $20", texto: "Paga desde Brasil con Pix. Con eso la vaca llega a $60 y Doña Rosa recibe el sobre.", antes: () => pagarVaca("thiago") },
    { sel: "#reloj", titulo: "Nadie guarda las cuotas", texto: "Doña Rosa no abre su sobre. Avancemos 14 días.", siguiente: "Avanzar 14 días", alSiguiente: async () => { await avanzarTiempo(14); await espera(1800); } },
    { sel: "#tel-izq", titulo: "El dinero vuelve", texto: "Las cuotas vencidas regresan solas a tu saldo: ahora tienes $540.00 USD₮, lo tuyo y lo que juntaron los demás.", antes: async () => { S.appIzq = "belo"; S.vistaIzq = "inicio"; pintarIzq(); await espera(300); } },
    { sel: "#btn-panel", titulo: "Todo queda registrado", texto: "El libro contable muestra cada movimiento, y Belo ve cuánto dinero guarda y cuánto devuelve." },
  ],
};

function iniciarTour(caso) {
  TOUR.caso = caso;
  TOUR.pasos = PASOS[caso];
  TOUR.i = 0;
  TOUR.activo = true;
  $("#tour").classList.remove("oculto");
  $$(".rec").forEach((b) => b.classList.toggle("activo", b.dataset.caso === String(caso)));
  mostrarPaso(0);
}

function cerrarTour() {
  TOUR.activo = false;
  $("#tour").classList.add("oculto");
  $("#tour").innerHTML = "";
  $$(".rec").forEach((b) => b.classList.remove("activo"));
}

async function mostrarPaso(i, { sinAntes = false } = {}) {
  if (!TOUR.activo) return;
  const paso = TOUR.pasos[i];
  TOUR.i = i;
  pintarTour(null, paso, true);
  if (paso.antes && !sinAntes) { try { await paso.antes(); } catch (e) { toast(e.message, "error"); } }
  if (!TOUR.activo || TOUR.i !== i) return;
  const el = typeof paso.sel === "function" ? paso.sel() : $(paso.sel);
  if (el) el.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
  await espera(60);
  pintarTour(el, paso, false);
}

function pintarTour(el, paso, cargando) {
  const raiz = $("#tour");
  const total = TOUR.pasos.length;
  const r = el ? el.getBoundingClientRect() : null;
  const pad = 8;
  const hueco = r ? `left:${r.left - pad}px;top:${r.top - pad}px;width:${r.width + pad * 2}px;height:${r.height + pad * 2}px` : "left:50%;top:50%;width:0;height:0";
  // la tarjeta va al lado con más espacio
  const vw = window.innerWidth, vh = window.innerHeight, ancho = 320;
  let pos = `left:${Math.max(12, (vw - ancho) / 2)}px;top:${Math.max(12, vh / 2 - 90)}px`;
  let lado = "";
  if (r) {
    const derecha = vw - r.right, izquierda = r.left;
    if (derecha >= ancho + 28) { pos = `left:${r.right + pad + 16}px;top:${Math.min(Math.max(12, r.top + r.height / 2 - 100), vh - 230)}px`; lado = "izq"; }
    else if (izquierda >= ancho + 28) { pos = `left:${r.left - pad - 16 - ancho}px;top:${Math.min(Math.max(12, r.top + r.height / 2 - 100), vh - 230)}px`; lado = "der"; }
    else if (vh - r.bottom >= 220) { pos = `left:${Math.min(Math.max(12, r.left), vw - ancho - 12)}px;top:${r.bottom + pad + 16}px`; lado = "arriba"; }
    else { pos = `left:${Math.min(Math.max(12, r.left), vw - ancho - 12)}px;top:${Math.max(12, r.top - pad - 16 - 190)}px`; lado = "abajo"; }
  }
  raiz.innerHTML = `
    <div class="tour-capa"></div>
    <div class="tour-hueco" style="${hueco}"></div>
    <div class="tour-tarjeta ${lado}" style="${pos};width:${ancho}px">
      <div class="tour-paso">Paso ${TOUR.i + 1} de ${total}</div>
      <b>${esc(paso.titulo)}</b>
      <p>${esc(paso.texto)}</p>
      <div class="tour-botones">
        <button class="btn suave chico" data-tour-acc="salir">Salir</button>
        <span class="tour-fin"></span>
        ${TOUR.i > 0 ? `<button class="btn suave chico" data-tour-acc="atras" ${cargando ? "disabled" : ""}>Atrás</button>` : ""}
        <button class="btn chico" data-tour-acc="sig" ${cargando ? "disabled" : ""}>${cargando ? "Un momento" : paso.siguiente || (TOUR.i === total - 1 ? "Terminar" : "Siguiente")}</button>
      </div>
    </div>`;
}

async function tourSiguiente() {
  const paso = TOUR.pasos[TOUR.i];
  if (paso.alSiguiente) {
    pintarTour(null, paso, true);
    try { await paso.alSiguiente(); } catch (e) { toast(e.message, "error"); }
  }
  if (TOUR.i >= TOUR.pasos.length - 1) return cerrarTour();
  mostrarPaso(TOUR.i + 1);
}

// ═════════════════════ arranque ═════════════════════

async function iniciar() {
  $("#btn-panel").innerHTML = `${ico("chart")}<span>Panel</span>`;
  $("#reiniciar").innerHTML = `${ico("refresh")}<span>Reiniciar</span>`;
  $("#cerrar-panel").innerHTML = ico("close");
  pintarCabeceras();
  conectarIzq();
  conectarDer();

  $$(".rec").forEach((b) => (b.onclick = () => iniciarTour(Number(b.dataset.caso))));
  $("#tour").addEventListener("click", (ev) => {
    const a = ev.target.closest("[data-tour-acc]")?.dataset.tourAcc;
    if (a === "salir") cerrarTour();
    else if (a === "atras") mostrarPaso(Math.max(0, TOUR.i - 1), { sinAntes: true });
    else if (a === "sig") tourSiguiente();
  });
  window.addEventListener("resize", () => { if (TOUR.activo) { const p = TOUR.pasos[TOUR.i]; pintarTour(typeof p.sel === "function" ? p.sel() : $(p.sel), p, false); } });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && TOUR.activo) cerrarTour(); });

  $$(".botones-dia button").forEach((b) => (b.onclick = () => avanzarTiempo(Number(b.dataset.dias))));
  $("#slider-dias").addEventListener("input", actualizarSlider);
  $("#ir").onclick = () => avanzarTiempo(Number($("#slider-dias").value));
  $("#reiniciar").onclick = reiniciar;

  const panel = $("#panel");
  const alternar = (abrir) => {
    panel.classList.toggle("abierto", abrir);
    panel.setAttribute("aria-hidden", String(!abrir));
    $("#btn-panel").setAttribute("aria-expanded", String(abrir));
    $("#btn-panel").classList.toggle("activo", abrir);
    document.body.classList.toggle("con-panel", abrir);
    if (abrir) pintarPanel();
  };
  $("#btn-panel").onclick = () => alternar(!panel.classList.contains("abierto"));
  $("#cerrar-panel").onclick = () => alternar(false);
  $("#tabs-panel").addEventListener("click", (ev) => { const t = ev.target.closest("[data-tab]"); if (t) { S.panelTab = t.dataset.tab; pintarPanel(); } });
  $("#panel-cuerpo").addEventListener("toggle", (ev) => {
    const d = ev.target.closest?.("details.libro");
    if (d) d.open ? S.abiertos.add(d.dataset.slug) : S.abiertos.delete(d.dataset.slug);
  }, true);

  cargarBasePublica();
  await refrescar();
  setInterval(() => { if (!S.ocupado && !document.hidden && !TOUR.activo) refrescar(); }, 3000);
}

iniciar();
