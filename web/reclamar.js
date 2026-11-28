// Página del destinatario: abre el link, ve el sobre, "Aceptar dinero" → OTP (crea cuenta si es nueva) → saldo.

const $ = (s) => document.querySelector(s);
const TOKEN = location.pathname.split("/").filter(Boolean).pop();
let SOBRE = null;
let estadoAccion = null; // qué está mostrando #accion, para no pisarlo en cada polling
let moneda = prefMoneda();
let poll = null;

async function cargar() {
  try {
    SOBRE = await api(`/sobres/${TOKEN}`);
    renderSobre();
    renderAccion();
    if (["RECLAMADO", "DEVUELTO"].includes(SOBRE.estado)) clearInterval(poll);
  } catch (e) {
    clearInterval(poll);
    $("#sobre").innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
}

function renderSobre() {
  const s = SOBRE;
  const vaca = s.tipo === "vaca";
  const otros = vaca ? [...new Set((s.aportes || []).map((a) => a.nombre))].filter((n) => n !== s.creador_nombre) : [];
  const de = otros.length ? `${esc(s.creador_nombre)} y ${otros.length} persona(s) más` : esc(s.creador_nombre);
  $("#sobre").innerHTML = `
    <p class="muted" style="margin:0">${de} te ${otros.length ? "enviaron" : "envió"} un sobre</p>
    <h2 style="margin:6px 0">${esc(s.titulo || "🎁 Un sobre para ti")}</h2>
    ${s.mensaje ? `<p>“${esc(s.mensaje)}”</p>` : ""}
    <div class="big">${fmtUSD(s.total_usd)}</div>
    <div class="row"><span class="muted">≈ ${TASAS ? fmtNum(usdA(s.total_usd, moneda)) : "…"} ${moneda}</span>
      <select id="moneda" style="width:auto">${opcionesMonedas(moneda)}</select></div>
    ${vaca && s.meta_usd ? progreso(s.total_usd, s.meta_usd) : ""}
    ${otros.length ? `<p class="small muted">Aportaron: ${[s.creador_nombre, ...otros].map(esc).join(", ")}</p>` : ""}
    ${s.requiere_documento ? `<p class="small">🔒 Solo lo puede recibir el documento terminado en <b class="mono">${esc(s.destinatario_mask)}</b></p>` : ""}
    <div class="row">${badge(s.estado)}
      ${["CREADO", "RECIBIENDO_APORTES", "LISTO"].includes(s.estado) ? `<span class="small muted" data-vence="${s.vence_en}"></span>` : ""}</div>`;
  $("#moneda").onchange = (e) => { moneda = prefMoneda(e.target.value); renderSobre(); };
}

function renderAccion() {
  const s = SOBRE;
  const box = $("#accion");
  const clave = s.estado;
  if (["login", "exito", "error"].includes(estadoAccion)) return; // el usuario está en medio de algo
  if (clave === estadoAccion) return;
  estadoAccion = clave;
  box.hidden = false;

  if (s.vista === "creador") {
    box.innerHTML = `<p>Este es <b>tu</b> sobre. Envía este link a quien lo va a recibir.
      Para probarlo como otra persona, ábrelo en otra pestaña o ventana de incógnito.</p>`;
    return;
  }
  if (s.estado === "LISTO") {
    box.innerHTML = `<button id="aceptar" style="width:100%;font-size:1.1rem">Aceptar dinero</button>
      <p class="small muted center">Sin descargar nada. Tus dólares quedan guardados en Belo.</p>`;
    $("#aceptar").onclick = aceptar;
  } else if (s.estado === "RECIBIENDO_APORTES") {
    box.innerHTML = `<p>⏳ Este sobre todavía se está llenando. Esta página se actualiza sola: vas a poder recibirlo apenas esté listo.</p>`;
  } else if (s.estado === "RECLAMADO") {
    box.innerHTML = `<p>✅ Este sobre ya fue recibido${s.reclamado_por ? ` por <b>${esc(s.reclamado_por)}</b>` : ""}.</p>`;
  } else {
    box.innerHTML = `<p>⏰ Este sobre venció sin ser reclamado y el dinero volvió a ${esc(s.creador_nombre)}.</p>`;
  }
}

function aceptar() {
  if (Sesion.token) return reclamar();
  estadoAccion = "login";
  montarLogin($("#accion"), {
    contexto: "reclamo",
    intro: `<p><b>Para recibirlo, identifícate.</b> Si es tu primera vez, creamos tu cuenta Belo en segundos con tu documento
            y el sobre será tu primer saldo.</p>`,
    onLogin: () => reclamar(),
  });
}

async function reclamar() {
  const box = $("#accion");
  try {
    box.innerHTML = `<p class="center muted">Depositando en tu cuenta…</p>`;
    const r = await api(`/sobres/${TOKEN}/reclamar`, { method: "POST" });
    estadoAccion = "exito";
    clearInterval(poll);
    SOBRE = r.sobre;
    renderSobre();
    box.innerHTML = `
      <div class="center">
        <div style="font-size:3rem">🎉</div>
        <h2>¡Recibiste ${fmtUSD(r.monto_usd)}!</h2>
        <p>Hola, <b>${esc(r.usuario.nombre)}</b>. Tu saldo en Belo ahora es</p>
        <div class="big">${fmtUSD(r.usuario.saldo_usd)}</div>
        <p class="muted">≈ ${TASAS ? fmtNum(usdA(r.usuario.saldo_usd, moneda)) : ""} ${moneda} · guardados en dólares digitales</p>
        <a href="/"><button style="width:100%">Ir a mi cuenta</button></a>
      </div>`;
  } catch (e) {
    estadoAccion = "error";
    box.innerHTML = `<p class="error">${esc(e.message)}</p>
      ${e.status === 403 && Sesion.token ? `<button class="secondary" id="otra">Entrar con otro documento</button>` : ""}`;
    const otra = $("#otra");
    if (otra) otra.onclick = () => { Sesion.cerrar(); aceptar(); };
  }
}

alCambiarTasas.push(() => SOBRE && estadoAccion !== "exito" && renderSobre());
iniciarTasas();
cargar();
poll = setInterval(cargar, 3000);
