-- DDL de referencia generado desde api/models.py (PostgreSQL).
-- La API lo aplica sola al arrancar con DEMO_MODE=true (drop_all -> create_all -> seed si el esquema está viejo).
-- Uso manual: psql -U sobre -d sobres -f db/schema.sql

CREATE TABLE estado_sistema (
	id SERIAL NOT NULL, 
	reloj_offset_segundos BIGINT NOT NULL, 
	nuevos_belotags_captados INTEGER NOT NULL, 
	actualizado_en TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE mensajes_demo (
	id SERIAL NOT NULL, 
	destinatario_telefono VARCHAR(32) NOT NULL, 
	destinatario_slug VARCHAR(32), 
	remitente_nombre VARCHAR(80) NOT NULL, 
	canal VARCHAR(16) NOT NULL, 
	texto VARCHAR(500) NOT NULL, 
	url_accion VARCHAR(80), 
	codigo_otp VARCHAR(6), 
	sobre_token VARCHAR(24), 
	leido BOOLEAN NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT mensaje_canal_valido CHECK (canal IN ('WHATSAPP', 'SMS_OTP', 'BELO_PUSH', 'BANCO_PUSH'))
);
CREATE INDEX ix_mensajes_demo_destinatario_slug ON mensajes_demo (destinatario_slug);
CREATE INDEX ix_mensajes_demo_destinatario_telefono ON mensajes_demo (destinatario_telefono);

CREATE TABLE usuarios (
	id SERIAL NOT NULL, 
	slug_demo VARCHAR(32), 
	nombre VARCHAR(80) NOT NULL, 
	telefono VARCHAR(32) NOT NULL, 
	documento VARCHAR(32), 
	tiene_cuenta_belo BOOLEAN NOT NULL, 
	belotag VARCHAR(40), 
	pais_iso VARCHAR(2) NOT NULL, 
	moneda_local VARCHAR(4) NOT NULL, 
	riel_preferido VARCHAR(24) NOT NULL, 
	identificador_riel VARCHAR(64), 
	saldo_usd NUMERIC(14, 2) NOT NULL, 
	saldo_local NUMERIC(16, 2) NOT NULL, 
	saldo_efectivo_cop NUMERIC(16, 2) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT usuario_saldo_usd_no_negativo CHECK (saldo_usd >= 0), 
	CONSTRAINT usuario_saldo_local_no_negativo CHECK (saldo_local >= 0), 
	CONSTRAINT usuario_efectivo_no_negativo CHECK (saldo_efectivo_cop >= 0), 
	CONSTRAINT belo_con_belotag CHECK (NOT tiene_cuenta_belo OR belotag IS NOT NULL), 
	UNIQUE (slug_demo), 
	UNIQUE (telefono), 
	UNIQUE (documento), 
	UNIQUE (belotag)
);

CREATE TABLE sobres (
	id SERIAL NOT NULL, 
	creador_id INTEGER NOT NULL, 
	modo_fondeo VARCHAR(16) NOT NULL, 
	destino_fondos VARCHAR(20) NOT NULL, 
	modo_entrega VARCHAR(16) NOT NULL, 
	estado VARCHAR(24) NOT NULL, 
	titulo VARCHAR(80) NOT NULL, 
	mensaje VARCHAR(280), 
	codigo_seguridad VARCHAR(24) NOT NULL, 
	meta_usd NUMERIC(14, 2), 
	total_recaudado_usd NUMERIC(14, 2) NOT NULL, 
	saldo_boveda_usd NUMERIC(14, 2) NOT NULL, 
	total_retirado_usd NUMERIC(14, 2) NOT NULL, 
	total_devuelto_host_usd NUMERIC(14, 2) NOT NULL, 
	total_liquidado_host_usd NUMERIC(14, 2) NOT NULL, 
	num_semanas INTEGER NOT NULL, 
	dias_gracia_reclamo INTEGER NOT NULL, 
	destinatario_nombre VARCHAR(80), 
	destinatario_telefono VARCHAR(32), 
	destinatario_documento VARCHAR(32), 
	receptor_usuario_id INTEGER, 
	recordatorio_host_activo BOOLEAN NOT NULL, 
	recordatorio_receptor_activo BOOLEAN NOT NULL, 
	acepta_aportes BOOLEAN NOT NULL, 
	token_aporte VARCHAR(24), 
	token_reclamo VARCHAR(24), 
	vence_fondeo_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	activado_en TIMESTAMP WITH TIME ZONE, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT sobre_modo_fondeo_valido CHECK (modo_fondeo IN ('INDIVIDUAL', 'VACA')), 
	CONSTRAINT sobre_destino_valido CHECK (destino_fondos IN ('COBRO_HOST', 'BOVEDA_RECEPTOR')), 
	CONSTRAINT sobre_entrega_valida CHECK (modo_entrega IN ('INMEDIATO', 'SEMANAL')), 
	CONSTRAINT sobre_estado_valido CHECK (estado IN ('CREADO', 'FONDEANDO', 'ACTIVO', 'LIQUIDADO', 'DEVUELTO_TOTAL', 'FINALIZADO')), 
	CONSTRAINT sobre_recaudado_no_negativo CHECK (total_recaudado_usd >= 0), 
	CONSTRAINT sobre_boveda_no_negativa CHECK (saldo_boveda_usd >= 0), 
	CONSTRAINT sobre_semanas_rango CHECK (num_semanas BETWEEN 1 AND 12), 
	CONSTRAINT sobre_gracia_valida CHECK (dias_gracia_reclamo IN (7, 14)), 
	CONSTRAINT boveda_con_telefono CHECK (destino_fondos <> 'BOVEDA_RECEPTOR' OR destinatario_telefono IS NOT NULL), 
	CONSTRAINT vaca_con_meta CHECK (modo_fondeo <> 'VACA' OR meta_usd > 0), 
	FOREIGN KEY(creador_id) REFERENCES usuarios (id), 
	FOREIGN KEY(receptor_usuario_id) REFERENCES usuarios (id)
);
CREATE INDEX ix_sobres_creador ON sobres (creador_id);
CREATE INDEX ix_sobres_estado_vence ON sobres (estado, vence_fondeo_en);
CREATE UNIQUE INDEX ix_sobres_token_aporte ON sobres (token_aporte);
CREATE UNIQUE INDEX ix_sobres_token_reclamo ON sobres (token_reclamo);

CREATE TABLE aportes (
	id SERIAL NOT NULL, 
	sobre_id INTEGER NOT NULL, 
	usuario_id INTEGER, 
	nombre_pagador VARCHAR(80) NOT NULL, 
	riel VARCHAR(24) NOT NULL, 
	identificador_origen VARCHAR(64) NOT NULL, 
	moneda_origen VARCHAR(4) NOT NULL, 
	token_puente VARCHAR(12) NOT NULL, 
	monto_local_pagado NUMERIC(16, 2) NOT NULL, 
	tasa_base NUMERIC(16, 6) NOT NULL, 
	spread_usd NUMERIC(14, 2) NOT NULL, 
	monto_neto_usd NUMERIC(14, 2) NOT NULL, 
	referencia VARCHAR(32) NOT NULL, 
	claim_belotag_token VARCHAR(32), 
	convirtio_a_belotag BOOLEAN NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT aporte_riel_valido CHECK (riel IN ('BELOTAG', 'BRE_B', 'PIX')), 
	CONSTRAINT aporte_monto_positivo CHECK (monto_neto_usd > 0), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE, 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	UNIQUE (claim_belotag_token)
);
CREATE INDEX ix_aportes_sobre_id ON aportes (sobre_id);

CREATE TABLE eventos_sobre (
	id SERIAL NOT NULL, 
	sobre_id INTEGER NOT NULL, 
	estado_anterior VARCHAR(24), 
	estado_nuevo VARCHAR(24) NOT NULL, 
	detalle VARCHAR(200) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE
);
CREATE INDEX ix_eventos_sobre_sobre_id ON eventos_sobre (sobre_id);

CREATE TABLE movimientos (
	id SERIAL NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	sobre_id INTEGER, 
	bolsillo VARCHAR(16) NOT NULL, 
	moneda VARCHAR(4) NOT NULL, 
	tipo VARCHAR(24) NOT NULL, 
	monto NUMERIC(16, 2) NOT NULL, 
	saldo_resultante NUMERIC(16, 2) NOT NULL, 
	descripcion VARCHAR(200) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT mov_bolsillo_valido CHECK (bolsillo IN ('BELO_USD', 'LOCAL_FIAT', 'BOVEDA_LINK', 'EFECTIVO_COP')), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE SET NULL
);
CREATE INDEX ix_movimientos_usuario_id ON movimientos (usuario_id);

CREATE TABLE otps (
	id SERIAL NOT NULL, 
	telefono VARCHAR(32) NOT NULL, 
	sobre_id INTEGER, 
	codigo_hash VARCHAR(64) NOT NULL, 
	codigo_visible_demo VARCHAR(6), 
	intentos INTEGER NOT NULL, 
	usado BOOLEAN NOT NULL, 
	expira_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE
);
CREATE INDEX ix_otps_telefono ON otps (telefono);

CREATE TABLE retiros_boveda (
	id SERIAL NOT NULL, 
	sobre_id INTEGER NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	riel_salida VARCHAR(28) NOT NULL, 
	destino_detalle VARCHAR(80) NOT NULL, 
	monto_usd_descontado NUMERIC(14, 2) NOT NULL, 
	comision_usd NUMERIC(14, 2) NOT NULL, 
	moneda_destino VARCHAR(4) NOT NULL, 
	tasa_aplicada NUMERIC(16, 6) NOT NULL, 
	monto_local_entregado NUMERIC(16, 2) NOT NULL, 
	pin_efectivo VARCHAR(20), 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id), 
	CONSTRAINT retiro_riel_valido CHECK (riel_salida IN ('LLAVE_BRE_B', 'PIX', 'EFECTIVO_CORRESPONSAL', 'A_MI_BELOTAG')), 
	CONSTRAINT retiro_monto_positivo CHECK (monto_usd_descontado > 0), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE, 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);
CREATE INDEX ix_retiros_boveda_sobre_id ON retiros_boveda (sobre_id);

CREATE TABLE sesiones (
	token_hash VARCHAR(64) NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	alcance VARCHAR(20) NOT NULL, 
	sobre_id_acotado INTEGER, 
	expira_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (token_hash), 
	CONSTRAINT sesion_alcance_valido CHECK (alcance IN ('BELO_APP', 'PORTADOR_BOVEDA')), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE, 
	FOREIGN KEY(sobre_id_acotado) REFERENCES sobres (id) ON DELETE CASCADE
);

CREATE TABLE tramos_sobre (
	id SERIAL NOT NULL, 
	sobre_id INTEGER NOT NULL, 
	indice_semana INTEGER NOT NULL, 
	monto_usd NUMERIC(14, 2) NOT NULL, 
	estado VARCHAR(20) NOT NULL, 
	habilitado_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	vence_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	alerta_48h_enviada BOOLEAN NOT NULL, 
	procesado_en TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT tramo_estado_valido CHECK (estado IN ('PROGRAMADO', 'DISPONIBLE', 'ACEPTADO', 'DEVUELTO')), 
	CONSTRAINT tramo_monto_no_negativo CHECK (monto_usd >= 0), 
	CONSTRAINT tramo_semana_unica UNIQUE (sobre_id, indice_semana), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE
);
CREATE INDEX ix_tramos_estado_fechas ON tramos_sobre (estado, habilitado_en, vence_en);
CREATE INDEX ix_tramos_sobre_sobre_id ON tramos_sobre (sobre_id);
