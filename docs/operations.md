# Operations

## Imports and health checks

`MAX_ACTIVE_IMPORTS` sets the number of queued and running imports per learner. It accepts a positive integer and defaults to 10. The API returns `429` when a new import or a retry would exceed the limit. A capture replay can still retrieve its original job. Cancelling an import frees a slot immediately.

The API exposes `/health/live` for process liveness and `/health/ready` for a short database readiness check under the runtime role. Compose waits for readiness before starting the frontend. Set `COOKIE_SECURE=true` when serving the workspace over HTTPS. The worker finishes its current stage on shutdown. If a worker stops before committing, another worker can recover the job when the lease expires.

Collect the `api_response` events from API logs to compute response time percentiles and error rates by route template, method and status. Streaming response time measures header availability. The worker emits `import_stage` after each committed stage transition and `import_queue` every 30 seconds while available. The queue events include queued and running counts and the age of the oldest job currently eligible for dispatch. These events omit record identifiers, search terms, source content, and learner answers.

### Rehearse a database restore

Use PostgreSQL 16 client tools and an isolated restore database. Set `BACKUP_DATABASE_URL` to an administrator connection for the source database and `RESTORE_DATABASE_URL` to an administrator connection for a newly created empty database. Provision the `recallshift_app` and `recallshift_worker` logins and their membership on the destination cluster, and install the same pgvector version before restoring. Set `BACKUP_FILE` to a new file in a protected directory outside the repository because the dump contains private learner material.

```sh
umask 077
pg_dump --format=custom --file="$BACKUP_FILE" "$BACKUP_DATABASE_URL"
pg_restore --exit-on-error --single-transaction --no-owner \
  --dbname="$RESTORE_DATABASE_URL" "$BACKUP_FILE"
```

Keep the restored stack isolated while validating. Compare source and review row counts, open a saved session under each of two test accounts, and verify that neither owner can retrieve the other’s sources, search results, or review history. On a staging cutover, drain workers and fence the old writer before switching the write endpoint. Preserve writes accepted after cutover when planning a rollback. A logical dump rehearsal exercises recovery from that snapshot. The pilot’s point-in-time recovery objective requires separate off-host encrypted backups and WAL archiving.

The staging capacity targets are 25 and 250 burst requests per second, with 50 and 500 imports per hour respectively. Run both profiles against representative corpora and report queue latency, rating latency, search latency, capture latency, oldest dispatchable job age, and foreground error rate before publishing a capacity limit.

## Graph prioritization experiment

Set `GRAPH_PRIORITY_EXPERIMENT=true` on the API or in the Compose environment to enable stable 50/50 allocation between `fsrs-v1` and `graph-v1`. Both use the same time budget and due dates. The variant can reserve up to one fifth of the queue for due connections last rated Again after both concepts have a Good or Easy review. It preserves recall questions already selected by FSRS and overdue by at least one day. Sessions record the policy, budget, selection reasons, and displaced due count. The flag defaults to off. The planned pilot uses held-out scenarios scored by blinded graders at 7 and 30 days under equal practice time.
