"""Fictional design examples and a no-database harness for the two-design view."""
from collections import defaultdict
from itertools import combinations
import json
from backend.design_comparisons import extract_facts,spelling
from backend.comparison_summary import choice_label
from backend.design_pair import build_profiles

examples = {
  "Chat messaging": [
    "The chat service delivers private messages to connected devices and retains undelivered messages.",
    "The workload consists of small, frequent writes and many open device connections.",
    "This design works well for small groups that need fast delivery and offline catch-up.",
    "Redis tracks online presence because each gateway needs a current device route. This approach requires expiring stale routes.",
    "Kafka buffers messages so that a slow gateway can catch up after reconnecting. The trade-off is extra delivery latency under load.",
    "Kafka partitions events by conversation_id. This keeps events for one conversation on the same partition.",
    "Chat uses Elasticsearch for full-text search so that members can find an older message. This approach requires server-readable content.",
    "The chat service uses PostgreSQL to store user sessions because a reconnect needs durable device state.",
    "A conversation sequence number restores ordering after replay.",
    "After a gateway failure, the client fetches messages after its last acknowledged sequence."
  ],
  "News feed": [
    "The home feed serves a ranked timeline of posts from followed authors.",
    "Read-heavy traffic and bursts from popular authors dominate the workload.",
    "This design fits when a fresh first page matters more than instant visibility of every post.",
    "The feed uses Redis to cache timeline entries because opening a page otherwise requires many lookups. This approach costs memory for each active reader.",
    "The feed uses Kafka for fan-out so that workers can update follower timelines independently. This approach requires a way to split large follower lists.",
    "Kafka partitions events by author_id. This keeps posts from an author together.",
    "Elasticsearch indexes public posts so that readers can discover new topics. This approach requires filtering deleted posts at read time.",
    "The feed uses PostgreSQL for deduplication because a post can arrive twice.",
    "A timeline can be stale, but each post must still pass a visibility check.",
    "After a worker failure, the timeline rebuilds from the post store."
  ],
  "Order processing": [
    "Checkout lets a buyer reserve inventory and confirm an order.",
    "During peak traffic, checkout uses Apache Kafka to buffer order events because inventory workers drain them slowly. This approach requires enough workers to clear the backlog.",
    "Kafka partitions events by order_id. This keeps events for one order on the same partition.",
    "Checkout uses Redis for rate limiting because flash sales can overwhelm the inventory service.",
    "Checkout uses PostgreSQL for locking because concurrent buyers compete for the last unit.",
    "This design is suitable for scarce items with a strict stock limit.",
    "An atomic stock reservation prevents overselling.",
    "A payment timeout requires checking the provider before retrying the charge."
  ],
  "Video streaming":[
    "The video service delivers recorded lessons in multiple bitrates.",
    "The workload is dominated by large sequential reads and bursts at release time.",
    "This design works well for recorded media with many viewers per title.",
    "The player service uses Redis to cache playback positions because returning viewers often resume a lesson.",
    "The player uses Kafka to publish viewing events so that analytics workers can process them independently.",
    "Kafka partitions events by viewer_id.",
    "The video service uses Elasticsearch for full-text search so that viewers can find lessons by title.",
    "Playback position can be stale between checkpoints.",
    "After an edge failure, the player retries a lower bitrate from another location."
  ]
}

def fixture():
    chunks, facts, sources = [], defaultdict(dict),[]
    for i,(title,lines) in enumerate(examples.items()):
        sid=str(i)
        sources.append(dict(id=sid,kind="text",title=title))
        for n,line in enumerate(lines):
            chunks.append(dict(source_id=sid, ordinal=n, passage=line, page=1))
            mentions=[(0,len(line),k) for k in ("Redis","Kafka","Elasticsearch","PostgreSQL") if spelling(k).search(line)]
            for topic,facet,value,_,start,end in extract_facts(line,0,mentions):
                witness=dict(source_id=sid,ordinal=n,page=1,start_pos=start,end_pos=end,quote=line[start:end])
                facts[topic,facet].setdefault(sid,{}).setdefault(value,witness)
    results={}
    for x,y in combinations(sources,2):
        ids=[x["id"],y["id"]]
        points=[]
        for (topic,facet),items in facts.items():
            choices=defaultdict(list)
            conflicts=[]
            for sid in ids:
                if len(items.get(sid,{}))>1:
                    conflicts.append(sid)
                elif sid in items:
                    for value, witness in items[sid].items():
                        choices[value].append(dict(witness))
            points.append(dict(topic=topic,facet=facet,conflicts=conflicts,choices=[
                dict(value=choice_label(facet,value),evidence=evidence) for value,evidence in choices.items()]))
        results["-".join(ids)]=build_profiles([dict(x),dict(y)],[c for c in chunks if c["source_id"] in ids],points)
    return dict(options=sources,results=results,chunks=chunks)

if __name__=="__main__":
    print(json.dumps(fixture()))
