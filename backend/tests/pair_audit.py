"""Run python -m backend.tests.pair_audit. Synthetic signed roles, not a production estimate."""
from time import perf_counter
from statistics import median
from backend.design_comparisons import extract_facts

# One role per example. None means abstain about this design's current use.
cases = [
  ("Kafka", "buffer", "During peak traffic, checkout uses Apache Kafka to buffer order events because inventory workers drain them slowly."),
  ("Kafka", "fan-out", "For live updates, the feed uses Kafka for fan-out so that subscribers can consume events independently."),
  ("Kafka", "publish", "The notification processor uses Kafka to publish alerts."),
  ("Kafka", "replay", "Kafka replays events after an outage."),
  ("Kafka", "event log", "The payments service uses Kafka as a durable event log."),
  ("Kafka", "event streaming", "Billing relies on Kafka for event streaming."),
  ("Redis", "presence tracking", "In group chats, Redis tracks online presence."),
  ("Redis", "cache", "Our search service uses Redis to cache product results."),
  ("Redis", "session storage", "Redis stores sessions."),
  ("Redis", "rate limiting", "Our API uses Redis for rate limiting."),
  ("Redis", "locking", "Checkout uses Redis as a distributed lock."),
  ("Redis", "deduplication", "Redis deduplicates order events."),
  ("Redis", "ranking", "The app uses Redis for ranking."),
  ("Redis", "queue", "Dispatch uses Redis as a job queue."),
  ("Redis", "publish/subscribe", "Chat uses Redis for pub/sub."),
  ("Redis", "cache", "We cache profile data in Redis."),
  ("Redis", "session storage", "The login service keeps session state in Redis."),
  ("Redis", "cache", "We use Redis to cache responses and Kafka to buffer events."),
  ("Elasticsearch","full-text search","Product discovery uses Elasticsearch for full-text search."),
  ("Elasticsearch","indexing","Elasticsearch indexes catalogue descriptions."),
  ("PostgreSQL","session storage","The gateway uses Postgres to store user sessions."),
  ("PostgreSQL","session storage","PostgreSQL stores session state for the API."),
  ("WebSocket","message delivery","The gateway uses WebSocket to deliver live messages."),
  ("RabbitMQ","queue","Orders uses RabbitMQ as a message queue."),
  ("Redis",None,"We might use Redis for ranking."),
  ("Redis",None,"We use Redis to store the cache settings."),
  ("Redis",None,"We stopped using Redis for rate limiting."),
  ("Redis",None,"Our team rejected Redis for caching."),
  ("Redis",None,"Redis caches responses. This is no longer true."),
  ("Redis",None,"We use Redis for caching in staging."),
  ("Redis",None,"Another system uses Redis as a queue."),
  ("Kafka",None,"The old service uses Kafka for buffering."),
  ("Kafka",None,"Our competitor uses Kafka for event streaming."),
  ("Kafka",None,"We are evaluating Kafka as an event log."),
  ("Kafka",None,"Can Kafka buffer events?"),
  ("Kafka",None,"We use Kafka to publish events only in tests."),
  ("Kafka",None,"The tutorial uses Kafka to buffer events."),
  ("Kafka",None,"A different product uses Kafka for replay."),
  ("Elasticsearch",None,"Elasticsearch is mentioned in the appendix."),
  ("Redis",None,"Redis is not used as a cache."),
  ("Redis",None,"The prototype uses Redis for caching."),
  ("Redis",None,"Redis caches entries only when maintenance begins."),
  ("Redis",None,"If load grows, Redis caches reports."),
  ("Redis",None,"We use Redis to store replay tokens."),
  ("Redis",None,"Redis caches responses or buffers events."),
  ("Redis",None,"A former release uses Redis for caching."),
  ("Redis",None,"We use Redis as a cache for demonstration."),
  ("Redis",None,"Redis cache entries contain timestamps."),
]

def measure(filtered, examples=cases):
    from backend.design_pair import OUT_OF_SCOPE
    pairs=[]
    for tech,expected,text in examples:
        facts=extract_facts(text,0,[(0,len(text),tech)])
        roles={value for topic,facet,value,detail,lo,hi in facts
               if topic==tech and facet=="Role" and (not filtered or not OUT_OF_SCOPE.search(text[lo:hi]))}
        assert len(roles)<=1
        pairs.append((expected,next(iter(roles),None)))
    return pairs

if __name__=="__main__":
    for filtered in [False, True]:
        results=measure(filtered, cases)
        tp=sum(bool(a) and a==b for a,b in results)
        fp=sum(bool(b) and a!=b for a,b in results)
        fn=sum(bool(a) and a!=b for a,b in results)
        print("Pair filter",filtered,"TP",tp,"FP",fp,"FN",fn,"exact",sum(a==b for a,b in results),"/",len(cases))
        for i,(a,b) in enumerate(results):
            if a!=b: print(i+1,a,b,cases[i][-1])
    times=[]
    for _ in range(100):
        t=perf_counter()
        measure(True)
        times.append(1000*(perf_counter()-t))
    print("48 snippets, milliseconds per batch",median(times),sorted(times)[94])

# An additional set scored only after the projection and filters were fixed.
# The later scope fix makes the current repeat a regression check, not a blind score.
challenge = [
 ("Kafka","fan-out","For breaking news, the publisher uses Kafka to fan out updates."),
 ("Kafka","buffer","During peak sales, our fulfilment service uses Kafka as a message buffer."),
 ("Kafka","replay","We use Kafka for replay because consumers need to rebuild their state."),
 ("Kafka","publish","The billing API publishes receipts to Kafka."),
 ("Kafka","event streaming","Analytics uses Apache Kafka for event streaming."),
 ("Redis","rate limiting","The edge service uses Redis as a distributed rate limiter."),
 ("Redis","presence tracking","Redis tracks user presence for signed-in devices."),
 ("Redis","cache","Video metadata is cached in Redis."),
 ("Redis","queue","Email delivery uses Redis as a work queue."),
 ("Redis","locking","The ticket service uses Redis to acquire a distributed lock."),
 ("Redis","session storage","The web gateway uses Redis for session storage."),
 ("Redis","cache","The web server uses Redis as a shared cache because inventory lookups are slow."),
 ("Elasticsearch","indexing","Elasticsearch indexes all published lessons."),
 ("Elasticsearch","full-text search","The help desk uses Elasticsearch for full-text search."),
 ("WebSocket","message delivery","Chat uses WebSockets to send messages."),
 ("PostgreSQL","deduplication","The processor uses PostgreSQL for deduplication."),
 ("Kafka",None,"The authors propose Kafka as an event log."),
 ("Kafka",None,"The simulator uses Kafka to buffer orders for a benchmark."),
 ("Kafka",None,"We decided against Kafka for fan-out."),
 ("Kafka",None,"Workers use Kafka to store the replay configuration."),
 ("Redis",None,"Redis tracks historical presence preferences."),
 ("Redis",None,"Redis caches profile names in a test harness."),
 ("Redis",None,"Redis is a candidate for distributed locking."),
 ("Redis",None,"Our chat service could use Redis as a queue."),
 ("Elasticsearch",None,"The system stores the Elasticsearch index configuration."),
 ("WebSocket",None,"We use WebSocket to send messages in development."),
 ("PostgreSQL",None,"We are moving away from PostgreSQL for session storage."),
 ("Redis",None,"Redis is used for ranking. However, we stopped doing this."),
 ("Kafka",None,"We do not rely on Kafka for event streaming."),
 ("Redis",None,"A reference implementation uses Redis as a cache."),
 ("Redis",None,"Redis is not our distributed lock."),
 ("Kafka",None,"The design would use Kafka to publish events.")
]
if __name__=="__main__":
    cases=challenge
    for filtered in (False,True):
        results=measure(filtered, cases)
        tp=sum(bool(a) and a==b for a,b in results)
        fp=sum(bool(b) and a!=b for a,b in results)
        fn=sum(bool(a) and a!=b for a,b in results)
        print("Stress",filtered,"TP",tp,"FP",fp,"FN",fn,"exact",sum(a==b for a,b in results),"/",len(cases))
        for i,(a,b) in enumerate(results):
            if a!=b: print(i+1,a,b,cases[i][-1])
        # Count contrasts only when the same supplied tool has two distinct roles.
        from itertools import combinations
        tp=fp=fn=0
        for i,j in combinations(range(len(cases)),2):
            if cases[i][0]!=cases[j][0]:continue
            a,x=results[i]
            b,y=results[j]
            present=bool(x and y and x!=y)
            expected=bool(a and b and a!=b)
            tp+=int(present and expected and (x,y)==(a,b))
            fp+=int(present and (x,y)!=(a,b))
            fn+=int(expected and (x,y)!=(a,b))
        print("Stress pair simulation",tp,fp,fn)
