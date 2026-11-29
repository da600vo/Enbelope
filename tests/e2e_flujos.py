"""Suite E2E de Belo sin Fronteras contra PostgreSQL real.

Recorre los escenarios del producto con asserts estrictos y verifica la invariante contable al centavo en todos los
sobres y que cada bolsillo de cada usuario sea igual a la suma de sus asientos.

Las pruebas usan tasas FIJAS (TASAS_MODO=fijas) para que los montos sean exactos: COP 4.150, BRL 5,80 y comisión de 0,8 %.

Uso:
    python tests/e2e_flujos.py
        → levanta la app con TestClient sobre TEST_DATABASE_URL (por defecto sobres_test). ¡La base se reinicia!
    TASAS_MODO=fijas uvicorn ... &  python tests/e2e_flujos.py http://localhost:8000
        → contra una API ya levantada con tasas fijas (también la reinicia con /demo/reset).
"""
import os
import re
import sys
import traceback
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

URL_VIVA = sys.argv[1] if len(sys.argv) > 1 else None
os.environ["TASAS_MODO"] = "fijas"
if not URL_VIVA:
    os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql://sobre:sobre@localhost:5432/sobres_test")
    os.environ["DEMO_MODE"] = "true"
    os.environ["VENCIMIENTO_INTERVALO_SEG"] = "3600"  # el test controla el reloj; el loop de fondo no estorba

D = Decimal


def dec(x) -> Decimal:
    return D(str(x)).quantize(D("0.01"))


class E2E:
    def __init__(self, cliente, capturar_sql=None):
        self.c = cliente
        self.pasos = 0
        self.capturar_sql = capturar_sql

    # ───── helpers HTTP ─────
    def req(self, metodo, ruta, codigo=200, token=None, **kw):
        headers = kw.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        r = self.c.request(metodo, ruta, headers=headers, **kw)
        assert r.status_code == codigo, f"{metodo} {ruta} → {r.status_code} (esperaba {codigo}): {r.text}"
        return r.json()

    def ok(self, msg):
        self.pasos += 1
        print(f"  ✔ {msg}")

    def estado(self):
        return self.req("GET", "/demo/estado")

    def perfil(self, slug):
        return self.estado()["perfiles"][slug]

    def sobre(self, token, tok_sesion=None):
        return self.req("GET", f"/sobres/{token}", token=tok_sesion)

    def mensajes(self, slug, canal=None):
        return [m for m in self.perfil(slug)["mensajes"] if canal is None or m["canal"] == canal]

    def ultimo_sms(self, slug):
        return self.mensajes(slug, "SMS_OTP")[0]["codigo_otp"]

    def pagar(self, token, slug, riel, monto, codigo=201, **extra):
        return self.req("POST", f"/sobres/{token}/aportes", codigo, json={"riel": riel, "monto": monto, "actor_slug_demo": slug, **extra})

    def crear_sobre(self, codigo=201, **body):
        return self.req("POST", "/sobres", codigo, token=self.tk_carlos, json=body)

    def abrir(self, tok, slug, documento=None, palabra=None):
        """Cobro completo de un sobre: código SMS (+ palabra si pide) y confirmación de identidad. Devuelve el token de sesión."""
        self.req("POST", f"/sobres/{tok}/otp")
        v = self.req("POST", f"/sobres/{tok}/verificar", json={"codigo": self.ultimo_sms(slug), **({"palabra": palabra} if palabra else {})})
        t = v["token"]
        if v["nivel"] < 2:
            datos = self.req("GET", f"/sobres/{tok}/identidad", token=t)
            if documento:
                datos["documento"] = documento
            self.req("POST", f"/sobres/{tok}/identidad", token=t, json={k: datos[k] for k in ("nombres", "apellidos", "tipo_documento", "documento")})
        return t

    # ───── escenarios ─────
    def esc0_reset(self):
        print("Escenario 0 · Reset y semilla")
        e = self.req("POST", "/demo/reset")
        p = e["perfiles"]
        assert set(p) == {"carlos", "joao", "valentina", "thiago", "gladys", "intruso"}, p.keys()
        assert dec(p["carlos"]["saldo_usd"]) == D("500.00") and p["carlos"]["belotag"] == "$carlos.us" and p["carlos"]["perfil_verificado"]
        assert dec(p["valentina"]["saldo_local"]) == D("800000.00") and p["valentina"]["moneda_local"] == "COP"
        assert dec(p["joao"]["saldo_local"]) == D("1500.00") and p["joao"]["moneda_local"] == "BRL"
        assert dec(p["thiago"]["saldo_usd"]) == D("150.00") and p["thiago"]["moneda_local"] == "ARS" and p["thiago"]["tiene_cuenta_belo"]
        g = p["gladys"]
        assert not g["tiene_cuenta_belo"] and dec(g["saldo_local"]) == 0 and dec(g["saldo_efectivo_cop"]) == 0 and g["documento"] == "43555666"
        assert p["intruso"]["nombre"] == "Desconocido"
        assert e["reloj"]["dias_avanzados"] == 0
        assert {m["tipo"] for m in p["carlos"]["movimientos"]} == {"seed", "pago"}
        assert all(m["tipo"] == "seed" for k in ("joao", "valentina", "thiago", "gladys", "intruso") for m in p[k]["movimientos"])
        assert p["carlos"]["token_sesion_demo"] and p["thiago"]["token_sesion_demo"] and p["gladys"]["token_sesion_demo"] is None
        self.tk_carlos, self.tk_thiago = p["carlos"]["token_sesion_demo"], p["thiago"]["token_sesion_demo"]
        assert self.req("GET", "/tasas")["modo"] == "fijas", "El servidor debe correr con TASAS_MODO=fijas para estas pruebas"
        self.ok("6 actores con saldos exactos; Gladys sin banco; Carlos con pagos anteriores y $500.00")

    def esc1_dividir_cuenta(self):
        print("Escenario 1 · Dividir cuenta (pago anterior + partes por persona)")
        pagos = self.req("GET", "/me/pagos", token=self.tk_carlos)
        cena = next(x for x in pagos if x["descripcion"].startswith("Cena"))
        assert dec(cena["monto_usd"]) == D("90.00") and not cena["ya_dividido"]
        parte = D("22.50")  # $90 entre 4 personas (Carlos + 3)
        s = self.crear_sobre(
            modo_fondeo="VACA", destino_fondos="COBRO_HOST", tipo_reunion="DIVIDIR", origen_pago_id=cena["id"], titulo="Cena de cumpleaños",
            meta_usd=float(parte * 3), monto_inicial_usd=0, reparto="EQUITATIVO",
            participantes=[{"slug": x, "cuota_usd": float(parte)} for x in ("joao", "valentina", "thiago")],
        )
        tok = s["token_aporte"]
        assert s["estado"] == "FONDEANDO" and s["origen_gasto"].startswith("Cena") and dec(s["monto_gasto_usd"]) == D("90.00")
        assert dec(self.perfil("carlos")["saldo_usd"]) == D("500.00"), "Dividir una cuenta ya pagada no descuenta nada"
        assert [round(p["porcentaje"], 2) for p in s["participantes"]] == [33.33, 33.33, 33.33]
        txt = {x: next(m for m in self.mensajes(x, "WHATSAPP") if m["url_accion"] == f"/a/{tok}") for x in ("joao", "valentina", "thiago")}
        assert all(m["de"] == "carlos" for m in txt.values())
        assert "Te toca $22.50" in txt["valentina"]["texto"] and "COP" in txt["valentina"]["texto"] and "Vence el" in txt["valentina"]["texto"]
        assert "R$" in txt["joao"]["texto"]
        assert {m["para"] for m in self.perfil("carlos")["enviados"] if m["url_accion"] == f"/a/{tok}"} == {"joao", "valentina", "thiago"}
        self.ok("Dividir «Cena» ($90): cada quien recibe su parte de $22.50 (33,33 %) en su moneda; Carlos no paga nada")

        # Thiago (con Belo) paga con $belotag, sin comisión
        r = self.req("POST", f"/sobres/{tok}/aportes", 201, token=self.tk_thiago, json={"riel": "BELOTAG", "monto": 22.5})
        assert dec(r["aporte"]["spread_usd"]) == 0 and dec(self.perfil("thiago")["saldo_usd"]) == D("127.50")
        # Valentina: cotización congelada y explicación en lenguaje simple
        cot = self.req("GET", "/cotizar/aporte", params={"riel": "BRE_B", "monto": 22.5, "destino": "Carlos"})
        assert dec(cot["monto_local_pagado"]) == D("94122.00") and dec(cot["spread_usd"]) == D("0.18") and cot["valida_seg"] == 900
        assert cot["explicacion"].startswith("Vas a pagar") and "COP" in cot["explicacion"] and "dólares digitales" in cot["explicacion"]
        self.pagar(tok, "valentina", "BRE_B", 40, 409)  # se pasa de su parte
        r = self.pagar(tok, "valentina", "BRE_B", 22.5, cotizacion=cot["cotizacion"])
        assert dec(r["aporte"]["monto_local_pagado"]) == D("94122.00") and r["aporte"]["token_puente"] == "COLT"
        assert dec(self.perfil("valentina")["saldo_local"]) == D("705878.00")
        ap_vale, claim = r["aporte"], r["claim_belotag_token"]
        self.pagar(tok, "valentina", "BRE_B", 1, 409)  # su parte ya está paga
        self.pagar(tok, "joao", "PIX", 30, 409)  # su parte es $22.50
        r = self.pagar(tok, "joao", "PIX", 22.5)
        assert dec(r["aporte"]["monto_local_pagado"]) == D("131.54") and dec(self.perfil("joao")["saldo_local"]) == D("1368.46")
        s = r["sobre"]
        assert s["estado"] == "LIQUIDADO" and dec(s["total_recaudado_usd"]) == D("67.50")
        assert dec(self.perfil("carlos")["saldo_usd"]) == D("567.50")
        assert all(p["estado"] == "PAGO" for p in s["participantes"])
        assert next(x for x in self.req("GET", "/me/pagos", token=self.tk_carlos) if x["id"] == cena["id"])["ya_dividido"]
        self.ok("Thiago ($belotag), Valentina (94.122 COP con tasa congelada) y João (R$ 131,54): se completa y Carlos recibe $67.50")

        b = self.req("POST", f"/aportes/{ap_vale['id']}/crear-belotag", json={"claim_token": claim, "belotag_deseado": "$vale.co"})
        assert b["belotag"] == "$vale.co" and b["nuevos_belotags_captados"] == 1 and dec(self.perfil("valentina")["saldo_usd"]) == 0
        self.ok("Valentina crea $vale.co en 1 clic (saldo USD₮ = 0, sin bono)")

    def esc2_cobro_seguro(self):
        print("Escenario 2 · Cobro en dos pasos, palabra familiar y confirmación del destinatario")
        info = self.req("GET", "/destinatarios/consultar", token=self.tk_carlos, params={"telefono": "+57 310 555 0199"})
        assert info["primer_envio"] and info["limite_usd"] == 200 and info["nombre_enmascarado"] == "Gladys O****" and not info["tiene_cuenta_belo"]
        self.crear_sobre(422, modo_fondeo="INDIVIDUAL", destino_fondos="BOVEDA_RECEPTOR", monto_inicial_usd=300, destinatario_telefono="+573110001111")
        self.crear_sobre(422, modo_fondeo="INDIVIDUAL", destino_fondos="BOVEDA_RECEPTOR", monto_inicial_usd=10)
        self.crear_sobre(422, modo_fondeo="INDIVIDUAL", destino_fondos="COBRO_HOST", monto_inicial_usd=10)
        self.req("POST", "/sobres", 401, json={"modo_fondeo": "VACA", "destino_fondos": "COBRO_HOST", "meta_usd": 10})
        self.ok("Primer envío a un número nuevo: tope de $200; se muestra el nombre enmascarado")

        s = self.crear_sobre(
            modo_fondeo="INDIVIDUAL", destino_fondos="BOVEDA_RECEPTOR", modo_entrega="SEMANAL", titulo="Mercado de mamá", monto_inicial_usd=100,
            num_semanas=4, dias_gracia_reclamo=14, destinatario_slug="gladys", mensaje="Para la plaza", cancelable=True,
        )
        self.tok = tok = s["token_reclamo"]
        self.codigo = s["codigo_seguridad"]
        assert s["estado"] == "ACTIVO" and s["requiere_documento"] and not s["abierto"]
        assert [t["estado"] for t in s["tramos"]] == ["LIBERADO", "PROGRAMADO", "PROGRAMADO", "PROGRAMADO"]
        assert dec(s["boveda"]["saldo_boveda_usd"]) == D("25.00") and dec(self.perfil("carlos")["saldo_usd"]) == D("467.50")
        wa = next(m for m in self.mensajes("gladys", "WHATSAPP") if m["url_accion"] == f"/s/{tok}")
        assert wa["de"] == "carlos" and self.codigo in wa["texto"] and "COP" in wa["texto"]
        self.ok("Sobre semanal $100 en 4 × $25 para Gladys: la primera cuota ya es suya; WhatsApp personal con el código")

        pub = self.sobre(tok)
        assert pub["protegido"] and "meta_usd" not in pub and "boveda" not in pub and "titulo" not in pub and "tramos" not in pub
        assert pub["codigo_seguridad"] == self.codigo and pub["destinatario_telefono_mask"] == "••0199"
        self.ok("El link NO muestra monto, título ni cuotas antes de confirmar la identidad")

        # Un desconocido con el link pide el código: llega al celular de Gladys, no al suyo
        self.req("POST", "/demo/compartir", json={"sobre_token": tok, "tipo_link": "reclamo", "destinatarios_slugs": ["intruso"]})
        r = self.req("POST", f"/sobres/{tok}/otp", json={"telefono": "+573009998888"})
        assert r["telefono_mask"] == "••0199" and "codigo" not in r and r["slug_destino_demo"] == "gladys" and not r["requiere_palabra"]
        assert not self.mensajes("intruso", "SMS_OTP") and self.mensajes("gladys", "SMS_OTP")
        self.req("POST", f"/sobres/{tok}/verificar", 400, json={"codigo": "000000"})
        self.req("POST", f"/sobres/{tok}/retirar", 403, json={"monto_usd": 1, "riel_salida": "EFECTIVO_CORRESPONSAL"})
        self.ok("Desconocido con el link: el SMS llega a Gladys (••0199) y sin código no entra ni a retirar")

        # Con ese intento fallido hay riesgo: la página oculta el código y pide la palabra de la familia
        sospechoso = self.sobre(tok)
        assert sospechoso["requiere_palabra"] and sospechoso["codigo_seguridad"] is None
        self.req("POST", f"/sobres/{tok}/otp")  # Gladys pide su código
        codigo = self.ultimo_sms("gladys")
        d = self.req("POST", f"/sobres/{tok}/verificar", 403, json={"codigo": codigo})
        assert d["requiere_palabra"]
        d = self.req("POST", f"/sobres/{tok}/verificar", 403, json={"codigo": codigo, "palabra": "ZZZQX"})
        assert d["requiere_palabra"]
        palabra = re.sub(r"[^A-Za-z]", "", self.codigo.split(" ")[1].split("-")[0])
        v = self.req("POST", f"/sobres/{tok}/verificar", json={"codigo": codigo, "palabra": palabra})
        tk = self.tk_gladys = v["token"]
        assert v["nivel"] == 1 and v["sobre"]["protegido"] and v["sobre"]["necesita_identidad"] and 0 < v["sobre"]["sesion_segundos"] <= 900
        self.req("POST", f"/sobres/{tok}/verificar", 400, json={"codigo": codigo, "palabra": palabra})  # código de un solo uso
        self.ok("Con señales de riesgo se pide además la palabra familiar: sin ella o con otra, no pasa; con ella sí")

        self.req("POST", f"/sobres/{tok}/retirar", 403, token=tk, json={"monto_usd": 1, "riel_salida": "EFECTIVO_CORRESPONSAL"})
        pre = self.req("GET", f"/sobres/{tok}/identidad", token=tk)
        assert pre["documento"] == "43555666" and pre["tipo_documento"] == "CC" and pre["nombres"] == "Gladys"
        body = {k: pre[k] for k in ("nombres", "apellidos", "tipo_documento")}
        self.req("POST", f"/sobres/{tok}/identidad", 403, token=tk, json={**body, "documento": "99999999"})
        assert any("documento" in m["texto"] for m in self.mensajes("carlos", "BELO_PUSH")), "Carlos se entera del intento"
        r = self.req("POST", f"/sobres/{tok}/identidad", token=tk, json={**body, "documento": pre["documento"]})
        s = r["sobre"]
        assert not s["protegido"] and s["es_receptor"] and dec(s["total_recaudado_usd"]) == D("100.00") and s["abierto"]
        assert s["opciones_retiro"] == ["EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG"] and dec(r["usuario"]["saldo_usd"]) == 0 and not r["usuario"]["tiene_cuenta_belo"]
        assert any("abrió" in m["texto"] for m in self.mensajes("carlos", "BELO_PUSH"))
        info = self.req("GET", "/destinatarios/consultar", token=self.tk_carlos, params={"telefono": "+573105550199"})
        assert info["reclamos_previos"] == 1 and not info["primer_envio"] and info["limite_usd"] == 10000
        self.ok("Cédula incorrecta: bloqueado y Carlos avisado. Cédula correcta: se muestra el monto, sin bono, y el tope de Carlos sube")

    def esc3_boveda(self):
        print("Escenario 3 · Bóveda en USD₮, solo efectivo sin banco y abrir cuenta Belo")
        tok, tk = self.tok, self.tk_gladys
        self.req("POST", f"/sobres/{tok}/retirar", 409, token=tk, json={"monto_usd": 10, "riel_salida": "LLAVE_BRE_B"})
        self.req("POST", f"/sobres/{tok}/retirar", 409, token=tk, json={"monto_usd": 10, "riel_salida": "PIX"})
        self.req("POST", f"/sobres/{tok}/retirar", 409, token=tk, json={"monto_usd": 10, "riel_salida": "A_MI_BELOTAG"})
        r = self.req("POST", f"/sobres/{tok}/retirar", token=tk, json={"monto_usd": 5, "riel_salida": "EFECTIVO_CORRESPONSAL"})
        assert re.match(r"^EFX-\d{6}$", r["retiro"]["pin_efectivo"]) and dec(r["retiro"]["comision_usd"]) == D("0.05")
        assert dec(r["retiro"]["monto_local_entregado"]) == D("20542.50") and dec(self.perfil("gladys")["saldo_efectivo_cop"]) == D("20542.50")
        assert dec(r["sobre"]["boveda"]["saldo_boveda_usd"]) == D("20.00")
        assert not any("retir" in m["texto"].lower() or "usó" in m["texto"] for m in self.mensajes("carlos", "BELO_PUSH")), "Al remitente no se le avisa cómo se gasta"
        assert any(r["retiro"]["pin_efectivo"] in m["texto"] for m in self.mensajes("gladys", "BANCO_PUSH"))
        self.ok("Sin banco: efectivo ($5 → PIN y 20.542,50 COP); Bre-B y Pix no aplican y $belotag pide abrir la cuenta; Carlos no recibe aviso")

        a = self.req("POST", "/asistente/preguntar", token=tk, json={"token": tok, "pregunta": "¿Qué son los dólares digitales?"})
        assert "dólares digitales" in a["respuesta"] and not a["usa_ia"]
        a = self.req("POST", "/asistente/preguntar", token=tk, json={"token": tok, "pregunta": "¿Cuánto me llega en pesos?"})
        assert "$20.00" in a["respuesta"] and "COP" in a["respuesta"]
        self.req("POST", "/asistente/preguntar", 403, json={"token": tok, "pregunta": "hola"})
        self.ok("«Pregúntale a Belo» responde con los datos del sobre y solo a quien ya confirmó su identidad")

        c = self.req("POST", f"/sobres/{tok}/abrir-cuenta-belo", token=tk)
        assert c["belotag"] == "$gladys.co" and "LLAVE_BRE_B" in c["sobre"]["opciones_retiro"] and dec(c["usuario"]["saldo_usd"]) == 0
        self.req("POST", f"/sobres/{tok}/abrir-cuenta-belo", 409, token=tk)
        assert self.estado()["metricas_belo"]["nuevos_belotags"] == 2
        r = self.req("POST", f"/sobres/{tok}/retirar", token=tk, json={"monto_usd": 10, "riel_salida": "LLAVE_BRE_B"})
        assert dec(r["retiro"]["monto_local_entregado"]) == D("41500.00") and dec(r["retiro"]["comision_usd"]) == 0
        assert dec(self.perfil("gladys")["saldo_local"]) == D("41500.00") and dec(r["sobre"]["boveda"]["saldo_boveda_usd"]) == D("10.00")
        self.ok("Abre su cuenta Belo gratis: ahora puede sacar $10 a su llave Bre-B (41.500 COP) sin comisión; quedan $10 guardados")

    def esc4_tiempo(self):
        print("Escenario 4 · Máquina del tiempo: lo liberado es de Gladys")
        carlos = dec(self.perfil("carlos")["saldo_usd"])
        r = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 7})
        assert r["reloj"]["dias_avanzados"] == 7
        lib = [e for e in r["eventos_disparados"] if e["tipo"] == "tramo_liberado"]
        assert [e["indice_semana"] for e in lib] == [2] and dec(lib[0]["monto_usd"]) == D("25.00")
        assert not [e for e in r["eventos_disparados"] if e["tipo"] in ("clawback_tramo", "sobre_devuelto")]
        pub = self.sobre(self.tok, self.tk_gladys)  # la sesión de 15 min venció con el reloj: vuelve a pedir código
        assert pub["protegido"] and not pub["es_receptor"]
        self.tk_gladys = self.abrir(self.tok, "gladys")  # ya confirmó su identidad en este sobre: solo código
        s = self.sobre(self.tok, self.tk_gladys)
        assert [t["estado"] for t in s["tramos"]] == ["LIBERADO", "LIBERADO", "PROGRAMADO", "PROGRAMADO"]
        assert dec(s["boveda"]["saldo_boveda_usd"]) == D("35.00") and dec(self.perfil("carlos")["saldo_usd"]) == carlos
        assert any("Semana 2" in m["texto"] and "no vence" in m["texto"] for m in self.mensajes("gladys", "WHATSAPP"))
        self.ok("+7 días: la Semana 2 se libera sola (bóveda $35), ya es suya y no hay nada que aceptar; no se devuelve nada")

    def esc5_cancelar_futuras(self):
        print("Escenario 5 · Cancelar lo que aún no se libera")
        carlos = dec(self.perfil("carlos")["saldo_usd"])
        r = self.req("POST", f"/sobres/{self.tok}/cancelar", token=self.tk_carlos)
        assert r["alcance"] == "futuras" and dec(r["devuelto_usd"]) == D("50.00")
        s = r["sobre"]
        assert [t["estado"] for t in s["tramos"]] == ["LIBERADO", "LIBERADO", "DEVUELTO", "DEVUELTO"] and dec(s["boveda"]["saldo_boveda_usd"]) == D("35.00")
        assert dec(self.perfil("carlos")["saldo_usd"]) == carlos + D("50.00") and s["estado"] == "ACTIVO" and not s["puede_cancelar"]
        self.req("POST", f"/sobres/{self.tok}/cancelar", 409, token=self.tk_carlos)
        self.req("POST", f"/sobres/{self.tok}/cancelar", 403, token=self.tk_thiago)
        assert any("canceló" in m["texto"] and "$35.00" in m["texto"] for m in self.mensajes("gladys", "WHATSAPP"))
        self.ok("Carlos cancela las 2 cuotas que faltaban (+$50); los $35 ya liberados siguen siendo de Gladys y ella lo sabe")

    def esc6_conjunto_y_reembolso(self):
        print("Escenario 6 · Sobre entre varios y reembolso proporcional antes de que lo abran")
        antes = {k: self.perfil(k) for k in ("carlos", "valentina", "joao")}
        s = self.crear_sobre(
            modo_fondeo="VACA", destino_fondos="BOVEDA_RECEPTOR", titulo="Regalo de mamá", meta_usd=60, monto_inicial_usd=20, reparto="MONTO",
            destinatario_slug="gladys", cancelable=True, mensaje="De tus tres hijos",
            participantes=[{"slug": "valentina", "cuota_usd": 20}, {"slug": "joao", "cuota_usd": 20}],
        )
        tok_a, tok_s = s["token_aporte"], s["token_reclamo"]
        assert s["codigo_seguridad"] == self.codigo, "La palabra familiar es la misma entre los mismos dos números"
        assert [p["porcentaje"] for p in s["participantes"]] == [33.33, 33.33]
        assert "Te toca $20.00" in next(m for m in self.mensajes("valentina", "WHATSAPP") if m["url_accion"] == f"/a/{tok_a}")["texto"]
        self.pagar(tok_a, "valentina", "BRE_B", 20)
        r = self.pagar(tok_a, "joao", "PIX", 20)
        s = r["sobre"]
        assert s["estado"] == "ACTIVO" and dec(s["boveda"]["saldo_boveda_usd"]) == D("60.00") and not s["abierto"]
        wa = [m for m in self.mensajes("gladys", "WHATSAPP") if m["url_accion"] == f"/s/{tok_s}"][0]
        assert wa["de"] is None and "Código de seguridad" in wa["texto"]
        self.ok("Sobre conjunto $60 (Carlos $20 + Valentina $20 + João $20): al completarse llega a Gladys; la palabra familiar se repite")

        c = self.req("POST", f"/sobres/{tok_a}/cancelar", token=self.tk_carlos)
        assert c["alcance"] == "todo" and dec(c["devuelto_usd"]) == D("60.00") and c["sobre"]["estado"] == "DEVUELTO_TOTAL"
        despues = {k: self.perfil(k) for k in antes}
        assert dec(despues["carlos"]["saldo_usd"]) == dec(antes["carlos"]["saldo_usd"])
        assert dec(despues["valentina"]["saldo_local"]) == dec(antes["valentina"]["saldo_local"]), "Valentina recupera exactamente lo que pagó, en pesos"
        assert dec(despues["joao"]["saldo_local"]) == dec(antes["joao"]["saldo_local"]), "João recupera exactamente lo que pagó, en reales"
        assert dec(despues["valentina"]["saldo_usd"]) == 0
        assert any("83.664 COP" in m["texto"] for m in self.mensajes("valentina", "BANCO_PUSH"))
        assert any("R$ 116,93" in m["texto"] for m in self.mensajes("joao", "BANCO_PUSH"))
        self.ok("Cancelado antes de que lo abran: cada quien recupera lo suyo por su medio (83.664 COP, R$ 116,93, $20) y Gladys no recibe nada")

    def esc7_vencimientos(self):
        print("Escenario 7 · Fondo vencido, sobre sin abrir y sobre garantizado")
        antes = {k: self.perfil(k) for k in ("carlos", "valentina", "joao")}
        s = self.crear_sobre(
            modo_fondeo="VACA", destino_fondos="COBRO_HOST", tipo_reunion="SOLICITAR", reparto="ABIERTO", titulo="Viaje que no fue", meta_usd=50,
            monto_inicial_usd=10, vence_fondeo_minutos=60 * 24 * 3, compartir_con_slugs=["valentina", "joao"],
        )
        tok = s["token_aporte"]
        self.pagar(tok, "valentina", "BRE_B", 8)
        r = self.pagar(tok, "joao", "PIX", 5)
        assert dec(r["sobre"]["total_recaudado_usd"]) == D("23.00") and r["sobre"]["porcentaje_reunido"] == 46.0 and dec(r["sobre"]["faltante_usd"]) == D("27.00")
        ev = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 7})["eventos_disparados"]
        assert any(e["tipo"] == "devolucion_vaca" for e in ev)
        v = self.sobre(tok)
        assert v["estado"] == "DEVUELTO_TOTAL" and dec(v["boveda"]["total_devuelto_host_usd"]) == D("23.00")
        despues = {k: self.perfil(k) for k in antes}
        assert dec(despues["carlos"]["saldo_usd"]) == dec(antes["carlos"]["saldo_usd"])
        assert dec(despues["valentina"]["saldo_local"]) == dec(antes["valentina"]["saldo_local"]) and dec(despues["joao"]["saldo_local"]) == dec(antes["joao"]["saldo_local"])
        aviso = self.mensajes("valentina", "WHATSAPP")[0]
        assert "venció el" in aviso["texto"] and aviso["de"] is None
        self.pagar(tok, "valentina", "BRE_B", 1, 409)
        self.ok("Fondo abierto (46 %) que vence: cada aportante recupera lo suyo por su medio, no solo el Host, y a todos les llega el aviso con la fecha")

        # Sobre que nadie abre: vuelve a quien lo envió
        saldo = dec(self.perfil("carlos")["saldo_usd"])
        s = self.crear_sobre(modo_fondeo="INDIVIDUAL", destino_fondos="BOVEDA_RECEPTOR", monto_inicial_usd=40, destinatario_slug="valentina", dias_gracia_reclamo=7)
        assert dec(self.perfil("carlos")["saldo_usd"]) == saldo - 40 and s["vence_reclamo_en"]
        ev = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 6})["eventos_disparados"]
        assert any(e["tipo"] == "alerta_48h" for e in ev)
        ev = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 2})["eventos_disparados"]
        assert any(e["tipo"] == "sobre_devuelto" for e in ev) and dec(self.perfil("carlos")["saldo_usd"]) == saldo
        assert self.sobre(s["token_reclamo"])["estado"] == "DEVUELTO_TOTAL"
        self.ok("Sobre que nadie abre en 7 días: aviso a las 48 h y luego vuelve a Carlos")

        # Garantizado: una vez abierto, nadie lo puede cancelar
        s = self.crear_sobre(modo_fondeo="INDIVIDUAL", destino_fondos="BOVEDA_RECEPTOR", monto_inicial_usd=50, destinatario_slug="joao", cancelable=False, titulo="Para ti")
        tk = self.abrir(s["token_reclamo"], "joao")
        assert self.sobre(s["token_reclamo"], tk)["es_receptor"]
        d = self.req("POST", f"/sobres/{s['token_reclamo']}/cancelar", 409, token=self.tk_carlos)
        assert "garantizado" in d["detail"]
        self.ok("Sobre garantizado: João lo abre con código y cédula (CPF) y nadie puede quitárselo")

    def esc8_lectura_perezosa(self):
        print("Escenario 8 · Lectura sin lock salvo que el reloj haya movido algo")
        s = self.crear_sobre(modo_fondeo="INDIVIDUAL", destino_fondos="BOVEDA_RECEPTOR", modo_entrega="SEMANAL", num_semanas=2, monto_inicial_usd=40, destinatario_slug="gladys")
        tok = s["token_reclamo"]
        if self.capturar_sql:
            with self.capturar_sql() as sql:
                self.sobre(tok)
            assert not any("FOR UPDATE" in x for x in sql), "GET sin cambios del reloj no debe bloquear filas"
            from sqlalchemy import text

            from api.db import SessionLocal

            with SessionLocal() as db:
                db.execute(text("UPDATE estado_sistema SET reloj_offset_segundos = reloj_offset_segundos + 7*86400 WHERE id = 1"))
                db.commit()
            with self.capturar_sql() as sql:
                pub = self.sobre(tok)
            assert any("FOR UPDATE" in x for x in sql), "Con una cuota por liberar el GET debe bloquear y procesar"
            assert pub["protegido"]
            tk = self.abrir(tok, "gladys")
            s = self.sobre(tok, tk)
            assert [t["estado"] for t in s["tramos"]] == ["LIBERADO", "LIBERADO"] and dec(s["boveda"]["saldo_boveda_usd"]) == D("40.00")
            self.ok("El GET solo toma lock (FOR UPDATE) cuando el reloj liberó una cuota; si no, lee sin bloquear")

    def esc9_chat_y_estafas(self):
        print("Escenario 9 · Chat entre personas y verificador de mensajes")
        m = self.req("POST", "/demo/chat", 201, json={"de": "carlos", "a": "valentina", "texto": "¿Llegas al asado?"})
        assert m["de"] == "carlos" and m["para"] == "valentina" and not m["leido"]
        assert any(x["id"] == m["id"] for x in self.perfil("carlos")["enviados"]) and self.mensajes("valentina", "WHATSAPP")[0]["id"] == m["id"]
        assert self.req("POST", "/demo/leer", json={"slug": "valentina", "de_slug": "carlos"})["leidos"] >= 1
        self.req("POST", "/demo/chat", 404, json={"de": "carlos", "a": "carlos", "texto": "hola yo"})
        malo = self.req("POST", "/asistente/estafa", json={"texto": "Mamá soy yo, cambié de número. Necesito que me mandes plata urgente, dame el código que te llegó https://belo-premios.xyz/gana"})
        assert malo["nivel"] == "alto" and len(malo["razones"]) >= 3 and "palabra de tu familia" in malo["consejo"]
        bueno = self.req("POST", "/asistente/estafa", json={"texto": "Nos vemos el sábado a las 7 en la casa de la abuela"})
        assert bueno["nivel"] == "bajo" and not bueno["razones"]
        self.ok("Chat persona a persona con lectura; el verificador marca como estafa el «cambié de número» y deja pasar un mensaje normal")

    def esc10_cuadre(self, db_check):
        print("Escenario 10 · Cuadre global del libro mayor")
        e = self.estado()
        for s in e["sobres"]:
            b = s["boveda"]
            prog = sum(dec(t["monto_usd"]) for t in s["tramos"] if t["estado"] == "PROGRAMADO")
            en_fondeo = dec(s["total_recaudado_usd"]) if s["estado"] in ("CREADO", "FONDEANDO") else D("0")
            partes = dec(b["saldo_boveda_usd"]) + dec(b["total_retirado_usd"]) + prog + dec(b["total_devuelto_host_usd"]) + dec(b["total_liquidado_host_usd"]) + en_fondeo
            assert partes == dec(s["total_recaudado_usd"]) and s["cuadre"]["ok"], (s["titulo"], partes, s["total_recaudado_usd"])
            assert sum(dec(a["monto_neto_usd"]) for a in s["aportes"]) == dec(s["total_recaudado_usd"]), s["titulo"]
            assert sum(dec(a["reembolsado_usd"]) for a in s["aportes"]) == dec(b["total_devuelto_host_usd"]), f"Lo devuelto debe cuadrar con lo reembolsado: {s['titulo']}"
        self.ok(f"Invariante contable al centavo en los {len(e['sobres'])} sobres y los reembolsos cuadran con cada aporte")
        n = db_check()
        self.ok(f"Libro mayor: Σ movimientos por bolsillo == saldo actual en {n} bolsillos de todos los usuarios")


def cuadre_libro_mayor_sql() -> int:
    """Revisa directo en PostgreSQL que cada bolsillo = suma de sus asientos."""
    from sqlalchemy import func, select

    from api.db import SessionLocal
    from api.models import Movimiento, Sobre, Usuario

    revisados = 0
    with SessionLocal() as db:
        for u in db.execute(select(Usuario)).scalars():
            def suma(bolsillo):
                return dec(db.execute(select(func.coalesce(func.sum(Movimiento.monto), 0)).where(Movimiento.usuario_id == u.id, Movimiento.bolsillo == bolsillo)).scalar())
            assert suma("BELO_USD") == dec(u.saldo_usd), (u.slug_demo or u.telefono, "BELO_USD", suma("BELO_USD"), u.saldo_usd)
            assert suma("LOCAL_FIAT") == dec(u.saldo_local), (u.slug_demo or u.telefono, "LOCAL_FIAT")
            assert suma("EFECTIVO_COP") == dec(u.saldo_efectivo_cop), (u.slug_demo or u.telefono, "EFECTIVO_COP")
            boveda = dec(db.execute(select(func.coalesce(func.sum(Sobre.saldo_boveda_usd), 0)).where(Sobre.receptor_usuario_id == u.id)).scalar())
            assert suma("BOVEDA_LINK") == boveda, (u.slug_demo or u.telefono, "BOVEDA_LINK", suma("BOVEDA_LINK"), boveda)
            for bolsillo, col in (("BELO_USD", u.saldo_usd), ("LOCAL_FIAT", u.saldo_local), ("EFECTIVO_COP", u.saldo_efectivo_cop)):
                ult = db.execute(select(Movimiento).where(Movimiento.usuario_id == u.id, Movimiento.bolsillo == bolsillo).order_by(Movimiento.id.desc()).limit(1)).scalar_one_or_none()
                if ult is not None:
                    assert dec(ult.saldo_resultante) == dec(col), (u.slug_demo or u.telefono, bolsillo)
            revisados += 4
    return revisados


def cuadre_libro_mayor_api(t: E2E):
    """Variante para API viva: usa los últimos asientos expuestos en /demo/estado."""
    def _check():
        n = 0
        for slug, p in t.estado()["perfiles"].items():
            for bolsillo, col in (("BELO_USD", "saldo_usd"), ("LOCAL_FIAT", "saldo_local"), ("EFECTIVO_COP", "saldo_efectivo_cop")):
                ult = next((m for m in p["movimientos"] if m["bolsillo"] == bolsillo), None)
                if ult:
                    assert dec(ult["saldo_resultante"]) == dec(p[col]), (slug, bolsillo)
                    n += 1
        return n
    return _check


def correr(cliente, db_check_factory, capturar_sql=None):
    t = E2E(cliente, capturar_sql)
    for esc in (t.esc0_reset, t.esc1_dividir_cuenta, t.esc2_cobro_seguro, t.esc3_boveda, t.esc4_tiempo, t.esc5_cancelar_futuras,
                t.esc6_conjunto_y_reembolso, t.esc7_vencimientos, t.esc8_lectura_perezosa, t.esc9_chat_y_estafas):
        esc()
    t.esc10_cuadre(db_check_factory(t))
    return t.pasos


def main() -> int:
    try:
        if URL_VIVA:
            import httpx
            with httpx.Client(base_url=URL_VIVA, timeout=20) as c:
                pasos = correr(c, cuadre_libro_mayor_api)
        else:
            from contextlib import contextmanager

            from fastapi.testclient import TestClient
            from sqlalchemy import event

            from api.db import engine
            from api.main import app

            @contextmanager
            def capturar_sql():
                capturado: list[str] = []

                def _antes(conn, cursor, statement, params, context, executemany):
                    capturado.append(statement)

                event.listen(engine, "before_cursor_execute", _antes)
                try:
                    yield capturado
                finally:
                    event.remove(engine, "before_cursor_execute", _antes)

            with TestClient(app) as c:
                pasos = correr(c, lambda _t: cuadre_libro_mayor_sql, capturar_sql)
    except AssertionError as e:
        traceback.print_exc()
        print(f"\n✘ FALLÓ: {e}")
        return 1
    print(f"\n✅ TODO EN VERDE — 11 escenarios, {pasos} verificaciones, invariantes contables al centavo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
