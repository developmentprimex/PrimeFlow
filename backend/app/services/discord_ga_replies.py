"""Evidence-based M1 reply summary; never infer replies from adjacent messages."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.config import settings
from app.models.discord_assistant import DiscordLink
from app.models.discord_ga_reply_snapshot import DiscordGaReplySnapshot
from app.models.user import User
from app.services.primeflow_report import previous_working_day, report_timezone

NO_REPLY = "Nuk ka përgjigje ose komente nga GA për këtë raport."
LEGACY_NO_REPLY = "Nuk ka përgjigje të lidhura nga GA."
EMPTY_REPLY_ROW = "Asnjë reply"
UNAVAILABLE = "Teksti i përgjigjeve të GA nuk është i disponueshëm."
STALE_REPLY_NOTE = "Discord i lexuar deri në"
LEGACY_REPLY_LINK = re.compile(r"^Përgjigjja GA: https://discord\.com/channels/\d+/\d+/(\d+)[ \t]*\r?$", re.M)
GA_MESSAGES_CAPTION = "Përgjigjet dhe komentet e GA"
GA_REPLIES_SECTION_TITLE = "(GA) A KA REPLY NGA GA TEK DETYRAT NGA STAFI PER GA?"
GA_REPLIES_WINDOW_VERSION = 2
GA_REPLIES_CAPTURE_VERSION = 1
GA_REPLIES_CAPTURE_VERSION_KEY = "ga_replies_capture_version"
GA_FILES_HEADER = "SKEDARËT"
_REPLY_COLUMNS = [("NR", 2), ("PËR KË", 7), ("MESAZHI ORIGJINAL", 40), ("PËRGJIGJJA E GA", 52)]


class ChannelMessage(BaseModel):
    id: str = Field(pattern=r"^\d{1,32}$")
    author_id: str = Field(pattern=r"^\d{1,32}$")
    author: str = Field(max_length=100)
    content: str = Field(max_length=4000)
    created_at: datetime
    mentions_ga: bool = False
    reference_id: str | None = Field(default=None, pattern=r"^\d{1,32}$")
    thread_root_id: str | None = Field(default=None, pattern=r"^\d{1,32}$")
    # Signed attachment URLs are obtained on demand and never stored.
    attachments: int = Field(default=0, ge=0, le=100)


class ChannelEvidence(BaseModel):
    guild_id: str = Field(pattern=r"^\d{1,32}$")
    channel_id: str = Field(pattern=r"^\d{1,32}$")
    ga_user_id: str = Field(pattern=r"^\d{1,32}$")
    captured_at: datetime
    window_start: datetime
    status: str = Field(pattern=r"^(OK|PARTIAL|UNAVAILABLE)$")
    messages: list[ChannelMessage] = Field(default_factory=list, max_length=5000)


async def ga_identity(db, *, guild_id=None):
    identity = (await db.execute(select(DiscordLink.discord_user_id).join(
        User, User.id == DiscordLink.user_id).where(
        User.username == settings.GA_USERNAME, User.is_active.is_(True),
        DiscordLink.enabled.is_(True), DiscordLink.guild_id == (guild_id or settings.DISCORD_GUILD_ID),
    ))).scalar_one_or_none()
    if not identity:
        raise HTTPException(424, "GA nuk ka lidhje aktive Discord në këtë server.")
    return identity


def validate_evidence(value, ga_id, now):
    if value.guild_id != settings.DISCORD_GUILD_ID or value.channel_id != settings.DISCORD_GA_REPLIES_CHANNEL_ID:
        raise HTTPException(403, "Kanali nuk është burimi i M1 për përgjigjet GA.")
    if value.ga_user_id != ga_id:
        raise HTTPException(409, "Lidhja Discord e GA ka ndryshuar; rilexo burimin.")
    if value.captured_at.tzinfo is None or value.window_start.tzinfo is None:
        raise HTTPException(422, "Koha e burimit duhet të ketë zonë kohore.")
    if not now - timedelta(minutes=5) <= value.captured_at <= now + timedelta(seconds=30):
        raise HTTPException(409, "Burimi Discord është i vjetruar.")
    if abs((value.captured_at - value.window_start) - timedelta(days=30)) > timedelta(seconds=1):
        raise HTTPException(422, "Dritarja e burimit duhet të jetë 30 ditë.")
    if any(m.created_at.tzinfo is None or not value.window_start <= m.created_at <= value.captured_at for m in value.messages):
        raise HTTPException(422, "Mesazh jashtë intervalit të burimit.")


def _reply_author_ids(evidence):
    ga_id = evidence["ga_user_id"]
    additional_id = settings.DISCORD_GA_ADDITIONAL_REPLY_USER_ID
    return {ga_id, additional_id} if additional_id else {ga_id}


def requests_with_replies(messages, ga_id, *, additional_id=None):
    """One explicitly addressed message = one request, even with several questions."""
    ga_ids = {ga_id, additional_id} if additional_id else {ga_id}
    by_id = {m["id"]: m for m in messages}
    requests = {}
    for m in by_id.values():
        text = re.sub(r"<@!?\d+>", "", m["content"]).strip()
        mentions_ga = m["mentions_ga"] or (additional_id and additional_id in re.findall(r"<@!?(\d+)>", m["content"]))
        if (m["author_id"] not in ga_ids and mentions_ga and not m.get("reference_id")
                and not m.get("thread_root_id") and (text or m.get("attachments"))):
            requests[m["id"]] = {**m, "reply_id": None}
    for m in sorted(by_id.values(), key=lambda item: int(item["id"])):
        if m["author_id"] not in ga_ids or not (m["content"].strip() or m.get("attachments")):
            continue
        parent = m.get("thread_root_id") or m.get("reference_id")
        seen = {m["id"]}
        while parent and parent not in seen:
            if parent in requests:
                requests[parent]["reply_id"] = m["id"]
                break
            seen.add(parent)
            ancestor = by_id.get(parent, {})
            parent = ancestor.get("thread_root_id") or ancestor.get("reference_id")
    return sorted(requests.values(), key=lambda item: int(item["id"]))


def _without_links(text):
    text = re.sub(r"\[([^\]\n]+)\]\(https?://[^\s)]+\)", r"\1", text)
    return re.sub(r"<?https?://[^\s<>]+>?", "", text).strip()


def _message_time(message):
    return datetime.fromisoformat(message["created_at"])


def _linked_reply_ids(evidence):
    rows = requests_with_replies(
        evidence["messages"], evidence["ga_user_id"], additional_id=settings.DISCORD_GA_ADDITIONAL_REPLY_USER_ID,
    )
    return [row["reply_id"] for row in rows if row["reply_id"]]


def _ga_message_rows(evidence, reply_ids, *, include_context=True, initials_by_user=None, include_details=False):
    from app.services.meetings_report import _initials

    messages = {message["id"]: message for message in evidence["messages"]}
    ga_ids = _reply_author_ids(evidence)
    rows = []
    for reply_id in dict.fromkeys(reply_ids):
        reply = messages.get(reply_id)
        if not reply or reply["author_id"] not in ga_ids:
            continue
        text = _without_links(reply["content"])
        attachments = reply.get("attachments", 0) if include_details else 0
        if not text and not attachments:
            continue
        author, first_sentence = "", ""
        if include_context:
            text = re.sub(r"<@!?\d+>\s*", "", text).strip()
            if not text and not attachments:
                continue
            original = messages.get(reply.get("reference_id") or reply.get("thread_root_id"))
            if original:
                author = " ".join(_without_links(original["author"]).split())
                if initials_by_user is not None and author:
                    author = initials_by_user.get(original["author_id"]) or _initials(author)
                original_text = re.sub(r"<@!?\d+>\s*", "", _without_links(original["content"])).strip()
                first_line = original_text.split("\n", 1)[0].strip()
                first_sentence = re.split(r"(?<=[!?])\s+|(?<!\d\.)(?<=\.)\s+", first_line, maxsplit=1)[0]
                if len(first_sentence) > 240:
                    first_sentence = first_sentence[:239].rsplit(" ", 1)[0] + "…"
        if include_details:
            channel = reply.get("thread_root_id") or evidence["channel_id"]
            files = f'{attachments} https://discord.com/channels/{evidence["guild_id"]}/{channel}/{reply_id}' if attachments else ""
            posted = _message_time(reply).astimezone(report_timezone()).strftime("%d.%m.%Y %H:%M")
            rows.append((author, first_sentence, text, files, posted))
        else:
            rows.append((author, first_sentence, text))
    return rows


def _included_message_ids(evidence, report_day, reply_ids):
    linked_ids = _linked_reply_ids(evidence) if reply_ids is None else reply_ids
    ga_ids = _reply_author_ids(evidence)
    daily_ids = {
        message["id"] for message in evidence["messages"]
        if message["author_id"] in ga_ids
        and _message_time(message).astimezone(report_timezone()).date() == report_day
        and (reply_ids is None or not (message.get("reference_id") or message.get("thread_root_id")))
    }
    return sorted(daily_ids.union(linked_ids), key=int), linked_ids


def _previous_context_body(rows):
    texts = []
    for author, original, text in rows:
        if author:
            context = f"Përgjigje për {author}" + (f" — «{original}»" if original else "")
            text = f"{context}\n{text}"
        texts.append(text)
    return "\n\n".join(texts)


def _render_reply_table(values, *, include_details=False):
    from app.services.after_break_report import _ascii_table

    columns = [*_REPLY_COLUMNS, (GA_FILES_HEADER, 12), ("DATA / ORA", 16)] if include_details else _REPLY_COLUMNS
    return "\n".join(_ascii_table(GA_MESSAGES_CAPTION, columns, values))


def _empty_reply_table(*, include_details=False):
    return _render_reply_table([["-", "", "", EMPTY_REPLY_ROW, "", ""]], include_details=include_details)


def _has_reply(evidence, message_ids):
    selected = set(message_ids)
    return any(
        message["id"] in selected and (message.get("reference_id") or message.get("thread_root_id"))
        for message in evidence["messages"]
    )


def _report_window(day, report, cutoff):
    tz = report_timezone()
    if report == "M1":
        start_day = previous_working_day(day) if day.weekday() == 0 else day - timedelta(days=1)
        start = datetime.combine(start_day, time(16, 30), tz)
    else:
        start = datetime.combine(day, time(8), tz)
    end_of_day = datetime.combine(day, time.max, tz)
    return start, min(cutoff, end_of_day)


def m1_report_cutoff(generated_snapshot: dict | None, sent_at: datetime | None = None) -> datetime:
    generated_at = (generated_snapshot or {}).get("ga_replies_generated_at")
    return datetime.fromisoformat(generated_at) if generated_at else sent_at or datetime.now(timezone.utc)


def render_summary(evidence, captured_at, now, *, day=None, reply_ids=None, initials_by_user=None, window=None,
                   allow_verified_stale=False, include_details=False):
    if not evidence or evidence.get("status") == "UNAVAILABLE":
        return UNAVAILABLE
    stale = now - captured_at > timedelta(minutes=5)
    incomplete_window = bool(window and captured_at < window[1] and allow_verified_stale)
    if stale and not allow_verified_stale:
        return UNAVAILABLE
    if window:
        start, cutoff = window
        ga_ids = _reply_author_ids(evidence)
        message_ids = sorted({message["id"] for message in evidence["messages"]
                              if message["author_id"] in ga_ids
                              and start <= _message_time(message) <= cutoff}, key=int)
        linked_ids = []
    else:
        message_ids, linked_ids = _included_message_ids(evidence, day or captured_at.astimezone(report_timezone()).date(), reply_ids)
    rows = _ga_message_rows(evidence, message_ids, initials_by_user=initials_by_user or {}, include_details=include_details)
    if not rows:
        if stale or incomplete_window or linked_ids or _has_reply(evidence, message_ids) or evidence["status"] == "PARTIAL":
            return UNAVAILABLE
        return _empty_reply_table(include_details=include_details)
    values = [[str(index), *(value.replace("|", "¦") for value in row)] for index, row in enumerate(rows, 1)]
    table = _render_reply_table(values, include_details=include_details)
    if stale or incomplete_window:
        local_capture = captured_at.astimezone(report_timezone())
        return f"{STALE_REPLY_NOTE} {local_capture:%d.%m.%Y %H:%M}.\n\n{table}"
    return table


async def _recipient_initials(db, evidence):
    from app.services.meetings_report import _initials

    authors_by_id = {message["id"]: message["author_id"] for message in evidence["messages"]}
    ga_ids = _reply_author_ids(evidence)
    recipient_ids = {
        authors_by_id[parent]
        for message in evidence["messages"] if message["author_id"] in ga_ids
        if (parent := message.get("reference_id") or message.get("thread_root_id")) in authors_by_id
    }
    if not recipient_ids:
        return {}
    links = await db.execute(select(DiscordLink.discord_user_id, User.full_name).join(
        User, User.id == DiscordLink.user_id,
    ).where(DiscordLink.guild_id == evidence["guild_id"], DiscordLink.enabled.is_(True),
            DiscordLink.discord_user_id.in_(recipient_ids)))
    return {discord_id: _initials(full_name) for discord_id, full_name in links.all() if full_name}


def _upgrade_old_reply_table(body, evidence, initials_by_user):
    from app.services.meetings_report import _initials, _section_report_blocks

    by_display_name = {}
    for message in evidence.get("messages", []):
        author = " ".join(_without_links(message["author"]).split())
        initials = initials_by_user.get(message["author_id"])
        if initials:
            by_display_name.setdefault(author, set()).add(initials)
    rows = next((block["rows"] for block in _section_report_blocks(body) if block["kind"] == "table"), [])
    if not rows:
        return body
    values = []
    for number, author, original, reply in rows:
        author = " ".join(author.split())
        options = by_display_name.get(author, set())
        initials = next(iter(options)) if len(options) == 1 else _initials(author) if author else ""
        values.append([number, initials, original, reply])
    return _render_reply_table(values)


async def _snapshot_for_day(db, day):
    channel_id = settings.DISCORD_GA_REPLIES_CHANNEL_ID
    if settings.DISCORD_GUILD_ID:
        return await db.get(DiscordGaReplySnapshot, (settings.DISCORD_GUILD_ID, channel_id, day))
    # Report-only instances may lack bot settings. Discord channel IDs are globally unique.
    return (await db.execute(select(DiscordGaReplySnapshot).where(
        DiscordGaReplySnapshot.channel_id == channel_id, DiscordGaReplySnapshot.day == day,
    ))).scalar_one_or_none()


async def summary_for_day(db, day, *, report=None, generated_at=None):
    now = datetime.now(timezone.utc)
    row = await _snapshot_for_day(db, day)
    current = day == now.astimezone(report_timezone()).date()
    if row and current:
        try:
            if row.evidence.get("ga_user_id") != await ga_identity(db, guild_id=row.evidence.get("guild_id")):
                row = None
        except HTTPException:
            row = None
    if not row:
        return UNAVAILABLE
    window = _report_window(day, report, generated_at or now) if report else None
    verified_fallback = report in {"M1", "M2"}
    reference = window[1] if verified_fallback else now if current else row.captured_at
    return render_summary(row.evidence, row.captured_at, reference,
                          day=day, initials_by_user=await _recipient_initials(db, row.evidence),
                          window=window, allow_verified_stale=verified_fallback, include_details=verified_fallback)


async def attachment_links_for_report(db, day, report, cutoff, message_id):
    snapshot = await _snapshot_for_day(db, day)
    evidence = snapshot.evidence if snapshot else {}
    ga_ids = _reply_author_ids(evidence) if snapshot else set()
    start, end = _report_window(day, report, cutoff)
    message = next((item for item in evidence.get("messages", [])
                    if item["id"] == message_id and item.get("attachments")
                    and item["author_id"] in ga_ids
                    and start <= _message_time(item) <= end), None)
    if not message:
        raise HTTPException(404, "Mesazhi me bashkëngjitje nuk gjendet në këtë raport.")
    if (day == datetime.now(report_timezone()).date()
            and evidence["ga_user_id"] != await ga_identity(db, guild_id=evidence["guild_id"])):
        raise HTTPException(404, "Mesazhi nuk përputhet me burimin e raportit.")
    channel_id = message.get("thread_root_id") or evidence["channel_id"]
    return await fetch_discord_message_attachments(channel_id, message_id, message["author_id"])


async def fetch_discord_message_attachments(
    channel_id: str, message_id: str, author_id: str, *, bot_token: str | None = None,
) -> list[dict]:
    token = bot_token or settings.DISCORD_BOT_TOKEN
    if not token:
        raise HTTPException(424, {
            "code": "discord_preview_not_configured",
            "message": "Ky server nuk ka të konfiguruar botin e Discord për pamjen paraprake.",
        })
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            response = await client.get(
                f"https://discord.com/api/v10/channels/{channel_id}/messages/{message_id}",
                headers={"Authorization": f"Bot {token}"},
            )
            response.raise_for_status()
            source = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Bashkëngjitjet nuk mund të lexohen nga Discord.") from None
    if (source.get("id") != message_id or source.get("channel_id") != channel_id
            or source.get("author", {}).get("id") != author_id):
        raise HTTPException(404, "Mesazhi nuk përputhet me burimin e raportit.")
    files = []
    for attachment in source.get("attachments", []):
        url = attachment.get("url", "")
        asset = urlsplit(url)
        if (asset.scheme == "https" and asset.netloc in {"cdn.discordapp.com", "media.discordapp.net"}
                and asset.path.startswith(f"/attachments/{channel_id}/")):
            content_type = attachment.get("content_type") or ""
            files.append({"url": url, "filename": attachment["filename"],
                          "image": content_type in {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"}})
    return files


def _saved_reply_table(body):
    from app.services.meetings_report import _section_report_blocks

    if not body.startswith((f"{GA_MESSAGES_CAPTION}:", STALE_REPLY_NOTE)):
        return None
    return next((block for block in _section_report_blocks(body)
                 if block["kind"] == "table" and block["caption"] == f"{GA_MESSAGES_CAPTION}:"), None)


def _without_redundant_empty_reply(section):
    if (section.get("section_key") or section.get("title")) != GA_REPLIES_SECTION_TITLE:
        return section
    body = section.get("body") or ""
    if EMPTY_REPLY_ROW not in body:
        return section
    table = _saved_reply_table(body)
    if not table or not any(row[0].isdigit() and any(row[1:]) for row in table["rows"]):
        return section
    lines = body.splitlines(keepends=True)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cells = [cell.strip() for cell in stripped[1:-1].split("|")]
        if cells[:4] == ["-", "", "", EMPTY_REPLY_ROW] and not any(cells[4:]):
            lines[index] = ""
            if index + 1 < len(lines) and re.fullmatch(r"\+(?:-+\+)+", lines[index + 1].strip()):
                lines[index + 1] = ""
    return {**section, "body": "".join(lines).rstrip("\r\n")}


def _add_saved_reply_details(table, refreshed):
    source = _saved_reply_table(refreshed)
    matches = defaultdict(list)
    if source and GA_FILES_HEADER in source["header"]:
        # Old reports omitted messages containing only files. Restore those
        # too when the saved text still matches the generated table in order.
        saved_comments = [row[1:4] for row in table["rows"] if (row[0], row[3]) != ("-", EMPTY_REPLY_ROW)]
        source_comments = [row[1:4] for row in source["rows"] if row[0].isdigit() and row[3]]
        if saved_comments == source_comments:
            return refreshed
        for row in source["rows"]:
            matches[tuple(row[1:4])].append(row[4:])
    saved_counts = Counter(tuple(row[1:4]) for row in table["rows"])
    values = []
    for row in table["rows"]:
        key = tuple(row[1:4])
        details = matches.get(key, [])
        values.append([*row, *(details[0] if len(details) == saved_counts[key] == 1 else ("", ""))])
    return _render_reply_table(values, include_details=True)


async def refresh_m1_section(db, sections, day, *, refresh_current=True, sent_at=None, generated_snapshot=None):
    return await refresh_ga_reply_section(db, sections, day, report="M1", refresh_current=refresh_current,
                                          sent_at=sent_at, generated_snapshot=generated_snapshot)


async def refresh_ga_reply_section(db, sections, day, *, report=None, refresh_current=True, sent_at=None,
                                   populate_missing=False, generated_snapshot=None):
    sections = [_without_redundant_empty_reply(section) for section in sections]
    if generated_at := (generated_snapshot or {}).get("ga_replies_generated_at"):
        if report not in {"M1", "M2"}:
            return sections
        legacy_monday = (
            report == "M1" and day.weekday() == 0
            and generated_snapshot.get("ga_replies_window_version", 1) < GA_REPLIES_WINDOW_VERSION
        )
        result = []
        for section in sections:
            body = section.get("body") or ""
            if (section.get("section_key") or section.get("title")) == GA_REPLIES_SECTION_TITLE:
                retry = body == UNAVAILABLE or body.startswith(STALE_REPLY_NOTE)
                # The old Sunday cutoff could produce a confirmed empty table on Monday.
                outdated_empty = legacy_monday and body == _empty_reply_table()
                # Older reports could declare an empty window before the bot finished reading it.
                unverified_empty = (
                    refresh_current and not generated_snapshot.get(GA_REPLIES_CAPTURE_VERSION_KEY)
                    and body == _empty_reply_table(include_details=True)
                )
                table = _saved_reply_table(body)
                old_columns = table and table["header"] == [name for name, _ in _REPLY_COLUMNS]
                if retry or outdated_empty or unverified_empty or old_columns:
                    refreshed = await summary_for_day(db, day, report=report, generated_at=datetime.fromisoformat(generated_at))
                    if old_columns and not (outdated_empty or retry):
                        if refreshed != UNAVAILABLE:
                            section = {**section, "body": _add_saved_reply_details(table, refreshed)}
                    elif refreshed != UNAVAILABLE or outdated_empty:
                        section = {**section, "body": refreshed}
            result.append(section)
        return result
    current = refresh_current and day == datetime.now(report_timezone()).date()
    result = []
    for section in sections:
        if (section.get("section_key") or section.get("title")) != GA_REPLIES_SECTION_TITLE:
            result.append(section)
            continue
        body = section.get("body") or ""
        if current:
            body = await summary_for_day(db, day, report=report)
        elif populate_missing and body in {"", "(Ploteso manualisht)", UNAVAILABLE}:
            snapshot = await _snapshot_for_day(db, day)
            evidence = _evidence_until(snapshot.evidence, sent_at) if snapshot else None
            body = render_summary(evidence, snapshot.captured_at, snapshot.captured_at, day=day,
                                  initials_by_user=await _recipient_initials(db, evidence),
                                  window=_report_window(day, report, sent_at or snapshot.captured_at) if report else None,
                                  include_details=report in {"M1", "M2"}) if evidence else UNAVAILABLE
        elif body in {NO_REPLY, LEGACY_NO_REPLY}:
            body = _empty_reply_table()
        elif body.startswith(f"{GA_MESSAGES_CAPTION}:") and f"| {'PËR KË':<19} |" in body:
            snapshot = await _snapshot_for_day(db, day)
            evidence = snapshot.evidence if snapshot else {}
            initials = await _recipient_initials(db, evidence) if evidence else {}
            body = _upgrade_old_reply_table(body, evidence, initials)
        elif (sent_at and report in {"M1", "M2"} and (table := _saved_reply_table(body))
                and table["header"] == [name for name, _ in _REPLY_COLUMNS]):
            refreshed = await summary_for_day(db, day, report=report, generated_at=sent_at)
            if refreshed != UNAVAILABLE:
                body = _add_saved_reply_details(table, refreshed)
        else:
            legacy = body.startswith(("GA është përgjigjur në ", "KONTROLL I PJESSHËM:")) and "Burimi: #det-nga-stafi-per-ga" in body
            can_upgrade = sent_at and not body.startswith(f"{GA_MESSAGES_CAPTION}:")
            if not (legacy or can_upgrade):
                result.append(section)
                continue
            snapshot = await _snapshot_for_day(db, day)
            if not snapshot and legacy:
                body = UNAVAILABLE if LEGACY_REPLY_LINK.search(body) or body.startswith("KONTROLL I PJESSHËM:") else _empty_reply_table()
            elif snapshot:
                evidence = _evidence_until(snapshot.evidence, sent_at)
                old_text = "\n\n".join(text for _, _, text in _ga_message_rows(
                    evidence, _linked_reply_ids(evidence), include_context=False,
                ))
                message_ids, _ = _included_message_ids(evidence, day, None)
                previous_context = _previous_context_body(_ga_message_rows(evidence, message_ids))
                if legacy or body in {UNAVAILABLE, LEGACY_NO_REPLY} or (body and body in {old_text, previous_context}):
                    reply_ids = LEGACY_REPLY_LINK.findall(body) if legacy else None
                    updated = render_summary(evidence, snapshot.captured_at, snapshot.captured_at, day=day,
                                             reply_ids=reply_ids, initials_by_user=await _recipient_initials(db, evidence))
                    if body != UNAVAILABLE or updated != _empty_reply_table():
                        body = updated
        result.append({**section, "body": body})
    return result


def _evidence_until(evidence, sent_at):
    if not sent_at:
        return evidence
    return {**evidence, "messages": [
        message for message in evidence["messages"] if _message_time(message) <= sent_at
    ]}
