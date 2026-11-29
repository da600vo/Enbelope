# Resumen de implementación (Especificación Maestra · BELOHACKATHON PLAN.txt)

Fecha: 28-nov-2026. Stack intacto: FastAPI + SQLAlchemy 2 (psycopg 3) + PostgreSQL + HTML/CSS/JS puro servido por la
misma API (`--workers 1`). Todo simulado.

## Qué cambió respecto a la versión anterior

| Antes | Ahora |
|---|---|
| `/reclamar` vaciaba el sobre en el saldo general y lo mataba (`RECLAMADO`) | `/s/{token}` es una **bóveda persistente en USD₮**: aceptar suma a `saldo_boveda_usd`, retiros parciales a Bre-B, Pix, efectivo con PIN o `$belotag` |
| `GET /sobres/{token}` bloqueaba con `FOR UPDATE` en cada lectura | Lectura sin lock; solo bloquea si el reloj liberó/venció algo (probado en el E2E capturando el SQL) |
| Vencer devolvía el sobre entero | **Clawback por tramo**: vuelve solo la cuota vencida; lo aceptado nunca vence; vaca en `FONDEANDO` vencida → 100 % al Host |
| OTP al teléfono que mandara el cliente; bono de bienvenida controlado desde el frontend | OTP **solo** a `sobre.destinatario_telefono`; el portador de bóveda arranca en $0 y no existe bono |
| Tasas oscilantes y un solo saldo en USD | Tasas fijas (COP 4.150 vía COLt, BRL 5,80 vía BRAt), spread 0,8 % en entrada externa, 1 % en efectivo, 0 % en `$belotag`; bolsillos reales `saldo_usd`, `saldo_local`, `saldo_efectivo_cop` con asiento en `movimientos` |
| `datetime.now()` en todas partes | **Reloj virtual** `ahora(db)` = hora real + `estado_sistema.reloj_offset_segundos`; la máquina del tiempo (+7/+14 días) es atómica |
| Formularios planos en varias pestañas | **Simulador split-screen**: Carlos fijo a la izquierda, puente de red de 1,4 s, 5 celulares conmutables con skins, mini-apps y cintas contables vivas |

## Verificación

- `tests/e2e_flujos.py` contra PostgreSQL 16: **7 escenarios + extras, 26 verificaciones en verde** (TestClient) y 23 contra la
  API viva. Cubre la invariante contable al centavo en todos los sobres, Σ asientos == saldo en cada bolsillo de cada usuario,
  OTP no robable, cero bono, retiros por los 4 rieles, recordatorios, clawback parcial y total, cierre anticipado,
  vaca de hermanos → bóveda, conversión a `$belotag` y la lectura perezosa con lock solo cuando hace falta.
- Auto-migración probada contra un esquema viejo con claves foráneas (`notificaciones`, `movimientos` antiguos): detecta,
  hace `drop_all → create_all → seed` y deja las 11 tablas.
- Los 3 casos guiados se recorrieron en el navegador con clics reales en los iframes (aportes Pix/Bre-B/$belotag,
  OTP con autocompletar, retiros, Curioso con link reenviado, +7/+14 días), y las vistas `/a` y `/s` sueltas en tamaño móvil.
- El generador de QR propio (SVG, corrección M, versiones 1–10) se validó decodificando 5 códigos con OpenCV.

## Decisiones tomadas donde la especificación no era exacta

- Montos de la narrativa vs. fórmula: se usó la fórmula de §5.1 (Valentina paga 83.664 COP y Thiago R$ 116,93 por $20,00 exactos).
- Se agregó `sobres.total_liquidado_host_usd` para que la invariante también cierre en vacas `COBRO_HOST` liquidadas.
- Las sesiones duran 30 días **de reloj virtual**, para que la máquina del tiempo no expulse a Doña Rosa ni a Carlos.
- Un sobre con bóveda en `ACTIVO` y saldo > 0 sigue `ACTIVO` aunque no le queden cuotas: el link nunca muere mientras haya plata.
- El monto sugerido de cada aporte es «equitativo»: (meta − aporte del Host) ÷ invitados por WhatsApp.
- Bancos de los contactos con nombres genéricos (MeuBanco, Billetera CO) para no imitar marcas reales.

## Segunda iteración: rediseño del simulador (28-nov-2026)

- **Mensajes tipo WhatsApp** en los dos lados: conversaciones separadas, burbujas izquierda/derecha, ✓/✓✓/✓✓ azul, escribir a otra
  persona. Los links de Carlos salen como mensaje **personal** suyo (en primera persona); los avisos automáticos vienen del hilo «Belo».
  Backend: `mensajes_demo` guarda `remitente_slug`/`remitente_telefono`; `POST /demo/chat` y `POST /demo/leer` (por conversación).
- **El celular de Carlos es normal** y tiene la app Belo instalada: *Armar vaca* (dividir gastos / juntar para alguien) y *Enviar
  sobre* son pantallas distintas, con la descripción de cada propósito, selector de contactos en hoja inferior y resumen con colores
  (sale de tu saldo en rojo, lo que llega en verde, comisión siempre visible).
- **Lenguaje simple y moneda local:** «Completo», «Juntando plata», «Devuelto»; los mensajes a Valentina y Thiago traen el monto en
  COP y BRL; los teléfonos se muestran con espacios (+57 350 402 4984); las fechas están arriba y en cada vaca/cuota.
- **Fechas y tiempo:** fecha simulada visible, slider de 0 a 30 días con «Hoy» / «Mañana», botones +1/+7/+14. Cuando una vaca vence,
  quienes recibieron el link reciben un aviso con la fecha en que venció.
- **Layout:** columnas alineadas con cabeceras de la misma altura, línea divisoria con la red en el centro, contactos grandes con
  avatar, contexto y saldo inicial de cada persona, celulares con notch/batería/operador distintos y giro al cambiar de celular.
- **Panel lateral** (Para Belo / Libro contable / Red) en lugar de las cintas bajo cada celular; sin emojis en la interfaz (íconos SVG
  en el color del tema).
- **Recorridos guiados** con foco sobre el elemento, tarjeta explicativa y botón Siguiente; ejecutan ellos mismos los pasos de cada caso.
- **Pendiente a propósito:** sincronizar las tasas con el valor real al momento de consultar (se hará con la fuente que indique el equipo).
