# enbelope · plata sin fronteras en dólares digitales (USD₮)

Hackathon 30X · Reto Belo «Plata sin fronteras». Mover, **guardar** y usar plata entre países de LATAM, también para quien
nunca tuvo banco.

**Pruébalo en línea: https://72-60-115-6.sslip.io/** — la landing explica la idea y «Probar demo» te asigna una sala libre
del simulador, sin registrarte.

- **Enviar sobre.** Carlos (con cuenta Belo) manda dólares a alguien por un link, aunque no tenga banco ni app. Puede ponerlos
  **solo él** o **entre varios** (cada persona ve cuánto le toca). El dinero queda guardado en USD₮ dentro del sobre; la persona
  saca lo que necesita y el resto sigue protegido de la devaluación. Entrega en cuotas semanales, sobre **cancelable** (lo no
  liberado vuelve) o **garantizado**. Lo liberado es de quien recibe y no vence.
- **Reunir fondos.** *Solicitar plata* (monto cerrado dividido entre N, o **abierto** con porcentaje y faltante a la vista) y
  *Dividir cuenta* (eliges un pago ya hecho, los contactos y el reparto por igual, por porcentaje o por monto).
  Quien invita ve «Te toca $X (≈ en su moneda), N % del total». Si se cancela o vence, **cada aportante recupera lo suyo** por
  el mismo medio con que pagó (no todo vuelve al Host).
- **Cobro seguro.** Paso 1: código SMS solo al celular fijado por quien envía; si algo se ve raro (≥ 2 códigos o 1 intento fallido)
  se pide además la **palabra de la familia**. Paso 2: confirmar identidad contra el documento declarado. Recién ahí se ven los
  montos. Sesiones de 15 minutos. Primer envío a un número nuevo: tope de $200 (sube cuando lo abren).
- **Elige cómo cobrar.** Desde el primer momento quien recibe ve sus salidas: **efectivo** siempre, **Bre-B** (Colombia) o
  **Pix** (Brasil) si ya usa ese medio, y **$belotag**; si aún no tiene cuenta Belo, al elegirla la abre gratis con un toque.
- **Lenguaje simple.** Cada pago se explica («Vas a pagar 48.000 COP. Llegan como 12 dólares digitales…», con lectura en voz alta),
  «Pregúntale a Belo» responde con los datos del sobre y «Verificar este mensaje» detecta estafas conocidas.
- **Precios reales.** Tasas de la API pública de Belo (bid/ask, caché y respaldo). Cada pago o retiro **congela el precio 15
  minutos** con cuenta regresiva y muestra el costo de cambio. Euro y otras monedas usan un medio simulado.

> Todo es simulado: saldos, SMS/WhatsApp y medios de pago. «Entrar con tu rostro» y el código por correo solo se mencionan
> («próximamente»). Los datos de las personas son inventados (`ejemplo.com`).

## Correr en local

Requisitos: Python 3.10+ y PostgreSQL.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r api\requirements.txt
copy .env.example .env          # DATABASE_URL=postgresql://sobre:sobre@localhost:5432/sobres
iniciar.bat                     # o: .venv\Scripts\python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1
```

- Inicio (cómo funciona): http://localhost:8000 · Demo: http://localhost:8000/demo · Swagger: http://localhost:8000/docs
  (en local «Probar demo» va directo a `/demo`; el selector de salas solo actúa en el servidor)
- Con `DEMO_MODE=true` la API revisa el esquema al arrancar y, si está viejo, hace `drop_all → create_all → seed`. `db/schema.sql`
  es el DDL de referencia generado desde `api/models.py`.
- `--workers 1` es obligatorio (sesiones demo y cotizaciones congeladas viven en memoria).
- `TASAS_MODO=vivas` (por defecto) usa los precios de Belo; `TASAS_MODO=fijas` usa valores fijos (COP 4.150, BRL 5,80, 0,8 %)
  y es lo que fuerzan las pruebas. `ANTHROPIC_API_KEY` es opcional: solo redacta más cálidas las respuestas del asistente.

### PostgreSQL portátil (opcional)

```powershell
uv venv --python 3.12 .pg\venv
uv pip install --python .pg\venv\Scripts\python.exe pgserver
```

`iniciar.bat` levanta ese PostgreSQL si existe `.pg\data`.

### Pruebas E2E

```powershell
$env:PYTHONIOENCODING="utf-8"; .venv\Scripts\python tests\e2e_flujos.py
```

11 escenarios, 24 verificaciones: dividir cuenta, cobro en dos pasos con palabra familiar, bóveda y salidas de retiro, máquina del
tiempo, cancelación parcial, sobre entre varios con reembolso proporcional, vencimientos, lectura sin lock, chat y verificador,
y el cuadre contable al centavo (Σ asientos == saldo en cada bolsillo).

## El simulador (`/demo`)

- **Izquierda:** el celular de Carlos con la app Belo (fondo oscuro, grises y dos verdes): **Enviar sobre**, **Reunir fondos**,
  **Perfil verificado** y **Mensajes**. **Derecha:** el celular de cada contacto, con su propio estilo, modelo (isla, notch,
  punch-hole, antiguo con botón), batería y operador. La foto de cada persona es la bandera de su país.
- **Línea de tiempo** (arriba, centrada): nunca se reinicia, se llena como una barra de carga y avanza día por día con +1/+7/+14
  o arrastrando. **¡Pruébame!** (menú): Sobre entre varios · Remesa a mamá · Dividir una cuenta · Seguridad (laboratorio de ataques del
  Desconocido, incluida la intercepción de SMS). Al entrar hay una introducción sin mover plata; salir a mitad de un recorrido
  reinicia la demo. **Panel** lateral: Para Belo, Libro contable, Tasas y Red. Los avisos tardan 1,5 s en
  cruzar la red.
- El escenario **se escala para que los dos celulares se vean completos** en cualquier ventana, sin scroll de página.

| Persona | Rol | Inicia con |
|---|---|---|
| Carlos · `$carlos.us` | Con Belo, vive en Estados Unidos | $500,00 USD₮ y tres pagos anteriores |
| Doña Gladys | Su mamá. Sin banco ni app | Sin saldo |
| Valentina · `@vale310` | Amiga en Bogotá, sin Belo | $800.000 COP |
| João | Amigo en Brasil, sin Belo (Pix) | R$ 1.500,00 |
| Thiago · `$thiago.ar` | Amigo en Argentina, con Belo | $150,00 USD₮ |
| Desconocido | Número no guardado, con laboratorio de ataques | Sin saldo |

## Arquitectura

```
api/   FastAPI + SQLAlchemy 2 (psycopg 3) + PostgreSQL — sirve también web/ en el mismo origen
  models.py  13 tablas     rates.py  tasas, cotizaciones congeladas, medios     logica.py  reloj, sobres, reparto, reembolsos
  auth.py    OTP y sesiones (15 min)   asistente.py  preguntas y verificador     main.py    endpoints de producto y /demo/*
  seed.py    auto-migración, actores y pagos anteriores
  salas.py   selector de salas (/entrar) y presencia   limites.py  límites del asistente (por IP y presupuesto de Claude)
web/   HTML/CSS/JS puro: landing.html (/), index.html + simulador.js (escenario), sim-belo.js (app Belo),
       sim-tours.js (laboratorio y recorridos), sala.js (latido de presencia), aportar.* (/a/{token}), reclamar.* (/s/{token}),
       common.js (HTTP, formato, banderas, QR)
deploy/  setup_vps.sh, configurar_nginx.sh / configurar_caddy.sh, deploy.sh, servicio systemd enbelope@.service
tests/e2e_flujos.py
```

- **Reloj virtual:** nada usa `datetime.now()` fuera de `logica.ahora(db)` (hora real + `reloj_offset_segundos`).
- **Lectura sin lock:** `GET /sobres/{token}` solo bloquea si el reloj movió algo.
- **Contabilidad cerrada:** cada cambio de saldo deja un asiento en `movimientos`; cada sobre expone su `cuadre`.
- **Estados:** sobre `CREADO → FONDEANDO | ACTIVO`, `FONDEANDO → ACTIVO | LIQUIDADO | DEVUELTO_TOTAL`,
  `ACTIVO → FINALIZADO | DEVUELTO_TOTAL`; cuota `PROGRAMADO → LIBERADO | DEVUELTO`.

## Endpoints principales

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/tasas`, `/cotizar/aporte`, `/cotizar/retiro` | Precios y cotización con token de 15 min |
| POST | `/auth/otp`, `/auth/verificar` · GET `/me`, `/me/sobres`, `/me/pagos` | Cuenta Belo, sus sobres y pagos para dividir |
| GET | `/destinatarios/consultar` | Nombre enmascarado y tope de primer envío |
| POST | `/sobres` · `/sobres/{token}/aportes`, `/cerrar`, `/cancelar` | Crear, aportar, cerrar o cancelar |
| POST | `/sobres/{token}/otp`, `/verificar`, GET/POST `/identidad` | Cobro en dos pasos (con palabra familiar si hay riesgo) |
| POST | `/sobres/{token}/retirar`, `/abrir-cuenta-belo`, `/recordatorios` | Retiros parciales y cuenta gratis |
| POST | `/asistente/preguntar`, `/asistente/estafa` | «Pregúntale a Belo» y verificador |
| GET/POST | `/demo/estado`, `/demo/avanzar-tiempo`, `/demo/compartir`, `/demo/chat`, `/demo/leer`, `/demo/mensajes/{id}/leer`, `/demo/reset`, `/demo/red` | Orquestación del simulador (solo demo) |
| GET/POST | `/entrar` · `/demo/presencia`, `/demo/ocupacion` | Selector de salas y latido de presencia |

## Despliegue (VPS Ubuntu, 6 salas aisladas)

Cada **sala** es una copia completa de la demo con su propia base de datos, para que varios jurados la usen a la vez sin
pisarse (un «+7 días» o «Reiniciar» en una sala no toca las demás).

```
https://<dominio>/            landing (la sirve la sala 1)
https://<dominio>/entrar      selector: elige una sala LIBRE, la reinicia al día 1 y redirige a https://salaN.<dominio>/demo
https://salaN.<dominio>/demo  acceso directo a una sala (para el equipo; no pasa por el selector)

Nginx + Let's Encrypt → uvicorn 127.0.0.1:8001…8006 (systemd enbelope@salaN, 1 worker) → PostgreSQL enbelope_1…6
```

**Selector de salas** (`api/salas.py`, `web/sala.js`): mientras la demo está abierta y visible, la página manda un latido a su
sala cada 20 s. Una sala con un latido de otra persona en los últimos 2 min está **ocupada**. «Probar demo» lleva a
`/entrar`, que reserva por 2 min la sala libre que lleva más tiempo sin uso, la reinicia y redirige. Una cookie recuerda la
sala de cada visitante para que vuelva a la suya sin perder lo hecho. Si las 6 están ocupadas, una página reintenta cada
10 s y ofrece «Entrar igual» (la menos activa, sin reiniciar). Si dos personas coinciden en una sala por un link directo,
ambas ven un aviso con el botón «Ir a una sala libre». En local (sin `SALAS_TOTAL`), `/entrar` lleva directo a `/demo`.

**Instalación (una vez, como root en el VPS):**

```bash
curl -fsSL https://raw.githubusercontent.com/da600vo/BeloHackaton/main/deploy/setup_vps.sh | bash -s -- auto 6
```

`auto` usa `<ip>.sslip.io` (HTTPS gratis). Si el VPS ya tiene **Nginx** con otros sitios (nuestro caso: convive con otro
proyecto), el script publica las salas con Nginx y certbot en un archivo propio (`zz-enbelope`) sin tocar los demás sitios; si
no hay Nginx, usa Caddy. Con dominio propio: registros DNS `A` para `@` y `*` → IP del VPS y luego
`sudo bash /opt/enbelope/deploy/configurar_nginx.sh midominio.com` (o `configurar_caddy.sh` si se usa Caddy).

**Deploy automático:** cada push a `main` corre `.github/workflows/deploy.yml`, que entra por SSH con una llave que solo puede
ejecutar `deploy/deploy.sh` (git pull, dependencias, reinicio y verificación de cada sala). Secrets del repo:
`VPS_HOST` (IP) y `VPS_SSH_KEY` (`cat /etc/enbelope/gha_deploy` en el VPS).

**Operación en el VPS:**

| Qué | Comando |
|---|---|
| Clave de Claude y límites | `nano /etc/enbelope/comun.env` y luego `systemctl restart enbelope.target` |
| Estado / logs | `systemctl status 'enbelope@*'` · `journalctl -u enbelope@sala2 -f` |
| Deploy manual | `sudo -u enbelope bash /opt/enbelope/deploy/deploy.sh` |

El asistente tiene límite por IP (30/min, 300/h) y un presupuesto de llamadas a Claude repartido entre las salas (~20/min y
~900/día en total); al agotarse responde con las respuestas armadas, sin IA. Cada sala usa un pool chico de conexiones
(3 + 5) para no pasar el máximo de 100 de PostgreSQL.
