// Panel del usuario: saldo, crear sobres/vacas, ver sus sobres y notificaciones (polling).

const $ = (s) => document.querySelector(s);
let USUARIO = null;
let ultimaNoti = 0;
let ultimoRenderSobres = "";
let pollTimer = null;
let moneda = prefMoneda();

// ───────── sesión ─────────

function mostrarLogin() {
  clearInterval(pollTimer);
  $("#vista-app").hidden = true;
  $("#vista-login").hidden = false;
  $("#usuario-box").innerHTML = "";
  montarLogin($("#login"), {
    contexto: "registro",
    onLogin: (r) => {
      if (r.nuevo) toast(`¡Bienvenido, ${r.usuario.nombre}! Tu cuenta arranca con ${fmtUSD(r.usuario.saldo_usd)}`);
      iniciarApp();
    },
  });
}

async function iniciarApp() {
  $("#vista-login").hidden = true;
  $("#vista-app").hidden = false;
  ultimaNoti = 0;
  ultimoRenderSobres = "";
  $("#notis").innerHTML = "";
  await refrescar(true);
  clearInterval(pollTimer);
  pollTimer = setInterval(() => refrescar(false), 3000);
}

$("#usuario-box").addEventListener("click", (e) => {
  if (e.target.id === "salir") {
    Sesion.cerrar();
    mostrarLogin();
  }
});

// ───────── polling ─────────

async function refrescar(primeraVez) {
  try {
    const [me, sobres, notis, movs] = await Promise.all([
      api("/me"),
      api("/me/sobres"),
      api(`/notificaciones?desde=${ultimaNoti}`),
      api("/me/movimientos"),
    ]);
    USUARIO = me;
    renderUsuario();
    renderSobres(sobres);
    renderNotis(notis, primeraVez);
    renderMovs(movs);
  } catch (e) {
    if (e.status === 401) mostrarLogin();
  }
}

function renderUsuario() {
  $("#usuario-box").innerHTML = `<span><b>${esc(USUARIO.nombre)}</b> <span class="muted small">doc ${esc(USUARIO.documento)}</span></span>
    <button class="secondary small" id="salir">Salir</button>`;
  $("#saldo").textContent = fmtUSD(USUARIO.saldo_usd);
  renderSaldoLocal();
}

function renderSaldoLocal() {
  if (!USUARIO || !TASAS) return;
  $("#saldo-local").textContent = `≈ ${fmtNum(usdA(USUARIO.saldo_usd, moneda))} ${moneda}`;
  $("#saldo-tabla").innerHTML = Object.entries(TASAS.monedas)
    .map(([c, m]) => `<tr><td>${c} · ${esc(m.nombre)}</td><td>${fmtNum(USUARIO.saldo_usd * m.por_usdt)}</td></tr>`)
    .join("");
}

function renderNotis(notis, primeraVez) {
  const ul = $("#notis");
  if (notis.length) ul.querySelector(".vacio")?.remove();
  for (const n of notis) {
    ultimaNoti = Math.max(ultimaNoti, n.id);
    if (!primeraVez) toast(n.mensaje);
    const li = document.createElement("li");
    li.innerHTML = `${esc(n.mensaje)}<div class="muted small">${new Date(n.creado_en).toLocaleTimeString()}</div>`;
    ul.prepend(li);
  }
  if (!ul.children.length) ul.innerHTML = `<li class="muted vacio">Sin novedades</li>`;
}

const TIPOS_MOV = {
  bono_bienvenida: "🎁 Saldo inicial",
  sobre_creado: "✉️ Sobre creado",
  sobre_recibido: "📥 Sobre recibido",
  devolucion: "↩️ Devolución",
};

function renderMovs(movs) {
  $("#movs").innerHTML = movs.length
    ? movs.map((m) => `<li><div class="row"><span>${TIPOS_MOV[m.tipo] || m.tipo}</span>
        <span class="${m.monto_usd >= 0 ? "pos" : "neg"}">${m.monto_usd >= 0 ? "+" : ""}${fmtNum(m.monto_usd)}</span></div>
        <div class="muted small">${esc(m.descripcion)} · saldo ${fmtUSD(m.saldo_resultante_usd)}</div></li>`).join("")
    : `<li class="muted">Sin movimientos</li>`;
}

// ───────── mis sobres ─────────

function linkBox(label, url, ayuda = "") {
  return `<div class="small" style="margin-top:10px"><b>${label}</b> ${ayuda ? `<span class="muted">${ayuda}</span>` : ""}
    <div class="linkbox"><input readonly value="${esc(url)}">
      <button class="small secondary" data-accion="copiar" data-url="${esc(url)}">Copiar</button>
      <a href="${esc(url)}" target="_blank" rel="noopener"><button class="small secondary" type="button">Abrir</button></a>
    </div></div>`;
}

function tarjetaSobre(s) {
  const activo = ["CREADO", "RECIBIENDO_APORTES", "LISTO"].includes(s.estado);
  const esVaca = s.tipo === "vaca";
  const para = s.destinatario_documento ? `para el doc. <b>${esc(s.destinatario_documento)}</b>` : "para quien tenga el link";
  let html = `<div class="card" style="margin-bottom:12px">
    <div class="row"><b>${esVaca ? "🐄" : "✉️"} ${esc(s.titulo || (esVaca ? "Vaca" : "Sobre"))}</b>${badge(s.estado)}</div>
    <div class="muted small">${esVaca ? "Vaca" : "Sobre simple"} · ${para}</div>
    <div class="big">${fmtUSD(s.total_usd)}</div>
    ${TASAS ? `<div class="muted small">≈ ${fmtNum(usdA(s.total_usd, moneda))} ${moneda}</div>` : ""}
    ${esVaca ? progreso(s.total_usd, s.meta_usd) : ""}
    ${activo ? `<div class="small muted" data-vence="${s.vence_en}">⏳ vence en ${tiempoRestante(s.vence_en)}</div>` : ""}
    ${s.estado === "RECLAMADO" ? `<div class="small">Lo recibió <b>${esc(s.reclamado_por || "")}</b></div>` : ""}
    ${s.estado === "DEVUELTO" ? `<div class="small">Venció sin reclamarse; la plata volvió a tu saldo.</div>` : ""}`;

  if (esVaca && s.acepta_aportes) html += linkBox("🔗 Link de aportes", linkAporte(s.token_aporte), "compártelo con quienes ponen plata");
  if (activo)
    html += linkBox(
      "🎁 Link para recibir",
      linkReclamo(s.token_reclamo),
      esVaca && s.estado !== "LISTO" ? "se podrá reclamar cuando la vaca esté lista" : "envíaselo a quien recibe"
    );

  if (esVaca && s.aportes?.length) {
    html += `<details class="small" style="margin-top:10px"><summary>${s.aportes.length} aporte(s)</summary><ul class="list">
      ${s.aportes.map((a) => `<li><div class="row"><span>${esc(a.nombre)} <span class="muted">· ${esc(a.metodo)}</span></span><b>${fmtUSD(a.monto_usd)}</b></div>
        <div class="muted small">${fmtNum(a.monto_local)} ${a.moneda} @ ${fmtNum(a.tasa, 4)}</div></li>`).join("")}</ul></details>`;
  }

  const acciones = [];
  if (esVaca && s.acepta_aportes) acciones.push(`<button class="small secondary" data-accion="cerrar" data-token="${s.token_reclamo}">Cerrar vaca${s.estado === "RECIBIENDO_APORTES" ? " (pasar a LISTO)" : ""}</button>`);
  if (activo) acciones.push(`<button class="small danger" data-accion="vencer" data-token="${s.token_reclamo}">⏩ Vencer ahora (demo)</button>`);
  if (acciones.length) html += `<div class="row" style="justify-content:flex-start;margin-top:12px">${acciones.join("")}</div>`;
  return html + "</div>";
}

function renderSobres(sobres) {
  const clave = JSON.stringify(sobres) + moneda + (TASAS ? "t" : "");
  if (clave === ultimoRenderSobres) return; // evita parpadeos si nada cambió
  ultimoRenderSobres = clave;
  $("#sobres").innerHTML = sobres.length ? sobres.map(tarjetaSobre).join("") : `<p class="muted">Todavía no creaste sobres.</p>`;
}

$("#sobres").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-accion]");
  if (!btn) return;
  const { accion, token, url } = btn.dataset;
  if (accion === "copiar") return copiar(url);
  try {
    btn.disabled = true;
    if (accion === "cerrar") {
      await api(`/sobres/${token}/cerrar`, { method: "POST" });
      toast("Vaca cerrada: ya no recibe aportes y está lista para reclamar");
    }
    if (accion === "vencer") {
      if (!confirm("¿Forzar el vencimiento? La plata vuelve a tu saldo.")) return;
      await api(`/demo/sobres/${token}/vencer`, { method: "POST" });
    }
    await refrescar(false);
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

// ───────── crear sobre ─────────

const fCrear = $("#f-crear");

function actualizarFormTipo() {
  const vaca = fCrear.tipo.value === "vaca";
  $("#lbl-meta").hidden = !vaca;
  $("#lbl-monto").firstChild.textContent = vaca ? "Tu aporte inicial (USD, puede ser 0) " : "Monto (USD) ";
  if (vaca && fCrear.monto.value === "20") fCrear.monto.value = "0";
  if (!vaca && Number(fCrear.monto.value) === 0) fCrear.monto.value = "20";
  $("#tipo-ayuda").textContent = vaca
    ? "Una vaca junta aportes de varias personas (sin cuenta Belo, por su riel local). Cuando llega a la meta, o la cierras, se puede reclamar."
    : "El monto sale de tu saldo ahora y queda guardado en el sobre hasta que lo reclamen.";
  actualizarMontoLocal();
}

function actualizarMontoLocal() {
  const v = Number(fCrear.monto.value || 0);
  $("#monto-local").textContent = TASAS && v ? `≈ ${fmtNum(usdA(v, moneda))} ${moneda}` : "";
}

fCrear.addEventListener("change", (e) => e.target.name === "tipo" && actualizarFormTipo());
fCrear.monto.addEventListener("input", actualizarMontoLocal);

fCrear.addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("#crear-error");
  err.hidden = true;
  const vaca = fCrear.tipo.value === "vaca";
  const body = {
    tipo: fCrear.tipo.value,
    titulo: fCrear.titulo.value,
    mensaje: fCrear.mensaje.value || null,
    monto_inicial_usd: fCrear.monto.value || "0",
    meta_usd: vaca ? fCrear.meta.value : null,
    destinatario_documento: fCrear.destinatario.value || null,
    vence_en_minutos: Number(fCrear.vence.value),
  };
  try {
    await api("/sobres", { method: "POST", body });
    toast(vaca ? "🐄 Vaca creada. Comparte el link de aportes." : "✉️ Sobre creado. Comparte el link para recibir.");
    fCrear.titulo.value = fCrear.mensaje.value = fCrear.destinatario.value = "";
    await refrescar(false);
  } catch (e2) {
    err.textContent = e2.message;
    err.hidden = false;
  }
});

// ───────── moneda de referencia ─────────

$("#moneda-ver").addEventListener("change", (e) => {
  moneda = prefMoneda(e.target.value);
  renderSaldoLocal();
  actualizarMontoLocal();
  ultimoRenderSobres = "";
  refrescar(false);
});

alCambiarTasas.push(() => {
  if (!$("#moneda-ver").options.length) $("#moneda-ver").innerHTML = opcionesMonedas(moneda);
  renderSaldoLocal();
  actualizarMontoLocal();
});

// ───────── arranque ─────────

iniciarTasas();
actualizarFormTipo();
if (Sesion.token) iniciarApp();
else mostrarLogin();
