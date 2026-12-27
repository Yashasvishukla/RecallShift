BEGIN;

-- Only the first successful import schedules work. Embedding refreshes don't
-- represent new reading. The deadline survives restarts and missed hours.
ALTER TABLE import_jobs ADD COLUMN insight_due_at timestamptz;
CREATE INDEX pending_insights ON import_jobs(insight_due_at,owner) WHERE insight_due_at IS NOT NULL;
CREATE FUNCTION schedule_insights() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status='ready' AND NOT NEW.reindex_only AND
       (TG_OP='INSERT' OR OLD.status<>'ready') THEN
        NEW.insight_due_at := date_trunc('hour',clock_timestamp(),'UTC') + interval '1 hour';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER schedule_insights BEFORE INSERT OR UPDATE OF status ON import_jobs
    FOR EACH ROW EXECUTE FUNCTION schedule_insights();

-- Existing readings participate in future comparisons without generating
-- a backlog of notifications on upgrade.
UPDATE import_jobs SET insight_due_at='-infinity' WHERE status='ready' OR reindex_only;

-- One witness per reading and topic. Offsets refer to the saved chunk,
-- never a live URL, a digest, or generated prose.
CREATE TABLE reading_contexts (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    topic_key text NOT NULL,
    topic text NOT NULL,
    ordinal integer NOT NULL,
    start_pos integer NOT NULL CHECK (start_pos >= 0),
    end_pos integer NOT NULL CHECK (end_pos > start_pos),
    signature bytea NOT NULL,
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner,topic_key,source_id),
    UNIQUE (owner,topic_key,signature),
    FOREIGN KEY (owner,source_id,ordinal) REFERENCES source_chunks
);

-- Rotate the notification ID when new evidence arrives. An old open tab
-- cannot acknowledge a comparison the learner has yet to see.
CREATE TABLE reading_insights (
    owner uuid NOT NULL REFERENCES learners,
    topic_key text NOT NULL,
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    read_at timestamptz,
    PRIMARY KEY (owner,topic_key),
    UNIQUE (owner,id)
);
CREATE INDEX recent_insights ON reading_insights(owner,updated_at DESC,id);
CREATE INDEX unread_insights ON reading_insights(owner) WHERE read_at IS NULL;

ALTER TABLE reading_contexts ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_contexts FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON reading_contexts USING (owner=nullif(current_setting('app.owner',true),'')::uuid);
ALTER TABLE reading_insights ENABLE ROW LEVEL SECURITY;
ALTER TABLE reading_insights FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON reading_insights USING (owner=nullif(current_setting('app.owner',true),'')::uuid);
GRANT SELECT ON reading_contexts, reading_insights TO recallshift_app;
GRANT UPDATE (read_at) ON reading_insights TO recallshift_app;
GRANT INSERT ON reading_contexts TO recallshift_worker;
GRANT INSERT, UPDATE ON reading_insights TO recallshift_worker;

COMMIT;
