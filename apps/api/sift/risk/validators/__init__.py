"""Category-specific knowledge. Each module parses a spec out of free text and validates listings."""

from sift.risk.validators import console, generic, gpu, laptop
from sift.risk.validators.generic import Verdict

__all__ = ["Verdict", "detect", "validate"]
VALIDATORS = {"gpu": gpu.validate, "laptop": laptop.validate, "console": console.validate}


def detect(text: str) -> tuple[str | None, str | None]:
    """(category, canonical_item) for a query or a listing title; (None, None) if unrecognised."""
    if (lap := laptop.parse(text)) is not None:  # before GPUs: "laptop with rtx 4060" is a laptop
        return "laptop", lap.canonical
    if (con := console.parse(text)) is not None:
        return "console", con.canonical
    if (card := gpu.parse(text)) is not None:
        return "gpu", card.canonical
    return None, None


def validate(category: str | None, query_text: str, title: str, description: str) -> Verdict:
    """Category validator (if we have one for this category) followed by the generic checks."""
    specific = VALIDATORS.get(category or "")
    return generic.validate(query_text, title, description, specific(query_text, title, description) if specific else None)
