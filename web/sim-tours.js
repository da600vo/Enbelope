// Laboratorio de ataques (celular del Desconocido) y recorridos guiados con foco sobre la pantalla.

// ═════════════════════ laboratorio de ataques ═════════════════════

const ATAQUES = {
  1: { titulo: "Reenviar el link", texto: "Alguien reenvía el link del sobre de Doña Gladys a este número e intenta abrirlo." },
  2: { titulo: "Pedirle el código a la víctima", texto: "Le escribe a Doña Gladys para que le dé el código del SMS. Aunque lo logre, ¿entra?" },
  3: { titulo: "Hacerse pasar por Carlos", texto: "Escribe como si fuera Carlos, con prisa y pidiendo plata o un código." },
  4: { titulo: "Interceptar los SMS de la víctima", texto: "Si alguien consigue que le pasen el número de Doña Gladys a su chip (SIM swap), los SMS le llegan a él. No pasa solo: aquí se prueba, y se ve si alcanza." },
};

const sobreDeGladys = () => (S.E.perfiles.gladys.sobres_para_mi || []).find((l) => ["ACTIVO", "LIQUIDADO"].includes(l.estado)) || null;

function vistaLaboratorio() {
  const objetivo = sobreDeGladys();
  const tarjetas = Object.entries(ATAQUES).map(([id, a]) => {
    const pasos = S.lab.pasos[id] || [];
    const corre = S.lab.corriendo === id;
    return `<div class="ataque" data-tour="ataque-${id}">
      <h4>${ico("bug")}${esc(a.titulo)}</h4><p>${esc(a.texto)}</p>
      ${pasos.length ? `<ul class="pasos-ataque">${pasos.map((p) => `<li class="${p.t}">${ico(p.t === "ok" ? "checkc" : p.t === "no" ? "close" : "info", "mini")}<span>${esc(p.txt)}</span></li>`).join("")}</ul>` : ""}
      ${pasos.some((p) => p.cierre) ? `<div class="capa-detuvo">${esc(pasos.find((p) => p.cierre).cierre)}</div>` : ""}
      <button class="btn chico ${pasos.length ? "suave" : ""}" data-acc="lab-${id}" ${corre || !objetivo ? "disabled" : ""}>${corre ? "Probando…" : pasos.length ? "Probar de nuevo" : "Probar ataque"}</button>
    </div>`;
  }).join("");
  const cuerpo = `<div class="lab">
    <div class="lab-objetivo"><b>Objetivo: Doña Gladys</b><br><span class="tenue">${objetivo ? `Tiene un sobre de Carlos: «${esc(objetivo.titulo || "Sobre")}».` : "Todavía no tiene ningún sobre. Carlos debe enviarle uno primero."}</span>
      ${objetivo ? "" : `<div style="margin-top:8px"><button class="btn chico" data-acc="lab-crear">Crear un sobre de prueba</button></div>`}</div>
    ${tarjetas}
    <button class="btn chico suave" data-acc="lab-limpiar">Limpiar resultados</button>
    ${S.lab.sim ? `<button class="btn chico peligro" data-acc="lab-sim-off">Dejar de interceptar los SMS</button>` : ""}</div>`;
  return pantallaApp(`<div class="cab-app"><b>Laboratorio de ataques</b></div>`, cuerpo);
}

async function crearSobreRapido() {
  await api("/sobres", { method: "POST", token: tokCarlos(), body: {
    modo_fondeo: "INDIVIDUAL", destino_fondos: "BOVEDA_RECEPTOR", modo_entrega: "INMEDIATO", titulo: "Sobre de prueba",
    monto_inicial_usd: 50, dias_gracia_reclamo: 14, cancelable: true, destinatario_slug: "gladys", reparto: "EQUITATIVO", participantes: [],
  } });
  await refrescar({ actor: "carlos" });
}

function pasoLab(id, t, txt, cierre) {
  (S.lab.pasos[id] = S.lab.pasos[id] || []).push({ t, txt, cierre });
  if (S.activo === "intruso") pintarDer();
}

const smsDe = (slug) => perfil(slug).mensajes.filter((m) => m.canal === "SMS_OTP");

async function accionLab(el) {
  const acc = el.dataset.acc;
  if (acc === "lab-limpiar") { S.lab.pasos = {}; return pintarDer(); }
  if (acc === "lab-sim-off") { S.lab.sim = false; return pintarDer(); }
  if (acc === "lab-crear") { try { await crearSobreRapido(); } catch (e) { toast(e.message, "error"); } return; }
  const id = acc.replace("lab-", "");
  if (ATAQUES[id]) await ejecutarAtaque(id);
}

async function ejecutarAtaque(id) {
  if (S.lab.corriendo) return;
  const obj = sobreDeGladys();
  if (!obj) return toast("Primero hace falta un sobre para Doña Gladys", "error");
  S.lab.corriendo = id;
  S.lab.pasos[id] = [];
  pintarDer();
  const token = obj.token_reclamo;
  const pausa = () => espera(900);
  try {
    if (id === "1") {
      pasoLab(id, "info", "El link del sobre se reenvía a este número.");
      const antes = smsDe("gladys").length;
      await api("/demo/compartir", { method: "POST", body: { sobre_token: token, tipo_link: "reclamo", destinatarios_slugs: ["intruso"] } });
      await refrescar({ actor: "carlos" }); await espera(DELAY_RED_MS + 300);
      await pausa();
      abrirLink("intruso", `/s/${token}`);
      pasoLab(id, "info", "Abre el link: no se ve ningún monto ni nombre hasta confirmar la identidad.");
      await pausa();
      const btn = await esperarEn("intruso", "#btn-otp"); btn?.click();
      await espera(1200);
      await refrescar({ actor: "intruso" }); await espera(DELAY_RED_MS + 300);
      const llego = smsDe("gladys").length > antes, enMio = smsDe("intruso").length > 0;
      pasoLab(id, llego && !enMio ? "ok" : "no", llego && !enMio ? "El SMS con el código llegó al celular de Doña Gladys, no a este." : "El código llegó a un lugar inesperado.");
      pasoLab(id, "no", "Sin el código no puede avanzar.", "Detenido: el código solo se envía al celular que Carlos dejó fijo.");
    } else if (id === "2") {
      pasoLab(id, "info", "Le escribe a Doña Gladys pidiéndole el código.");
      await api("/demo/chat", { method: "POST", body: { de: "intruso", a: "gladys", texto: "Hola Doña Gladys, soy de Belo. Le llegó un código por SMS, ¿me lo dice para activar su sobre?" } });
      await refrescar({ actor: "intruso" }); await espera(DELAY_RED_MS + 300);
      await pausa();
      for (let i = 0; i < 2; i++) { try { await api(`/sobres/${token}/otp`, { method: "POST" }); } catch {} }
      await refrescar({ actor: "intruso" }); await espera(DELAY_RED_MS + 300);
      pasoLab(id, "info", "Pidió dos códigos seguidos: Belo lo nota y marca el intento como sospechoso.");
      await pausa();
      const codigo = smsDe("gladys").map((m) => m.codigo_otp).filter(Boolean).pop();
      pasoLab(id, "info", `Supongamos que Doña Gladys le dio el código${codigo ? ` (${codigo})` : ""}.`);
      await pausa();
      try {
        await api(`/sobres/${token}/verificar`, { method: "POST", body: { codigo: codigo || "000000" } });
        pasoLab(id, "no", "Entró al sobre. Esto no debería pasar.");
      } catch (e) {
        pasoLab(id, e.datos?.requiere_palabra ? "ok" : "no", e.datos?.requiere_palabra ? "Belo pide además la palabra de la familia, que solo conocen Carlos y su mamá." : e.message);
        pasoLab(id, "no", "Sin la palabra, el código solo no sirve.", "Detenido: con señales raras se pide un segundo dato que no viaja por mensajes.");
      }
    } else if (id === "4") {
      pasoLab(id, "info", "Cambia el chip de Doña Gladys por uno suyo. Desde ahora, sus SMS le llegan también a este celular.");
      S.lab.sim = true;
      pasoLab(id, "info", "Pide el código del sobre dos veces. El SMS aparece en Mensajes, en «Interceptado».");
      for (let i = 0; i < 2; i++) { try { await api(`/sobres/${token}/otp`, { method: "POST" }); } catch {} }
      await refrescar({ actor: "intruso" }); await espera(DELAY_RED_MS + 300);
      const codigo = smsDe("gladys").map((m) => m.codigo_otp).filter(Boolean).pop();
      pasoLab(id, "info", `Lee el código ${codigo || ""} sin que Doña Gladys lo sepa. Esto sí funcionó.`);
      await pausa();
      try {
        await api(`/sobres/${token}/verificar`, { method: "POST", body: { codigo: codigo || "000000" } });
        pasoLab(id, "no", "Entró al sobre. Esto no debería pasar.");
      } catch (e) {
        pasoLab(id, e.datos?.requiere_palabra ? "ok" : "no", e.datos?.requiere_palabra ? "Pero Belo pide la palabra de la familia, que no viaja por SMS." : e.message);
        pasoLab(id, "no", "Con el SMS solo no alcanza.", "Detenido: por eso el sobre no depende solo del celular. Interceptar los SMS da el código, no la palabra ni el documento.");
      }
    } else {
      const texto = "Mami, soy Carlos, cambié de número. Estoy en apuros, mándame ya mismo el código que te llegó o consígname plata urgente.";
      pasoLab(id, "info", "Le escribe a Doña Gladys como si fuera Carlos, desde un número nuevo.");
      await api("/demo/chat", { method: "POST", body: { de: "intruso", a: "gladys", texto } });
      await refrescar({ actor: "intruso" }); await espera(DELAY_RED_MS + 300);
      await pausa();
      const v = await api("/asistente/estafa", { method: "POST", body: { texto } });
      pasoLab(id, v.nivel === "alto" ? "ok" : "no", `El verificador de Belo lo marca como ${v.nivel === "alto" ? "muy probable estafa" : v.nivel}.`);
      v.razones.forEach((r) => pasoLab(id, "info", r));
      pasoLab(id, "info", "Doña Gladys puede tocar «Verificar este mensaje» en su chat.", "Detenido: el mensaje es sospechoso y, aunque ella caiga, el sobre sigue pidiendo su celular y su palabra.");
    }
  } catch (e) { pasoLab(id, "info", e.message); }
  S.lab.corriendo = null;
  pintarDer();
}

// ═════════════════════ recorridos guiados ═════════════════════

const TOUR = { pasos: [], i: 0, caso: null, activo: false };

const enlaceDe = (slug, prefijo) => {
  const ms = perfil(slug).mensajes.filter((m) => m.url_accion && m.url_accion.startsWith(prefijo));
  return ms.length ? ms[ms.length - 1].url_accion : null;
};

async function esperarEn(slug, selector, ms = 8000) {
  const fin = Date.now() + ms;
  while (Date.now() < fin) {
    let el = null;
    try { el = $(`#nav-${slug} iframe`)?.contentDocument?.querySelector(selector); } catch {}
    if (el && !el.disabled) return el;
    await espera(150);
  }
  return null;
}

async function clickEn(slug, selector, despues = 700, ms = 8000) {
  const el = await esperarEn(slug, selector, ms);
  if (el) { await espera(450); el.click(); await espera(despues); }
  return !!el;
}

async function escribirEn(slug, selector, valor) {
  const el = await esperarEn(slug, selector);
  if (!el) return;
  el.value = valor;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  await espera(300);
}

async function pagarEnlace(slug, ruta = "/a/", pre = null) {
  await cambiarPerfil(slug);
  const url = enlaceDe(slug, ruta);
  if (!url) return;
  abrirLink(slug, url);
  if (pre) await pre();
  await clickEn(slug, "#btn-pagar", 2800);
}

const volverInicio = async () => { S.appIzq = "belo"; S.vistaIzq = "inicio"; S.hoja = null; pintarIzq(); await espera(200); };
const abrirForm = async (vista, datos) => {
  reiniciarFormularios();
  S.appIzq = "belo"; S.vistaIzq = vista; S.hoja = null;
  Object.assign(F, datos);
  if (vista === "fondo" && F.modo === "DIVIDIR") { S.pagos = await api("/me/pagos", { token: tokCarlos() }); }
  pintarIzq();
  await espera(250);
};
const enviarFormulario = async () => { await crearDesdeFormulario(); await espera(DELAY_RED_MS + 500); };
const mostrarConfirmacion = async () => { S.hoja = { lado: "izq", tipo: "confirmar-envio" }; pintarIzq(); await espera(250); };

const gladysAbreSobre = async () => {
  await cambiarPerfil("gladys");
  S.appDer.gladys = "mensajes"; S.hilo.gladys = "p:carlos"; pintarDer(); await espera(600);
};

const verCelular = (slug, app) => async () => { await cambiarPerfil(slug); if (app) S.appDer[slug] = app; pintarDer(); await espera(400); };

const TOURS = {
  intro: {
    nombre: "Conoce la demo", sub: "Un vistazo rápido, sin mover plata", num: "i", sinReset: true,
    pasos: [
      { sel: "#cab-izq", titulo: "Este es tu celular", texto: "Eres Carlos, vives en Estados Unidos y tienes la app de Belo con $500 en dólares digitales. Desde aquí puedes enviar sobres con plata, reunir fondos con tus amigos y hablar con tus contactos.", antes: volverInicio },
      { sel: "[data-tour=btn-sobre]", titulo: "Enviar sobre: lo principal", texto: "Mandas dólares a alguien por un link, aunque no tenga banco ni app. Puedes ponerlos tú solo o entre varios." },
      { sel: "[data-tour=btn-fondo]", titulo: "Reunir fondos", texto: "Pides plata entre varias personas o divides una cuenta que ya pagaste." },
      { sel: "#cab-der", titulo: "Estos son tus contactos", texto: "Toca cualquiera para ver su celular. Cada uno tiene su país, su moneda y su banco. Ahora estamos viendo a João, en Brasil.", antes: verCelular("joao", "mensajes") },
      { sel: "#dock-der", titulo: "Las apps de cada celular", texto: "Abajo están las apps a las que puedes entrar en cada celular: Mensajes, Navegador y Billetera." },
      { sel: "#dock-der", titulo: "Mensajes", texto: "Aquí llegan los mensajes de tus amigos y los códigos de confirmación por SMS.", antes: verCelular("joao", "mensajes") },
      { sel: "#dock-der", titulo: "Billetera", texto: "Aquí ves la plata que has recibido o la que tienes en tu banco o en tu cuenta.", antes: verCelular("joao", "billetera") },
      { sel: "#timeline", titulo: "Controla el tiempo", texto: "Avanza días para ver cómo se liberan las cuotas semanales o vencen los sobres. Aquí no pasa nada hasta que lo pidas." },
      { sel: "#btn-recorridos", titulo: "¡Ahora pruébalo!", texto: "Elige un recorrido y mira un caso completo, paso a paso: un sobre entre varios, una remesa a mamá, dividir una cuenta o un ataque de seguridad.", antes: verCelular("valentina", "mensajes") },
    ],
  },
  dividir: {
    nombre: "Dividir una cuenta", sub: "Carlos cobra a sus amigos lo que le toca a cada uno", num: "1",
    pasos: [
      { sel: "#cab-izq", titulo: "Una cena entre amigos", texto: "Carlos pagó una cena de $90 y quiere que cada amigo ponga su parte. Este es su celular, con la app de Belo.", antes: volverInicio },
      { sel: "[data-tour=btn-fondo]", titulo: "Reunir fondos", texto: "Sirve para pedir plata entre varios. Hoy usamos «Dividir cuenta»." },
      { sel: "[data-tour=form]", titulo: "Elige el pago y los amigos", texto: "Carlos elige la cena ya pagada, a Valentina, João y Thiago, y reparte por igual: $22.50 cada uno.", antes: async () => {
          await abrirForm("fondo", { modo: "DIVIDIR", invitar: ["valentina", "joao", "thiago"] });
          F.pago = (S.pagos.find((p) => /cena/i.test(p.descripcion) && !p.ya_dividido) || S.pagos.find((p) => !p.ya_dividido))?.id ?? null; pintarIzq(); } },
      { sel: "[data-tour=crear]", titulo: "Cobrar a cada uno", texto: "A cada persona le llega su parte por WhatsApp, en su moneda. Carlos no paga nada de nuevo.", siguiente: "Cobrar", alSiguiente: enviarFormulario },
      { sel: "#tel-der", titulo: "Valentina paga con Bre-B", texto: "Ve cuánto paga en pesos, el costo de cambio y cuánto llega, antes de confirmar. El precio queda fijo 15 minutos.", antes: () => pagarEnlace("valentina") },
      { sel: "#tel-der", titulo: "João paga con Pix", texto: "Paga en reales. Sin cuenta Belo, el cambio de moneda lleva un costo que se ve de entrada.", antes: () => pagarEnlace("joao") },
      { sel: "#tel-der", titulo: "Thiago paga con su cuenta Belo", texto: "Entre cuentas Belo no hay comisión. Con su parte, la cuenta queda completa.", antes: () => pagarEnlace("thiago") },
      { sel: "#tel-izq", titulo: "Cuenta completa", texto: "La plata de cada uno entró al saldo de Carlos. Todo quedó registrado en el libro contable.", antes: volverInicio },
      { sel: "#btn-panel", titulo: "Mira el detalle", texto: "El panel muestra el libro de cada persona y lo que esto significa para Belo." },
    ],
  },
  remesa: {
    nombre: "Remesa a mamá", sub: "Un sobre para quien no tiene banco ni app", num: "2",
    pasos: [
      { sel: "#cab-izq", titulo: "Una remesa a mamá", texto: "Carlos quiere mandarle dólares a Doña Gladys, que nunca tuvo banco ni app.", antes: volverInicio },
      { sel: "[data-tour=btn-sobre]", titulo: "Enviar sobre", texto: "Manda dólares a alguien, aunque no tenga cuenta." },
      { sel: "[data-tour=form]", titulo: "Cuatro cuotas semanales", texto: "$100 en cuatro cuotas de $25. Es cancelable: lo que no se libere puede volver a él.", antes: () => abrirForm("sobre", { titulo: "Mercado de mamá", monto: 100, dest: "gladys", entrega: "SEMANAL", semanas: 4, gracia: 14, cancelable: true, mensaje: "Para la plaza de cada semana" }) },
      { sel: "[data-tour=crear]", titulo: "Revisar y enviar", texto: "Antes de enviar, Belo confirma a quién va.", siguiente: "Continuar", alSiguiente: mostrarConfirmacion },
      { sel: "[data-tour=confirmar-envio]", titulo: "Confirma el destinatario", texto: "Ve el nombre enmascarado del destinatario. Por ser el primer envío a ese número, el máximo es $200.00; sube cuando lo abra.", siguiente: "Sí, enviar", alSiguiente: async () => { S.hoja = null; pintarIzq(); await enviarFormulario(); } },
      { sel: "#tel-der", titulo: "Le llega por WhatsApp", texto: "Con un link y un código de seguridad que debe coincidir. Aún no se ve ningún monto.", antes: gladysAbreSobre },
      { sel: "#tel-der", titulo: "Pide su código", texto: "Abre el link y pide el código. Le llega por SMS, solo al celular que dejó Carlos.", antes: async () => { abrirLink("gladys", enlaceDe("gladys", "/s/")); await clickEn("gladys", "#btn-otp", 2800); } },
      { sel: "#tel-der", titulo: "Entra con el SMS", texto: "Usa el código y pasa al segundo paso.", antes: async () => {
          const sms = smsDe("gladys").pop();
          if (sms) usarCodigo("gladys", sms.sobre_token, sms.codigo_otp);
          await espera(900); await clickEn("gladys", "#btn-verificar", 1800); } },
      { sel: "#tel-der", titulo: "Confirma quién es", texto: "Sus datos ya están verificados; los revisa, marca que no es un robot y confirma. Recién ahí ve cuánto le enviaron.", antes: async () => {
          await clickEn("gladys", "#captcha-check", 600); await clickEn("gladys", "#btn-identidad", 2200); } },
      { sel: "#tel-der", titulo: "Sin banco: efectivo o $belotag", texto: "Sin banco ni cuenta puede retirar en efectivo en un corresponsal, o dejar sus dólares en un $belotag. Belo le sugiere abrir una cuenta gratis.", antes: async () => {
          await clickEn("gladys", "[data-salida=EFECTIVO_CORRESPONSAL]", 1200); } },
      { sel: "#tel-der", titulo: "Abre su cuenta Belo", texto: "Con un toque, gratis. Ahora también puede sacar a una llave Bre-B.", antes: async () => {
          await clickEn("gladys", "#btn-abrir-belo", 2200); await espera(600); } },
      { sel: "#tel-der", titulo: "Saca solo lo que necesita", texto: "Retira $10 a Bre-B. El resto sigue guardado en dólares.", antes: async () => {
          await clickEn("gladys", "[data-salida=LLAVE_BRE_B]", 900); await escribirEn("gladys", "#monto-retiro", "10"); await clickEn("gladys", "#btn-sacar", 1200); await clickEn("gladys", "#btn-confirmar-sacar", 2500); } },
      { sel: "#timeline", titulo: "Que pase el tiempo", texto: "Con +7 días se libera la segunda cuota y Doña Gladys recibe un aviso.", siguiente: "Avanzar 7 días", alSiguiente: async () => { await avanzarTiempo(7); await espera(DELAY_RED_MS + 400); } },
    ],
  },
  varios: {
    nombre: "Sobre entre varios", sub: "Varios ponen y Carlos cancela antes de que lo abran", num: "3",
    pasos: [
      { sel: "#cab-izq", titulo: "Entre todos para mamá", texto: "Carlos, Valentina y Thiago ponen para un regalo a Doña Gladys.", antes: volverInicio },
      { sel: "[data-tour=form]", titulo: "Solo yo o entre varios", texto: "Con «Entre varios», cada persona ve cuánto le toca. Total $120: $40 cada uno.", antes: () => abrirForm("sobre", { quien: "VARIOS", titulo: "Regalo de mamá", monto: 120, dest: "gladys", invitar: ["valentina", "thiago"], inicial: 40, entrega: "INMEDIATO", cancelable: true, mensaje: "De sus tres hijos de corazón" }) },
      { sel: "[data-tour=crear]", titulo: "Revisar y enviar", texto: "Los links salen a Valentina y Thiago.", siguiente: "Continuar", alSiguiente: mostrarConfirmacion },
      { sel: "[data-tour=confirmar-envio]", titulo: "Confirma el destinatario", texto: "Siempre se confirma a quién va el sobre.", siguiente: "Sí, enviar", alSiguiente: async () => { S.hoja = null; pintarIzq(); await enviarFormulario(); } },
      { sel: "#tel-der", titulo: "Valentina pone su parte", texto: "Paga $40 con su llave Bre-B.", antes: () => pagarEnlace("valentina") },
      { sel: "#tel-der", titulo: "Thiago pone su parte", texto: "Con su cuenta Belo, sin comisión. Con eso el sobre queda completo y se manda a Doña Gladys.", antes: () => pagarEnlace("thiago") },
      { sel: "#tel-izq", titulo: "Carlos se arrepiente", texto: "Doña Gladys todavía no lo abrió, así que Carlos puede cancelar.", antes: volverInicio },
      { sel: "[data-tour=cancelar]", titulo: "Cancelar", texto: "Cancelar devuelve a cada persona lo que puso, por el mismo medio con que pagó. No se lo queda Carlos.", siguiente: "Cancelar el sobre", alSiguiente: async () => {
          const s = S.izq.sobres.filter((x) => x.creador.slug_demo === "carlos" && x.puede_cancelar).pop();
          if (s) await cancelarSobre(s.id); await espera(DELAY_RED_MS + 500); } },
      { sel: "#tel-der", titulo: "Valentina recupera sus pesos", texto: "Le devolvieron lo que puso, en pesos y a su llave Bre-B.", antes: async () => { await cambiarPerfil("valentina"); S.appDer.valentina = "mensajes"; S.hilo.valentina = null; pintarDer(); } },
      { sel: "#btn-panel", titulo: "Todo cuadra", texto: "El libro contable muestra cada devolución. Ningún dólar se pierde." },
    ],
  },
  seguridad: {
    nombre: "Seguridad: laboratorio de ataques", sub: "Un desconocido intenta robar el sobre de mamá", num: "4",
    pasos: [
      { sel: "#cab-der", titulo: "Un número desconocido", texto: "Alguien que Carlos no tiene guardado va a intentar quedarse con el sobre de Doña Gladys.", antes: async () => {
          if (!sobreDeGladys()) await crearSobreRapido();
          await cambiarPerfil("intruso"); S.appDer.intruso = "laboratorio"; pintarDer(); } },
      { sel: "[data-tour=ataque-1]", titulo: "Ataque 1: reenviar el link", texto: "Tiene el link, pero el código no llega a su celular: llega al de Doña Gladys.", siguiente: "Probar ataque", alSiguiente: () => ejecutarAtaque("1") },
      { sel: "[data-tour=ataque-2]", titulo: "Ataque 2: pedirle el código", texto: "Aunque Doña Gladys le diera el código, Belo pide además la palabra de la familia.", siguiente: "Probar ataque", alSiguiente: () => ejecutarAtaque("2") },
      { sel: "[data-tour=ataque-3]", titulo: "Ataque 3: hacerse pasar por Carlos", texto: "El verificador reconoce el cuento del familiar en apuros.", siguiente: "Probar ataque", alSiguiente: () => ejecutarAtaque("3") },
      { sel: "#tel-der", titulo: "Doña Gladys se defiende", texto: "En su chat, el mensaje del desconocido tiene el botón «Verificar este mensaje».", antes: async () => { await cambiarPerfil("gladys"); S.appDer.gladys = "mensajes"; S.hilo.gladys = `p:intruso`; pintarDer(); } },
    ],
  },
};

const ORDEN_MENU = ["varios", "remesa", "dividir", "seguridad"];

function conectarTours() {
  const menu = $("#menu-recorridos");
  const item = (k, num) => `<button role="menuitem" data-tour-caso="${k}"><i>${num}</i><span><b>${TOURS[k].nombre}</b><small>${TOURS[k].sub}</small></span></button>`;
  menu.innerHTML = ORDEN_MENU.map((k, i) => item(k, i + 1)).join("") + `<div class="menu-sep"></div>` + item("intro", "?");
  $("#btn-recorridos").classList.add("pruebame");
  $("#btn-recorridos").onclick = (ev) => {
    ev.stopPropagation();
    const abrir = menu.classList.contains("oculto");
    menu.classList.toggle("oculto", !abrir);
    $("#btn-recorridos").setAttribute("aria-expanded", String(abrir));
  };
  menu.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-tour-caso]");
    if (!b) return;
    menu.classList.add("oculto");
    iniciarTour(b.dataset.tourCaso);
  });
  document.addEventListener("click", (ev) => { if (!ev.target.closest("#menu-recorridos, #btn-recorridos")) menu.classList.add("oculto"); });
  $("#tour").addEventListener("click", (ev) => {
    const a = ev.target.closest("[data-tour-acc]")?.dataset.tourAcc;
    if (a === "salir") salirTour();
    else if (a === "atras") mostrarPaso(Math.max(0, TOUR.i - 1), { sinAntes: true });
    else if (a === "sig") tourSiguiente();
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && TOUR.activo) salirTour(); });
}

const estadoLimpio = () => S.E && S.E.sobres.length === 0 && S.E.reloj.dias_avanzados === 0 && Object.values(S.E.perfiles).every((p) => p.mensajes.length === 0 && p.enviados.length === 0);

async function iniciarTour(caso) {
  if (TOUR.activo) return;
  const t = TOURS[caso];
  if (!t.sinReset && !estadoLimpio()) {
    if (!confirm("Los recorridos empiezan desde cero. Se reiniciará la demo (saldos, sobres y mensajes). ¿Seguimos?")) return;
    await reiniciarDemo();
  }
  TOUR.caso = caso;
  TOUR.pasos = t.pasos;
  TOUR.i = 0;
  TOUR.activo = true;
  $("#tour").classList.remove("oculto");
  mostrarPaso(0);
}

function cerrarTour() {
  TOUR.activo = false;
  $("#tour").classList.add("oculto");
  $("#tour").innerHTML = "";
}

// Salir a mitad de un recorrido deja todo como estaba antes de empezar: la demo vuelve a su estado inicial.
async function salirTour() {
  const caso = TOUR.caso;
  cerrarTour();
  if (!TOURS[caso].sinReset) await reiniciarDemo();
  else { await cambiarPerfil("valentina"); S.appDer.valentina = "mensajes"; pintarDer(); }
}

const elementoDelPaso = (paso) => (typeof paso.sel === "function" ? paso.sel() : $(paso.sel));

async function mostrarPaso(i, { sinAntes = false } = {}) {
  if (!TOUR.activo) return;
  const paso = TOUR.pasos[i];
  TOUR.i = i;
  pintarTour(null, paso, true);
  if (paso.antes && !sinAntes) { try { await paso.antes(); } catch (e) { toast(e.message, "error"); } }
  if (!TOUR.activo || TOUR.i !== i) return;
  await espera(80);
  pintarTour(elementoDelPaso(paso), paso, false);
}

function tourReposicionar() {
  const p = TOUR.pasos[TOUR.i];
  if (p) pintarTour(elementoDelPaso(p), p, false);
}

function pintarTour(el, paso, cargando) {
  const raiz = $("#tour");
  const total = TOUR.pasos.length;
  if (cargando) {
    raiz.innerHTML = `<div class="tour-capa"></div><div class="tour-cargando"><span class="punto"></span>${esc(paso.titulo)}</div>`;
    return;
  }
  const r = el ? el.getBoundingClientRect() : null;
  const pad = 8, ancho = 320, vw = window.innerWidth, vh = window.innerHeight;
  const hueco = r ? `left:${r.left - pad}px;top:${r.top - pad}px;width:${r.width + pad * 2}px;height:${r.height + pad * 2}px` : "left:50%;top:50%;width:0;height:0";
  let pos = `left:${Math.max(12, (vw - ancho) / 2)}px;top:${Math.max(12, vh / 2 - 90)}px`, lado = "";
  if (r) {
    const arriba = Math.min(Math.max(12, r.top + r.height / 2 - 100), vh - 250);
    if (vw - r.right >= ancho + 28) { pos = `left:${r.right + pad + 16}px;top:${arriba}px`; lado = "izq"; }
    else if (r.left >= ancho + 28) { pos = `left:${r.left - pad - 16 - ancho}px;top:${arriba}px`; lado = "der"; }
    else if (vh - r.bottom >= 230) { pos = `left:${Math.min(Math.max(12, r.left), vw - ancho - 12)}px;top:${r.bottom + pad + 16}px`; lado = "arriba"; }
    else { pos = `left:${Math.min(Math.max(12, r.left), vw - ancho - 12)}px;top:${Math.max(12, r.top - pad - 16 - 200)}px`; lado = "abajo"; }
  }
  raiz.innerHTML = `
    <div class="tour-capa"></div>
    <div class="tour-hueco" style="${hueco}"></div>
    <div class="tour-tarjeta ${lado}" style="${pos};width:${ancho}px">
      <div class="tour-paso">${esc(TOURS[TOUR.caso].nombre)} · ${TOUR.i + 1} de ${total}</div>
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
