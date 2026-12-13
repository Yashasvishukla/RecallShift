"""Index explicit implementation choices with citations into immutable source chunks."""
import re
from collections import defaultdict
from functools import lru_cache

from .evidence import QUALIFIER, complete_spans

# Keep page coordinates in Python characters, as in source_chunks and PostgreSQL substr.
STATEMENT = re.compile(r"[^\r\n;]+?(?:[.!?](?=\s|$)|(?=[\r\n;]|$))")
NAME = r"[A-Z][\w.+/#-]*(?:[ -][A-Z][\w.+/#-]*){0,3}"
CHANGE_OF_ACTOR = re.compile(rf",?\s+(?:whereas|while|and|but)\s+(?={NAME}\s+"
                             r"(?:uses?|adopts?|stores?|keeps?|reads?|writes?|expires?|buffers?|tracks?)\b)")
NAMED_USE = re.compile(rf"\b(?i:uses?|using|adopts?|via|through|over|stored in|written to|read from)\s+(?:(?:a|an|the) )?({NAME})\b")
NAMED_SUBJECT = re.compile(rf"^(?:The |the )?({NAME})\s+(?i:stores?|caches?|holds?|tracks?|publishes?|routes?|indexes?|reads?|retrieves?|fetches|writes?|buffers?|streams?|replicates?|partitions?|expires?|ranks?)\b")
GENERIC = set("a an the it this that we our client clients server servers service system database cache "
              "worker api application store queue users user data design backend keys key entries records "
              "services workers consumers subscribers messages events requests nodes replicas".split())
UNASSERTED = re.compile(r"\b(?:can|could|might|may|would|should|consider(?:ed)?|alternativ\w*|instead of|rather than|"
                        r"for example|e\.g\.|supports?|not|never|doesn.t|don.t|avoid\w*|either|or|if|"
                        r"whereas|while|but|mentioned?|recommend\w*|propos\w*|formerly|previously|"
                        r"used to|no longer|plan(?:s|ned)? to|instead|reject\w*|discard\w*|hypothetical|"
                        r"except|unless|until|sometimes|occasionally|typically|usually|only when|only for|only in|"
                        r"obsolete|deprecated|legacy|without using|test only|in tests?|in development|"
                        r"staging|sandbox|prototype|experiment\w*|disabled|abandon\w*|incorrect|false|"
                        r"was replaced|replaced by|cannot|can.t|won.t|isn.t|aren.t|hasn.t|hadn.t)\b", re.I)
OTHER_SUBJECT = re.compile(r"\b(?:and|although|because|when|where|then)\s+(?:the\s+)?(?!it\b)"
                           r"[\w.-]+(?:\s+[\w.-]+){0,2}\s+(?:uses?|stores?|reads?|expires?|has|sets?|caches?)\b", re.I)
ACTION = re.compile(r"\b(?:us(?:e[sd]?|ing)|stor(?:e[sd]?|ing)|sav(?:e[sd]?|ing)|writ(?:es?|ing)|"
                    r"read(?:s|ing)?|look(?:s|ing)? up|retriev\w+|fetch\w*|quer(?:y|ies)|cache[sd]?|"
                    r"keep[s]?|kept|hold[s]?|track[s]?|expir\w+|set[s]?|send[s]?|push\w*|receiv\w+|"
                    r"deliver\w*|travel[s]?|publish\w*|stream[s]?|rout\w+|buffer[s]?|replicat\w+|partition\w*|"
                    r"rank[s]?|reserv\w+|lock[s]?|deduplicat\w+|replay\w*|broadcast[s]?)\b", re.I)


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
ROLES = choices({
    "cache": r"caches|caching|to cache|as (?:an? )?cache",
    "locking": r"to lock|locking|as (?:a |a distributed )?lock|acquir\w* (?:a |the )?lock",
    "deduplication": r"deduplicat\w*|idempotency keys?", "buffer": r"buffers|buffering|to buffer|as a buffer",
    "fan-out": r"fan[ -]?out|broadcast\w*", "replay": r"replay\w*", "publish": r"publish\w*",
})
WORKLOADS = choices({"presence": r"(?:tracks?|stores?|maintains?|caches?|caching) (?:user |online )?presence",
                     "reservation": r"reservations?|(?:seat|ticket) holds?",
                     "ranking": r"rankings?|leaderboards?", "rate limiting": r"rate[ -]limit\w*"})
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
ALIASES = {"PostgreSQL": r"postgres(?:ql)?|psql", "WebSocket": r"web[ -]?sockets?",
           "SSE": r"sse|server.sent events?", "Kubernetes": r"kubernetes|k8s", "MongoDB": r"mongo\s?db",
           "OpenTelemetry": r"opentelemetry|otel", "Elasticsearch": r"elastic\s?search"}


@lru_cache(maxsize=512)
def spelling(name):
    return re.compile(r"\b(?:" + ALIASES.get(name, re.escape(name)) + r")\b", re.I)


def bound_use(line, name):
    """Require the named component to perform, receive, or implement this operation."""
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
            r"(?:is (?:used|configured)|(?:keys?|entries|records) (?:has|have|expires?)|"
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
            canonical = value.strip("`").casefold()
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
    for facet, options in (("Storage structure", STRUCTURES), ("Access pattern", ACCESS),
                           ("Direction", DIRECTION), ("Routing", ROUTING), ("Role", ROLES), ("Workload", WORKLOADS)):
        labeled = field and field[1].casefold() == facet.casefold()
        if facet == "Storage structure" and not labeled and not STORE.search(text):
            continue
        if facet == "Access pattern" and not labeled and not READ.search(text):
            continue
        match = one_choice(options, field[2] if labeled else text)
        if match:
            name, detail = match
            if facet == "Storage structure" and not labeled and not re.search(
                    r"\b(?:as|in|into|using|uses?|maintains?)\s+(?:an? |the |per-\w+ )?(?:" + re.escape(topic) + r" )?"
                    + re.escape(detail) + r"\b", text, re.I):
                continue
            if facet in {"Role", "Storage structure", "Access pattern", "Workload"}:
                detail = field[2] if labeled else text
            facts.append((facet, name, detail))
    return facts


def clauses(passage):
    for sentence in STATEMENT.finditer(passage):
        start = sentence.start()
        for change in CHANGE_OF_ACTOR.finditer(passage, start, sentence.end()):
            yield start, change.start()
            start = change.end()
        yield start, sentence.end()


def extract_facts(passage, base, mentions):
    """A continuation needs an explicit antecedent in the same paragraph and chunk."""
    active = None
    previous_end = 0
    for clause_start, clause_end in clauses(passage):
        raw = passage[clause_start:clause_end]
        line = raw.strip().lstrip("#*- ").strip()
        if not line:
            continue
        start = base + clause_start + raw.index(line)
        end = start + len(line)
        if re.search(r"\n\s*\n", passage[previous_end:clause_start]):
            active = None
        previous_end = clause_end
        known = {name for a, b, name in mentions if a < end and b > start and spelling(name).search(line)}
        # The SQL mention index can include a dependent sentence in a span.
        # Only an actual named sentence establishes a new antecedent.
        inherited = bool(CONTINUATION.match(line))
        names = set(known)
        transport = one_choice(TRANSPORT, line)
        if transport:
            names.add(transport[0])
        discovered = [m[1].rstrip(".") for m in NAMED_USE.finditer(line)]
        if subject := NAMED_SUBJECT.match(line):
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
        tail = passage[clause_end:]
        following = tail.lstrip(" ;\r\n\t")
        wrapped = (not line.endswith((".", "!")) and not heading and not field
                   and re.match(r"[ \t]*\r?\n[ \t]*[a-z0-9]", tail))
        if (wrapped or QUALIFIER.match(following) or end - anchor > 700 or len(line) > 360 or line.endswith("?")
                or UNASSERTED.search(line) or OTHER_SUBJECT.search(line)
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
        for facet, value, detail in assertions(line, topic, field):
            yield topic, facet, value, detail, anchor, end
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

    def facts():
        complete = complete_spans(rows, "passage")
        for row in rows:
            ordinal, text, base = row["ordinal"], row["passage"], row["start_offset"]
            parts = complete[ordinal]
            if not parts:
                continue
            # Keep the original offsets even when a neighboring chunk cuts a statement in half.
            first, last = parts[0][0], parts[-1][1]
            for fact in extract_facts(text[first:last], base + first, mentions[ordinal]):
                yield (*key, ordinal, *fact)

    with db.cursor() as cursor:
        cursor.executemany("""INSERT INTO design_facts(owner,source_id,ordinal,topic,facet,choice,detail,quote_start,quote_end)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""", facts())
