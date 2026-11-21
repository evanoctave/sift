from sqlmodel import Session

from sift.db.models import Listing
from sift.query.schema import StructuredQuery
from sift.risk.models import MatchResult, RiskReport


def evaluate_match(listing: Listing, q: StructuredQuery) -> MatchResult:
    return MatchResult(score=100)  # placeholder until the validators land


def assess(s: Session, listing: Listing, q: StructuredQuery) -> RiskReport:
    return RiskReport(trust_score=50, level="caution")  # placeholder until the risk engine lands
