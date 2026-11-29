BEGIN;

CREATE INDEX import_active_by_owner ON import_jobs(owner)
    WHERE status IN ('queued','running');

COMMIT;
