BEGIN;

CREATE TABLE connections (
    owner uuid NOT NULL REFERENCES learners,
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    left_id uuid NOT NULL,
    right_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('depends_on', 'contrasts_with', 'uses')),
    rationale text NOT NULL,
    boundary text NOT NULL,
    comparison jsonb,
    decision text NOT NULL DEFAULT 'suggested'
        CHECK (decision IN ('suggested', 'approved', 'dismissed')),
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner, id),
    FOREIGN KEY (owner, left_id) REFERENCES items,
    FOREIGN KEY (owner, right_id) REFERENCES items,
    CHECK (left_id <> right_id),
    CHECK ((kind = 'contrasts_with') = (comparison IS NOT NULL))
);
CREATE UNIQUE INDEX connections_pair ON connections (
    owner, kind,
    (CASE WHEN kind = 'contrasts_with' THEN least(left_id, right_id) ELSE left_id END),
    (CASE WHEN kind = 'contrasts_with' THEN greatest(left_id, right_id) ELSE right_id END)
);
CREATE INDEX connections_left ON connections(owner, left_id);
CREATE INDEX connections_right ON connections(owner, right_id);
CREATE INDEX connections_inbox ON connections(owner, decision, created_at DESC, id);
ALTER TABLE connections ENABLE ROW LEVEL SECURITY;
ALTER TABLE connections FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON connections USING (owner = nullif(current_setting('app.owner', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE (decision, version) ON connections TO recallshift_app;

ALTER TABLE items ALTER COLUMN source_id DROP NOT NULL,
    ADD COLUMN connection_id uuid,
    ADD UNIQUE (owner, connection_id),
    ADD FOREIGN KEY (owner, connection_id) REFERENCES connections,
    ADD CHECK ((source_id IS NOT NULL AND connection_id IS NULL)
        OR (source_id IS NULL AND chunk_ordinal IS NULL AND connection_id IS NOT NULL));

ALTER TABLE attempts ADD COLUMN practice_mode text NOT NULL DEFAULT 'recall'
    CHECK (practice_mode IN ('recall', 'connect', 'apply')),
    ADD COLUMN scenario_index integer CHECK (scenario_index IN (0, 1)),
    ADD CHECK ((practice_mode = 'apply') = (scenario_index IS NOT NULL));
CREATE INDEX attempts_item_latest ON attempts(owner, item_id, reviewed_at DESC);

ALTER TABLE sessions ADD COLUMN plan_policy text NOT NULL DEFAULT 'fsrs-v1',
    ADD COLUMN plan_budget integer CHECK (plan_budget BETWEEN 1 AND 60),
    ADD COLUMN displaced_due integer NOT NULL DEFAULT 0 CHECK (displaced_due >= 0);

COMMIT;
