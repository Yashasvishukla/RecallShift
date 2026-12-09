BEGIN;

CREATE INDEX source_chunks_english ON source_chunks USING gin (to_tsvector('english', passage));

COMMIT;
