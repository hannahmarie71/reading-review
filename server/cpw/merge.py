"""How two changes to the same word or picture come together. Used by the workbench and by the server that holds the shared master.

A row is a word {"fields", "seq"}, a picture {"word", "at", "fields", "sha"} or the name of a passage {"title"}; None means it is not there.
"""


def compose_transcriptions(f):
    parts = [("lane/gr", "Lane / GR"), ("bc", "BC Learners' spelling"), ("kamloops", "Kamloops spelling (Robertson)"),
             ("1898", "1898 spelling"), ("1924", "1924 spelling")]
    return "\n".join(f"{k}: {f[c]}" for k, c in parts if f.get(c)) or None


def merge(was, now, cur):
    """`now` is what somebody made of `was`; `cur` is what the row has become meanwhile. The change is applied to `cur`, field by field."""
    if now == was:
        return cur
    if now is None:  # taken away: only if it is still what was taken away, so that nobody's later work goes with it
        return None if cur == was else cur
    if cur is None:
        return now
    if "title" in now:  # a passage name: the latest one wins
        return now
    if was is None:  # both have it as new: what is empty here never empties what is there
        was = {"fields": {}, **({"word": None, "at": []} if "at" in now else {})}
    out = {k: now.get(k) if now.get(k) != was.get(k) else cur.get(k) for k in {**cur, **now} if k != "fields"}
    if "at" in now:  # the word of a picture and its places are one thing
        out.update({k: (now if (now["word"], now["at"]) != (was["word"], was["at"]) else cur)[k] for k in ("word", "at")})
    a, b, c = was["fields"], now["fields"], cur["fields"]
    out["fields"] = f = {k: b.get(k) if b.get(k) != a.get(k) else c.get(k) for k in {**c, **b} if k in b or k not in a}
    if "at" not in now and "Transcriptions" in f and all(x.get("Transcriptions") == compose_transcriptions(x) for x in (b, c)):
        f["Transcriptions"] = compose_transcriptions(f)
    return out
