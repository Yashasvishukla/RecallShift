BEGIN;

CREATE TABLE design_facts (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    ordinal integer NOT NULL,
    topic text NOT NULL,
    facet text NOT NULL,
    choice text NOT NULL,
    detail text NOT NULL,
    quote_start integer NOT NULL CHECK (quote_start >= 0),
    quote_end integer NOT NULL CHECK (quote_end > quote_start),
    PRIMARY KEY (owner,source_id,ordinal,quote_start,topic,facet,choice),
    FOREIGN KEY (owner,source_id,ordinal) REFERENCES source_chunks
);
CREATE INDEX design_fact_lookup ON design_facts(owner,topic,facet,source_id);
ALTER TABLE design_facts ENABLE ROW LEVEL SECURITY;
ALTER TABLE design_facts FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON design_facts USING (owner = nullif(current_setting('app.owner',true),'')::uuid);
GRANT SELECT, INSERT ON design_facts TO recallshift_app;

-- The worker revisits immutable passages without fetching the original URL or regenerating embeddings.
ALTER TABLE import_jobs ADD COLUMN design_backfill boolean NOT NULL DEFAULT false;
UPDATE import_jobs j SET design_backfill=true WHERE EXISTS (
    SELECT 1 FROM source_chunks c WHERE (c.owner,c.source_id)=(j.owner,j.source_id)
);
CREATE INDEX pending_design_facts ON import_jobs(owner,source_id) WHERE design_backfill;

COMMIT;
