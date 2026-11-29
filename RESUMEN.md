# Resumen de la entrega

Demo en línea: **https://72-60-115-6.sslip.io/** (6 salas aisladas; «Probar demo» asigna una libre).

Stack intacto: FastAPI + SQLAlchemy 2 (psycopg 3) + PostgreSQL + HTML/CSS/JS puro servido por la misma API (`--workers 1`).

**Producto:** sobres por link (solo yo o entre varios, cancelables o garantizados, cuotas semanales), reunir fondos (solicitar con
monto cerrado o abierto, dividir una cuenta ya pagada), cobro seguro en dos pasos con palabra familiar ante señales de riesgo,
salidas a elección desde el inicio (efectivo, Bre-B o Pix según el país, y $belotag con cuenta gratis de un toque), reembolsos proporcionales por el medio original,
precios reales de Belo con cotización congelada 15 min, explicaciones en lenguaje simple con voz, asistente y verificador de estafas.

**Simulador:** escenario que se escala para verse completo en cualquier pantalla, línea de tiempo absoluta que avanza día por día,
seis personas con su celular y estilo, 4 recorridos guiados y laboratorio de ataques.

**Verificación:** `tests/e2e_flujos.py` (11 escenarios, 24 verificaciones, cuadre contable al centavo) en verde; los 4 recorridos
se recorrieron en el navegador con clics reales dentro de los celulares.

**Fuera de alcance (solo mencionado):** entrar con el rostro, código por correo, tokens gemelos reales (ARGt, BRAt, COLt…):
la interfaz los nombra pero nada de eso es funcional.
