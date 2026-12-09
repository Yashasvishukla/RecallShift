BEGIN;

ALTER TABLE source_imports ADD COLUMN derive_title boolean NOT NULL DEFAULT false;

CREATE TABLE source_digests (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    highlights jsonb NOT NULL,
    grok jsonb,
    grok_consent_version integer,
    PRIMARY KEY (owner, source_id),
    FOREIGN KEY (owner, source_id) REFERENCES sources
);

CREATE TABLE source_reviews (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    review_count integer NOT NULL CHECK (review_count > 0),
    reviewed_at timestamptz NOT NULL,
    due_at timestamptz NOT NULL,
    PRIMARY KEY (owner, source_id),
    FOREIGN KEY (owner, source_id) REFERENCES sources
);
CREATE INDEX source_reviews_due ON source_reviews(owner, due_at);

ALTER TABLE source_digests ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_digests FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON source_digests USING (owner = nullif(current_setting('app.owner', true), '')::uuid);
ALTER TABLE source_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_reviews FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON source_reviews USING (owner = nullif(current_setting('app.owner', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE ON source_digests, source_reviews TO recallshift_app;

COMMIT;
