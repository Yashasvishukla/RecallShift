BEGIN;

CREATE FUNCTION recall_engineering_technologies(passage text) RETURNS text[]
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT RETURN ARRAY(
        SELECT unnest(recall_graph_technologies(passage))
        UNION
        SELECT name FROM (VALUES
            ('WebSocket', 'web[ -]?sockets?'), ('Azure Service Bus', 'azure service bus'),
            ('Service Bus', 'service bus'), ('Java', 'java'), ('JavaScript', 'javascript'),
            ('Rust', 'rust'), ('Kotlin', 'kotlin'), ('Swift', 'swift'),
            ('HTTP/2', 'http/2'), ('TLS', 'tls'), ('CQRS', 'cqrs'),
            ('Event sourcing', 'event sourcing'), ('Circuit breaker', 'circuit breakers?'),
            ('Outbox', 'transactional outbox'), ('Dependency injection', 'dependency injection'),
            ('Observer pattern', 'observer pattern'), ('Strategy pattern', 'strategy pattern')
        ) AS alias(name, pattern)
        WHERE passage ~* ('\m(' || pattern || ')\M')
          AND (name <> 'Service Bus' OR regexp_replace(passage,'\mazure service bus\M','','gi') ~* '\mservice bus\M')
        ORDER BY 1
    );

ALTER TABLE items DROP COLUMN graph_technologies,
    ADD COLUMN graph_technologies text[] GENERATED ALWAYS AS
        (CASE WHEN source_id IS NOT NULL THEN recall_engineering_technologies(reference) END) STORED;
CREATE INDEX items_graph_technologies ON items USING gin(graph_technologies) WHERE source_id IS NOT NULL;
CREATE INDEX items_source_passages ON items(owner, source_id) WHERE chunk_ordinal IS NOT NULL;
UPDATE items SET graph_indexed=false WHERE source_id IS NOT NULL AND graph_indexed
    AND graph_technologies <> recall_graph_technologies(reference);

ALTER TABLE source_imports ADD COLUMN schedule_contexts boolean NOT NULL DEFAULT false;
ALTER TABLE import_jobs ADD COLUMN indexed_version text, ADD COLUMN reindex_only boolean NOT NULL DEFAULT false;
CREATE INDEX import_index_version ON import_jobs(indexed_version,available_at) WHERE status='ready';

-- Each edge cites a span in an immutable page. A popular technology costs one
-- row per mention, independent of how many other sources already mention it.
CREATE TABLE technology_contexts (
    owner uuid NOT NULL,
    source_id uuid NOT NULL,
    ordinal integer NOT NULL,
    technology text NOT NULL,
    quote_start integer NOT NULL,
    quote_end integer NOT NULL CHECK (quote_end > quote_start),
    PRIMARY KEY (owner,source_id,ordinal,quote_start,technology),
    FOREIGN KEY (owner,source_id,ordinal) REFERENCES source_chunks
);
CREATE INDEX technology_lookup ON technology_contexts(owner,technology,source_id,ordinal,quote_start);
ALTER TABLE technology_contexts ENABLE ROW LEVEL SECURITY;
ALTER TABLE technology_contexts FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON technology_contexts USING (owner = nullif(current_setting('app.owner', true), '')::uuid);
GRANT SELECT, INSERT ON technology_contexts TO recallshift_app;

CREATE FUNCTION recall_context_spans(body text, base_offset integer)
RETURNS TABLE(technology text,quote_start integer,quote_end integer)
LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
    sentence text;
    names text[] := '{}';
    found_names text[];
    cursor_pos integer := 1;
    start_pos integer;
    end_pos integer;
    gap integer;
BEGIN
    IF cardinality(recall_engineering_technologies(body)) = 0 THEN RETURN; END IF;
    FOR sentence IN SELECT regexp_split_to_table(body,
        $split$(?<=[.!?])\s+|[\r\n]+|[,;]?\s+(?:(?:whereas|while|and|but)\s+)(?=[A-Z][[:alnum:]._-]*\s+(?:uses?|adopts?|implements?|requires?)\M)|;\s*(?=[A-Z][[:alnum:]_.-]*\s+uses?\M)$split$) LOOP
        sentence := btrim(sentence);
        IF sentence = '' THEN CONTINUE; END IF;
        gap := strpos(substr(body,cursor_pos),sentence)-1;
        cursor_pos := cursor_pos + gap;
        found_names := recall_engineering_technologies(sentence);
        -- Keep explicit continuations within the paragraph and the named context.
        IF cardinality(found_names)=0 AND cardinality(names)>0
           AND substr(body,cursor_pos-gap,gap) !~ E'[\\r\\n]'
           AND substr(sentence,2) !~ '\m[A-Z][[:alnum:]_-]*'
           AND sentence ~* '^(because|therefore|this (lets|allows|prevents|ensures|reduces|requires|avoids)|it (must|requires|only)|only when|however,|otherwise,|if |unless |clients? must )' THEN
            end_pos := cursor_pos + length(sentence);
        ELSE
            RETURN QUERY SELECT unnest(names),base_offset+start_pos-1,base_offset+end_pos-1;
            names := found_names;
            start_pos := cursor_pos;
            end_pos := cursor_pos + length(sentence);
        END IF;
        cursor_pos := cursor_pos + length(sentence);
    END LOOP;
    RETURN QUERY SELECT unnest(names),base_offset+start_pos-1,base_offset+end_pos-1;
END
$$;

CREATE FUNCTION index_chunk_contexts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO technology_contexts
        SELECT NEW.owner,NEW.source_id,NEW.ordinal,technology,quote_start,quote_end
        FROM recall_context_spans(NEW.passage,NEW.start_offset);
    RETURN NEW;
END
$$;
CREATE TRIGGER index_chunk_contexts AFTER INSERT ON source_chunks
    FOR EACH ROW EXECUTE FUNCTION index_chunk_contexts();

INSERT INTO technology_contexts
    SELECT c.owner,c.source_id,c.ordinal,t.* FROM source_chunks c
    CROSS JOIN LATERAL recall_context_spans(c.passage,c.start_offset) t;

-- Legacy notes get the same parse and indexing pipeline, without generating cards.
INSERT INTO source_imports(owner,source_id,fingerprint,generate,consent_version)
    SELECT owner,id,'note:' || id,false,0 FROM sources WHERE kind='note';
INSERT INTO import_jobs(owner,source_id)
    SELECT owner,id FROM sources WHERE kind='note';

CREATE INDEX chunk_cosine_hnsw ON source_chunks USING hnsw (embedding vector_cosine_ops)
    WHERE embedding IS NOT NULL;

ALTER TABLE attempts ADD COLUMN predicted_recall double precision CHECK (predicted_recall BETWEEN 0 AND 1),
    ADD COLUMN point_results jsonb;
COMMIT;
