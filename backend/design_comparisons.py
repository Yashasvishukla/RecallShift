"""Index explicit implementation choices with citations into immutable source chunks."""
import re
from collections import defaultdict
from functools import lru_cache

from .evidence import LIST_MARKER, QUALIFIER, SCOPE_HEADING, complete_spans
from .usage import WHY, context_rank

# Keep page coordinates in Python characters, as in source_chunks and PostgreSQL substr.
STATEMENT = re.compile(r"[^\r\n;]+?(?:[.!?](?=\s|$)|(?=[\r\n;]|$))")
NAME = r"[A-Z][\w.+/#-]*(?:[ -][A-Z][\w.+/#-]*){0,3}"
CHANGE_OF_ACTOR = re.compile(rf",?\s+(?:whereas|while|and|but)\s+(?={NAME}\s+"
                             r"(?:uses?|adopts?|stores?|keeps?|reads?|writes?|expires?|buffers?|tracks?)\b)")
NAMED_USE = re.compile(rf"\b(?i:uses?|using|adopts?|via|through|over|stored in|written to|read from)\s+(?:(?:a|an|the) )?({NAME})\b")
NAMED_SUBJECT = re.compile(rf"^(?:The |the )?({NAME})\s+(?i:stores?|caches?|holds?|tracks?|publishes?|routes?|indexes?|reads?|retrieves?|fetches|writes?|buffers?|streams?|replicates?|partitions?|expires?|ranks?|deduplicates?|queues?|replays?|acts as|serves as|is used)\b")
GENERIC = set("a an the it this that we our client clients server servers service system database cache "
              "worker api application store queue users user data design backend keys key entries records "
              "services workers consumers subscribers messages events requests nodes replicas".split())
UNASSERTED = re.compile(r"\b(?:can|could|might|may|would|should|will|shall|must|consider\w*|alternativ\w*|instead of|rather than|"
                        r"for example|e\.g\.|supports?|not|never|doesn.t|don.t|avoid\w*|either|or|if|"
                        r"whereas|while|but|mentioned?|recommend\w*|propos\w*|formerly|previously|"
                        r"(?<!is )(?<!are )used to|no longer|plan(?:s|ned)? to|instead|reject\w*|discard\w*|hypothetical|"
                        r"except|unless|until|sometimes|occasionally|typically|usually|only when|only for|only in|"
                        r"obsolete|deprecated|legacy|without using|test only|in tests?|in development|"
                        r"staging|sandbox|prototype|experiment\w*|disabled|abandon\w*|incorrect|false|"
                        r"imagine|suppose|suggest\w*|potential\w*|wouldn.t|didn.t|mightn.t|future|planned|"
                        r"without (?:ever )?(?:using|adopting)|stopped using|planning|intend\w*|evaluat\w*|"
                        r"no (?:production|real)|test environments?|previous|rumou?red|mistakenly|replac\w*|"
                        r"for (?:local )?(?:tests?|testing|development|demos?)|(?:testing|development|demo) only|"
                        r"old (?:system|service|version|implementation)|retracted|withdrawn|ruled out|"
                        r"was replaced|replaced by|cannot|can.t|won.t|isn.t|aren.t|hasn.t|hadn.t)\b", re.I)
OTHER_SUBJECT = re.compile(r"\b(?:and|although|because|when|where|then)\s+(?:the\s+)?(?!it\b)"
                           r"[\w.-]+(?:\s+[\w.-]+){0,2}\s+(?:uses?|stores?|reads?|expires?|has|sets?|caches?)\b", re.I)
ACTION = re.compile(r"\b(?:us(?:e[sd]?|ing)|stor(?:e[sd]?|ing)|sav(?:e[sd]?|ing)|writ(?:es?|ing)|"
                    r"read(?:s|ing)?|look(?:s|ing)? up|retriev\w+|fetch\w*|quer(?:y|ies)|cache[sd]?|"
                    r"keep[s]?|kept|hold[s]?|track[s]?|expir\w+|set[s]?|send[s]?|push\w*|receiv\w+|"
                    r"deliver\w*|travel[s]?|publish\w*|stream[s]?|rout\w+|buffer[s]?|replicat\w+|partition\w*|"
                    r"rank[s]?|reserv\w+|lock[s]?|deduplicat\w+|replay\w*|broadcast[s]?|queues?|"
                    r"acts as|serves as|rate.limits?|fans? out|index(?:es)?|schedules?)\b", re.I)


def choices(patterns):
    return [(label, re.compile(r"\b(?:" + pattern + r")\b", re.I)) for label, pattern in patterns.items()]


STRUCTURES = choices({
    "sorted set": r"sorted[ -]sets?|zsets?", "hash": r"hash(?:es| maps?)?", "string": r"strings?",
    "list": r"lists?", "set": r"(?<!sorted )(?<!sorted-)sets?",
    "stream": r"streams?", "bitmap": r"bitmaps?", "table": r"tables?", "document": r"documents?",
    "B-tree": r"b[ -]?trees?", "append-only log": r"append[ -]only logs?",
})
ACCESS = choices({
    "range scan": r"range (?:scans?|quer(?:y|ies)|reads?)|zrange\w*", "key lookup": r"(?:by|per) (?:primary )?key|key(?:ed)? lookups?|point (?:reads?|lookups?)",
    "sequential scan": r"sequential (?:scans?|reads?)", "prefix scan": r"prefix (?:scans?|lookups?)",
    "batch read": r"batch(?:ed)? (?:reads?|lookups?)|mget", "full scan": r"full (?:table )?scans?",
    "hash field lookup": r"by (?:hash )?field|hget", "all fields": r"hgetall",
})
# Match a predicate, never a keyword in an object ("store replay tokens"),
# a different actor's clause, the scenario, or the stated reason.
ROLE_VERBS = choices({
    "cache": r"caches?", "locking": r"locks?|acquires? (?:a |the )?(?:distributed )?locks?",
    "deduplication": r"deduplicates?", "buffer": r"buffers?", "fan-out": r"fans? out|broadcasts?",
    "replay": r"replays?", "publish": r"publish(?:es)?", "rate limiting": r"rate[ -]limits?",
    "queue": r"queues?|enqueues?", "scheduling": r"schedules?", "ranking": r"ranks?",
    "indexing": r"index(?:es)?", "presence tracking": r"tracks? (?:user |online )?presence",
    "session storage": r"(?:store|keep) (?:user )?(?:sessions?|session (?:state|data))",
    "event streaming": r"streams? (?:order |user )?events",
    "message delivery": r"(?:send|deliver)s? (?:live )?(?:messages|notifications|updates)",
})
ROLE_NOUNS = choices({
    "cache": r"(?:(?:distributed|shared|local|read.through|write.through|session) )?cach(?:e|ing)",
    "locking": r"(?:distributed )?lock(?:s|ing(?: mechanism)?)?", "buffer": r"(?:event |message )?buffer(?:ing)?",
    "deduplication": r"deduplication|deduplicating", "fan-out": r"fan[ -]?out|broadcasting",
    "replay": r"(?:event )?replay|replaying", "publish": r"publishing",
    "rate limiting": r"(?:distributed )?rate[ -]limit(?:ing|er)",
    "queue": r"(?:(?:job|task|message|work) )?queue(?:ing)?",
    "scheduling": r"(?:job |task )?scheduling", "ranking": r"ranking|leaderboards?",
    "publish/subscribe": r"pub[ /-]?sub|publish[ /-]subscribe",
    "presence tracking": r"(?:user )?presence tracking|tracking (?:user |online )?presence",
    "event log": r"(?:(?:durable|append-only) )?event log",
    "stream processing": r"(?:real.time )?stream processing",
    "full-text search": r"full[ -]text search",
    "session storage": r"(?:user )?session (?:store|storage)",
    "event streaming": r"event streaming",
})
SITUATION_PREFIX = re.compile(r"^(?:during|when|in|under|for|on|at) [^,.!?\n]{2,100},\s+", re.I)
ACTOR_USE = re.compile(
    r"^(?!(?:it|they|this|that|these|those|to|using|by|why|how|whether)\b)"
    r"[\w.+/#-]+(?:\s+[\w.+/#-]+){0,6}\s+(?:uses?|adopts?|rel(?:y|ies) on)(?: an?| the)?$", re.I)
INDIRECT = re.compile(r"\b(?:that|which|whether|claims?|says?|think\w*|believe\w*|asks?|reports?|"
                      r"if|using|unlike|except|supposedly|maybe|possibly|plans?|testing)\b", re.I)


def explicit_role(mechanism, topic):
    """Bind one operation to the grammatical subject or the named tool."""
    line = SITUATION_PREFIX.sub("", mechanism)
    component = spelling(topic).search(line)
    if not component:
        return None
    actor = line[:component.start()].strip()
    tail = line[component.end():].strip().rstrip(".!")
    if actor.casefold() in {"", "the", "our"}:
        # "Redis cache entries" contains a noun, not a finite verb.
        if re.match(r"^(?:cache|buffer|lock|queue|index|replay|publish|ranking)\b", tail, re.I):
            return None
        tail = re.sub(r"^(?:(?:is|are) used (?:by [\w.-]+(?: [\w.-]+){0,2}? (?=to |for |as ))?"
                      r"|(?:serves?|acts?) (?=as ))", "", tail, flags=re.I)
    elif match := re.fullmatch(r"[\w.-]+(?: [\w.-]+){0,4}? (caches? [\w -]+) in", actor, re.I):
        if tail or INDIRECT.search(actor):
            return None
        tail = match[1]
    elif not ACTOR_USE.fullmatch(actor) or INDIRECT.search(actor) or not re.match(r"^(?:to|for|as) ", tail, re.I):
        return None
    if re.search(r"\b(?:and|then|which|where|while|that|via|using|unless|except)\b|[,;]", tail, re.I):
        return None
    noun = re.match(r"(?:as|for) (?:an? |the )?", tail, re.I)
    operation = tail[noun.end():] if noun else re.sub(r"^to ", "", tail, flags=re.I)
    for name, pattern in ROLE_NOUNS if noun else ROLE_VERBS:
        match = pattern.match(operation)
        if not match:
            continue
        rest = operation[match.end():].strip()
        # A bare noun before another noun could be an adjective ("replay tokens").
        if noun and rest and not match[0].lower().endswith(("caching", "deduplicating", "replaying", "publishing")) and not re.match(
                r"^(?:of|for|to|on|in|across|during|between|by|with)\b", rest, re.I):
            return None
        return name
    return None


WORKLOADS = choices({
    "presence": r"(?:tracks?|stores?|maintains?|caches?|caching) (?:user |online )?presence",
    "reservation": r"(?:stores?|expires?|maintains?|tracks?|locks?|for) (?:reservations?|(?:seat|ticket) holds?)",
    "ranking": r"(?:stores?|maintains?|computes?|for) (?:rankings?|leaderboards?)",
    "rate limiting": r"(?:for rate[ -]limiting|as a rate limiter|to rate[ -]limit)",
})
DIRECTION = choices({"bidirectional": r"bidirectional|two[ -]way|full[ -]duplex",
                     "unidirectional": r"one[ -]way|unidirectional|only from the server to the client"})
ROUTING = choices({"unicast": r"unicast|one[ -]to[ -]one|per[ -]user (?:channel|connection)s?|to (?:an individual|a single) (?:client|recipient)",
                   "broadcast": r"broadcast\w*|one[ -]to[ -]many|fan[ -]?out",
                   "multicast": r"multicast|per[ -]room channels?"})
TTL = re.compile(r"\b(?:ttl(?:\s+of)?|time[ -]to[ -]live(?:\s+of)?|expir(?:es?|y|ation)(?:\s+(?:of|after|in))?)"
                 r"\s*(?:is\s+|set to\s+|[:=]\s*)?(\d+)\s*[- ]?\s*(milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d)\b|"
                 r"(?<![.\d,-])\b(\d+)[ -](milliseconds?|seconds?|minutes?|hours?|days?)[ -](?:ttl|expir(?:y|ation))\b", re.I)
DURATION = {"ms": 1, "s": 1000, "m": 60000, "h": 3600000, "d": 86400000}
# Explicit field/value evidence also supports dimensions specific to a particular component.
FIELD = re.compile(r"^([\w][\w /-]{1,36}?)\s*[:=]\s*([`\w][^.!?;]{0,75})[.!]?$")
STATED_FIELD = re.compile(r"^(?:its |the )([\w][\w -]{1,36}?) is (?:set to )?([`\w][\w`_.-]*?)[.!]?$", re.I)
IDENTIFIER_VALUE = re.compile(r"(?:`[\w.:-]+`|[a-z]\w*[_:.][\w.:-]+|\d+)", re.I)
CONFIG_LABEL = re.compile(r"\b(?:key|factor|size|policy|mode|algorithm|strategy|level|limit|format|count|timeout|interval|codec)$", re.I)
CONTINUATION = re.compile(r"^(?:it\b|its\b|(?:(?:the|each|these) )?(?:keys?|entries|records)\b|ttl\b|time[ -]to[ -]live\b|"
                          r"(?:reads?|writes?) (?:use|go|scan)|we (?:read|retrieve|fetch) (?:the|these|those)\b)", re.I)
TRANSPORT = choices({"WebSocket": r"web[ -]?sockets?", "SSE": r"sse|server.sent events?", "Long polling": r"long.polling"})
DELIVERY = re.compile(r"\b(?:send\w*|push\w*|stream\w*|receiv\w*|deliver\w*|travel\w*|broadcast\w*)\b", re.I)
MESSAGE = re.compile(r"\b(?:updates?|messages?|notifications?|events?)\b", re.I)
RECIPIENT = r"(?:clients?|browsers?|participants?|users?|subscribers?|dispatchers?|devices?)"
INBOUND = re.compile(
    rf"\b(?:to|towards?|for)\s+(?:(?:the|a|an|each|all|connected|online|individual|mobile|web|other)\s+)*{RECIPIENT}\b"
    rf"|\b{RECIPIENT}\s+(?:(?:can|only|also|send and|will|to)\s+)*(?:receive[sd]?|get[s]?|consume[s]?)\b"
    rf"|\b{RECIPIENT}\s+uses?\b[^.;]*\bto receive\b", re.I)
OUTBOUND = re.compile(
    rf"\b(?:from (?:the )?{RECIPIENT}|to (?:the |a |an )?(?:backend|servers?|workers?|brokers?|queues?)|"
    rf"{RECIPIENT}\s+(?:send[s]?|publish\w*|push\w*|upload\w*)(?! and receive)|upload\w*)\b", re.I)
RECEIVING_SENTENCE = re.compile(rf"{RECIPIENT}\s+(?:only\s+)?receive[s]?\s+[^.!?\n]{{1,180}}[.!](?=\s|$)", re.I)
KEY = re.compile(r"\b(?:keyed by|partition(?:ed|s)? by|shard(?:ed|s)? by|look(?:s)? up by|by)\s+"
                 r"(?:the |a |an )?(`[^\s`]{1,64}`|[\w]+_(?:id|key)\b|[\w-]+ (?:ID|identifier)\b)", re.I)
READ = re.compile(r"\b(?:read\w*|retriev\w*|fetch\w*|look\w*|quer\w*|scans?|zrange\w*|hget\w*|mget)\b", re.I)
STORE = re.compile(r"\b(?:stor\w*|writ\w*|save[sd]?|keeps?|holds?|maintains?|uses?|cached?)\b", re.I)
OPERATION = re.compile(r"\b(?i:by calling|by invoking|with|using|calls?)\s+(?:(?i:the) )?`?"
                       r"([a-zA-Z_]\w*(?:\.\w+)*\(\)|[A-Z][A-Z0-9_]{2,}(?=`? command\b))`?(?=[\s,.;]|$)")
ALIASES = {"Kafka": r"(?:apache )?kafka", "PostgreSQL": r"postgres(?:ql)?", "WebSocket": r"web[ -]?sockets?",
           "SSE": r"sse|server.sent events?", "Kubernetes": r"kubernetes|k8s", "MongoDB": r"mongo\s?db",
           "OpenTelemetry": r"opentelemetry|otel", "Elasticsearch": r"elastic\s?search"}

# Full clauses only. A cluster total, a replication factor and a number of
# consumers are not evidence of a partition count per topic.
KAFKA = ALIASES["Kafka"]
TOPIC = rf"(?:(?:each|every|the|our) )?{KAFKA} topics?"
ACTOR = r"(?:we|(?:the |our )?(?:service|producer|system|application))"
TOPIC_USE = rf"(?:{KAFKA} (?:uses|creates)|{ACTOR} (?:uses?|creates?)(?: {KAFKA} with)?)"
WORKERS = rf"(?:(?:the|our) )?{KAFKA} (?:consumer )?(?:workers?|consumers?)"
PARTITION_KEY = r"(?P<key>`[a-z][\w.-]{0,60}`|[a-z]\w*_(?:id|key)|[a-z]+ (?:id|identifier))"
MESSAGING_PATTERNS = [
    ("Topic layout", rf"{TOPIC_USE} (?:a|one|a separate|a dedicated) (?:{KAFKA} )?topic "
     r"(?:per|for each) (?P<unit>tenant|event type|event|customer|service|user|region|domain|entity type|worker|stream)"),
    ("Topic layout", rf"{TOPIC_USE} (?:a|one|a single) shared (?:{KAFKA} )?topic"),
    ("Topic creation", rf"(?:{TOPIC} (?:is|are) created|{ACTOR} creates? {KAFKA} topics?) "
     r"(?P<mode>automatically|manually)"),
    ("Topic creation time", rf"(?:{TOPIC} (?:is|are) created|{ACTOR} creates? {KAFKA} topics?) "
     r"(?P<mode>on demand|at startup)"),
    ("Partitions per topic", rf"{TOPIC} (?:has|have|uses?|contains?|is configured with) "
     r"(?P<number>[1-9]\d{0,6}) partitions?(?: each)?"),
    ("Partitions per topic", rf"(?:{KAFKA} uses|{ACTOR} uses?(?: {KAFKA} with)?) "
     rf"(?P<number>[1-9]\d{{0,6}}) partitions? per (?:{KAFKA} )?topic"),
    ("Partition key", rf"(?:{KAFKA} partitions (?:events|messages|records|data)|"
     rf"{TOPIC} (?:is|are) partitioned|{ACTOR} partitions? {KAFKA} (?:events|messages|records)) by {PARTITION_KEY}"),
    ("Partition key", rf"(?:the )?{KAFKA} partition key is {PARTITION_KEY}"),
    ("Worker batching", rf"{WORKERS} process(?:es)? (?:events|messages|records|jobs|orders) "
     r"(?P<mode>in batches|one at a time|individually)"),
    ("Consumer reads", rf"{WORKERS} (?:reads?|consumes?) (?:events|messages|records) "
     r"(?P<mode>in batches|one at a time|individually)"),
    ("Worker concurrency", rf"{WORKERS} process(?:es)? (?:events|messages|records|jobs|orders) "
     r"(?P<mode>in parallel|sequentially)"),
    ("Consumer groups", rf"{WORKERS} (?:use|share|join|belong to) (?:a|one|a single) (?:shared )?consumer group"),
    ("Consumer groups", rf"{WORKERS} (?:use|join|belong to) separate consumer groups"),
]
MESSAGING = [(facet, re.compile(pattern, re.I)) for facet, pattern in MESSAGING_PATTERNS]
TOPIC_CONTINUATION = re.compile(r"^(each|every|the|our) (topics?) ", re.I)
LAYOUT_PARTITIONS = re.compile(r",? with ([1-9]\d{0,6}) partitions?(?: each| per topic)?\.$", re.I)
SCOPED_EXAMPLE = re.compile(
    r"\b(?:for example|e\.g\.|hypothetical|example|reject\w*|discard\w*|propos\w*|consider\w*|"
    r"no longer|previously|formerly|used to use|staging|in tests?|test only|prototype|"
    r"legacy|deprecated|alternatives?|(?:old|former|previous|future) (?:design|architecture)|experiments?|in development|"
    r"(?:do|does|did) not use|never use[sd]?|don.t use|doesn.t use)\b", re.I)
DENIAL = re.compile(
    r"\b(?:(?:do not|does not|did not|don.t|doesn.t|didn.t|never|no longer) (?:use[sd]?|rely on)|"
    r"stopped using|migrated (?:away )?from|removed|replaced|abandoned|retired|rejected)\s+(?:the )?", re.I)
WITHDRAWN = re.compile(r"\s+(?:(?:is|was|has been) (?:not used|no longer used|replaced|retired|removed|rejected)"
                       r"|(?:does not|doesn.t|never|no longer)\s+(?:cache|store|buffer|publish|replay|handle|serve))\b", re.I)


def denied_topics(passages, topics):
    """An explicit withdrawal anywhere vetoes an earlier positive match."""
    denied = set()
    for row in passages:
        text = row["passage"]
        if not (DENIAL.search(text) or WITHDRAWN.search(text)):
            continue
        for topic in topics - denied:
            if any(spelling(topic).match(text, match.end()) for match in DENIAL.finditer(text)) or any(
                    WITHDRAWN.match(text, match.end()) for match in spelling(topic).finditer(text)):
                denied.add(topic)
    return denied


def messaging_choice(line):
    """Match the entire statement, including the component and the unit of measurement."""
    line = line.removesuffix(".")
    if not spelling("Kafka").search(line):
        return None
    for facet, pattern in MESSAGING:
        if not (match := pattern.fullmatch(line)):
            continue
        fields = match.groupdict()
        if facet == "Partitions per topic":
            value = fields["number"]
        elif facet == "Partition key":
            key = fields["key"]
            value = re.sub(r" (?:id|identifier)$", "_id", key.strip("`"), flags=re.I)
        elif facet == "Topic layout":
            value = "one topic per " + fields["unit"].lower() if fields else "one shared topic"
        elif facet == "Consumer groups":
            value = "separate groups" if "separate" in line.lower() else "one shared group"
        else:
            value = fields["mode"].lower()
            if value == "individually":
                value = "one at a time"
        return facet, value
    return None


@lru_cache(maxsize=512)
def spelling(name):
    return re.compile(r"\b(?:" + ALIASES.get(name, re.escape(name)) + r")\b", re.I)


def bound_use(line, name):
    """Require the named component to perform, receive, or implement this operation."""
    line = SITUATION_PREFIX.sub("", line)
    match = spelling(name).search(line)
    if not match:
        return False
    before, after = line[:match.start()].strip(), line[match.end():].strip()
    if re.search(r"\busing$", before, re.I) and DELIVERY.search(before):
        return True
    if re.search(r"\b(?:us(?:es?|ed|ing)|adopts?|implements?|rel(?:y|ies) on)(?:\s+(?:the|an?))?$", before, re.I):
        return bool(re.match(r"(?:to|for|as|with)\b", after, re.I) or
                    re.match(r"(?:hashes|strings?|sorted sets?|lists?|streams?) (?:for|to|keyed by)\b", after, re.I))
    if re.search(r"\b(?:in|into|from|via|over|through|using|to)(?:\s+(?:the|an?))?(?: persistent)?$", before, re.I):
        return bool(ACTION.search(before))
    if before.casefold() in {"", "the", "our", "each"}:
        return bool(ACTION.match(after) or re.match(
            r"(?:(?:is|are) (?:used|configured)|(?:keys?|entries|records) (?:has|have|expires?)|"
            r"is sufficient because|connections? (?:send|carry|stream)|has (?:a |an )?ttl)\b", after, re.I))
    return False


def one_choice(patterns, text):
    matches = [(name, m[0]) for name, pattern in patterns if (m := pattern.search(text))]
    return matches[0] if len(matches) == 1 else None


def ttl_value(match):
    amount, unit = match.groups()[:2] if match[1] else match.groups()[2:]
    scale = "ms" if unit.lower().startswith(("ms", "milli")) else unit.lower()[0]
    return str(int(amount) * DURATION[scale])


def assertions(text, topic, field=None):
    facts = []
    if field:
        label, value = field.groups()
        if CONFIG_LABEL.search(label) and (IDENTIFIER_VALUE.fullmatch(value) or re.fullmatch(r"[\w-]{2,40}", value)):
            canonical = value.strip("`")
            if label.casefold().endswith("key"):
                canonical = re.sub(r"[ -]+", "_", canonical)
            facts.append((label.casefold().capitalize(), canonical, value))
    durations = list(TTL.finditer(text))
    # A range, estimate, compound duration or bound is not a single fixed TTL.
    if (len(durations) == 1 and len(re.findall(r"\d+", text)) == 1
            and not re.search(r"\b(?:at (?:least|most)|up to|about|around|approximately|minimum|maximum|"
                              r"less than|more than|under|over|nearly|roughly|default|or more)\b|[~<>≈±]", text, re.I)):
        ttl = durations[0]
        facts.append(("TTL", ttl_value(ttl), ttl[0]))
    if re.search(r"\b(?:no TTL|without (?:a |an )?(?:TTL|expir(?:y|ation)))\b", text, re.I):
        facts.append(("TTL", "none", text))
    keys = list(KEY.finditer(text))
    if len(keys) == 1 and (STORE.search(text) or READ.search(text)):
        key = keys[0][1]
        canonical = re.sub(r"[ _-]+", "_", key.strip("`").casefold())
        canonical = re.sub(r"_identifier$", "_id", canonical)
        facts.append(("Key", canonical, key))
    operations = OPERATION.findall(text)
    if len(operations) == 1:
        if READ.search(text):
            facts.append(("Read operation", operations[0], operations[0]))
        elif re.search(r"\b(?:writes?|stores?|inserts?|appends?|updates?)\b", text, re.I):
            facts.append(("Write operation", operations[0], operations[0]))
    role = explicit_role(text, topic)
    if role:
        facts.append(("Role", role, text))
    for facet, options in (("Storage structure", STRUCTURES), ("Access pattern", ACCESS),
                           ("Direction", DIRECTION), ("Routing", ROUTING), ("Workload", WORKLOADS)):
        labeled = field and field[1].casefold() == facet.casefold()
        if facet == "Storage structure" and not labeled and not STORE.search(text):
            continue
        if facet == "Access pattern" and not labeled and not READ.search(text):
            continue
        if facet in {"Routing", "Direction"} and not labeled and not re.search(
                r"\b(?:sends?|push\w*|receives?|delivers?|routes?|streams?|connections?|channels?|broadcasts|fans? out)\b",
                text, re.I):
            continue
        match = one_choice(options, field[2] if labeled else SITUATION_PREFIX.sub("", text))
        if match:
            name, detail = match
            if facet == "Workload" and (role == name or re.search(
                    r"\b(?:configuration|metadata|setting|options?|documentation|limits?)\b", text, re.I)):
                continue
            if facet == "Storage structure" and not labeled and not re.search(
                    r"\b(?:as|in|into|using|uses?|maintains?)\s+(?:an? |the |per-\w+ )?(?:" + re.escape(topic) + r" )?"
                    + re.escape(detail) + r"\b", text, re.I):
                continue
            if facet in {"Storage structure", "Access pattern", "Workload"}:
                detail = field[2] if labeled else text
            facts.append((facet, name, detail))
    return facts


def clauses(passage):
    for sentence in STATEMENT.finditer(passage):
        start = sentence.start()
        # A conditional or speculative introduction can govern both actors.
        # Splitting it would turn the second action into an asserted choice.
        if (sentence[0].endswith("?") or SCOPED_EXAMPLE.search(sentence[0])
                or re.search(r"\b(?:if|unless|should|would|might|could|never|not|will|suppose|imagine|may)\b",
                             sentence[0], re.I)):
            yield start, sentence.end()
            continue
        for change in CHANGE_OF_ACTOR.finditer(passage, start, sentence.end()):
            yield start, change.start()
            start = change.end()
        yield start, sentence.end()


# Reflow possible prose wraps without changing character positions. Keep field
# lines, list boundaries and paragraph breaks distinct. Re-read evidence from
# the original text so even a token split by a PDF newline remains auditable.
SOFT_WRAP = re.compile(r"(?<=[\w,])\r?\n(?=[a-z](?![\w -]{0,36}[:=]))")


def extract_facts(passage, base, mentions, *, unsafe_context=False):
    prose = SOFT_WRAP.sub(lambda m: " " * len(m[0]), passage)
    for topic, facet, value, detail, start, end in _facts(prose, base, mentions, unsafe_context):
        if prose != passage:
            offset = prose.index(detail, start-base, end-base)
            detail = passage[offset:offset + len(detail)]
        yield topic, facet, value, detail, start, end


def outcome_end(passage, base, mentions, line, tail, following, anchor, end, topic):
    # Include a directly attached outcome, never an unrelated next
    # sentence. It supplies context only, never a new role or setting.
    evidence_end = end
    if (line.endswith(".") and not WHY.search(line) and WHY.match(following)
            and not re.search(r"\n\s*\n", tail[:len(tail)-len(following)])):
        outcome = STATEMENT.match(following)
        if outcome and outcome[0].endswith("."):
            stop = base + len(passage) - len(following) + outcome.end()
            if (stop - anchor <= 500 and not QUALIFIER.match(passage[stop-base:].lstrip())
                    and not UNASSERTED.search(re.sub(r"\bcan\b", "", outcome[0], flags=re.I))
                    and not any(a < stop and b > end and name != topic for a, b, name in mentions)):
                evidence_end = stop
    return evidence_end


def _facts(passage, base, mentions, unsafe_context):
    """A continuation needs an explicit antecedent in the same paragraph and chunk."""
    active = None
    scoped_heading = False
    previous_end = 0
    for clause_start, clause_end in clauses(passage):
        raw = passage[clause_start:clause_end]
        line = raw.strip().lstrip("# ")
        if marker := LIST_MARKER.match(line):
            line = line[marker.end():]
        if not line:
            continue
        start = base + clause_start + raw.index(line)
        end = start + len(line)
        if re.search(r"\n\s*\n", passage[previous_end:clause_start]):
            active = None
            unsafe_context = scoped_heading
        previous_end = clause_end
        scoped_heading = bool(SCOPE_HEADING.search(line) or SCOPED_EXAMPLE.search(line) and
                              (line.endswith(":") or len(line.split()) <= 6 or raw.lstrip().startswith("#")))
        tail = passage[clause_end:]
        following = tail.lstrip(" ;\r\n\t")
        if marker := LIST_MARKER.match(following):
            following = following[marker.end():]
        # A single new line can be a PDF wrap. Never infer a Kafka setting
        # from a prefix cut off before a condition, correction or other actor.
        if unsafe_context or SCOPED_EXAMPLE.search(line) or SCOPE_HEADING.search(line):
            unsafe_context = True
            active = None
            continue
        if line.endswith(".") and not QUALIFIER.match(following):
            # Only resolve "each topic" with an unbroken local antecedent.
            # The citation includes both the anchor and the original words.
            inherited = active and active[0] == "Kafka" and TOPIC_CONTINUATION.match(line)
            candidate = TOPIC_CONTINUATION.sub(r"\1 Kafka \2 ", line) if inherited else line
            anchor = active[1] if inherited else start
            # A combined layout and count must attach to a single topic.
            suffix = LAYOUT_PARTITIONS.search(candidate)
            setting = messaging_choice(candidate[:suffix.start()] if suffix else candidate)
            if setting and end - anchor <= 700 and (not suffix or setting[0] == "Topic layout"):
                active = ("Kafka", anchor)
                stop = outcome_end(passage, base, mentions, line, tail, following, anchor, end, "Kafka")
                yield "Kafka", *setting, line, anchor, stop
                if suffix:
                    yield "Kafka", "Partitions per topic", suffix[1], line, anchor, stop
                continue
        known = {name for a, b, name in mentions if a < end and b > start and spelling(name).search(line)}
        # The SQL mention index can include a dependent sentence in a span.
        # Only an actual named sentence establishes a new antecedent.
        inherited = bool(CONTINUATION.match(line))
        names = set(known)
        transport = one_choice(TRANSPORT, line)
        if transport:
            names.add(transport[0])
        discovered = [m[1].rstrip(".") for m in NAMED_USE.finditer(line)]
        # In "Checkout caches data in Redis", Checkout is the actor.
        subject = NAMED_SUBJECT.match(SITUATION_PREFIX.sub("", line))
        if subject and not (known and re.search(r"\bcaches? [\w -]+ in [\w.-]+[.!]?$", line, re.I)):
            discovered.append(subject[1])
        names.update(name for name in discovered if name.casefold() not in GENERIC
                     and not any(spelling(canonical).fullmatch(name) for canonical in known))
        heading = re.fullmatch(rf"({NAME}):?", line)
        if heading and heading[1].lower() not in GENERIC:
            names.add(next(iter(known)) if len(known) == 1 else heading[1])
        field = (FIELD.fullmatch(line) or STATED_FIELD.fullmatch(line)) if active and not names else None
        if len(names) == 1:
            topic = names.pop()
            if not heading and not bound_use(line, topic):
                active = None
                continue
            anchor = start
        elif active and not names and (inherited or field):
            topic, anchor = active
        else:
            active = None
            continue
        # Do not extract a claim immediately qualified or corrected in the next clause.
        wrapped = (not line.endswith((".", "!")) and not heading and not field
                   and re.match(r"[ \t]*\r?\n[ \t]*(?!\r?\n)\w", tail))
        # A capability in a purpose clause doesn't make the main use
        # hypothetical. Neither the purpose nor the reason supplies settings.
        mechanism = re.split(r",?\s+(?:so that|because|in order to)\s+", line, maxsplit=1, flags=re.I)[0]
        if (wrapped or QUALIFIER.match(following) or end - anchor > 700 or len(line) > 360 or line.endswith("?")
                or UNASSERTED.search(re.sub(r"\bcan\b", "", line[len(mechanism):], flags=re.I))
                or UNASSERTED.search(mechanism) or OTHER_SUBJECT.search(mechanism)
                or re.search(r"\b(?:where|which|whether|such as|says?|claims?|suggests?)\b", mechanism, re.I)
                or re.match(r"^(?:why|how|imagine|suppose|consider|what|should|why not|using)\b", mechanism, re.I)
                or re.match(r"^(?:this|that|it|we|they) (?:was|is|were|have been|has been)?\s*"
                            r"(?:wrong|inaccurate|rejected|abandoned|deprecated|discontinued)\b", following, re.I)
                or re.search(r"https?://|\b(?:tutorial|introduction|learn about)\b", line, re.I)):
            active = None
            continue
        if heading:
            active = (topic, anchor)
            continue
        if not (ACTION.search(line) or field or TTL.search(line)):
            active = None
            continue
        active = (topic, anchor)
        evidence_end = outcome_end(passage, base, mentions, line, tail, following, anchor, end, topic)
        for facet, value, detail in assertions(mechanism, topic, field):
            yield topic, facet, value, detail, anchor, evidence_end
        if transport and DELIVERY.search(line) and MESSAGE.search(line) and not OUTBOUND.search(line):
            if INBOUND.search(line):
                yield "Client updates", "Delivery method", transport[0], line, anchor, end
            elif (receiver := RECEIVING_SENTENCE.match(following)) and not re.search(r"\n\s*\n", tail[:len(tail)-len(following)]):
                # Cite both sentences when only the second identifies the destination.
                stop = base + len(passage) - len(following) + receiver.end()
                if (stop - anchor <= 700 and MESSAGE.search(receiver[0]) and not UNASSERTED.search(receiver[0])
                        and not any(pattern.search(receiver[0]) for _, pattern in TRANSPORT)
                        and not QUALIFIER.match(passage[stop-base:].lstrip())):
                    yield "Client updates", "Delivery method", transport[0], line, anchor, stop


def index_design_facts(db, key):
    rows = db.execute("""SELECT ordinal,passage,start_offset FROM source_chunks
        WHERE owner=%s AND source_id=%s ORDER BY ordinal""", key).fetchall()
    mentions = defaultdict(list)
    for row in db.execute("""SELECT ordinal,quote_start,quote_end,technology FROM technology_contexts
            WHERE owner=%s AND source_id=%s""", key):
        mentions[row["ordinal"]].append((row["quote_start"], row["quote_end"], row["technology"]))

    def candidates():
        complete = complete_spans(rows, "passage")
        scoped = False
        for row in rows:
            ordinal, text, base = row["ordinal"], row["passage"], row["start_offset"]
            parts = complete[ordinal]
            inherited = scoped
            # Carry a rejected/proposed paragraph through hard chunk splits.
            paragraphs = re.split(r"\n\s*\n", text)
            scoped = bool((scoped and len(paragraphs) == 1) or SCOPED_EXAMPLE.search(paragraphs[-1])
                          or SCOPE_HEADING.search(text))
            if not parts:
                continue
            # Keep the original offsets even when a neighboring chunk cuts a statement in half.
            first, last = parts[0][0], parts[-1][1]
            prefix = text[:first]
            if re.search(r"\n\s*\n", prefix):
                inherited = False
            inherited = inherited or bool(SCOPED_EXAMPLE.search(re.split(r"\n\s*\n", prefix)[-1]))
            for fact in extract_facts(text[first:last], base + first, mentions[ordinal], unsafe_context=inherited):
                quote = text[fact[-2] - base:fact[-1] - base]
                if fact[3] in quote:
                    yield (ordinal, *fact, context_rank(quote))

    facts = list(candidates())
    denied = denied_topics(rows, {fact[1] for fact in facts})
    with db.cursor() as cursor:
        cursor.executemany("""INSERT INTO design_facts(
            owner,source_id,ordinal,topic,facet,choice,detail,quote_start,quote_end,context_rank)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            ((*key, *fact) for fact in facts if fact[1] not in denied))
    return rows
