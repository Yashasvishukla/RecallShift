BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE learners ADD COLUMN ai_processing boolean NOT NULL DEFAULT false,
    ADD COLUMN ai_consent_version integer NOT NULL DEFAULT 0;

ALTER TABLE sources ADD COLUMN kind text NOT NULL DEFAULT 'note'
    CHECK (kind IN ('note', 'text', 'url', 'pdf')),
    ADD COLUMN title_search tsvector GENERATED ALWAYS AS (to_tsvector('simple', title)) STORED,
    ADD COLUMN note_search tsvector GENERATED ALWAYS AS (to_tsvector('simple', passage)) STORED;
CREATE INDEX source_titles ON sources USING gin (title_search);
CREATE INDEX source_notes ON sources USING gin (note_search) WHERE kind='note';

CREATE TABLE source_imports (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    fingerprint text NOT NULL,
    location text,
    final_url text,
    blob bytea,
    generate boolean NOT NULL,
    consent_version integer NOT NULL,
    generation jsonb,
    PRIMARY KEY (owner, source_id),
    UNIQUE (owner, fingerprint, consent_version),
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

CREATE TABLE import_events (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    version integer NOT NULL,
    stage text NOT NULL,
    status text NOT NULL,
    message text,
    PRIMARY KEY (owner, source_id, version),
    FOREIGN KEY (owner, source_id) REFERENCES import_jobs
);

CREATE FUNCTION record_import_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO import_events(owner, source_id, version, stage, status, message)
    VALUES (NEW.owner, NEW.source_id, NEW.version, NEW.stage, NEW.status, NEW.message);
    RETURN NEW;
END
$$;

CREATE TRIGGER import_event AFTER INSERT OR UPDATE OF version ON import_jobs
    FOR EACH ROW EXECUTE FUNCTION record_import_event();

CREATE TABLE source_chunks (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    ordinal integer NOT NULL,
    page integer NOT NULL,
    start_offset integer NOT NULL,
    end_offset integer NOT NULL,
    passage text NOT NULL,
    lexical tsvector GENERATED ALWAYS AS (to_tsvector('simple', passage)) STORED,
    embedding vector(1024),
    embedding_version text,
    PRIMARY KEY (owner, source_id, ordinal),
    FOREIGN KEY (owner, source_id) REFERENCES source_imports
);

CREATE INDEX chunk_text ON source_chunks USING gin (lexical);

CREATE TABLE source_candidates (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    ordinal integer NOT NULL,
    source_version integer NOT NULL,
    origin text NOT NULL CHECK (origin IN ('manual','grok')),
    model text,
    pipeline text,
    proposed_prompt text NOT NULL,
    proposed_reference text NOT NULL,
    prompt text NOT NULL,
    reference text NOT NULL,
    quote_start integer NOT NULL,
    quote_end integer NOT NULL,
    decision text NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending','approved','rejected')),
    version integer NOT NULL DEFAULT 1,
    PRIMARY KEY (owner, source_id, id),
    FOREIGN KEY (owner, source_id, ordinal) REFERENCES source_chunks
);
CREATE TABLE generation_usage (
    owner uuid NOT NULL REFERENCES learners,
    day date NOT NULL,
    calls integer NOT NULL,
    PRIMARY KEY (owner, day)
);

ALTER TABLE items ADD COLUMN source_id uuid,
    ADD COLUMN chunk_ordinal integer,
    ADD COLUMN source_version integer NOT NULL DEFAULT 1;
ALTER TABLE items NO FORCE ROW LEVEL SECURITY;
UPDATE items SET source_id=id;
ALTER TABLE items FORCE ROW LEVEL SECURITY;
ALTER TABLE items ALTER COLUMN source_id SET NOT NULL,
    DROP CONSTRAINT items_owner_id_fkey,
    ADD FOREIGN KEY (owner,source_id) REFERENCES sources,
    ADD FOREIGN KEY (owner,source_id,chunk_ordinal) REFERENCES source_chunks;

DO $migration$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY['source_imports','import_requests','import_jobs','import_events','source_chunks','source_candidates','generation_usage'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('CREATE POLICY own ON %I USING (owner = nullif(current_setting(''app.owner'',true),'''')::uuid)', relation);
    END LOOP;
END
$migration$;
GRANT SELECT, INSERT, UPDATE ON source_imports, import_jobs, source_candidates TO recallshift_app;
GRANT SELECT, INSERT ON import_requests, import_events, source_chunks TO recallshift_app;
GRANT SELECT, INSERT, UPDATE ON generation_usage TO recallshift_worker;
GRANT UPDATE (embedding, embedding_version) ON source_chunks TO recallshift_worker;
-- Only the worker login can dispatch across owners. It switches to an owner before reading content.
CREATE POLICY dispatch ON import_jobs TO recallshift_worker
    USING (nullif(current_setting('app.owner',true),'') IS NULL);
CREATE POLICY dispatch_event ON import_events FOR INSERT TO recallshift_worker
    WITH CHECK (nullif(current_setting('app.owner',true),'') IS NULL);

COMMIT;
