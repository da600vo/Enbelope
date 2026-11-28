// Página de aportes: cualquiera con el link aporta en su moneda por un riel simulado (Bre-B, Pix, SPEI…).

const $ = (s) => document.querySelector(s);
const TOKEN = location.pathname.split("/").filter(Boolean).pop();
let VACA = null;
const f = $("#f-aporte");

// ───────── datos de la vaca (polling) ─────────

async function cargar() {
  try {
    VACA = await api(`/sobres/${TOKEN}`);
    renderVaca();
    renderDisponibilidad();
  } catch (e) {
    $("#vaca").innerHTML = `<p class="error">${esc(e.message)}</p>`;
    f.hidden = true;
  }
}

function renderVaca() {
  const v = VACA;
  const falta = Math.max(0, v.meta_usd - v.total_usd);
  const abierto = $("#vaca details")?.open; // conservar la lista abierta entre refrescos
  $("#vaca").innerHTML = `
    <p class="muted" style="margin:0">Organiza <b>${esc(v.creador_nombre)}</b></p>
    <h2 style="margin:6px 0">${esc(v.titulo || "Vaca")}</h2>
    ${v.mensaje ? `<p>“${esc(v.mensaje)}”</p>` : ""}
    <div class="big">${fmtUSD(v.total_usd)}</div>
    ${progreso(v.total_usd, v.meta_usd)}
    <div class="row small">${badge(v.estado)}
      ${falta > 0 ? `<span>Faltan <b>${fmtUSD(falta)}</b></span>` : `<span>🎯 ¡Meta alcanzada!</span>`}
      ${["RECIBIENDO_APORTES", "LISTO"].includes(v.estado) ? `<span class="muted" data-vence="${v.vence_en}"></span>` : ""}</div>
    ${v.aportes?.length ? `<details class="small" style="margin-top:8px"><summary>${v.aportes.length} aporte(s)</summary><ul class="list">
      ${v.aportes.map((a) => `<li class="row"><span>${esc(a.nombre)} <span class="muted">· ${esc(a.metodo)} · ${fmtNum(a.monto_local)} ${a.moneda}</span></span>
        <b>${fmtUSDT(a.monto_usd)}</b></li>`).join("")}</ul></details>` : ""}`;
  if (abierto && $("#vaca details")) $("#vaca details").open = true;
}

function renderDisponibilidad() {
  const abierta = VACA.acepta_aportes && ["RECIBIENDO_APORTES", "LISTO"].includes(VACA.estado);
  f.hidden = !abierta;
  const c = $("#cerrada");
  c.hidden = abierta;
  if (!abierta) {
    const msg = {
      LISTO: "La organizadora cerró la vaca. ¡Gracias!",
      RECLAMADO: "Esta vaca ya fue entregada. ¡Gracias a todos!",
      VENCIDO: "Esta vaca venció.",
      DEVUELTO: "Esta vaca venció y el dinero se devolvió.",
    }[VACA.estado] || "Esta vaca ya no recibe aportes.";
    c.innerHTML = `<p>${msg}</p>`;
  }
  actualizarPreview();
}

// ───────── formulario de aporte ─────────

function llenarSelects() {
  if (!f.moneda.options.length) {
    f.moneda.innerHTML = opcionesMonedas(prefMoneda());
    llenarMetodos();
  }
  if (!$("#c-moneda").options.length) $("#c-moneda").innerHTML = opcionesMonedas(prefMoneda());
}

function llenarMetodos() {
  const metodos = TASAS.monedas[f.moneda.value].metodos;
  f.metodo.innerHTML = metodos.map((m) => `<option>${esc(m)}</option>`).join("");
}

function actualizarPreview() {
  if (!TASAS || !VACA || !f.moneda.value) return;
  const mon = f.moneda.value;
  const t = TASAS.monedas[mon].por_usdt;
  const monto = Number(f.monto.value || 0);
  const usdt = aUSD(monto, mon);
  const falta = Math.max(0, VACA.meta_usd - VACA.total_usd);
  $("#preview").innerHTML = `
    <div class="muted small live">1 USDT = ${fmtNum(t, 4)} ${mon} · tasa simulada en vivo</div>
    <div>Estás aportando</div>
    <div class="usdt">≈ ${fmtUSDT(usdt || 0)}</div>
    ${falta > 0 ? `<div class="small">Para completar la meta faltan ${fmtUSDT(falta)} ≈ ${fmtNum(falta * t)} ${mon}
        <button type="button" class="link-btn" id="completar">poner lo que falta</button></div>` : ""}
    <div class="muted small">La tasa final se fija al momento de confirmar el pago. Comisión: 0 (demo).</div>`;
  const comp = $("#completar");
  if (comp) comp.onclick = () => { f.monto.value = (Math.ceil(falta * t * 100) / 100).toFixed(2); actualizarPreview(); };
  $("#btn-pagar").textContent = monto > 0 ? `Pagar ${fmtNum(monto)} ${mon} con ${f.metodo.value}` : "Pagar";
}

f.moneda.addEventListener("change", () => { prefMoneda(f.moneda.value); llenarMetodos(); actualizarPreview(); });
f.metodo.addEventListener("change", actualizarPreview);
f.monto.addEventListener("input", actualizarPreview);

f.addEventListener("submit", (e) => {
  e.preventDefault();
  const datos = { nombre: f.nombre.value.trim(), moneda: f.moneda.value, metodo: f.metodo.value, monto_local: f.monto.value };
  if (!(Number(datos.monto_local) > 0)) return toast("Pon un monto mayor a 0", "error");
  pagoSimulado(datos);
});

// Simula la pantalla del banco / billetera del riel elegido.
function pagoSimulado(datos) {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal stack">
      <div class="muted small">Simulación · ${esc(datos.metodo)}</div>
      <h2>Confirmar pago</h2>
      <p>Vas a pagar <b>${fmtNum(datos.monto_local)} ${datos.moneda}</b> a la vaca
        <b>${esc(VACA.titulo || "de " + VACA.creador_nombre)}</b> (recauda Belo).</p>
      <p class="small muted">≈ ${fmtUSDT(aUSD(datos.monto_local, datos.moneda))} al llegar</p>
      <div class="row"><button class="secondary" id="cancelar">Cancelar</button><button id="confirmar">Confirmar pago</button></div>
    </div>`;
  document.body.appendChild(bg);
  bg.querySelector("#cancelar").onclick = () => bg.remove();
  bg.querySelector("#confirmar").onclick = async () => {
    bg.querySelector(".modal").innerHTML = `<p class="center">⏳ Procesando pago con ${esc(datos.metodo)}…</p>`;
    await new Promise((r) => setTimeout(r, 1200));
    try {
      const r = await api(`/sobres/${TOKEN}/aportes`, { method: "POST", body: datos });
      const a = r.aporte;
      bg.querySelector(".modal").innerHTML = `<div class="center stack">
          <div style="font-size:3rem">✅</div>
          <h2>¡Aporte confirmado!</h2>
          <p>Pagaste <b>${fmtNum(a.monto_local)} ${a.moneda}</b> por ${esc(a.metodo)}<br>
             y llegaron <b>${fmtUSDT(a.monto_usd)}</b> a la vaca.</p>
          <p class="small muted">Tasa aplicada: 1 USDT = ${fmtNum(a.tasa, 4)} ${a.moneda} · Ref. <span class="mono">${a.referencia}</span></p>
          <p class="small">No necesitaste cuenta Belo. <a href="/" target="_blank" rel="noopener">¿Quieres la tuya?</a></p>
          <button id="ok">Listo</button></div>`;
      bg.querySelector("#ok").onclick = () => bg.remove();
      f.monto.value = "";
      VACA = r.sobre;
      renderVaca();
      renderDisponibilidad();
    } catch (err) {
      bg.querySelector(".modal").innerHTML = `<p class="error">${esc(err.message)}</p><button id="ok">Cerrar</button>`;
      bg.querySelector("#ok").onclick = () => bg.remove();
      cargar();
    }
  };
}

// ───────── conversor ─────────

function actualizarConversor() {
  if (!TASAS) return;
  const mon = $("#c-moneda").value;
  const monto = Number($("#c-monto").value || 0);
  const usdt = monto / TASAS.monedas[mon].por_usdt;
  $("#c-usdt").textContent = `${fmtNum(monto)} ${mon} = ${fmtUSDT(usdt)}`;
  $("#c-tasa").textContent = `1 USDT = ${fmtNum(TASAS.monedas[mon].por_usdt, 4)} ${mon}`;
  $("#c-tabla").innerHTML =
    `<tr><td class="muted">Ese mismo aporte en otras monedas</td><td></td></tr>` +
    Object.entries(TASAS.monedas)
      .filter(([c]) => c !== mon)
      .map(([c, m]) => `<tr><td>${c} · ${esc(m.pais)}</td><td>${fmtNum(usdt * m.por_usdt)}</td></tr>`)
      .join("");
}
$("#c-monto").addEventListener("input", actualizarConversor);
$("#c-moneda").addEventListener("change", actualizarConversor);

document.querySelector(".tabs").addEventListener("click", (e) => {
  const tab = e.target.dataset.tab;
  if (!tab) return;
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $("#tab-aportar").hidden = tab !== "aportar";
  $("#tab-conversor").hidden = tab !== "conversor";
});

// ───────── arranque ─────────

alCambiarTasas.push(() => { llenarSelects(); actualizarPreview(); actualizarConversor(); });
iniciarTasas();
cargar();
setInterval(cargar, 3000);
