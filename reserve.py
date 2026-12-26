def reserve(primary,original,limit=8):
    """Use the same candidate budget, retaining both query perspectives."""
    half=limit//2
    p=list(primary)
    o=list(original)
    first=[v for pair in zip(p[:half],o[:half]) for v in pair]
    return list(dict.fromkeys(first+p+o))[:limit]
