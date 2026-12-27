BEGIN;

-- Two readings can support the same choice with identical wording. A duplicate
-- counts towards coverage but does not by itself warrant another notification.
ALTER TABLE reading_contexts DROP CONSTRAINT reading_contexts_owner_topic_key_signature_key;
-- An exclusively conflicting reading belongs in the denominator, but cannot
-- supply a representative excerpt or trigger an alert.
ALTER TABLE reading_contexts ALTER COLUMN signature DROP NOT NULL;
CREATE INDEX reading_context_signatures ON reading_contexts(owner,topic_key,signature);
GRANT UPDATE (signature,ordinal,start_pos,end_pos,topic) ON reading_contexts TO recallshift_worker;

-- Refresh only derived choices. Preserve chunks, vectors, previously scheduled
-- deliveries, notification IDs and acknowledgements. Revisit old contexts silently.
TRUNCATE TABLE design_facts;
UPDATE import_jobs j SET design_backfill=true,
    insight_due_at=CASE WHEN status='ready' OR reindex_only
        THEN coalesce(insight_due_at,'-infinity'::timestamptz) ELSE insight_due_at END
WHERE EXISTS (SELECT 1 FROM source_chunks c WHERE (c.owner,c.source_id)=(j.owner,j.source_id));

COMMIT;
