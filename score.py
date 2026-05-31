"""Weighted scoring engine. Kept deliberately small and framework-agnostic."""

from config import CRITERIA


def score_listing(listing):
    """Returns (final_score, breakdown_dict).

    final_score is in [0, 1]. breakdown_dict shows each criterion's
    contribution so you can debug why something ranked where it did.
    Missing data is handled by renormalizing over available criteria.
    """
    total_weight = 0.0
    weighted_sum = 0.0
    breakdown = {}

    for crit in CRITERIA:
        score = crit["score_fn"](listing)
        if score is None:
            breakdown[crit["name"]] = {"score": None, "weight": crit["weight"]}
            continue
        breakdown[crit["name"]] = {"score": score, "weight": crit["weight"]}
        weighted_sum += score * crit["weight"]
        total_weight += crit["weight"]

    final = weighted_sum / total_weight if total_weight > 0 else 0.0
    return final, breakdown


def rank(listings):
    """Returns listings sorted best-first, each with `score` and `breakdown` added."""
    scored = []
    for listing in listings:
        final, breakdown = score_listing(listing)
        scored.append({**listing, "score": final, "breakdown": breakdown})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored
