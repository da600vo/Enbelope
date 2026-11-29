# 🟣 Belo sin Fronteras — vacas multimoneda y sobres programables en USD₮

Hackathon 30X · Reto Belo «Plata sin fronteras». Mover, **guardar** y usar plata entre países de LATAM,
también para quien nunca tuvo banco.

- **Vaca multimoneda:** un Host con cuenta Belo arma una vaca; cada amigo aporta **sin cuenta**, en su moneda y por el
  riel de su país (Pix en BRL, Bre-B en COP) o con su `$belotag` (0 %). Todo cae en USD₮ y se liquida sola al llegar a la meta.
- **Sobre-bóveda («el link ES la billetera»):** el Host manda dólares a alguien sin banco ni app. El link `/s/{token}`
  se abre en el navegador, se valida con un OTP que llega **solo** al celular que fijó el Host, y el dinero queda
  **ahorrado en USD₮** dentro del link. La persona saca lo que necesita a su llave Bre-B, a Pix, en efectivo con PIN o a su
  propio `$belotag`, y el resto sigue protegido de la devaluación.
- **Entrega semanal + clawback:** el sobre se libera en cuotas semanales; cada cuota no reclamada a tiempo vuelve sola al
  Host (solo esa cuota: lo ya ahorrado nunca vence).
- **Gancho de adquisición (CAC = $0):** quien pagó por Bre-B/Pix ve cuánto se habría ahorrado y crea su `$belotag` en 1 toque.

> Todo es simulado: saldos, SMS/OTP, WhatsApp, rieles y tasas (fijas: 1 USD₮ = 4.150 COP = 5,80 BRL).

## Correr en local

Requisitos: Python 3.10+ y PostgreSQL (cualquier versión reciente).

```powershell
python -m venv .venv
.venv\Scripts\pip install -r api\requirements.txt
copy .env.example .env          # DATABASE_URL=postgresql://sobre:sobre@localhost:5432/sobres
iniciar.bat                     # o: .venv\Scripts\python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1
```

- Simulador: http://localhost:8000 · Swagger: http://localhost:8000/docs
- Al arrancar con `DEMO_MODE=true` la API revisa el esquema: si faltan `tramos_sobre`, `estado_sistema` o
  `sobres.saldo_boveda_usd` (por ejemplo, una base de una versión vieja), hace `drop_all → create_all → seed` sola.
- `--workers 1` es obligatorio: las sesiones demo y el loop de vencimientos viven en ese único proceso.

### PostgreSQL sin instalar nada en el sistema (opcional)

Si la máquina no tiene PostgreSQL, se puede usar uno portátil dentro del repo (`.pg/`, ignorado por git):

```powershell
uv venv --python 3.12 .pg\venv
uv pip install --python .pg\venv\Scripts\python.exe pgserver
$B = ".pg\venv\Lib\site-packages\pgserver\pginstall\bin"
"sobre" | Out-File -Encoding ascii .pg\pw.txt
& "$B\initdb.exe" -D .pg\data -U sobre --pwfile=.pg\pw.txt -A scram-sha-256 -E UTF8 --locale=C
& "$B\pg_ctl.exe" -D .pg\data -l .pg\postgres.log -o "-p 5432" -w start
$env:PGPASSWORD = "sobre"; & "$B\createdb.exe" -h localhost -U sobre sobres; & "$B\createdb.exe" -h localhost -U sobre sobres_test
```

`iniciar.bat` arranca ese PostgreSQL automáticamente si existe `.pg\data`.

### Pruebas E2E (contra PostgreSQL real)

```powershell
.venv\Scripts\python tests\e2e_flujos.py                         # TestClient sobre la base sobres_test (se reinicia)
.venv\Scripts\python tests\e2e_flujos.py http://localhost:8000   # contra la API levantada (hace /demo/reset)
```

Recorre los 7 escenarios (reset y semilla · vaca de cobro · robo de link y cero bono · bóveda y retiros ·
máquina del tiempo · clawback parcial · vaca vencida + vaca de hermanos + cuadre global) y verifica al centavo la
**invariante contable** en todos los sobres y que cada bolsillo de cada usuario sea igual a la suma de sus asientos.
En modo TestClient también comprueba que `GET /sobres/{token}` no use `FOR UPDATE` salvo que el reloj haya movido algo.

## Cómo se usa el simulador (`/`)

- **Izquierda, tu celular (Carlos):** un celular normal con la app **Belo** instalada. En Belo hay dos entradas distintas:
  **Armar vaca** (dividir gastos o juntar para alguien) y **Enviar sobre**. También tiene **Mensajes**, como WhatsApp.
- **Derecha, los contactos:** cinco celulares con modelos distintos (isla, notch, punch-hole, uno antiguo con botón), batería y
  operador propios. Se cambia de persona con los círculos de arriba; el celular gira al cambiar. Cada uno tiene **Mensajes**,
  **Navegador** (carga las páginas reales `/a/{token}` y `/s/{token}`) y **Billetera**.
- **Mensajes:** lista de chats, conversación a izquierda y derecha, ✓ enviado, ✓✓ entregado y ✓✓ azul leído, y un campo para
  escribirle a otra persona. Lo que Carlos manda aparece en su chat y llega al del otro con 1,4 s de retraso de red.
- **Arriba:** tres **recorridos guiados** (tutorial con el resto de la pantalla oscurecida y un botón Siguiente), la **fecha** y
  la **máquina del tiempo** (slider de días, botones +1, +7 y +14 días) y el botón **Panel**.
- **Panel lateral:** *Para Belo* (dinero guardado, guardado por personas sin cuenta, volumen, ingresos, devoluciones, nuevas
  cuentas), *Libro contable* (desplegable por persona) y *Red* (lo que ha cruzado entre los celulares).
- El botón **QR** de cada tarjeta abre el código **dentro del celular** de Carlos. El OTP de un sobre siempre llega al celular de
  su destinataria, nunca a quien reenvió el link.

## Perfiles sembrados

| Perfil | Rol | Bolsillos iniciales |
|---|---|---|
| `carlos` · $carlos.co | Host Belo (izquierda, fijo) | 500,00 USD₮ |
| `thiago` · Pix | Hermano en Brasil, sin Belo | R$ 1.500,00 |
| `valentina` · @vale310 | Hermana en Bogotá, sin Belo | $800.000 COP |
| `martin` · $martin.ar | Amigo con Belo | 150,00 USD₮ |
| `mama_rosa` · +57 310 555 0199 | Mamá sin banco ni app | $20.000 COP en Bre-B, 0 en efectivo |
| `intruso` · +57 300 999 8888 | Número desconocido al que se le reenvía un link | $0 |

## Arquitectura

```
api/   FastAPI + SQLAlchemy 2 (psycopg 3) + PostgreSQL — sirve también web/ en el mismo origen
  config.py   entorno           models.py  11 tablas          rates.py  tasas fijas y rieles (Decimal)
  auth.py     OTP + sesiones BELO_APP / PORTADOR_BOVEDA       logica.py reloj virtual, estados, tramos, retiros, clawback
  seed.py     auto-migración + 6 actores + reset              main.py   endpoints de producto y /demo/*
db/schema.sql DDL generado desde models.py
web/   HTML/CSS/JS puro: index.html + simulador.js (escenario), aportar.* (/a), reclamar.* (/s), common.js (HTTP, formato, QR)
tests/e2e_flujos.py
```

**Reglas clave del motor**

- **Reloj virtual:** nada usa `datetime.now()` fuera de `logica.ahora(db)`, que suma `estado_sistema.reloj_offset_segundos`.
  La máquina del tiempo mueve ese offset y procesa todo en una transacción.
- **Lectura sin lock:** `GET /sobres/{token}` lee sin `FOR UPDATE`; solo bloquea y procesa si en memoria detecta una vaca
  vencida, un tramo por liberar o vencer, o una alerta de 48 h pendiente.
- **Seguridad:** `POST /sobres/{token}/otp` no recibe teléfono: el código va solo a `sobre.destinatario_telefono`. La sesión
  `PORTADOR_BOVEDA` queda acotada a ese sobre y el portador nunca recibe bono (arranca con `saldo_usd = 0`).
- **Contabilidad cerrada:** cada cambio de `saldo_usd`, `saldo_local`, `saldo_efectivo_cop` o de una bóveda deja un asiento en
  `movimientos` (bolsillos `BELO_USD`, `LOCAL_FIAT`, `EFECTIVO_COP`, `BOVEDA_LINK`).
- **Invariante por sobre:** `total_recaudado = saldo_boveda + total_retirado + Σ DISPONIBLE + Σ PROGRAMADO + total_devuelto_host`
  (+ `total_liquidado_host` en vacas de cobro). Cada sobre la expone en `cuadre`.

### Rieles

| Riel | Moneda | Puente | Costo |
|---|---|---|---|
| `BELOTAG` | USD₮ | USD₮ | 0 % |
| `BRE_B` (entrada) / `LLAVE_BRE_B` (salida) | COP | COLt (1 COP = 1 COLt) | 0,8 % de spread al entrar sin Belo · salida 0 % |
| `PIX` | BRL | BRAt | 0,8 % de spread al entrar sin Belo · salida 0 % |
| `EFECTIVO_CORRESPONSAL` | COP | — | 1 % · PIN `EFX-XXXXXX` |
| `A_MI_BELOTAG` | USD₮ | — | 0 % · crea la cuenta Belo si no existe |

Aporte en modo `USD_EXACTO` (el usado en vacas): la vaca recibe exactamente X USD₮; el pagador cubre
`X × 1,008` convertido a su moneda (p. ej. $20 → 83.664,00 COP o R$ 116,93).

### Estados

```
Sobre:  CREADO ─(INDIVIDUAL)→ ACTIVO ─(todo procesado y bóveda en 0)→ FINALIZADO
        CREADO ─(VACA)→ FONDEANDO ─(meta o /cerrar)→ LIQUIDADO (COBRO_HOST) | ACTIVO (BOVEDA_RECEPTOR)
        FONDEANDO ─(vence)→ DEVUELTO_TOTAL        ACTIVO ─(ninguna cuota aceptada y todas vencidas)→ DEVUELTO_TOTAL
Tramo:  PROGRAMADO → DISPONIBLE → ACEPTADO (a la bóveda, nunca vence) | DEVUELTO (clawback al Host)
```

## Endpoints

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/tasas`, `/cotizar/aporte`, `/cotizar/retiro` | Tasas, rieles y cotización exacta |
| POST | `/auth/otp`, `/auth/verificar` | Login de cuentas Belo ($belotag o celular) con OTP al celular registrado |
| GET | `/me`, `/me/sobres` | Sesión actual y sobres del Host |
| POST | `/sobres` | Crear sobre/vaca (`modo_fondeo` × `destino_fondos` × `modo_entrega`) |
| GET | `/sobres/{token}` | Ver por token de aporte o de reclamo (lectura sin lock) |
| POST | `/sobres/{token}/aportes` | Aporte BELOTAG / BRE_B / PIX |
| POST | `/aportes/{id}/crear-belotag` | Conversión 1 clic a `$belotag` |
| POST | `/sobres/{token}/cerrar` | El Host cierra la vaca antes de la meta |
| POST | `/sobres/{token}/otp`, `/verificar` | OTP al destinatario fijado → sesión `PORTADOR_BOVEDA` |
| POST | `/sobres/{token}/aceptar-tramo`, `/retirar`, `/recordatorios` | Bóveda: guardar cuotas, retiros parciales, avisos |
| GET/POST | `/demo/estado`, `/demo/avanzar-tiempo`, `/demo/compartir`, `/demo/chat`, `/demo/leer`, `/demo/mensajes/{id}/leer`, `/demo/reset`, `/demo/red` | Orquestación del simulador (solo `DEMO_MODE=true`). `/demo/chat` escribe un mensaje entre dos personas; `/demo/leer` marca una conversación como leída |
