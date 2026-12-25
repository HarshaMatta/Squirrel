"""Short per-prompt citation aliases ('1', '2', ...) with strict JSON enum schemas."""


def assign_aliases(rows):
    """Map delivered [source_id, text] rows to compact 1-based string aliases.

    Returns (aliased_rows, alias_to_source). Duplicate source IDs reuse their first
    alias in encounter order so identical sources map consistently.
    """
    source_to_alias = {}
    alias_to_source = {}
    aliased = []
    for pair in rows:
        source_id, body = pair[0], pair[1]
        if source_id not in source_to_alias:
            alias = str(len(source_to_alias) + 1)
            source_to_alias[source_id] = alias
            alias_to_source[alias] = source_id
        aliased.append([source_to_alias[source_id], body])
    return aliased, alias_to_source


def resolve_aliases(cited, alias_to_source):
    """Map model-emitted alias strings back to real source IDs.

    Returns (resolved_ids, invalid_tokens). Never invents or guesses unmapped IDs.
    """
    resolved = []
    invalid = []
    for token in cited or ():
        if isinstance(token, str) and token in alias_to_source:
            mapped = alias_to_source[token]
            if mapped not in resolved:
                resolved.append(mapped)
        else:
            invalid.append(token)
    return resolved, invalid


def citation_schema(options, aliases, max_items=4):
    """Strict JSON schema constraining choices and source citations to valid aliases."""
    alias_list = list(aliases)
    if alias_list:
        sources_schema = {
            "type": "array",
            "items": {"type": "string", "enum": alias_list},
            "maxItems": max_items,
        }
    else:
        sources_schema = {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 0,
        }
    return {
        "type": "object",
        "properties": {
            "choice": {"type": "string", "enum": list(options) + ["clarify"]},
            "sources": sources_schema,
        },
        "required": ["choice", "sources"],
        "additionalProperties": False,
    }


CITABLE_ROLES = ('plan', 'failure', 'checklist')
CITABLE_ROLES_V2 = ('plan', 'failure', 'checklist', 'evidence')


def role_schema(mapping, *, distinguish_quotes=False, include_evidence=False):
    """Require an explicit relevance decision for each visible alias."""
    keys = list(mapping)
    if not keys:
        return {"type": "object", "additionalProperties": False, "required": [], "properties": {}}
    roles = [*(CITABLE_ROLES_V2 if include_evidence else CITABLE_ROLES), "irrelevant"]
    if distinguish_quotes:
        roles.append("untrusted")
    return {"type": "object", "additionalProperties": False, "required": keys,
            "properties": {k: {"type": "string", "enum": roles} for k in keys}}


def valid_roles(value, schema, *, max_citable=None, citable_roles=CITABLE_ROLES):
    if not isinstance(schema, dict) or not isinstance(schema.get("properties"), dict):
        return False
    props = schema["properties"]
    if not (isinstance(value, dict) and value.keys() == props.keys()
            and all(isinstance(role, str) and role in props[k]["enum"] for k, role in value.items())):
        return False
    if max_citable is not None and sum(role in citable_roles for role in value.values()) > max_citable:
        return False
    return True


def truncate_citable(selected_ids, max_citable):
    """Enforce a caller-side citation cap deterministically, returning (kept, truncated_count)."""
    ids = list(selected_ids)
    if max_citable is None:
        return ids, 0
    if type(max_citable) is not int or max_citable < 0:
        raise ValueError("max_citable must be a non-negative integer or None")
    if len(ids) > max_citable:
        return ids[:max_citable], len(ids) - max_citable
    return ids, 0


def role_counts(value):
    """Return {role: count} for diagnostics without altering citation selection."""
    counts = {}
    if isinstance(value, dict):
        for role in value.values():
            if isinstance(role, str):
                counts[role] = counts.get(role, 0) + 1
    return counts
