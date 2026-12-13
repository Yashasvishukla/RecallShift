BEGIN;

-- Existing provider choices remain unchanged. OpenRouter needs a separate opt-in.
ALTER TABLE learners DROP CONSTRAINT learners_brief_provider_check,
    ADD CONSTRAINT learners_brief_provider_check CHECK (brief_provider IN ('openrouter','groq','xai'));
ALTER TABLE source_candidates DROP CONSTRAINT source_candidates_origin_check,
    ADD CONSTRAINT source_candidates_origin_check CHECK (origin IN ('manual','grok','groq','openrouter'));

COMMIT;
