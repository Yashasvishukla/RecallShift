BEGIN;

-- Re-evaluate predicates and their evidence from immutable chunks. Old
-- witnesses must disappear even when a topic no longer passes extraction.
TRUNCATE TABLE design_facts, reading_contexts;
ALTER TABLE design_facts ADD COLUMN context_rank smallint NOT NULL DEFAULT 0
    CHECK (context_rank BETWEEN 0 AND 3);
UPDATE import_jobs j SET design_backfill=true,
    insight_due_at=CASE WHEN status='ready' OR reindex_only
        THEN coalesce(insight_due_at,'-infinity'::timestamptz) ELSE insight_due_at END
WHERE EXISTS (SELECT 1 FROM source_chunks c WHERE (c.owner,c.source_id)=(j.owner,j.source_id));

-- reading_insights retains notification IDs and read timestamps. Inbox queries
-- only expose a notification while it has two distinct current witnesses.
COMMIT;
