"""Suite E2E de Belo sin Fronteras contra PostgreSQL real.

Recorre los 7 escenarios de la especificación con asserts estrictos y verifica la invariante
contable al centavo en todos los sobres y en todos los bolsillos de todos los usuarios.

Uso:
    python tests/e2e_flujos.py
        → levanta la app con TestClient sobre la base TEST_DATABASE_URL
          (por defecto postgresql://sobre:sobre@localhost:5432/sobres_test). ¡La base se reinicia!
    python tests/e2e_flujos.py http://localhost:8000
        → corre contra una API ya levantada (también la reinicia con /demo/reset).
"""
import os
import re
import sys
import traceback
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

URL_VIVA = sys.argv[1] if len(sys.argv) > 1 else None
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
        self.capturar_sql = capturar_sql  # solo en modo TestClient: lista de SQL emitido durante un bloque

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
        ms = self.perfil(slug)["mensajes"]
        return [m for m in ms if canal is None or m["canal"] == canal]

    # ───── escenarios ─────
    def esc0_reset(self):
        print("Escenario 0 · Reset y semilla contable")
        e = self.req("POST", "/demo/reset")
        p = e["perfiles"]
        assert set(p) == {"carlos", "thiago", "valentina", "martin", "mama_rosa", "intruso"}, p.keys()
        assert dec(p["carlos"]["saldo_usd"]) == D("500.00")
        assert p["carlos"]["belotag"] == "$carlos.co" and p["carlos"]["tiene_cuenta_belo"]
        assert dec(p["valentina"]["saldo_local"]) == D("800000.00") and p["valentina"]["moneda_local"] == "COP"
        assert dec(p["thiago"]["saldo_local"]) == D("1500.00") and p["thiago"]["moneda_local"] == "BRL"
        assert dec(p["martin"]["saldo_usd"]) == D("150.00")
        assert dec(p["mama_rosa"]["saldo_local"]) == D("20000.00") and dec(p["mama_rosa"]["saldo_efectivo_cop"]) == 0
        assert dec(p["intruso"]["saldo_usd"]) == 0 and dec(p["intruso"]["saldo_local"]) == 0
        assert e["reloj"]["dias_avanzados"] == 0 and e["reloj"]["etiqueta_semana"] == "Día 1 · Semana 1"
        for slug, perfil in p.items():
            assert perfil["movimientos"] and all(m["tipo"] == "seed" for m in perfil["movimientos"]), slug
        assert p["carlos"]["token_sesion_demo"] and p["martin"]["token_sesion_demo"]
        assert p["mama_rosa"]["token_sesion_demo"] is None, "Doña Rosa no tiene cuenta Belo: no debe tener sesión BELO_APP"
        self.tk_carlos = p["carlos"]["token_sesion_demo"]
        self.tk_martin = p["martin"]["token_sesion_demo"]
        self.ok("6 actores con saldos exactos y asientos 'seed'; reloj en Día 1")

    def esc1_vaca_cobro(self):
        print("Escenario 1 · Vaca multimoneda para cobro del Host (VACA + COBRO_HOST)")
        s = self.req("POST", "/sobres", 201, token=self.tk_carlos, json={
            "modo_fondeo": "VACA", "destino_fondos": "COBRO_HOST", "titulo": "Asado fin de semana",
            "meta_usd": 90, "monto_inicial_usd": 30, "compartir_con_slugs": ["thiago", "valentina", "martin"],
        })
        tok = s["token_aporte"]
        assert s["estado"] == "FONDEANDO" and s["token_reclamo"] is None and tok
        assert dec(self.perfil("carlos")["saldo_usd"]) == D("470.00")
        for slug in ("thiago", "valentina", "martin"):
            wa = [m for m in self.mensajes(slug, "WHATSAPP") if m["url_accion"] == f"/a/{tok}"]
            assert wa, f"{slug} no recibió el link de la vaca"
            assert wa[0]["de"] == "carlos", "El link llega como mensaje personal de Carlos, no de un bot"
        txt_vale = next(m for m in self.mensajes("valentina", "WHATSAPP") if m["url_accion"] == f"/a/{tok}")["texto"]
        assert "COP" in txt_vale and "Vence el" in txt_vale, txt_vale
        txt_thiago = next(m for m in self.mensajes("thiago", "WHATSAPP") if m["url_accion"] == f"/a/{tok}")["texto"]
        assert "R$" in txt_thiago, txt_thiago
        enviados = self.perfil("carlos")["enviados"]
        assert {m["para"] for m in enviados if m["url_accion"] == f"/a/{tok}"} == {"thiago", "valentina", "martin"}, "Carlos ve lo que envió"
        self.ok("Carlos crea la vaca de $90 con $30 propios (500 → 470) y comparte el link a 3 contactos")

        # Martín con su sesión Belo: 0 % comisión
        r = self.req("POST", f"/sobres/{tok}/aportes", 201, token=self.tk_martin, json={"riel": "BELOTAG", "monto": 20})
        assert dec(r["aporte"]["spread_usd"]) == 0 and dec(r["aporte"]["monto_neto_usd"]) == D("20.00")
        assert r["claim_belotag_token"] is None
        assert dec(self.perfil("martin")["saldo_usd"]) == D("130.00")
        self.ok("Martín aporta $20.00 con $belotag, 0 % spread (150 → 130)")

        # Valentina por Bre-B: $20 exactos netos → 20.16 USD brutos → 83,664.00 COP
        cot = self.req("GET", "/cotizar/aporte", params={"riel": "BRE_B", "monto": 20})
        assert dec(cot["monto_local_pagado"]) == D("83664.00") and dec(cot["spread_usd"]) == D("0.16")
        r = self.req("POST", f"/sobres/{tok}/aportes", 201, json={
            "riel": "BRE_B", "modo_monto": "USD_EXACTO", "monto": 20, "actor_slug_demo": "valentina", "nombre_pagador": "Valentina Gómez",
        })
        ap_vale = r["aporte"]
        assert ap_vale["token_puente"] == "COLT" and dec(ap_vale["monto_local_pagado"]) == D("83664.00")
        assert dec(ap_vale["spread_usd"]) == D("0.16") and dec(ap_vale["monto_neto_usd"]) == D("20.00")
        assert ap_vale["identificador_origen"] == "@vale310"
        claim = r["claim_belotag_token"]
        assert claim and dec(r["ahorro_con_belotag_usd"]) == D("0.16")
        assert dec(self.perfil("valentina")["saldo_local"]) == D("716336.00")
        self.ok("Valentina aporta $20.00 exactos por Bre-B: paga 83.664 COP (COP→COLt→USD₮, spread $0.16)")

        # Thiago por Pix: 20.16 × 5.80 = 116.928 → R$ 116.93
        r = self.req("POST", f"/sobres/{tok}/aportes", 201, json={"riel": "PIX", "monto": 20, "actor_slug_demo": "thiago"})
        assert r["aporte"]["token_puente"] == "BRAT" and dec(r["aporte"]["monto_local_pagado"]) == D("116.93")
        assert dec(self.perfil("thiago")["saldo_local"]) == D("1383.07")
        s = r["sobre"]
        assert s["estado"] == "LIQUIDADO" and dec(s["total_recaudado_usd"]) == D("90.00")
        assert dec(self.perfil("carlos")["saldo_usd"]) == D("560.00")
        self.ok("Thiago aporta $20.00 por Pix (R$ 116,93); al llegar a $90 se liquida sola: Carlos 470 → 560")

        # Ya no acepta aportes
        self.req("POST", f"/sobres/{tok}/aportes", 409, json={"riel": "PIX", "monto": 1, "actor_slug_demo": "thiago"})
        # Conversión 1-clic a $belotag (CAC = $0), sin bono
        self.req("POST", f"/aportes/{ap_vale['id']}/crear-belotag", 404, json={"claim_token": "token-falso-123"})
        b = self.req("POST", f"/aportes/{ap_vale['id']}/crear-belotag", json={"claim_token": claim, "belotag_deseado": "$vale.co"})
        assert b["belotag"] == "$vale.co" and b["nuevos_belotags_captados"] == 1
        v = self.perfil("valentina")
        assert v["tiene_cuenta_belo"] and dec(v["saldo_usd"]) == 0, "Convertir a $belotag no regala bono"
        assert self.estado()["metricas_belo"]["nuevos_belotags"] == 1
        self.req("POST", f"/aportes/{ap_vale['id']}/crear-belotag", 409, json={"claim_token": claim})
        self.ok("Valentina crea $vale.co en 1 clic (saldo USD₮ = 0, sin bono); contador de nuevos $belotags = 1")

    def esc2_seguridad(self):
        print("Escenario 2 · Defensa contra robo de link y cero bono infiltrado")
        s = self.req("POST", "/sobres", 201, token=self.tk_carlos, json={
            "modo_fondeo": "INDIVIDUAL", "destino_fondos": "BOVEDA_RECEPTOR", "modo_entrega": "SEMANAL",
            "titulo": "Mercado de mamá", "mensaje": "Para la plaza de cada semana ❤️", "monto_inicial_usd": 100,
            "num_semanas": 4, "dias_gracia_reclamo": 7, "destinatario_nombre": "Doña Rosa",
            "destinatario_telefono": "+57 310 555 0199", "recordatorio_host_activo": True,
        })
        self.tok_rosa = tok = s["token_reclamo"]
        assert s["estado"] == "ACTIVO" and s["token_aporte"] is None
        assert [t["monto_usd"] for t in s["tramos"]] == [25.0, 25.0, 25.0, 25.0]
        assert [t["estado"] for t in s["tramos"]] == ["DISPONIBLE", "PROGRAMADO", "PROGRAMADO", "PROGRAMADO"]
        assert re.match(r"^\S+ [A-Z]+-\d{2}$", s["codigo_seguridad"]), s["codigo_seguridad"]
        self.codigo_seg = s["codigo_seguridad"]
        assert dec(self.perfil("carlos")["saldo_usd"]) == D("460.00")
        wa = [m for m in self.mensajes("mama_rosa", "WHATSAPP") if m["url_accion"] == f"/s/{tok}"]
        assert wa and self.codigo_seg in wa[0]["texto"]
        self.ok("Sobre semanal $100 en 4 × $25 para Doña Rosa: Carlos 560 → 460; WhatsApp con link y código mutuo")

        # Validaciones de creación
        self.req("POST", "/sobres", 422, token=self.tk_carlos, json={
            "modo_fondeo": "INDIVIDUAL", "destino_fondos": "BOVEDA_RECEPTOR", "monto_inicial_usd": 10})
        self.req("POST", "/sobres", 422, token=self.tk_carlos, json={
            "modo_fondeo": "INDIVIDUAL", "destino_fondos": "COBRO_HOST", "monto_inicial_usd": 10})
        self.req("POST", "/sobres", 401, json={"modo_fondeo": "VACA", "destino_fondos": "COBRO_HOST", "meta_usd": 10})

        # El link se reenvía al intruso; él pide el OTP intentando colar su teléfono en el body
        self.req("POST", "/demo/compartir", json={"sobre_token": tok, "tipo_link": "reclamo", "destinatarios_slugs": ["intruso"]})
        assert any(m["url_accion"] == f"/s/{tok}" for m in self.mensajes("intruso", "WHATSAPP"))
        sms_rosa_antes = len(self.mensajes("mama_rosa", "SMS_OTP"))
        r = self.req("POST", f"/sobres/{tok}/otp", json={"telefono": "+573009998888"})
        assert r["telefono_mask"] == "••0199" and "codigo" not in r and r["slug_destino_demo"] == "mama_rosa"
        assert len(self.mensajes("intruso", "SMS_OTP")) == 0, "El intruso jamás recibe el OTP"
        sms_rosa = self.mensajes("mama_rosa", "SMS_OTP")
        assert len(sms_rosa) == sms_rosa_antes + 1 and sms_rosa[0]["codigo_otp"]
        self.req("POST", f"/sobres/{tok}/verificar", 400, json={"codigo": "000000" if sms_rosa[0]["codigo_otp"] != "000000" else "111111"})
        self.req("POST", f"/sobres/{tok}/aceptar-tramo", 401)
        self.ok("Intruso pide el OTP: el SMS cae en el celular de Doña Rosa (••0199); él recibe 0 SMS y no puede entrar")

        # Doña Rosa valida con el código de SU SMS
        codigo = self.mensajes("mama_rosa", "SMS_OTP")[0]["codigo_otp"]
        v = self.req("POST", f"/sobres/{tok}/verificar", json={"codigo": codigo})
        assert v["alcance"] == "PORTADOR_BOVEDA" and v["sobre"]["es_receptor"]
        self.tk_rosa = v["token"]
        u = v["usuario"]
        assert not u["tiene_cuenta_belo"] and dec(u["saldo_usd"]) == 0, "Portador de bóveda: sin bono de bienvenida"
        self.req("POST", f"/sobres/{tok}/verificar", 400, json={"codigo": codigo})  # el OTP es de un solo uso
        # Una sesión de portador no sirve como cuenta Belo
        self.req("POST", "/sobres", 403, token=self.tk_rosa, json={"modo_fondeo": "VACA", "destino_fondos": "COBRO_HOST", "meta_usd": 10})
        self.ok("Doña Rosa entra con su OTP: sesión PORTADOR_BOVEDA, saldo_usd = 0, OTP de un solo uso")

    def esc3_boveda(self):
        print("Escenario 3 · Bóveda persistente y retiros parciales (Bre-B y efectivo)")
        tok, tk = self.tok_rosa, self.tk_rosa
        r = self.req("POST", f"/sobres/{tok}/aceptar-tramo", token=tk, json={})
        assert dec(r["aceptado_usd"]) == D("25.00") and dec(r["sobre"]["boveda"]["saldo_boveda_usd"]) == D("25.00")
        assert r["sobre"]["tramos"][0]["estado"] == "ACEPTADO"
        self.req("POST", f"/sobres/{tok}/aceptar-tramo", 409, token=tk, json={})
        assert any("guardó" in m["texto"] for m in self.mensajes("carlos", "BELO_PUSH"))
        self.ok("Acepta la Semana 1: bóveda = $25.00 USD₮ (Carlos recibe el aviso)")

        r = self.req("POST", f"/sobres/{tok}/retirar", token=tk, json={"monto_usd": 10, "riel_salida": "LLAVE_BRE_B"})
        assert dec(r["retiro"]["monto_local_entregado"]) == D("41500.00") and dec(r["retiro"]["comision_usd"]) == 0
        assert dec(self.perfil("mama_rosa")["saldo_local"]) == D("61500.00")
        self.ok("Retira $10.00 a su llave Bre-B: recibe 41.500 COP (20.000 → 61.500)")

        r = self.req("POST", f"/sobres/{tok}/retirar", token=tk, json={"monto_usd": 5, "riel_salida": "EFECTIVO_CORRESPONSAL"})
        assert re.match(r"^EFX-\d{6}$", r["retiro"]["pin_efectivo"]), r["retiro"]
        assert dec(r["retiro"]["comision_usd"]) == D("0.05") and dec(r["retiro"]["monto_local_entregado"]) == D("20542.50")
        assert dec(self.perfil("mama_rosa")["saldo_efectivo_cop"]) == D("20542.50")
        s = r["sobre"]
        assert dec(s["boveda"]["saldo_boveda_usd"]) == D("10.00") and s["estado"] == "ACTIVO"
        assert dec(s["boveda"]["total_retirado_usd"]) == D("15.00")
        self.ok(f"Retira $5.00 en efectivo con PIN {r['retiro']['pin_efectivo']} (1 % = $0.05): quedan $10.00 ahorrados, sobre ACTIVO")

        self.req("POST", f"/sobres/{tok}/retirar", 409, token=tk, json={"monto_usd": "10.01", "riel_salida": "LLAVE_BRE_B"})
        self.req("POST", f"/sobres/{tok}/retirar", 409, token=tk, json={"monto_usd": 1, "riel_salida": "PIX"})
        self.req("POST", f"/sobres/{tok}/retirar", 403, token=self.tk_carlos, json={"monto_usd": 1, "riel_salida": "LLAVE_BRE_B"})
        # El link sigue vivo y muestra lo mismo al volver
        s = self.sobre(tok, tk)
        assert dec(s["boveda"]["saldo_boveda_usd"]) == D("10.00") and len(s["retiros"]) == 2 and s["retiros"][1]["pin_efectivo"]
        publico = self.sobre(tok)
        assert "retiros" not in publico, "Sin sesión no se ven retiros ni PINs"
        if self.capturar_sql:
            with self.capturar_sql() as sql:
                self.sobre(tok, tk)
            assert not any("FOR UPDATE" in x for x in sql), "GET sin cambios del reloj no debe bloquear filas"
            self.ok("GET /sobres/{token} sin vencimientos pendientes lee SIN 'FOR UPDATE'")
        self.ok("No deja sacar más de lo guardado, ni Pix a una billetera en COP, ni retirar a terceros; el PIN solo lo ve el receptor")

    def esc4_tiempo(self):
        print("Escenario 4 · Máquina del tiempo (+7 días) y recordatorios")
        wa_antes = len(self.mensajes("mama_rosa", "WHATSAPP"))
        r = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 7})
        assert r["reloj"]["dias_avanzados"] == 7 and r["reloj"]["etiqueta_semana"] == "Día 8 · Semana 2"
        tipos = [(e["tipo"], e.get("indice_semana")) for e in r["eventos_disparados"]]
        assert ("tramo_habilitado", 2) in tipos and ("recordatorio", 2) in tipos, tipos
        s = self.sobre(self.tok_rosa, self.tk_rosa)
        estados = [t["estado"] for t in s["tramos"]]
        assert estados == ["ACEPTADO", "DISPONIBLE", "PROGRAMADO", "PROGRAMADO"], estados
        assert dec(s["boveda"]["saldo_boveda_usd"]) == D("10.00") and dec(s["boveda"]["disponible_hoy_usd"]) == D("25.00")
        nuevos = self.mensajes("mama_rosa", "WHATSAPP")[: len(self.mensajes("mama_rosa", "WHATSAPP")) - wa_antes]
        assert any("Semana 2" in m["texto"] and "$10.00" in m["texto"] for m in nuevos), nuevos
        self.ok("La Semana 2 pasa a DISPONIBLE, llega el WhatsApp de recordatorio y los $10.00 siguen intactos")

    def esc5_clawback(self):
        print("Escenario 5 · Clawback parcial automático (+7 días sin aceptar la Semana 2)")
        carlos_antes = dec(self.perfil("carlos")["saldo_usd"])
        assert carlos_antes == D("460.00")
        r = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 7})
        claw = [e for e in r["eventos_disparados"] if e["tipo"] == "clawback_tramo"]
        assert len(claw) == 1 and claw[0]["indice_semana"] == 2 and dec(claw[0]["monto_usd"]) == D("25.00"), claw
        s = self.sobre(self.tok_rosa, self.tk_rosa)
        estados = [t["estado"] for t in s["tramos"]]
        assert estados == ["ACEPTADO", "DEVUELTO", "DISPONIBLE", "PROGRAMADO"], estados
        assert dec(s["boveda"]["saldo_boveda_usd"]) == D("10.00")
        assert dec(s["boveda"]["total_devuelto_host_usd"]) == D("25.00")
        assert dec(self.perfil("carlos")["saldo_usd"]) == carlos_antes + D("25.00")
        assert any("Semana 2" in m["texto"] and "devolvimos" in m["texto"] for m in self.mensajes("carlos", "BELO_PUSH"))
        self.ok("Solo la Semana 2 vuelve a Carlos (+$25.00 → 485); los $10.00 de Doña Rosa no se tocan y la Semana 3 queda DISPONIBLE")

        # Recordatorio manual del Host y switch del receptor
        r = self.req("POST", f"/sobres/{self.tok_rosa}/recordatorios", token=self.tk_carlos, json={"actor": "HOST", "enviar_ahora": True})
        assert r["enviado"]
        r = self.req("POST", f"/sobres/{self.tok_rosa}/recordatorios", token=self.tk_rosa, json={"actor": "RECEPTOR", "activo": True})
        assert r["sobre"]["recordatorio_receptor_activo"]
        self.req("POST", f"/sobres/{self.tok_rosa}/recordatorios", 403, token=self.tk_martin, json={"actor": "HOST", "enviar_ahora": True})
        self.ok("Recordatorio manual del Host por WhatsApp y switch de avisos del receptor")

    def esc6_vencida_y_cuadre(self, db_check):
        print("Escenario 6 · Vaca vencida completa, vaca de hermanos y cuadre global del libro mayor")
        # Vaca de hermanos → bóveda para mamá (VACA + BOVEDA_RECEPTOR, INMEDIATO)
        s = self.req("POST", "/sobres", 201, token=self.tk_carlos, json={
            "modo_fondeo": "VACA", "destino_fondos": "BOVEDA_RECEPTOR", "modo_entrega": "INMEDIATO", "titulo": "Regalo cumpleaños mamá",
            "meta_usd": 40, "monto_inicial_usd": 20, "destinatario_telefono": "+573105550199", "compartir_con_slugs": ["thiago"],
        })
        tok_regalo = s["token_aporte"]
        r = self.req("POST", f"/sobres/{tok_regalo}/aportes", 201, json={"riel": "PIX", "monto": 20, "actor_slug_demo": "thiago"})
        assert r["sobre"]["estado"] == "ACTIVO" and len(r["sobre"]["tramos"]) == 1 and r["sobre"]["tramos"][0]["estado"] == "DISPONIBLE"
        tok_regalo_s = self.estado()["sobres"][0]["token_reclamo"]
        assert any(m["url_accion"] == f"/s/{tok_regalo_s}" for m in self.mensajes("mama_rosa", "WHATSAPP"))
        # La sesión de Doña Rosa está acotada a SU primer sobre: no abre el segundo sin OTP
        self.req("POST", f"/sobres/{tok_regalo_s}/aceptar-tramo", 403, token=self.tk_rosa, json={})
        self.ok("Vaca de hermanos ($20 Carlos + $20 Thiago por Pix) activa la bóveda de mamá; la sesión de otro sobre no sirve aquí")

        # Cierre anticipado de una vaca de cobro
        s = self.req("POST", "/sobres", 201, token=self.tk_carlos, json={
            "modo_fondeo": "VACA", "destino_fondos": "COBRO_HOST", "titulo": "Pizza", "meta_usd": 30, "monto_inicial_usd": 0})
        self.req("POST", f"/sobres/{s['token_aporte']}/cerrar", 409, token=self.tk_carlos)  # sin aportes no se puede cerrar
        self.req("POST", f"/sobres/{s['token_aporte']}/aportes", 201, token=self.tk_martin, json={"riel": "BELOTAG", "monto": 12})
        self.req("POST", f"/sobres/{s['token_aporte']}/cerrar", 403, token=self.tk_martin)
        c = self.req("POST", f"/sobres/{s['token_aporte']}/cerrar", token=self.tk_carlos)
        assert c["estado"] == "LIQUIDADO" and dec(c["boveda"]["total_liquidado_host_usd"]) == D("12.00")
        self.ok("Carlos cierra antes de la meta una vaca de cobro: liquida los $12.00 recaudados")

        # Vaca que nunca se cierra → vence → DEVUELTO_TOTAL al Host
        s = self.req("POST", "/sobres", 201, token=self.tk_carlos, json={
            "modo_fondeo": "VACA", "destino_fondos": "COBRO_HOST", "titulo": "Viaje que no fue", "meta_usd": 50,
            "monto_inicial_usd": 10, "vence_fondeo_minutos": 60 * 24 * 3, "compartir_con_slugs": ["valentina"],
        })
        tok_v = s["token_aporte"]
        self.req("POST", f"/sobres/{tok_v}/aportes", 201, json={"riel": "PIX", "monto": 5, "actor_slug_demo": "thiago"})
        carlos_antes = dec(self.perfil("carlos")["saldo_usd"])
        r = self.req("POST", "/demo/avanzar-tiempo", json={"dias": 7})
        tipos = {(e["tipo"], e.get("indice_semana")) for e in r["eventos_disparados"]}
        assert ("devolucion_vaca", None) in tipos, tipos
        assert ("clawback_tramo", 3) in tipos and ("clawback_tramo", 1) in tipos, tipos  # Semana 3 de mamá y el regalo sin aceptar
        v = self.sobre(tok_v)
        assert v["estado"] == "DEVUELTO_TOTAL" and dec(v["boveda"]["total_devuelto_host_usd"]) == D("15.00")
        aviso = self.mensajes("valentina", "WHATSAPP")[0]
        assert "venció el" in aviso["texto"] and aviso["de"] is None and aviso["remitente_nombre"] == "Belo", aviso
        self.ok("A quien recibió el link de una vaca vencida le llega el aviso de que venció, con la fecha")
        self.req("POST", f"/sobres/{tok_v}/aportes", 409, json={"riel": "PIX", "monto": 1, "actor_slug_demo": "thiago"})
        regalo = self.sobre(tok_regalo_s)
        assert regalo["estado"] == "DEVUELTO_TOTAL", "Ningún tramo del regalo se aceptó: vuelve el 100 %"
        assert dec(self.perfil("carlos")["saldo_usd"]) == carlos_antes + D("15.00") + D("25.00") + D("40.00")
        self.ok("Vaca vencida → DEVUELTO_TOTAL ($15.00 a Carlos, incluido el aporte de Thiago); el regalo nunca aceptado vuelve al 100 %")

        # Chat entre personas: lo que Carlos escribe lo ve Valentina y queda en lo que Carlos envió
        m = self.req("POST", "/demo/chat", 201, json={"de": "carlos", "a": "valentina", "texto": "¿Llegas al asado?"})
        assert m["de"] == "carlos" and m["para"] == "valentina" and not m["leido"]
        assert any(x["id"] == m["id"] for x in self.perfil("carlos")["enviados"])
        assert self.mensajes("valentina", "WHATSAPP")[0]["id"] == m["id"]
        n = self.req("POST", "/demo/leer", json={"slug": "valentina", "de_slug": "carlos"})
        assert n["leidos"] >= 1
        assert all(x["leido"] for x in self.perfil("valentina")["mensajes"] if x["de"] == "carlos")
        self.req("POST", "/demo/chat", 404, json={"de": "carlos", "a": "carlos", "texto": "hola yo"})
        self.ok("Chat persona a persona: el mensaje aparece en lo enviado por Carlos y en lo recibido por Valentina; leerlo lo marca leído")

        # Doña Rosa pasa $2 a su propio $belotag (cuarto riel de salida)
        tk = self.tk_rosa
        r = self.req("POST", f"/sobres/{self.tok_rosa}/retirar", token=tk, json={"monto_usd": 2, "riel_salida": "A_MI_BELOTAG"})
        assert r["usuario"]["tiene_cuenta_belo"] and r["usuario"]["belotag"] == "$rosa.co" and dec(r["usuario"]["saldo_usd"]) == D("2.00")
        assert self.estado()["metricas_belo"]["nuevos_belotags"] == 2
        self.ok("Doña Rosa mueve $2.00 a su nuevo $rosa.co (nuevos $belotags = 2)")

        # ───── Cuadre global ─────
        e = self.estado()
        for s in e["sobres"]:
            b = s["boveda"]
            disp = sum(dec(t["monto_usd"]) for t in s["tramos"] if t["estado"] == "DISPONIBLE")
            prog = sum(dec(t["monto_usd"]) for t in s["tramos"] if t["estado"] == "PROGRAMADO")
            en_fondeo = dec(s["total_recaudado_usd"]) if s["estado"] in ("CREADO", "FONDEANDO") else D("0")
            partes = (dec(b["saldo_boveda_usd"]) + dec(b["total_retirado_usd"]) + disp + prog
                      + dec(b["total_devuelto_host_usd"]) + dec(b["total_liquidado_host_usd"]) + en_fondeo)
            assert partes == dec(s["total_recaudado_usd"]), (s["titulo"], partes, s["total_recaudado_usd"])
            assert s["cuadre"]["ok"], s["cuadre"]
            assert sum(dec(a["monto_neto_usd"]) for a in s["aportes"]) == dec(s["total_recaudado_usd"]), s["titulo"]
            if s["destino_fondos"] == "BOVEDA_RECEPTOR" and s["estado"] in ("ACTIVO", "FINALIZADO", "DEVUELTO_TOTAL"):
                assert dec(b["total_liquidado_host_usd"]) == 0
                assert sum(dec(t["monto_usd"]) for t in s["tramos"]) == dec(s["total_recaudado_usd"]), "Tramos sin perder centavos"
        self.ok(f"Invariante contable al centavo en los {len(e['sobres'])} sobres")
        n = db_check()
        self.ok(f"Libro mayor: Σ movimientos por bolsillo == saldo actual en {n} bolsillos de todos los usuarios")

        # Conservación del dinero dentro del sistema USD₮
        p = e["perfiles"]
        assert dec(p["mama_rosa"]["saldo_efectivo_cop"]) == D("20542.50") and dec(p["mama_rosa"]["saldo_local"]) == D("61500.00")
        self.ok("Bolsillos finales de Doña Rosa: 61.500 COP en Bre-B, 20.542,50 COP en efectivo, $8.00 en bóveda, $2.00 en Belo")


def extra_lectura_perezosa(t: E2E) -> None:
    """Bug #1: el GET solo toma lock cuando el reloj movió algo. Movemos el reloj por SQL (sin procesar)
    y comprobamos que el GET del link detecta el vencimiento, bloquea, aplica el clawback y cuadra."""
    from sqlalchemy import text

    from api.db import SessionLocal

    print("Extra · Lectura perezosa con lock solo cuando hace falta")
    with SessionLocal() as db:
        db.execute(text("UPDATE estado_sistema SET reloj_offset_segundos = reloj_offset_segundos + 7*86400 WHERE id = 1"))
        db.commit()
    with t.capturar_sql() as sql:
        s = t.sobre(t.tok_rosa, t.tk_rosa)
    assert any("FOR UPDATE" in x for x in sql), "Con un tramo vencido el GET debe bloquear y procesar"
    assert [x["estado"] for x in s["tramos"]] == ["ACEPTADO", "DEVUELTO", "DEVUELTO", "DEVUELTO"], s["tramos"]
    assert s["estado"] == "ACTIVO" and dec(s["boveda"]["saldo_boveda_usd"]) == D("8.00"), "La bóveda aceptada nunca vence"
    assert s["cuadre"]["ok"]
    t.ok("Con la Semana 4 vencida, el GET bloquea (FOR UPDATE), devuelve solo ese tramo y la bóveda de $8.00 sigue viva")
    n = cuadre_libro_mayor_sql()
    t.ok(f"Libro mayor sigue cuadrando tras el clawback perezoso ({n} bolsillos)")


def cuadre_libro_mayor_sql() -> int:
    """Revisa directo en PostgreSQL que cada bolsillo = suma de sus asientos."""
    from sqlalchemy import func, select

    from api.db import SessionLocal
    from api.models import Movimiento, Sobre, Usuario

    revisados = 0
    with SessionLocal() as db:
        for u in db.execute(select(Usuario)).scalars():
            def suma(bolsillo):
                return dec(db.execute(select(func.coalesce(func.sum(Movimiento.monto), 0)).where(
                    Movimiento.usuario_id == u.id, Movimiento.bolsillo == bolsillo)).scalar())
            assert suma("BELO_USD") == dec(u.saldo_usd), (u.slug_demo, "BELO_USD", suma("BELO_USD"), u.saldo_usd)
            assert suma("LOCAL_FIAT") == dec(u.saldo_local), (u.slug_demo, "LOCAL_FIAT")
            assert suma("EFECTIVO_COP") == dec(u.saldo_efectivo_cop), (u.slug_demo, "EFECTIVO_COP")
            boveda = dec(db.execute(select(func.coalesce(func.sum(Sobre.saldo_boveda_usd), 0)).where(Sobre.receptor_usuario_id == u.id)).scalar())
            assert suma("BOVEDA_LINK") == boveda, (u.slug_demo, "BOVEDA_LINK", suma("BOVEDA_LINK"), boveda)
            # el último asiento de cada bolsillo muestra el saldo resultante real
            for bolsillo, col in (("BELO_USD", u.saldo_usd), ("LOCAL_FIAT", u.saldo_local), ("EFECTIVO_COP", u.saldo_efectivo_cop)):
                ult = db.execute(select(Movimiento).where(Movimiento.usuario_id == u.id, Movimiento.bolsillo == bolsillo)
                                 .order_by(Movimiento.id.desc()).limit(1)).scalar_one_or_none()
                if ult is not None:
                    assert dec(ult.saldo_resultante) == dec(col), (u.slug_demo, bolsillo)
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
    escenarios = [t.esc0_reset, t.esc1_vaca_cobro, t.esc2_seguridad, t.esc3_boveda, t.esc4_tiempo, t.esc5_clawback]
    for esc in escenarios:
        esc()
    t.esc6_vencida_y_cuadre(db_check_factory(t))
    if capturar_sql:
        extra_lectura_perezosa(t)
    return t.pasos


def main() -> int:
    try:
        if URL_VIVA:
            import httpx
            with httpx.Client(base_url=URL_VIVA, timeout=15) as c:
                pasos = correr(c, cuadre_libro_mayor_api)
        else:
            from fastapi.testclient import TestClient

            from contextlib import contextmanager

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
    print(f"\n✅ TODO EN VERDE — 7 escenarios, {pasos} verificaciones, invariantes contables al centavo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
