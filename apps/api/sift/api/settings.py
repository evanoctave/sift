"""Status and tuning: adapter health, which keys are configured, risk weights, recent searches."""

import asyncio
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from sift import notify
from sift.adapters import get_adapters
from sift.adapters.base import AdapterHealth
from sift.config import get_settings
from sift.db.models import Search
from sift.db.session import get_session
from sift.llm.provider import get_llm
from sift.risk.context import WEIGHTS_PATH, load_weights
from sift.risk.models import Family, Out, Severity

router = APIRouter(prefix="/api", tags=["settings"])


class SettingsOut(Out):
    adapter_mode: str
    default_location: str
    default_radius_miles: int
    llm_provider: str
    llm_enabled: bool
    llm_fast_model: str
    llm_strong_model: str
    llm_vision: bool
    llm_last_error: str | None
    anthropic_key_set: bool
    ebay_keys_set: bool
    fb_profile_exists: bool
    fb_profile_dir: str
    notify_channels: list[str]  # channels that are configured and can be picked on a watchlist
    scheduler_enabled: bool


class WeightRow(Out):
    id: str
    family: Family
    severity: Severity
    weight: float


class WeightsOut(Out):
    base: float
    critical_cap: float
    llm_max_adjust: int
    signals: list[WeightRow]


class WeightsUpdate(BaseModel):
    weights: dict[str, float] = Field(default_factory=dict)  # signal id -> new weight


class RecentSearch(Out):
    id: str
    text: str
    created_at: datetime
    total: int | None


def configured_channels() -> list[str]:
    return list(notify.configured())


@router.get("/adapters/health", response_model=list[AdapterHealth])
async def adapters_health() -> list[AdapterHealth]:
    async def check(adapter: object) -> AdapterHealth:
        try:
            return await adapter.healthcheck()  # type: ignore[attr-defined, no-any-return]
        except Exception as e:  # a health check must never 500 the settings page
            return AdapterHealth(platform=adapter.platform, status="degraded", detail=str(e))  # type: ignore[attr-defined]

    return list(await asyncio.gather(*(check(a) for a in get_adapters())))


@router.get("/settings", response_model=SettingsOut)
def read_settings() -> SettingsOut:
    st, llm = get_settings(), get_llm()
    return SettingsOut(
        adapter_mode=st.adapter_mode, default_location=st.default_location,
        default_radius_miles=st.default_radius_miles, llm_provider=st.llm_provider, llm_enabled=llm.enabled,
        llm_fast_model=llm.model("fast"), llm_strong_model=llm.model("strong"), llm_vision=st.llm_vision,
        llm_last_error=llm.last_error, anthropic_key_set=bool(st.anthropic_api_key),
        ebay_keys_set=bool(st.ebay_client_id and st.ebay_client_secret),
        fb_profile_exists=st.fb_profile_dir.is_dir() and any(st.fb_profile_dir.iterdir()),
        fb_profile_dir=str(st.fb_profile_dir), notify_channels=configured_channels(),
        scheduler_enabled=st.scheduler_enabled)


def _weights_out() -> WeightsOut:
    w = load_weights()
    return WeightsOut(base=w.base, critical_cap=w.caps["critical"], llm_max_adjust=w.llm_max_adjust,
                      signals=[WeightRow(id=k, **v.model_dump()) for k, v in w.signals.items()])


@router.get("/settings/weights", response_model=WeightsOut)
def read_weights() -> WeightsOut:
    return _weights_out()


@router.put("/settings/weights", response_model=WeightsOut)
def write_weights(update: WeightsUpdate) -> WeightsOut:
    """Rewrites only the `weight:` numbers in weights.yaml, so its comments and layout survive."""
    known = load_weights().signals
    text = WEIGHTS_PATH.read_text(encoding="utf-8")
    for signal_id, weight in update.weights.items():
        if signal_id not in known:
            raise HTTPException(422, f"unknown signal “{signal_id}”")
        if not -50 <= weight <= 100:
            raise HTTPException(422, f"{signal_id}: weight must be between -50 and 100")
        text, n = re.subn(rf"^(\s*{re.escape(signal_id)}:\s*\{{.*?weight:\s*)-?[\d.]+", rf"\g<1>{weight:g}", text,
                          flags=re.M)
        if n != 1:
            raise HTTPException(500, f"could not find “{signal_id}” in weights.yaml")
    WEIGHTS_PATH.write_text(text, encoding="utf-8", newline="\n")
    return _weights_out()


class NotifyTest(BaseModel):
    channel: str


class NotifyResult(Out):
    detail: str


@router.post("/settings/notify-test", response_model=NotifyResult)
async def notify_test(body: NotifyTest) -> NotifyResult:
    note = notify.Notification(title="Sift test notification", url=get_settings().public_web_url,
                               body="If you can read this, watchlist alerts will reach you on this channel.")
    error = (await notify.send_all([body.channel], note))[body.channel]
    if error:
        raise HTTPException(502, f"{body.channel}: {error}")
    return NotifyResult(detail=f"Test sent through {body.channel}.")


@router.get("/searches", response_model=list[RecentSearch])
def recent_searches(s: Session = Depends(get_session)) -> list[RecentSearch]:
    rows = s.exec(select(Search).order_by(col(Search.created_at).desc()).limit(40)).all()
    seen: set[str] = set()
    out = []
    for r in rows:  # newest run of each distinct query text
        if r.text.lower() not in seen:
            seen.add(r.text.lower())
            out.append(RecentSearch(id=r.id, text=r.text, created_at=r.created_at, total=r.summary.get("total")))
    return out[:8]
