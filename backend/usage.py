"""Source-preserving cues for revision, comparisons and evidence ranking."""
import re

SCENARIO = re.compile(
    r"^(?:Note:\s+)?((?:When|If|During|In|For|Under|On|At) (?!(?:example|instance|fact|contrast|general|short|summary|particular|"
    r"this (?:article|guide|reference design)),)[^,.!?]{3,120}),\s+\S.{8,}", re.I)
OUTCOME = r"this (?:allows|lets|means|makes|enables|ensures|reduces|avoids|prevents|keeps|improves|increases)"
WHY = re.compile(r"\b(?:because|so that|so (?=[\w -]{1,45}\bcan\b)|"
                 r"(?<=,\s)so (?=[\w -]{1,65}\bis sufficient\b)|in order to|which (?:allows|enables|lets|means|reduces|prevents)|"
                 + OUTCOME + r"|as a result|therefore)\b", re.I)
AIM = re.compile(r"\b(?:uses?|using|adopts?|applies|apply|implements?|is used)\b[^.!?;]{0,90}?\s(to|for)\s+\S", re.I)


def split_context(quote):
    """Partition one contiguous quote. Never substitute a reason from another passage."""
    situation = SCENARIO.match(quote)
    start = situation.end(1) + 1 if situation else 0
    why = WHY.search(quote, start)
    end, label = len(quote), None
    if why:
        end = why.start()
        marker = why[0].strip().casefold()
        label = ("Stated reason" if marker == "because" else
                 "Purpose" if marker in {"so", "so that", "in order to"} else "Result")
    elif purpose := AIM.search(quote, start):
        end, label = purpose.start(1), "Purpose"
    return {"situation": quote[:start], "statement": quote[start:end].strip(),
            "explanation": quote[end:], "label": label}


def context_rank(quote):
    """Prefer a stated explanation, then a situation, among equal choices."""
    return 2 * bool(WHY.search(quote)) + bool(SCENARIO.match(quote))
