BEGIN;

ALTER TABLE learners ADD COLUMN review_time time NOT NULL DEFAULT '18:00';
ALTER TABLE source_reviews DROP CONSTRAINT source_reviews_review_count_check,
    ADD CHECK (review_count >= 0),
    ALTER COLUMN reviewed_at DROP NOT NULL,
    ADD COLUMN version integer NOT NULL DEFAULT 1,
    ADD COLUMN last_review_version integer;

CREATE FUNCTION next_reading_slot(learner uuid, earliest date, excluded uuid)
RETURNS timestamptz LANGUAGE plpgsql STABLE AS $$
DECLARE
    target timestamptz;
    review_zone text;
    review_clock time;
BEGIN
    SELECT timezone,review_time INTO review_zone,review_clock FROM learners WHERE id=learner;
    FOR day_offset IN 0..3660 LOOP
        SELECT proposed.start_at INTO target FROM generate_series(0,7) AS slot(n)
        CROSS JOIN LATERAL (
            SELECT ((earliest+day_offset)+review_clock+slot.n*interval '15 minutes')
                AT TIME ZONE review_zone AS start_at
        ) proposed
        WHERE proposed.start_at>=now() AND NOT EXISTS (
            SELECT 1 FROM source_reviews r WHERE r.owner=learner AND r.source_id<>excluded
              AND r.due_at>proposed.start_at-interval '15 minutes'
              AND r.due_at<proposed.start_at+interval '15 minutes'
        )
        ORDER BY slot.n LIMIT 1;
        IF FOUND THEN RETURN target; END IF;
    END LOOP;
    RETURN NULL;
END
$$;

-- Keep original completion history and overdue reviews. Move upcoming legacy
-- midnight reviews into the learner's preferred window before adding new slots.
DO $$
DECLARE source record;
BEGIN
    FOR source IN SELECT r.owner,r.source_id,(r.due_at AT TIME ZONE l.timezone)::date AS review_day
        FROM source_reviews r JOIN learners l ON l.id=r.owner
        WHERE r.due_at > now() ORDER BY r.owner,r.due_at,r.source_id
    LOOP
        UPDATE source_reviews SET due_at=coalesce(next_reading_slot(source.owner,source.review_day,source.source_id),due_at)
            WHERE owner=source.owner AND source_id=source.source_id;
    END LOOP;
    FOR source IN SELECT s.owner,s.id AS source_id,(now() AT TIME ZONE l.timezone)::date AS review_day
        FROM sources s JOIN learners l ON l.id=s.owner
        LEFT JOIN source_reviews r ON (r.owner,r.source_id)=(s.owner,s.id)
        WHERE r.source_id IS NULL AND (s.kind='note' OR EXISTS (
            SELECT 1 FROM source_chunks c WHERE (c.owner,c.source_id,c.ordinal)=(s.owner,s.id,0)
        ))
        ORDER BY s.owner,s.created_at,s.id
    LOOP
        INSERT INTO source_reviews(owner,source_id,review_count,due_at)
            SELECT source.owner,source.source_id,0,start_at
            FROM (SELECT next_reading_slot(source.owner,source.review_day,source.source_id) AS start_at) slot
            WHERE start_at IS NOT NULL;
    END LOOP;
END
$$;

COMMIT;
