BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE sources ADD COLUMN kind text NOT NULL DEFAULT 'note'
    CHECK (kind IN ('note', 'text', 'url', 'pdf'));

CREATE TABLE source_imports (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    fingerprint text NOT NULL,
    location text,
    final_url text,
    blob bytea,
    generate boolean NOT NULL,
    PRIMARY KEY (owner, source_id),
    UNIQUE (owner, fingerprint),
    FOREIGN KEY (owner, source_id) REFERENCES sources
);

CREATE TABLE import_requests (
    owner uuid NOT NULL,
    key uuid NOT NULL,
    source_id uuid NOT NULL,
    PRIMARY KEY (owner, key),
    FOREIGN KEY (owner, source_id) REFERENCES source_imports
);

CREATE TABLE import_jobs (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    stage text NOT NULL DEFAULT 'parse' CHECK (stage IN ('parse', 'embed', 'extract', 'done')),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'ready', 'failed', 'cancelled')),
    version integer NOT NULL DEFAULT 1,
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    token uuid,
    message text,
    PRIMARY KEY (owner, source_id),
    FOREIGN KEY (owner, source_id) REFERENCES source_imports
);
CREATE INDEX import_dispatch ON import_jobs(available_at, source_id)
    WHERE status IN ('queued', 'running');

CREATE TABLE source_chunks (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    ordinal integer NOT NULL,
    page integer NOT NULL,
    start_offset integer NOT NULL,
    end_offset integer NOT NULL,
    passage text NOT NULL,
    PRIMARY KEY (owner, source_id, ordinal),
    FOREIGN KEY (owner, source_id) REFERENCES source_imports
);

DO $migration$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY['source_imports','import_requests','import_jobs','source_chunks'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('CREATE POLICY own ON %I USING (owner = nullif(current_setting(''app.owner'',true),'''')::uuid)', relation);
    END LOOP;
END
$migration$;
GRANT SELECT, INSERT, UPDATE ON source_imports, import_jobs TO recallshift_app;
GRANT SELECT, INSERT ON import_requests, source_chunks TO recallshift_app;
-- Only the worker login can dispatch across owners. It switches to an owner before reading content.
CREATE POLICY dispatch ON import_jobs TO recallshift_worker
    USING (nullif(current_setting('app.owner',true),'') IS NULL);

COMMIT;
