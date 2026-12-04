BEGIN;

ALTER TABLE connections DROP CONSTRAINT connections_kind_check,
    ADD CHECK (kind IN ('depends_on', 'contrasts_with', 'uses', 'related_to', 'shared_technology')),
    ADD COLUMN matched_terms text[] NOT NULL DEFAULT '{}',
    ADD CHECK ((kind IN ('related_to', 'shared_technology')) = (cardinality(matched_terms) > 0));

DROP INDEX connections_pair;
CREATE UNIQUE INDEX connections_pair ON connections (
    owner, kind,
    (CASE WHEN kind IN ('contrasts_with', 'related_to', 'shared_technology')
          THEN least(left_id, right_id) ELSE left_id END),
    (CASE WHEN kind IN ('contrasts_with', 'related_to', 'shared_technology')
          THEN greatest(left_id, right_id) ELSE right_id END)
);

CREATE FUNCTION recall_graph_terms(quote text) RETURNS text[]
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT RETURN ARRAY(
        SELECT term FROM unnest(tsvector_to_array(to_tsvector('english', quote))) AS t(term)
        WHERE length(term) >= 3 AND term !~ '^[0-9]'
        AND term NOT IN ('app','applic','can','data','exampl','help','make','provid','set',
                         'support','system','tool','use','work')
    );

-- Require a named technology in each approved quote. Canonicalize common spellings.
CREATE FUNCTION recall_graph_technologies(quote text) RETURNS text[]
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT RETURN ARRAY(
        SELECT name FROM (VALUES
            ('Airflow', 'airflow'), ('Angular', 'angular'), ('Ansible', 'ansible'),
            ('AWS Lambda', 'aws lambda'), ('BigQuery', 'bigquery'), ('Cassandra', 'cassandra'),
            ('Celery', 'celery'), ('ClickHouse', 'clickhouse'),
            ('Cloudflare', 'cloudflare'), ('CockroachDB', 'cockroachdb'),
            ('Datadog', 'datadog'), ('dbt', 'dbt'), ('Django', 'django'),
            ('Docker', 'docker'), ('DynamoDB', 'dynamodb'),
            ('Elasticsearch', 'elasticsearch|elastic search'), ('etcd', 'etcd'),
            ('FastAPI', 'fastapi'), ('Flask', 'flask'), ('Flink', 'flink'),
            ('GitHub Actions', 'github actions'), ('Go', 'golang|go language'),
            ('Grafana', 'grafana'), ('GraphQL', 'graphql'), ('gRPC', 'grpc'),
            ('HAProxy', 'haproxy'), ('Helm', 'helm chart(s)?'), ('Istio', 'istio'),
            ('Kafka', 'kafka'), ('Kubernetes', 'kubernetes|k8s'), ('Memcached', 'memcached'),
            ('MongoDB', 'mongodb|mongo db'), ('MySQL', 'mysql'), ('NATS', 'nats'),
            ('Next.js', 'next[.]?js'), ('Nginx', 'nginx'), ('Node.js', 'node[.]?js'),
            ('OpenSearch', 'opensearch'), ('OpenTelemetry', 'opentelemetry|otel'),
            ('PostgreSQL', 'postgresql|postgres|psql'), ('Prometheus', 'prometheus'),
            ('Python', 'python'),
            ('RabbitMQ', 'rabbitmq|rabbit mq'), ('React', 'react[.]?js|react native'),
            ('Redis', 'redis'), ('S3', 'amazon s3|aws s3|s3'), ('Snowflake', 'snowflake'),
            ('Spark', 'apache spark|pyspark'), ('Spring Boot', 'spring boot'), ('SQLite', 'sqlite'),
            ('Svelte', 'svelte'), ('Terraform', 'terraform'), ('TypeScript', 'typescript'),
            ('Vite', 'vite'), ('Vue.js', 'vue[.]?js')
        ) AS aliases(name, pattern)
        WHERE quote ~* ('\m(' || pattern || ')\M')
           OR (name = 'React' AND quote ~ '\mReact\M')
        ORDER BY name
    );

ALTER TABLE items
    ADD COLUMN graph_terms text[] GENERATED ALWAYS AS
        (CASE WHEN source_id IS NOT NULL THEN recall_graph_terms(reference) END) STORED,
    ADD COLUMN graph_technologies text[] GENERATED ALWAYS AS
        (CASE WHEN source_id IS NOT NULL THEN recall_graph_technologies(reference) END) STORED,
    ADD COLUMN graph_indexed boolean NOT NULL DEFAULT false;

CREATE INDEX items_graph_terms ON items USING gin(graph_terms) WHERE source_id IS NOT NULL;
CREATE INDEX items_graph_technologies ON items USING gin(graph_technologies) WHERE source_id IS NOT NULL;
CREATE INDEX items_graph_pending ON items(owner, id) WHERE source_id IS NOT NULL AND NOT graph_indexed;
CREATE INDEX attempts_item_first_success ON attempts(owner, item_id, reviewed_at)
    WHERE rating IN ('Good','Easy');

COMMIT;
