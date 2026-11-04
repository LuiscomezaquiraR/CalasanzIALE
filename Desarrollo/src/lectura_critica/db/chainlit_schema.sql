-- Esquema oficial de Chainlit para su SQLAlchemyDataLayer (persistencia de
-- hilos de conversacion), tomado de docs.chainlit.io/data-layers/sqlalchemy.
-- Vive aparte de schema.sql porque es infraestructura del framework, no del
-- dominio del proyecto -- si Chainlit cambia esta forma en una version
-- futura, este archivo es el que hay que actualizar.
--
-- users."identifier" es el valor que devuelve el password_auth_callback
-- (en este proyecto, docentes.usuario) -- Chainlit crea la fila aqui solo
-- cuando alguien inicia sesion, no hace falta poblarla a mano.
--
-- La doc web (docs.chainlit.io) quedo desactualizada respecto a la version
-- instalada (2.12.0): a la tabla steps le faltaba la columna "autoCollapse"
-- (chainlit/step.py:StepDict la incluye siempre, no es opcional), lo que
-- hacia fallar cada INSERT/UPDATE de step en silencio (se loguea como
-- WARNING, no rompe el flujo porque chainlit la dispara con
-- asyncio.create_task sin esperarla). Verificado leyendo el codigo fuente
-- instalado en agentesIA/Lib/site-packages/chainlit, no solo la doc.

CREATE TABLE IF NOT EXISTS users (
    "id" UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    "identifier" TEXT NOT NULL UNIQUE,
    "metadata" JSONB NOT NULL,
    "createdAt" TEXT
);

CREATE TABLE IF NOT EXISTS threads (
    "id" UUID PRIMARY KEY,
    "createdAt" TEXT,
    "name" TEXT,
    "userId" UUID,
    "userIdentifier" TEXT,
    "tags" TEXT[],
    "metadata" JSONB,
    FOREIGN KEY ("userId") REFERENCES users("id") ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS steps (
    "id" UUID PRIMARY KEY,
    "name" TEXT NOT NULL,
    "type" TEXT NOT NULL,
    "threadId" UUID NOT NULL,
    "parentId" UUID,
    "streaming" BOOLEAN NOT NULL,
    "waitForAnswer" BOOLEAN,
    "isError" BOOLEAN,
    "metadata" JSONB,
    "tags" TEXT[],
    "input" TEXT,
    "output" TEXT,
    "createdAt" TEXT,
    "command" TEXT,
    "start" TEXT,
    "end" TEXT,
    "generation" JSONB,
    "showInput" TEXT,
    "language" TEXT,
    "indent" INT,
    "defaultOpen" BOOLEAN,
    "autoCollapse" BOOLEAN,
    "modes" JSONB,
    FOREIGN KEY ("threadId") REFERENCES threads("id") ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS elements (
    "id" UUID PRIMARY KEY,
    "threadId" UUID,
    "type" TEXT,
    "url" TEXT,
    "chainlitKey" TEXT,
    "name" TEXT NOT NULL,
    "display" TEXT,
    "objectKey" TEXT,
    "size" TEXT,
    "page" INT,
    "language" TEXT,
    "forId" UUID,
    "mime" TEXT,
    "props" JSONB,
    FOREIGN KEY ("threadId") REFERENCES threads("id") ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS feedbacks (
    "id" UUID PRIMARY KEY,
    "forId" UUID NOT NULL,
    "threadId" UUID NOT NULL,
    "value" INT NOT NULL,
    "comment" TEXT,
    FOREIGN KEY ("threadId") REFERENCES threads("id") ON DELETE CASCADE
);
