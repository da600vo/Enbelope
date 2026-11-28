-- Esquema de Sobre Belo (PostgreSQL). Generado desde api/models.py.
-- La API lo crea sola al arrancar (create_all); este archivo es referencia / setup manual.

CREATE TABLE otps (
	id SERIAL NOT NULL, 
	documento VARCHAR(32) NOT NULL, 
	telefono VARCHAR(32) NOT NULL, 
	codigo_hash VARCHAR(64) NOT NULL, 
	expira_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	intentos INTEGER NOT NULL, 
	usado BOOLEAN NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_otps_documento ON otps (documento);

CREATE TABLE usuarios (
	id SERIAL NOT NULL, 
	documento VARCHAR(32) NOT NULL, 
	telefono VARCHAR(32) NOT NULL, 
	nombre VARCHAR(80) NOT NULL, 
	saldo_usd NUMERIC(18, 2) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT saldo_no_negativo CHECK (saldo_usd >= 0), 
	UNIQUE (documento)
);


CREATE TABLE sesiones (
	token_hash VARCHAR(64) NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	expira_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (token_hash), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE
);


CREATE TABLE sobres (
	id SERIAL NOT NULL, 
	tipo VARCHAR(10) NOT NULL, 
	estado VARCHAR(24) NOT NULL, 
	creador_id INTEGER NOT NULL, 
	titulo VARCHAR(80) NOT NULL, 
	mensaje VARCHAR(280), 
	meta_usd NUMERIC(18, 2), 
	total_usd NUMERIC(18, 2) NOT NULL, 
	destinatario_documento VARCHAR(32), 
	token_reclamo VARCHAR(32) NOT NULL, 
	token_aporte VARCHAR(32), 
	acepta_aportes BOOLEAN NOT NULL, 
	reclamado_por_id INTEGER, 
	reclamado_en TIMESTAMP WITH TIME ZONE, 
	vence_en TIMESTAMP WITH TIME ZONE NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT tipo_valido CHECK (tipo IN ('simple', 'vaca')), 
	CONSTRAINT estado_valido CHECK (estado IN ('CREADO', 'RECIBIENDO_APORTES', 'LISTO', 'RECLAMADO', 'VENCIDO', 'DEVUELTO')), 
	CONSTRAINT total_no_negativo CHECK (total_usd >= 0), 
	CONSTRAINT vaca_con_meta CHECK (tipo = 'simple' OR meta_usd > 0), 
	FOREIGN KEY(creador_id) REFERENCES usuarios (id), 
	UNIQUE (token_reclamo), 
	UNIQUE (token_aporte), 
	FOREIGN KEY(reclamado_por_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_sobres_creador ON sobres (creador_id);
CREATE INDEX ix_sobres_vencimiento ON sobres (estado, vence_en);

CREATE TABLE aportes (
	id SERIAL NOT NULL, 
	sobre_id INTEGER NOT NULL, 
	usuario_id INTEGER, 
	nombre VARCHAR(80) NOT NULL, 
	metodo VARCHAR(40) NOT NULL, 
	moneda VARCHAR(4) NOT NULL, 
	monto_local NUMERIC(20, 2) NOT NULL, 
	tasa NUMERIC(20, 6) NOT NULL, 
	monto_usd NUMERIC(18, 2) NOT NULL, 
	referencia VARCHAR(24) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE, 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id)
);

CREATE INDEX ix_aportes_sobre_id ON aportes (sobre_id);

CREATE TABLE eventos_sobre (
	id SERIAL NOT NULL, 
	sobre_id INTEGER NOT NULL, 
	estado_anterior VARCHAR(24), 
	estado_nuevo VARCHAR(24) NOT NULL, 
	detalle VARCHAR(200) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id) ON DELETE CASCADE
);

CREATE INDEX ix_eventos_sobre_sobre_id ON eventos_sobre (sobre_id);

CREATE TABLE movimientos (
	id SERIAL NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	sobre_id INTEGER, 
	tipo VARCHAR(24) NOT NULL, 
	monto_usd NUMERIC(18, 2) NOT NULL, 
	saldo_resultante_usd NUMERIC(18, 2) NOT NULL, 
	descripcion VARCHAR(200) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id)
);

CREATE INDEX ix_movimientos_usuario_id ON movimientos (usuario_id);

CREATE TABLE notificaciones (
	id SERIAL NOT NULL, 
	usuario_id INTEGER NOT NULL, 
	sobre_id INTEGER, 
	mensaje VARCHAR(240) NOT NULL, 
	creado_en TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(usuario_id) REFERENCES usuarios (id), 
	FOREIGN KEY(sobre_id) REFERENCES sobres (id)
);

CREATE INDEX ix_notificaciones_usuario_id ON notificaciones (usuario_id);

