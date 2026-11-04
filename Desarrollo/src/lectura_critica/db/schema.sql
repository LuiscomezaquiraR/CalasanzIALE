-- ============================================================================
-- ESQUEMA POSTGRESQL - Sistema de Personalizacion de Lectura Critica
-- IED Buenavista Calasanz
--
-- Nombre canonico de la vista de desempenio: desempenio_individual
-- (el script de migracion original creaba una vista materializada con otro
-- nombre; se corrigio para que coincidiera con la guia de implementacion
-- original y con CONSULTAS_SQL_UTILES.sql, que ya la referenciaban asi).
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS estudiantes_anonimizado (
    id_estudiante       SERIAL PRIMARY KEY,
    codigo_anonimizado  VARCHAR(20) NOT NULL UNIQUE,
    curso               VARCHAR(10) NOT NULL,
    fecha_creacion      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    activo              BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS items_saber (
    id_item             SERIAL PRIMARY KEY,
    numero_item         INTEGER NOT NULL UNIQUE,
    componente          VARCHAR(50) NOT NULL,
    opcion_correcta     CHAR(1) NOT NULL,
    tipo_pregunta       VARCHAR(100),
    complejidad         INTEGER,
    fecha_creacion      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS evaluaciones (
    id_evaluacion       SERIAL PRIMARY KEY,
    id_estudiante       INTEGER NOT NULL REFERENCES estudiantes_anonimizado(id_estudiante),
    periodo_academico   INTEGER NOT NULL,
    fecha_evaluacion    TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    tipo_evaluacion     VARCHAR(50) NOT NULL,
    calificacion_total  NUMERIC(5,2),
    fecha_creacion      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS respuestas_itemizadas (
    id_respuesta            SERIAL PRIMARY KEY,
    id_evaluacion            INTEGER NOT NULL REFERENCES evaluaciones(id_evaluacion),
    id_item                  INTEGER NOT NULL REFERENCES items_saber(id_item),
    opcion_seleccionada      CHAR(1),
    es_correcta               BOOLEAN,
    tiempo_respuesta_segundos INTEGER,
    fecha_creacion            TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    UNIQUE (id_evaluacion, id_item)
);

CREATE TABLE IF NOT EXISTS producciones_textuales (
    id_produccion            SERIAL PRIMARY KEY,
    id_evaluacion            INTEGER NOT NULL REFERENCES evaluaciones(id_evaluacion),
    componente_evaluado      VARCHAR(50) NOT NULL,
    texto_original_cifrado   BYTEA,
    texto_hash                VARCHAR(64),
    calificacion_componente  NUMERIC(5,2),
    observaciones_docente     TEXT,
    fecha_ocr_procesado       TIMESTAMP WITHOUT TIME ZONE,
    fecha_creacion             TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS resultados_agregados_por_componente (
    id_agregado              SERIAL PRIMARY KEY,
    id_evaluacion            INTEGER NOT NULL REFERENCES evaluaciones(id_evaluacion),
    componente                VARCHAR(50) NOT NULL,
    total_correctas           INTEGER,
    total_intentos             INTEGER,
    porcentaje_acierto        NUMERIC(5,2),
    porcentaje_omisiones      NUMERIC(5,2),
    fecha_calculo              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);

-- Credenciales de los docentes que usan el frontend de Chainlit. La
-- contrasena nunca se guarda en texto plano, solo su hash bcrypt (ver
-- db/docentes.py). No tiene relacion con estudiantes_anonimizado ni con
-- ningun otro dato de estudiantes -- es exclusivamente para autenticar el
-- acceso a la herramienta.
CREATE TABLE IF NOT EXISTS docentes (
    id_docente      SERIAL PRIMARY KEY,
    usuario         VARCHAR(50) NOT NULL UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,
    nombre          VARCHAR(100) NOT NULL,
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    fecha_creacion  TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_respuestas_evaluacion ON respuestas_itemizadas(id_evaluacion);
CREATE INDEX IF NOT EXISTS idx_respuestas_item ON respuestas_itemizadas(id_item);
CREATE INDEX IF NOT EXISTS idx_evaluaciones_estudiante ON evaluaciones(id_estudiante);
CREATE INDEX IF NOT EXISTS idx_producciones_evaluacion ON producciones_textuales(id_evaluacion);
CREATE INDEX IF NOT EXISTS idx_agregados_evaluacion ON resultados_agregados_por_componente(id_evaluacion);

CREATE OR REPLACE VIEW desempenio_individual AS
SELECT
    e.id_estudiante,
    e.codigo_anonimizado,
    e.curso,
    ev.id_evaluacion,
    ev.periodo_academico,
    COUNT(CASE WHEN ri.es_correcta = TRUE THEN 1 END) AS total_correctas,
    COUNT(ri.id_respuesta) AS total_intentos,
    ROUND(
        100.0 * COUNT(CASE WHEN ri.es_correcta = TRUE THEN 1 END)
        / NULLIF(COUNT(ri.id_respuesta), 0), 2
    ) AS porcentaje_acierto
FROM estudiantes_anonimizado e
JOIN evaluaciones ev ON e.id_estudiante = ev.id_estudiante
LEFT JOIN respuestas_itemizadas ri ON ev.id_evaluacion = ri.id_evaluacion
GROUP BY e.id_estudiante, e.codigo_anonimizado, e.curso, ev.id_evaluacion, ev.periodo_academico;

-- Las tablas de la cola de documentos (trabajos, diagnosticos y
-- trabajador_latido) no van aqui: las crea lectura_critica/cola.py
-- (asegurar_tablas) al arrancar la app o el trabajador, para que tambien
-- aparezcan en las bases ya creadas, que no vuelven a pasar por este archivo.
