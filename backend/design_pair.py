"""Read-only projection for an explicitly ordered pair of saved designs."""
import re
from collections import defaultdict

from .comparison_summary import comparisons
from .evidence import complete_spans
from .source_graph import attached_limit
from .usage import split_context

# These are excerpt selectors, not inferred facts. Keep the whole sentence and
# never treat an uncited or unrelated technology mention as a decision.
PROFILE = {
    "System purpose": r"\b(?:designed to|built to|purpose|goal|provides?|lets?|enables?|allows?|delivers?|handles?|serves?)\b",
    "Workload": r"\b(?:workload|read.heavy|write.heavy|bursts?|peak|traffic|throughput|concurrent|per second|requests?/s|qps|rps|high volume|read.mostly|fan.out)\b",
    "When it fits": r"\b(?:best (?:for|suited)|well.suited|suitable|works well|useful (?:for|when)|appropriate (?:for|when)|choose|prefer|fits? (?:when|a|the))\b",
    "Consistency": r"\b(?:consisten\w+|atomic\w*|durab\w+|ordering|idempoten\w+|stale|transaction\w*|exactly.once)\b",
    "Scaling": r"\b(?:scal\w+|shard\w*|partition\w*|replica\w*|batch\w*|backpressure|hot.?spot|backlog)\b",
    "Failure & recovery": r"\b(?:fail\w*|recover\w*|retr(?:y|ies)|outage|reconnect\w*|unavailable|timeout\w*|data loss|fallback|duplicate\w*)\b",
    "Trade-offs": r"\b(?:trade.off|downside|limitation|cost|expense|drawback|requires?|risk|at the expense|bottleneck|overhead)\b",
}
PATTERNS = {name: re.compile(regex, re.I) for name, regex in PROFILE.items()}
# Some statements name another design or an environment rather than this
# source's active implementation. This view suppresses those indexed hits.
OUT_OF_SCOPE = re.compile(r"\b(?:competitor(?:'s|s)?|another (?:product|system|design)|"
                          r"different (?:product|system)|in test only|in a demo|demo only|"
                          r"benchmarks?|test (?:harness|fixture|run|suite)|reference implementation|simulat(?:or|ion)s?|"
                          r"for demonstration|retired (?:system|design)|previous version|former (?:release|version|system|design))\b", re.I)


def build_profiles(sources, material, points):
    chunks = {(p["source_id"], p["ordinal"]): p for p in material}
    grouped = defaultdict(list)
    for chunk in material:
        grouped[chunk["source_id"]].append(chunk)
    allowed = {}
    for source in sources:
        sid = source["id"]
        profile = source["profile"] = {}
        spans = complete_spans(grouped[sid], "passage")
        for p in grouped[sid]:
            ordinal = p["ordinal"]
            allowed[sid, ordinal] = spans[ordinal]
            for start, end in spans[ordinal]:
                quote = p["passage"][start:end]
                if len(quote) > 480 or len(quote.split()) < 4 or OUT_OF_SCOPE.search(quote):
                    continue
                for name, pattern in PATTERNS.items():
                    if name not in profile and pattern.search(quote):
                        profile[name] = dict(ordinal=ordinal, page=p["page"], quote=quote,
                                             start_pos=start, end_pos=end)
    for point in points:
        for group in point["choices"]:
            for item in group["evidence"]:
                sid, ordinal = item["source_id"], item["ordinal"]
                p = chunks.get((sid, ordinal))
                lo, hi = item["start_pos"], item["end_pos"]
                if (not p or not 0 <= lo < hi <= len(p["passage"])
                        or p["passage"][lo:hi] != item["quote"] or OUT_OF_SCOPE.search(item["quote"])):
                    item["excluded"] = True
                    continue
                item.update(split_context(item["quote"]))
                limit = attached_limit(p["passage"], hi, 0)
                if limit and (limit["quote_start"], limit["quote_end"]) in allowed[sid, ordinal]:
                    item["limit"] = dict(ordinal=ordinal, page=p["page"], quote=limit["quote"],
                                         start_pos=limit["quote_start"], end_pos=limit["quote_end"])
            group["evidence"] = [e for e in group["evidence"] if not e.get("excluded")]
        point["choices"] = [g for g in point["choices"] if g["evidence"]]
        point["coverage"] = sum(len(g["evidence"]) for g in point["choices"])
    return {"sources": sources, "points": [p for p in points if p["coverage"] or p["conflicts"]]}


def design_pair(db, user, sources):
    ids = [source["id"] for source in sources]
    points = comparisons(db, user, ids, include_gaps=True)
    material = db.execute("""SELECT source_id,ordinal,page,passage FROM source_chunks
        WHERE owner=%s AND source_id=ANY(%s::uuid[]) ORDER BY source_id,ordinal""", (user, ids)).fetchall()
    return build_profiles(sources, material, points)
