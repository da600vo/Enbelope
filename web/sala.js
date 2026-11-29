// Presencia de la sala: mientras la demo está abierta y visible, avisa a su sala cada 20 s (POST /demo/presencia).
// El selector del dominio raíz (/entrar) usa esos latidos para no mandar a dos personas a la misma sala.
// Independiente del simulador: si algo falla aquí, se ignora y la demo sigue igual.
(() => {
  const CLAVE = "enbelope_visitante";
  const RE = /^[A-Za-z0-9_-]{8,40}$/;
  const params = new URLSearchParams(location.search);

  let visitante = params.get("v");
  try {
    if (visitante && RE.test(visitante)) localStorage.setItem(CLAVE, visitante);
    else visitante = localStorage.getItem(CLAVE);
    if (!visitante || !RE.test(visitante)) {
      visitante = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
      localStorage.setItem(CLAVE, visitante);
    }
  } catch {
    visitante = visitante && RE.test(visitante) ? visitante : "anon" + Math.random().toString(36).slice(2, 12);
  }

  // Quita ?v= de la barra para que el link copiado de la demo no arrastre la identidad del visitante.
  if (params.has("v")) {
    params.delete("v");
    const q = params.toString();
    try { history.replaceState(null, "", location.pathname + (q ? "?" + q : "") + location.hash); } catch {}
  }

  // En salaN.<dominio>, el selector está en <dominio>/entrar.
  const m = location.hostname.match(/^sala\d+\.(.+)$/i);
  const selector = m ? `${location.protocol}//${m[1]}${location.port ? ":" + location.port : ""}/entrar` : null;
  let avisado = false;

  function avisoCompartida() {
    if (avisado || !selector) return;
    avisado = true;
    const d = document.createElement("div");
    d.setAttribute("role", "status");
    d.style.cssText =
      "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:9999;max-width:calc(100vw - 32px);" +
      "background:#14161a;color:#fff;border-radius:12px;padding:10px 14px;font:14px system-ui,sans-serif;" +
      "box-shadow:0 8px 24px rgba(0,0,0,.25);display:flex;gap:12px;align-items:center;flex-wrap:wrap";
    d.innerHTML =
      '<span>Otra persona también está usando esta sala.</span>' +
      `<a href="${selector}" style="color:#4ade80;font-weight:600;text-decoration:none">Ir a una sala libre</a>` +
      '<button type="button" aria-label="Cerrar" style="background:none;border:0;color:#9aa3ad;font-size:18px;cursor:pointer;padding:0 2px">×</button>';
    d.querySelector("button").onclick = () => d.remove();
    document.body.appendChild(d);
  }

  async function latido() {
    if (document.hidden) return;
    try {
      const r = await fetch((window.API_BASE || "") + "/demo/presencia", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ visitante }),
        keepalive: true,
      });
      if (r.ok && (await r.json()).compartida) avisoCompartida();
    } catch {}
  }

  latido();
  setInterval(latido, 20000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) latido(); });
})();
