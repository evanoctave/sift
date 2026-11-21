"""Category-specific knowledge. Each module parses a spec out of free text and validates listings."""

from sift.risk.validators import console, gpu, laptop


def detect(text: str) -> tuple[str | None, str | None]:
    """(category, canonical_item) for a query or a listing title; (None, None) if unrecognised."""
    if (lap := laptop.parse(text)) is not None:  # before GPUs: "laptop with rtx 4060" is a laptop
        return "laptop", lap.canonical
    if (con := console.parse(text)) is not None:
        return "console", con.canonical
    if (card := gpu.parse(text)) is not None:
        return "gpu", card.canonical
    return None, None
