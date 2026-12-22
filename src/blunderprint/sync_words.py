"""The words of Settings › Sync and devices on the desktop and the phone, without widgets ("Desktop sync: every state",
"Pull request 3: the phone joins your library"). No Qt here: the phone runs this module too."""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlparse

# The sync states the screens show
OFF, CONNECTING, UPLOADING, SYNCING, OK = "off", "connecting", "uploading", "syncing", "ok"
OFFLINE, UNREACHABLE, LIMIT = "offline", "unreachable", "limit"

FREE_ROWS = 100_000  # D1 Free: rows written a day
KEEP_COPIES = 14
OLD_COPY_DAYS = 3


def day(t: dt.datetime | dt.date, today: dt.date | None = None) -> str:
    """'today', 'yesterday', '18 Dec'."""
    d = t.date() if isinstance(t, dt.datetime) else t
    days = ((today or dt.date.today()) - d).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{d.day} {d:%b}"


def when(t: dt.datetime, today: dt.date | None = None) -> str:
    """'today at 09:12', 'yesterday at 18:40', '12 Dec at 10:03'."""
    return f"{day(t, today)} at {t:%H:%M}"


def moment(value: object) -> dt.datetime | None:
    """A time from the backend (milliseconds since 1970, or ISO 8601), as local time without a zone."""
    try:
        if isinstance(value, (int, float)):
            return dt.datetime.fromtimestamp(value / 1000)
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t


def synced(last: dt.datetime | None, now: dt.datetime | None = None) -> str:
    if last is None:
        return "Not synced yet"
    now = now or dt.datetime.now()
    minutes = int((now - last).total_seconds() // 60)
    if minutes < 1:
        return "Synced just now"
    if minutes < 60:
        return f"Synced {minutes} minute{'s' if minutes != 1 else ''} ago"
    return f"Synced {when(last, now.date())}"


def seen(t: dt.datetime | None, now: dt.datetime | None = None, today: dt.date | None = None) -> str:
    """'seen just now', 'seen 2 minutes ago', 'seen today at 09:12'; '' when the time isn't known."""
    if t is None:
        return ""
    minutes = int(((now or dt.datetime.now()) - t).total_seconds() // 60)
    if minutes < 1:
        return "seen just now"
    if minutes < 60:
        return f"seen {minutes} minute{'s' if minutes != 1 else ''} ago"
    return f"seen {when(t, today)}"


def utc_midnight(now: dt.datetime | None = None) -> str:
    """The next midnight UTC in local time ('01:00' in Berlin in winter): when Cloudflare's daily limits start over."""
    now = now or dt.datetime.now(dt.UTC)
    nxt = (now.astimezone(dt.UTC) + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return f"{nxt.astimezone():%H:%M}"


def pill(state: str, sending: int = 0, last: dt.datetime | None = None, now: dt.datetime | None = None,
         here: str = "PC", every: int = 5) -> tuple[str, str, str, str]:
    """The status line: the badge's words, its style, the text beside it and its button ('' for none). here: 'PC' or
    'phone'; every: the minutes between tries."""
    if state == SYNCING:
        text = f"Sending {sending:,} change{'s' if sending != 1 else ''}" if sending else "Checking for new changes"
        return "Syncing…", "badge", text, "Sync now"
    if state == OFFLINE:
        return "Offline", "badgeMuted", f"Your changes wait on this {here} and go out when you're back online.", ""
    if state == UNREACHABLE:
        return ("Can't reach your backend", "badgeCritical",
                f"Trying again in {every} minutes. Your changes wait on this {here}.", "Try now")
    if state == LIMIT:
        return ("Today's free limit is used up", "badgeWarning",
                f"Cloudflare takes no more changes until {utc_midnight()} (midnight UTC). They wait on this {here} and "
                "go out then.", "")
    return "Up to date", "badgeGood", synced(last, now), "Sync now"


def upload_text(games: int, sent: int, total: int) -> str:
    pct = round(100 * sent / total) if total else 0
    return f"{games:,} game{'s' if games != 1 else ''}, {total:,} rows · {pct} %"


def size_text(size: int) -> str:
    return f"{max(0.1, size / 1_000_000):.1f} MB"


def sources_text(names: list[str]) -> str:
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]


def device_line(d: dict, here: str = "PC", today: dt.date | None = None, now: dt.datetime | None = None) -> str:
    """One device in the Devices row: this device with when it connected, any other with when it was last seen."""
    if d.get("you"):
        created = moment(d.get("created"))
        parts = [f"This {here}", str(d.get("platform") or ""), f"connected {day(created, today)}" if created else ""]
    else:
        parts = [str(d.get("name") or "A device"), str(d.get("platform") or ""),
                 seen(moment(d.get("seen")), now, today)]
    return " · ".join(x for x in parts if x)


def details(status: dict | None, address: str, sources: list[str], today: dt.date | None = None, here: str = "PC",
            now: dt.datetime | None = None) -> dict[str, str]:
    """The card's rows: Backend, Today, New games, Devices, Copies ('…' until the backend has answered)."""
    today = today or dt.date.today()
    host = urlparse(address).netloc or address
    rows = {"Backend": f"{host}, in your Cloudflare account"}
    if status is None:
        return {**rows, "Today": "…", "New games": "…", "Devices": "…", "Copies": "…"}
    devices = status.get("devices") or []
    mine = next((d for d in devices if d.get("you")), None)
    created = moment(mine.get("created")) if mine else None
    first = " (your first upload)" if created and created.date() == today else ""
    rows["Today"] = f"{int(status.get('written_today') or 0):,} of {FREE_ROWS:,} free rows written{first}"
    fetch = status.get("fetch")
    if not sources:
        rows["New games"] = "Nothing to fetch: add your chess.com or Lichess username above."
    else:
        every = f"Fetched every hour from {sources_text(sources)}."
        at = moment(fetch.get("at")) if fetch else None
        if fetch and at:
            error = str(fetch.get("error") or "")
            rows["New games"] = f"{every} Last fetch {when(at, today)}: {int(fetch.get('added') or 0)} new." + (
                f" {error}" if error else "")
        else:
            rows["New games"] = f"{every} No fetch yet."
    rows["Devices"] = "\n".join(device_line(d, here, today, now) for d in devices) or "—"
    rows["Copies"] = copies_text(status.get("copies") or [], today)[0]
    return rows


def copies_text(copies: list[dict], today: dt.date | None = None) -> tuple[str, bool]:
    """What the Copies row says, and whether the last copy is old (3 days or more)."""
    today = today or dt.date.today()
    every = f"One a day while this PC is on; the last {KEEP_COPIES} are kept."
    if not copies:
        return f"{every} No copy yet.", False
    newest = copies[0]
    made = moment(newest.get("uploaded"))
    try:
        made_on = dt.date.fromisoformat(str(newest.get("name", ""))[:10])
    except ValueError:
        made_on = made.date() if made else today
    days = (today - made_on).days
    if days >= OLD_COPY_DAYS:
        return (f"No copy for {days} days. A copy is made once a day while this PC is on and online; the last one is "
                f"from {made_on.day} {made_on:%b}.", True)
    last = when(made, today) if made else day(made_on, today)
    return f"{every} Last copy {last}, {size_text(int(newest.get('size') or 0))}.", False


def copy_label(copy: dict, today: dt.date | None = None) -> str:
    made = moment(copy.get("uploaded"))
    return f"{when(made, today) if made else copy.get('name')} · {size_text(int(copy.get('size') or 0))}"
