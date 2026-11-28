"""Prueba de punta a punta contra la API corriendo (por defecto http://localhost:8000).

Uso:  python tests/e2e_flujos.py [URL_BASE]
Recorre RF1-RF5 + cierre de vaca + vencimiento/devolución + casos de error.
"""
import random
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
c = httpx.Client(base_url=BASE, timeout=10)


def esperar_api():
    for _ in range(40):
        try:
            if c.get("/tasas").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise SystemExit("La API no responde")


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url} → {r.status_code}: {r.text}"
    return r.json()


def falla(r, code):
    assert r.status_code == code, f"esperaba {code}, vino {r.status_code}: {r.text}"
    return r.json()["detail"]


def login(documento, nombre=None, telefono=None, contexto="registro"):
    r = ok(c.post("/auth/otp", json={"documento": documento}))
    if r["nuevo"] and not r["enviado"]:
        r = ok(c.post("/auth/otp", json={"documento": documento, "telefono": telefono}))
    v = ok(c.post("/auth/verificar", json={"documento": documento, "codigo": r["codigo_demo"], "nombre": nombre, "contexto": contexto}))
    return {"Authorization": f"Bearer {v['token']}"}, v


def doc():
    return str(random.randint(10**9, 10**10 - 1))


esperar_api()
print("✔ API arriba")

# RF1 — registro con saldo inicial 100 USD
d_carlos = doc()
h_carlos, v = login(d_carlos, "Carlos", "+34 600 111 222")
assert v["nuevo"] and v["usuario"]["saldo_usd"] == 100.0, v
print("✔ RF1 registro: Carlos arranca con USD 100")

# OTP incorrecto
ok(c.post("/auth/otp", json={"documento": d_carlos}))
falla(c.post("/auth/verificar", json={"documento": d_carlos, "codigo": "000000"}), 400)
print("✔ OTP incorrecto rechazado")

# RF2 — sobre simple bloqueado a un documento
d_mama = doc()
s = ok(c.post("/sobres", headers=h_carlos, json={
    "tipo": "simple", "titulo": "Para mamá", "monto_inicial_usd": "30", "destinatario_documento": d_mama, "vence_en_minutos": 60,
}), 201)
assert s["estado"] == "LISTO" and s["total_usd"] == 30.0
assert ok(c.get("/me", headers=h_carlos))["saldo_usd"] == 70.0
print("✔ RF2 sobre simple creado (LISTO) y USD 30 descontados")

falla(c.post("/sobres", headers=h_carlos, json={"tipo": "simple", "monto_inicial_usd": "1000"}), 400)
print("✔ saldo insuficiente rechazado")

# RF3 — otra persona intenta reclamar → 403; la mamá (nueva, desde el link) → arranca en 0 + sobre
h_intruso, _ = login(doc(), "Intruso", "+57 300 000 0000", contexto="reclamo")
falla(c.post(f"/sobres/{s['token_reclamo']}/reclamar", headers=h_intruso), 403)
print("✔ documento distinto no puede reclamar")

publico = ok(c.get(f"/sobres/{s['token_reclamo']}"))
assert "token_reclamo" not in publico and publico["requiere_documento"]
h_mama, v = login(d_mama, "Rosa", "+57 300 555 1234", contexto="reclamo")
assert v["usuario"]["saldo_usd"] == 0.0
r = ok(c.post(f"/sobres/{s['token_reclamo']}/reclamar", headers=h_mama))
assert r["usuario"]["saldo_usd"] == 30.0 and r["sobre"]["estado"] == "RECLAMADO"
falla(c.post(f"/sobres/{s['token_reclamo']}/reclamar", headers=h_mama), 409)
print("✔ RF3 Rosa se registra desde el link (USD 0) y recibe USD 30; no se puede reclamar dos veces")

# RF4 — vaca con aporte inicial 10 y meta 50
vaca = ok(c.post("/sobres", headers=h_carlos, json={
    "tipo": "vaca", "titulo": "Vaca de hermanos", "monto_inicial_usd": "10", "meta_usd": "50", "vence_en_minutos": 60,
}), 201)
assert vaca["estado"] == "RECIBIENDO_APORTES" and vaca["token_aporte"]
print("✔ RF4 vaca creada con link de aportes")

# El link de reclamo no sirve aún; el de aportes no sirve para reclamar
falla(c.post(f"/sobres/{vaca['token_reclamo']}/reclamar", headers=h_mama), 409)
falla(c.post(f"/sobres/{vaca['token_aporte']}/reclamar", headers=h_mama), 403)
vista_aporte = ok(c.get(f"/sobres/{vaca['token_aporte']}"))
assert "token_reclamo" not in vista_aporte
print("✔ vaca sin llenar no se reclama; el link de aportes no expone el de reclamo")

# RF5 — aportes sin cuenta, en distintas monedas
tasas = ok(c.get("/tasas"))["monedas"]
a1 = ok(c.post(f"/sobres/{vaca['token_aporte']}/aportes", json={"nombre": "Ana", "moneda": "CLP", "metodo": "Transferencia", "monto_local": "18800"}), 201)
assert 19.5 < a1["aporte"]["monto_usd"] <= 20.1, a1
falla(c.post(f"/sobres/{vaca['token_aporte']}/aportes", json={"nombre": "X", "moneda": "BRL", "metodo": "Bre-B", "monto_local": "10"}), 422)
a2 = ok(c.post(f"/sobres/{vaca['token_aporte']}/aportes", json={"nombre": "Luis", "moneda": "EUR", "metodo": "Bizum", "monto_local": "30"}), 201)
assert a2["sobre"]["estado"] == "LISTO", a2["sobre"]
# Puede pasar la meta
a3 = ok(c.post(f"/sobres/{vaca['token_aporte']}/aportes", json={"nombre": "Pedro", "moneda": "BRL", "metodo": "Pix", "monto_local": "27"}), 201)
total = a3["sobre"]["total_usd"]
assert total > 50, total
print(f"✔ RF5 aportes CLP/EUR/BRL sin cuenta → LISTO y supera la meta (USD {total})")

notis = ok(c.get("/notificaciones", headers=h_carlos))
assert any("Ana aportó" in n["mensaje"] for n in notis) and any("meta" in n["mensaje"] for n in notis)
print(f"✔ notificaciones al creador ({len(notis)})")

# Cerrar y reclamar la vaca (sin documento fijo → cualquiera con el link, menos el creador)
ok(c.post(f"/sobres/{vaca['token_reclamo']}/cerrar", headers=h_carlos))
falla(c.post(f"/sobres/{vaca['token_aporte']}/aportes", json={"nombre": "Tarde", "moneda": "USD", "metodo": "Zelle", "monto_local": "5"}), 409)
falla(c.post(f"/sobres/{vaca['token_reclamo']}/reclamar", headers=h_carlos), 403)
r = ok(c.post(f"/sobres/{vaca['token_reclamo']}/reclamar", headers=h_mama))
assert abs(r["usuario"]["saldo_usd"] - (30 + total)) < 0.001
print(f"✔ vaca cerrada (no acepta más aportes) y reclamada; Rosa tiene USD {r['usuario']['saldo_usd']}")

# Cerrar antes de la meta → LISTO con lo que haya
vaca2 = ok(c.post("/sobres", headers=h_carlos, json={"tipo": "vaca", "monto_inicial_usd": "0", "meta_usd": "500", "vence_en_minutos": 60}), 201)
falla(c.post(f"/sobres/{vaca2['token_reclamo']}/cerrar", headers=h_carlos), 409)  # vacía
ok(c.post(f"/sobres/{vaca2['token_aporte']}/aportes", json={"nombre": "Ana", "moneda": "COP", "metodo": "Bre-B", "monto_local": "39000"}), 201)
cerrada = ok(c.post(f"/sobres/{vaca2['token_reclamo']}/cerrar", headers=h_carlos))
assert cerrada["estado"] == "LISTO" and not cerrada["acepta_aportes"]
print("✔ /cerrar antes de la meta → LISTO con lo acumulado")

# Vencimiento → DEVUELTO al creador (incluye aportes de gente sin cuenta)
saldo_antes = ok(c.get("/me", headers=h_carlos))["saldo_usd"]
vaca3 = ok(c.post("/sobres", headers=h_carlos, json={"tipo": "vaca", "monto_inicial_usd": "5", "meta_usd": "100", "vence_en_minutos": 2}), 201)
ok(c.post(f"/sobres/{vaca3['token_aporte']}/aportes", json={"nombre": "Ana", "moneda": "USD", "metodo": "Tarjeta", "monto_local": "15"}), 201)
venc = ok(c.post(f"/demo/sobres/{vaca3['token_reclamo']}/vencer", headers=h_carlos))
assert venc["estado"] == "DEVUELTO", venc
saldo_despues = ok(c.get("/me", headers=h_carlos))["saldo_usd"]
assert abs(saldo_despues - (saldo_antes + 15)) < 0.001, (saldo_antes, saldo_despues)  # -5 al crear, +20 al devolver
falla(c.post(f"/sobres/{vaca3['token_reclamo']}/reclamar", headers=h_mama), 409)
print("✔ vencimiento → VENCIDO → DEVUELTO: USD 20 vuelven a Carlos")

# Libro contable consistente: suma de movimientos == saldo
for h in (h_carlos, h_mama):
    movs = ok(c.get("/me/movimientos", headers=h))
    saldo = ok(c.get("/me", headers=h))["saldo_usd"]
    assert abs(sum(m["monto_usd"] for m in movs) - saldo) < 0.001
print("✔ movimientos cuadran con los saldos")

print("\nTodo OK ✅")
