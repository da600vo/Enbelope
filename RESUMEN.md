# Resumen de implementación vs. el plan (`PLAN_HACKATON_BELO.md`)

Fecha: 28-nov-2026 · Alcance: **primera etapa** (RF1–RF5). Todo simulado.

## 1. Qué se implementó

| Requisito | Cómo quedó | Dónde |
|---|---|---|
| **RF1** Registro con saldo | Registro y login con **documento + OTP simulado al celular** (el SMS aparece en pantalla). La cuenta nueva arranca con **USD 100**. El saldo se muestra en USD y su equivalente en 10 monedas. | `POST /auth/otp`, `POST /auth/verificar`, `web/index.html` |
| **RF2** Sobre simple con link | El creador define el monto, un título y mensaje opcionales, el **documento del destinatario** (opcional) y el vencimiento. La plata **sale de su saldo al crear** (“Reservar/retirar monto”) y el sobre queda `LISTO`. Se genera el link `/s/{token}`. | `POST /sobres` |
| **RF3** Abrir el link y aceptar | La página `/s/{token}` muestra quién envía, el monto y su equivalente local → **Aceptar dinero** → si es la primera vez, alta en segundos con OTP; esa cuenta arranca en **USD 0 + el sobre**. Si el sobre tiene documento asignado, solo esa persona lo puede reclamar. El creador recibe una notificación. | `GET /sobres/{id}`, `POST /sobres/{id}/reclamar`, `web/reclamar.html` |
| **RF4** Vaca con link de aportes | Es un sobre `vaca` con **meta** y aporte inicial (puede ser 0). Tiene **dos links distintos**: el de aportes (`/a/{token}`) y el de recibir (`/s/{token}`); con uno no se puede deducir el otro. Puede **superar la meta**. `/cerrar` la pasa a `LISTO` con lo que haya y corta los aportes. | `POST /sobres`, `POST /sobres/{id}/cerrar` |
| **RF5** Aportar con pago simulado | **Sin cuenta Belo.** Se elige moneda (COP, BRL, ARS, MXN, CLP, PEN, BOB, PYG, USD, EUR), el riel de esa moneda (Bre-B, Nequi, Pix, SPEI, Yape, Bizum…) y el monto. Una vista previa en vivo muestra **cuántos USDT se están aportando** y la pestaña “¿Cuántos dólares pongo?” sirve de conversor. Tiene pantalla de confirmación del “banco” y comprobante. **La tasa la fija el servidor** al momento del pago. | `POST /sobres/{id}/aportes`, `GET /tasas`, `web/aportar.html` |
| Estados y vencimiento | La máquina de estados del plan con sus bifurcaciones (ver §3). El vencimiento se configura por sobre (**⚡ DEMO 2 min**, 10 min, 1 h, 24 h, 7 d) y hay un botón **“Vencer ahora (demo)”**. Un proceso de fondo revisa cada 5 s, y además cada acceso al sobre verifica si ya venció. | `api/logica.py` |
| Notificaciones | Se guardan en la tabla `notificaciones` y la página hace **polling cada 3 s** (aportes, meta alcanzada, reclamo, devolución). | `GET /notificaciones` |

**Base de datos (PostgreSQL 18 local, el mismo motor que en el VPS):** `usuarios`, `otps`, `sesiones`, `sobres`, `aportes`, `movimientos` (libro contable: cada cambio de saldo con su saldo resultante), `eventos_sobre` (historial de estados) y `notificaciones`.

**Verificado:** `tests/e2e_flujos.py` recorre RF1–RF5, el cierre, el vencimiento y la devolución, además de los casos de error (OTP incorrecto, saldo insuficiente, documento que no coincide, reclamo doble, link equivocado, riel que no corresponde a la moneda). Al final comprueba que la suma de movimientos cuadre con cada saldo. Todo pasa contra el Postgres local.

## 2. Arquitectura: plan vs. implementación

| Componente | En el plan / diagramas | Implementado | Por qué / consecuencia |
|---|---|---|---|
| Página | Diagrama: “Página web, JS”. Plan §5: Next.js + Tailwind (PWA). | **JavaScript puro + CSS mínimo**, servido por la propia API. Se puede desplegar aparte (`web/config.js` + `CORS_ORIGINS`). | Decisión del equipo: la UI final se diseña con los assets de Belo. Sin build ni framework. |
| API | FastAPI, deploy en Vercel o Hostinger. | **FastAPI** con los 8 endpoints acordados + 5 de apoyo (`/me`, `/me/sobres`, `/me/movimientos`, `/notificaciones`, `/demo/...`). | **Vercel (serverless) no sirve**: el proceso que vence sobres necesita correr de forma continua. Un VPS (Hostinger) sí. |
| Base de datos | Diagrama: Supabase (Postgres). | **PostgreSQL propio en el VPS**; en local, PG 18. | Sin Supabase no hay *Supabase Realtime*, así que el “en vivo” del plan §3 quedó como **polling**. |
| Tiempo real | Plan §3: WebSocket o Supabase Realtime. | Polling cada 3 s (panel, página de reclamo, página de aportes). | Suficiente para la demo. Pasar a WebSocket o SSE no cambia el modelo de datos. |
| “Crear página recibir / aporte” (diagramas) | La API crea una página por sobre. | No se generan páginas: hay **dos páginas estáticas** (`/s/{token}`, `/a/{token}`) que leen el sobre con `GET /sobres/{token}`. | Más simple y equivalente para el usuario. |
| “Auth” (diagramas) | Paso de autenticación al abrir el link. | **OTP** (`/auth/otp` → `/auth/verificar`) con token Bearer; la sesión se guarda por pestaña. | Una pestaña = una persona, así la demo se hace con varias personas en un solo navegador. |
| “Depositar dinero en cuenta” | La API deposita al aceptar. | `POST /reclamar`: transacción con **bloqueo de fila** (`SELECT … FOR UPDATE`) sobre el sobre y el usuario. | Evita reclamos dobles y carreras entre un aporte y un reclamo. |
| “Notifica” al creador | Flecha API → User 1. | Tabla `notificaciones` + polling + toasts. | — |

### Mapeo de los diagramas de secuencia a endpoints

**Sobre simple:** Crear sobre → `POST /sobres` (descuenta el saldo) · Generar link → la respuesta trae `token_reclamo` · Abre link y acepta → `GET /sobres/{t}` + `/auth/*` · Depositar → `POST /sobres/{t}/reclamar` · Notifica → `notificaciones`.

**Vaca:** Crear sobre → `POST /sobres` (`tipo: vaca`, aporte inicial) · Generar link de aporte → `token_aporte` · Aporta con su medio Bre-B → `POST /sobres/{t}/aportes` · Notifica aporte → `notificaciones` · Generar link sobre → `token_reclamo` (funciona cuando está `LISTO`) · Abre link y acepta → igual que el sobre simple.

## 3. Máquina de estados

El plan la lista de forma lineal (`CREADO→RECIBIENDO_APORTES→LISTO→RECLAMADO→VENCIDO→DEVUELTO`), pero en la práctica **se bifurca**:

```
CREADO ──(vaca)──> RECIBIENDO_APORTES ──(meta o /cerrar)──> LISTO ──(/reclamar)──> RECLAMADO   [fin]
  └──(simple)───────────────────────────────────────────────> LISTO
RECIBIENDO_APORTES / LISTO ──(vence)──> VENCIDO ──(devolución)──> DEVUELTO                   [fin]
```

`CREADO` es transitorio (queda en el historial). Las transiciones válidas están en `TRANSICIONES` (`api/logica.py`); cualquier otra lanza un error.

## 4. Decisiones que se apartan del plan (para tener presentes en el pitch)

1. **Devolución al creador, no a cada aportante.** El enunciado decía “el dinero vuelve a cada contribuyente”, pero los aportantes **no tienen cuenta**, así que por ahora todo vuelve al creador (decisión del equipo). Los aportes quedan registrados con nombre, riel y monto, así que la devolución individual por el mismo riel es una extensión posible.
2. **El sobre sí es un “pozo”.** El plan (capa 4, ojo regulatorio) recomienda que Belo **no** junte la plata en un pozo común. La vaca, en cambio, retiene fondos hasta que alguien los reclama. Para la vaca de hermanos con **un solo beneficiario** tiene sentido, pero conviene tener lista la respuesta para el jurado: la vaca dura poco, tiene destino definido y vence con devolución.
3. **Bloqueo por documento en lugar de “OTP al teléfono que definió el remitente”** (plan 1.5 #1). Con documento asignado, el link **no sirve si lo reenvían**, que era el problema de Sling. **Sin documento asignado, el link funciona al portador**: quien lo abra primero, se lo lleva.
4. **Vencimiento configurable** (el plan menciona 24 h de belopay y 7 días de Ugly Cash) con un modo **DEMO de 2 minutos**.

## 5. Cobertura del plan

| Idea del plan | Estado |
|---|---|
| 1.5 #1 Reclamar sin app y de forma segura | ✅ Parcial: navegador + OTP + bloqueo por documento. ❌ KYC por niveles (selfie y documento). |
| 1.5 #2 Queda guardado en dólares | ✅ El saldo es en USD con su equivalente local. ❌ Retiro por Bre-B, Pix o efectivo. |
| 1.5 #4 Vaca de hermanos cross-border | ✅ Aportes en 10 monedas y sus rieles, consolidados en USDT. |
| Capa 1: link multimoneda, riel local, progreso en vivo | ✅ (en vivo = polling). Gancho “¿quieres tu cuenta Belo?” solo como link. ❌ QR. |
| 1.5 #3 Sobre con intención (70/30), #5 IA y nota de voz, #6 antifraude, #7 historial crediticio | ❌ Fuera de alcance de esta etapa. |
| Capas 2–4, NFC, ultrasonido, modo tendero | ❌ Fuera de alcance. |

## 6. Limitaciones conocidas y próximos pasos

- **OTP:** en `DEMO_MODE=true` el código viaja en la respuesta. Para algo real hace falta un proveedor de SMS o WhatsApp y `DEMO_MODE=false`.
- **Seguridad de demo:** no hay *rate limiting* y `/auth/otp` revela si un documento ya tiene cuenta. Las sesiones son tokens opacos guardados con hash (24 h).
- **Tasas** simuladas con una oscilación de ±0,4 % para que se vean “en vivo”; sin comisión. Se pueden cambiar por una API pública.
- **Esquema:** se crea con `create_all` al arrancar. Si el modelo empieza a cambiar seguido, conviene pasar a Alembic.
- **Varios workers:** cada uno corre su propio loop de vencimientos. Es seguro (`FOR UPDATE SKIP LOCKED`), pero alcanza con uno.
- **Siguientes pasos naturales:** WebSocket o SSE en lugar de polling, QR del link, devolución individual a los aportantes, retiro simulado por riel local y la UI con los assets de Belo.
