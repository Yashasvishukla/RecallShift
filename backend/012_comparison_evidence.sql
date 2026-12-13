BEGIN;

-- Only derived comparison facts are replaced. The worker recreates them from immutable chunks.
TRUNCATE TABLE design_facts;
UPDATE import_jobs j SET design_backfill=true WHERE EXISTS (
    SELECT 1 FROM source_chunks c WHERE (c.owner,c.source_id)=(j.owner,j.source_id)
);

COMMIT;
