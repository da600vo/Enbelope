# ✉️ Sobre Belo — demo (Hackathon Belo · Plata sin fronteras)

Sobres de dinero por link. **Sobre simple:** envías dólares digitales a alguien con un link; lo abre en el navegador,
se identifica con OTP y recibe la plata. **Vaca:** un sobre al que varias personas aportan **sin cuenta Belo**,
cada una en su moneda y por su riel local (Bre-B, Pix, SPEI…), y todo se guarda en USDT.

> Todo es simulado: saldos, SMS/OTP, pagos y tasas.

## Estructura

```
api/            FastAPI + SQLAlchemy (PostgreSQL)
  main.py       endpoints y páginas
  logica.py     máquina de estados, saldos, vencimientos
  auth.py       OTP simulado + sesiones Bearer
  models.py     tablas
  rates.py      tasas simuladas contra USDT + métodos de pago por moneda
web/            página en JavaScript puro (la sirve la API)
  index.html    registro / login + panel (saldo, crear sobre o vaca, mis sobres, notificaciones)
  reclamar.html /s/{token}  "Aceptar dinero"
  aportar.html  /a/{token}  aportar a una vaca + conversor a USDT
db/schema.sql   DDL de referencia (la API crea las tablas sola al arrancar)
tests/e2e_flujos.py  prueba de punta a punta de todos los flujos
RESUMEN.md      qué se implementó y cómo se compara con el plan
```

## Correr en local

Requisitos: Python 3.10+ y PostgreSQL.

```powershell
# 1. Base de datos (una sola vez, como superusuario en psql o pgAdmin)
#    CREATE USER sobre WITH PASSWORD 'sobre';
#    CREATE DATABASE sobres OWNER sobre;

# 2. Entorno
python -m venv .venv
.venv\Scripts\pip install -r api\requirements.txt
copy .env.example .env        # ajustar DATABASE_URL si hace falta

# 3. Arrancar
.venv\Scripts\python -m uvicorn api.main:app --reload --port 8000
```

- Página: http://localhost:8000
- Documentación interactiva de la API (Swagger): http://localhost:8000/docs

### Probar los flujos a mano

La sesión se guarda **por pestaña**, así que cada pestaña (o ventana de incógnito) es una persona distinta.

1. **RF1:** en `localhost:8000` regístrate con un documento. El SMS aparece en pantalla; arrancas con **USD 100**.
2. **RF2:** crea un **sobre simple** (opcional: el documento de quien recibe). Copia el *link para recibir*.
3. **RF3:** pega el link en **otra pestaña** → *Aceptar dinero* → regístrate con otro documento. Esa cuenta arranca
   en **USD 0 + el sobre**. La primera pestaña recibe la notificación.
4. **RF4:** crea una **vaca** con meta (el aporte inicial puede ser 0). Copia el *link de aportes*.
5. **RF5:** abre el link de aportes en otra pestaña: nombre, moneda, medio de pago y monto. Ve cuántos USDT
   estás aportando (en vivo) y confirma el pago simulado. La barra de progreso y el panel del creador se actualizan solos.
6. Cuando llega a la meta (o el creador la **cierra**), el link para recibir funciona como en el paso 3.
7. **Vencimiento:** elige *⚡ DEMO 2 minutos* al crear, o usa **Vencer ahora (demo)**: el sobre pasa a
   `VENCIDO → DEVUELTO` y la plata vuelve al creador.

### Prueba automática

Con la API corriendo:

```powershell
.venv\Scripts\python tests\e2e_flujos.py
```

## Endpoints

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/auth/otp` | Pide el código. Si el documento es nuevo, hace falta `telefono`. En demo devuelve `codigo_demo`. |
| POST | `/auth/verificar` | Valida el código, crea la cuenta si es nueva (`contexto`: `registro` → USD 100, `reclamo` → USD 0) y devuelve el token. |
| POST | `/sobres` | Crea un sobre `simple` o una `vaca`. Descuenta el monto inicial del saldo. |
| GET | `/sobres/{id}` | Ve un sobre. `{id}` es el token de un link (de reclamo o de aportes). |
| POST | `/sobres/{id}/aportes` | Aporte simulado sin cuenta (solo con el link de aportes). |
| POST | `/sobres/{id}/cerrar` | El creador cierra la vaca: deja de recibir aportes y pasa a `LISTO`. |
| POST | `/sobres/{id}/reclamar` | El destinatario recibe el dinero en su saldo. |
| GET | `/tasas` | Tasas simuladas contra USDT y métodos de pago por moneda. |
| GET | `/me`, `/me/sobres`, `/me/movimientos` | Datos del usuario para el panel. |
| GET | `/notificaciones?desde=N` | Polling de notificaciones del creador. |
| POST | `/demo/sobres/{id}/vencer` | Solo con `DEMO_MODE=true`: fuerza el vencimiento. |

## Estados del sobre

```
CREADO ──(vaca)──> RECIBIENDO_APORTES ──(llega a la meta o /cerrar)──> LISTO ──(/reclamar)──> RECLAMADO
  └──(simple: el creador ya puso la plata)────────────────────────────> LISTO
RECIBIENDO_APORTES / LISTO ──(vence)──> VENCIDO ──(se devuelve todo al creador)──> DEVUELTO
```

Cada transición queda en la tabla `eventos_sobre`; cada cambio de saldo, en `movimientos`.

## Despliegue en el VPS (resumen)

1. Instalar PostgreSQL y crear el usuario y la base como arriba (con una contraseña de verdad).
2. Clonar el repo, crear el venv, instalar dependencias y escribir el `.env`
   (`DEMO_MODE=false` si no quieren mostrar el OTP en pantalla).
3. Correr `uvicorn api.main:app --host 127.0.0.1 --port 8000` como servicio (systemd) detrás de Nginx con HTTPS.
4. Si la página se despliega aparte (p. ej. Vercel), poner la URL de la API en `web/config.js`
   y el dominio de la página en `CORS_ORIGINS`.

> No desplegar la API en un entorno serverless (Vercel Functions): el proceso que vence los sobres
> necesita un servidor que corra de forma continua.
