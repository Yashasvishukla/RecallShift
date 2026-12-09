BEGIN;

ALTER TABLE learners ADD COLUMN brief_provider text CHECK (brief_provider IN ('groq','xai'));
UPDATE learners SET brief_provider='xai' WHERE ai_processing;

COMMIT;
