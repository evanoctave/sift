"""Notification channels behind one small interface: ntfy, Discord webhook, email (SMTP)."""

import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import httpx
import structlog

from sift.config import Settings, get_settings

log = structlog.get_logger()


@dataclass
class Notification:
    title: str  # "RTX 3090 Founders Edition: $650, trust 91"
    body: str  # platform, place, match and the top signal
    url: str  # link to the listing on its platform
    urgent: bool = False


class Notifier(Protocol):
    name: str

    async def send(self, n: Notification) -> None: ...


class Ntfy:
    name = "ntfy"

    def __init__(self, st: Settings) -> None:
        self.url = st.ntfy_url or ""

    async def send(self, n: Notification) -> None:
        # ntfy headers must be latin-1, so non-ASCII in the title is dropped rather than failing the send
        headers = {"Title": n.title.encode("ascii", "ignore").decode(), "Click": n.url, "Tags": "mag",
                   "Priority": "high" if n.urgent else "default"}
        async with httpx.AsyncClient(timeout=15) as client:
            (await client.post(self.url, content=f"{n.body}\n{n.url}".encode(), headers=headers)).raise_for_status()


class Discord:
    name = "discord"

    def __init__(self, st: Settings) -> None:
        self.url = st.discord_webhook_url or ""

    async def send(self, n: Notification) -> None:
        payload = {"username": "Sift", "allowed_mentions": {"parse": []},  # listing text must not ping anyone
                   "embeds": [{"title": n.title[:256], "description": n.body[:2000], "url": n.url}]}
        async with httpx.AsyncClient(timeout=15) as client:
            (await client.post(self.url, json=payload)).raise_for_status()


class Email:
    name = "email"

    def __init__(self, st: Settings) -> None:
        self.st = st

    def _send(self, n: Notification) -> None:
        st = self.st
        msg = EmailMessage()
        msg["Subject"], msg["To"] = f"Sift: {n.title}", st.smtp_to or ""
        msg["From"] = st.smtp_from or st.smtp_user or ""
        msg.set_content(f"{n.body}\n\n{n.url}\n")
        with smtplib.SMTP(st.smtp_host or "", st.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if st.smtp_user:
                smtp.login(st.smtp_user, st.smtp_password or "")
            smtp.send_message(msg)

    async def send(self, n: Notification) -> None:
        await asyncio.to_thread(self._send, n)


def configured() -> dict[str, Notifier]:
    st = get_settings()
    out: dict[str, Notifier] = {}
    if st.ntfy_url:
        out["ntfy"] = Ntfy(st)
    if st.discord_webhook_url:
        out["discord"] = Discord(st)
    if st.smtp_host and st.smtp_to:
        out["email"] = Email(st)
    return out


async def send_all(channels: list[str], n: Notification) -> dict[str, str | None]:
    """Sends to each requested channel. Returns {channel: None on success, or the error text}."""
    available = configured()
    results: dict[str, str | None] = {}
    for name in channels:
        notifier = available.get(name)
        if notifier is None:
            results[name] = "not configured in .env"
            continue
        try:
            await notifier.send(n)
            results[name] = None
        except Exception as e:  # one failing channel must not stop the others
            results[name] = f"{type(e).__name__}: {str(e)[:200]}"
            log.warning("notify_failed", channel=name, error=results[name])
    return results
