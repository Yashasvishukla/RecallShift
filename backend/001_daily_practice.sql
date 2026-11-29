BEGIN;

CREATE TABLE learners (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    recovery_hash text NOT NULL,
    budget integer NOT NULL DEFAULT 10 CHECK (budget BETWEEN 1 AND 60),
    timezone text NOT NULL DEFAULT 'UTC'
);
CREATE TABLE logins (
    digest text PRIMARY KEY,
    owner uuid NOT NULL REFERENCES learners,
    expires timestamptz NOT NULL DEFAULT now() + interval '7 days'
);
CREATE TABLE sources (
    owner uuid NOT NULL REFERENCES learners,
    id uuid NOT NULL,
    title text NOT NULL,
    passage text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    decision text NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending','approved','rejected')),
    version integer NOT NULL DEFAULT 1,
    PRIMARY KEY (owner,id)
);
-- Phase one has one manually authored question per immutable note.
CREATE TABLE items (
    owner uuid NOT NULL,
    id uuid NOT NULL,
    prompt text NOT NULL,
    reference text NOT NULL,
    state jsonb NOT NULL,
    revision integer NOT NULL DEFAULT 0,
    due_at timestamptz NOT NULL,
    PRIMARY KEY (owner,id),
    FOREIGN KEY (owner,id) REFERENCES sources
);
CREATE INDEX items_due ON items(owner,due_at,id);
CREATE TABLE sessions (
    owner uuid NOT NULL REFERENCES learners,
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    queue jsonb NOT NULL,
    cursor integer NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','complete')),
    version integer NOT NULL DEFAULT 0,
    answer text NOT NULL DEFAULT '',
    missed boolean NOT NULL DEFAULT false,
    revealed_at timestamptz,
    saved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner,id)
);
CREATE UNIQUE INDEX one_open_session ON sessions(owner) WHERE status <> 'complete';
CREATE TABLE session_starts (
    owner uuid NOT NULL,
    key uuid NOT NULL,
    session_id uuid NOT NULL,
    PRIMARY KEY (owner,key),
    FOREIGN KEY (owner,session_id) REFERENCES sessions
);
CREATE TABLE attempts (
    owner uuid NOT NULL,
    key uuid NOT NULL,
    payload_hash text NOT NULL,
    session_id uuid NOT NULL,
    position integer NOT NULL,
    item_id uuid NOT NULL,
    prompt_version integer NOT NULL,
    rubric_version integer NOT NULL,
    source_version integer NOT NULL,
    prompt text NOT NULL,
    reference text NOT NULL,
    answer text NOT NULL,
    missed boolean NOT NULL,
    revealed_at timestamptz NOT NULL,
    reviewed_at timestamptz NOT NULL,
    rating text NOT NULL,
    origin text NOT NULL DEFAULT 'self',
    algorithm text NOT NULL,
    parameters jsonb NOT NULL,
    prior_state jsonb NOT NULL,
    next_state jsonb NOT NULL,
    due_at timestamptz NOT NULL,
    PRIMARY KEY (owner,key),
    UNIQUE (owner,session_id,position),
    FOREIGN KEY (owner,item_id) REFERENCES items,
    FOREIGN KEY (owner,session_id) REFERENCES sessions
);
CREATE INDEX attempts_history ON attempts(owner,reviewed_at DESC);
DO $migration$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY['sources','items','sessions','session_starts','attempts'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('CREATE POLICY own ON %I USING (owner = nullif(current_setting(''app.owner'',true),'''')::uuid)', relation);
    END LOOP;
END
$migration$;
GRANT USAGE ON SCHEMA public TO recallshift_app;
GRANT SELECT, INSERT, UPDATE ON learners, sources, items, sessions TO recallshift_app;
GRANT SELECT, INSERT, DELETE ON logins TO recallshift_app;
GRANT SELECT, INSERT ON attempts, session_starts TO recallshift_app;
COMMIT;
