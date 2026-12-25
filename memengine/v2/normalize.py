"""Canonical ID normalization for cross-run determinism comparisons (tests/eval only)."""


def normalize_delivery(response):
    """Replace ephemeral generated IDs and session tokens while preserving order and content."""
    if not isinstance(response, dict):
        return response
    maps = {
        "id": {},
        "revision": {},
        "chunk": {},
    }

    def canon(kind, value):
        if value is None or not isinstance(value, str):
            return value
        table = maps[kind]
        if value not in table:
            table[value] = f"<{kind}:{len(table)}>"
        return table[value]

    out = dict(response)
    if "session" in out and isinstance(out["session"], str):
        out["session"] = "<sess>"
    if "items" in out and isinstance(out["items"], list):
        items = []
        for raw in out["items"]:
            card = dict(raw)
            if "id" in card:
                card["id"] = canon("id", card["id"])
            if "revision" in card:
                card["revision"] = canon("revision", card["revision"])
            if "latest" in card:
                card["latest"] = canon("revision", card["latest"])
            if "chunk" in card:
                card["chunk"] = canon("chunk", card["chunk"])
            for rel in ("requires", "conflicts"):
                if rel in card and isinstance(card[rel], list):
                    card[rel] = [canon("id", x) for x in card[rel]]
            if "evidence" in card and isinstance(card["evidence"], dict):
                ev = dict(card["evidence"])
                if "revision" in ev:
                    ev["revision"] = canon("revision", ev["revision"])
                if "latest" in ev:
                    ev["latest"] = canon("revision", ev["latest"])
                if "attribution" in ev:
                    attr = dict(ev["attribution"])
                    attr["id"] = canon("id", attr["id"])
                    ev["attribution"] = attr
                if "chunk" in ev:
                    ev["chunk"] = canon("chunk", ev["chunk"])
                card["evidence"] = ev
            items.append(card)
        out["items"] = items
    return out
