"""Compact email-backed PX Notes and read the original without altering notes."""

import re
from html import escape
from email.utils import parseaddr
from urllib.parse import urlsplit


PX_EU_NOTE_ORIGIN = "PX_EU_MAIL"
HF_NOTE_ORIGIN = "HF_MAIL"
_PREFIXES = {
    "INFO_PX_MAIL": "EM INFO PX",
    "IT_MAIL": "EM IT",
    HF_NOTE_ORIGIN: "EM HF",
    PX_EU_NOTE_ORIGIN: "EM PX EU",
    "GMAIL": "EM GMAIL",
}
EMAIL_NOTE_ORIGINS = tuple(_PREFIXES)
EMAIL_NOTE_ICON = "\u2709\ufe0e"
EMAIL_NOTE_COLOR = "#14532D"
DISCORD_MAIL_DOMAINS = ("discord.com", "m.discord.com", "discordapp.com")
DISCORD_MENTION_SUBJECT = "mentioned you in"
_MAIL_WEB_HOSTS = {
    "outlook.office.com", "outlook.office365.com", "outlook.live.com", "outlook.cloud.microsoft",
    "mail.google.com", "mail.yandex.com", "mail.yandex.ru", "mail.ya.ru",
}
_MANUAL_EMAIL_LINK = re.compile(r"^Email origjinal:\s*(\S+)\s*$", re.IGNORECASE)
_INTERNET_MESSAGE_ID = re.compile(r"<[!-;=?-~]+@[!-;=?-~]+>")
_EMAIL_TITLE = re.compile(r"^(EM (?:INFO PX|IT|HF|PX EU|GA|GMAIL)):\s*\d{1,2}:\d{2}(?:[ \t]+(.+))?$", re.IGNORECASE)
_EMAIL_NOTE_PREFIX = re.compile(r"^EM(?:\s*:\s*|\s+)(?:INFO\s+PX|IT|HF|PX\s+EU|GA|GMAIL)\s*[:-]", re.I)
_LEGACY_HEADER = re.compile(
    r"^(EM INFO PX|EM IT|EM HF|EM PX EU) - (?P<subject>[^\r\n]*)\r?\nDërguesi: (?P<sender>[^\r\n]*)"
    r"|^EM: GMAIL: (?P<gmail_subject>[^\r\n]*)\r?\nDërguesi: (?P<gmail_sender>[^\r\n]*)"
)


def legacy_email(content: str) -> tuple[str, str, str] | None:
    match = _LEGACY_HEADER.match(content)
    if match is None:
        return None
    subject = match["subject"] if match["subject"] is not None else match["gmail_subject"]
    sender = match["sender"] if match["sender"] is not None else match["gmail_sender"]
    return subject, sender, content[match.end():].lstrip("\r\n")


def is_discord_mention_email(subject: str | None, sender: str | None) -> bool:
    address = parseaddr(sender or "")[1].casefold()
    domain = address.rpartition("@")[2]
    normalized_subject = " ".join((subject or "").casefold().split())
    return bool(address and domain in DISCORD_MAIL_DOMAINS and
                f" {DISCORD_MENTION_SUBJECT} " in f" {normalized_subject} ")


def is_discord_mention_note(note) -> bool:
    if getattr(note, "knowledge_type", None) not in EMAIL_NOTE_ORIGINS:
        return False
    metadata = getattr(note, "email_metadata", None) or {}
    subject, sender = metadata.get("subject"), metadata.get("sender")
    if not (subject and sender) and (original := legacy_email(note.content or "")):
        subject, sender = subject or original[0], sender or original[1]
    return is_discord_mention_email(subject, sender)


def format_email_title(prefix: str, label: str) -> str:
    name = " ".join(label.replace("|", "｜").split()).upper()
    return f"{prefix.upper()}: 08:00 {name}".rstrip()


def email_title_from_content(content: str) -> str | None:
    first_line = content.lstrip().split("\n", 1)[0].strip()
    match = _EMAIL_TITLE.fullmatch(first_line)
    return format_email_title(match[1], match[2] or "") if match else None


def is_email_note_content(content: str | None) -> bool:
    return bool(_EMAIL_NOTE_PREFIX.match((content or "").lstrip()))


def email_note_kind(content: str, subject: str = "") -> str:
    heading = content.lstrip().split("\n", 1)[0]
    title = _EMAIL_NOTE_PREFIX.sub("", heading, count=1)
    title = re.sub(r"^\s*\d{1,2}:\d{2}\s*", "", title)
    # Compact report rows carry the original subject after the saved heading.
    candidates = (subject, title.partition(" · ")[0], title.split(" · ")[1] if " · " in title else "")
    for candidate in candidates:
        if match := re.match(r"\s*(fwd?|wg|re|aw)\s*:", candidate, re.I):
            return "Reply" if match[1].lower() in {"re", "aw"} else "Forward"
    return ""


def email_note_html(content: str, rendered: str, *, subject: str = "", is_email: bool = False, kind: str | None = None) -> str:
    if not is_email and not is_email_note_content(content):
        return rendered
    kind = email_note_kind(content, subject) if kind is None else kind
    label = f'<div style="font-size:11px;">{escape(kind)}</div>' if kind else ""
    return (
        f'<div role="img" aria-label="Email" style="color:{EMAIL_NOTE_COLOR};font-size:24px;line-height:1;">'
        f'{EMAIL_NOTE_ICON}</div><div data-px-email-note-text="true">{rendered}</div>{label}'
    )


def email_note_lines(content: str, lines: list[str]) -> list[str]:
    if not is_email_note_content(content):
        return lines
    kind = email_note_kind(content)
    return [EMAIL_NOTE_ICON, *lines, *([kind] if kind else [])]


def draw_email_note_icon(draw, x, y, *, prominent: bool = False) -> None:
    if prominent:
        draw.rounded_rectangle((x, y, x + 39, y + 37), radius=7, fill=EMAIL_NOTE_COLOR, outline="white", width=2)
        draw.rectangle((x + 7, y + 10, x + 32, y + 27), outline="white", width=2)
        draw.line((x + 8, y + 11, x + 20, y + 21, x + 31, y + 11), fill="white", width=2)
    else:
        draw.rectangle((x, y + 2, x + 19, y + 15), outline=EMAIL_NOTE_COLOR, width=2)
        draw.line((x + 1, y + 3, x + 10, y + 10, x + 18, y + 3), fill=EMAIL_NOTE_COLOR, width=2)


def format_email_note_docx(cell, kind: str, *, size: int = 16) -> None:
    from docx.shared import Pt, RGBColor

    paragraph = cell.paragraphs[0]
    first_run = next(iter(paragraph.runs), None)
    icon = paragraph.add_run(EMAIL_NOTE_ICON + "\n")
    icon.font.name = "Segoe UI Symbol"
    icon.font.size = Pt(size)
    icon.font.color.rgb = RGBColor.from_string(EMAIL_NOTE_COLOR[1:])
    if first_run is not None:
        first_run._element.addprevious(icon._element)
    if kind:
        label = cell.paragraphs[-1].add_run("\n" + kind)
        label.font.size = Pt(8)


def email_note_xlsx(content: str, kind: str):
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont

    icon = EMAIL_NOTE_ICON + "\n"
    suffix = "\n" + kind if kind else ""
    return CellRichText(
        TextBlock(InlineFont(rFont="Segoe UI Symbol", sz=16, color=f"FF{EMAIL_NOTE_COLOR[1:]}"), icon),
        content[:32767 - len(icon) - len(suffix)] + suffix,
    )


def original_email_url(value: str | None) -> str | None:
    if not value or any(character.isspace() for character in value) or "\\" in value:
        return None
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.netloc.lower() in _MAIL_WEB_HOSTS:
            return value
    except ValueError:
        pass
    return None


def manual_original_email_url(content: str) -> str | None:
    link = _MANUAL_EMAIL_LINK.fullmatch(content.rstrip().rsplit("\n", 1)[-1].strip())
    return original_email_url(link[1]) if link else None


def internet_message_id(value: str | None) -> str | None:
    value = (value or "").strip()
    return value if len(value) <= 998 and _INTERNET_MESSAGE_ID.fullmatch(value) else None


def email_preview(note, *, include_outlook: bool = False) -> dict[str, str] | None:
    origin = getattr(note, "knowledge_type", None)
    prefix = _PREFIXES.get(origin)
    if not prefix:
        return None
    content = (note.content or "").lstrip()
    metadata = getattr(note, "email_metadata", None) or {}
    original = legacy_email(content)
    subject = metadata.get("subject") or (original[0] if original else "")
    heading, _, details = content.partition("\n")
    saved_title = metadata.get("title") or heading.strip()
    formatted = _EMAIL_TITLE.fullmatch(saved_title)
    # Structured notes store the summary and numbered steps under the title.
    # Legacy imports store the original message in that position instead.
    summary = details.strip() if not original and email_title_from_content(heading) else ""
    note_url = manual_original_email_url(summary)
    if note_url:
        summary = summary.rpartition("\n")[0].strip()
    source_url = None if origin == HF_NOTE_ORIGIN else original_email_url(metadata.get("original_email_url")) or note_url
    outlook = {}
    if origin != HF_NOTE_ORIGIN and include_outlook and (message_id := internet_message_id(metadata.get("internet_message_id"))):
        if mailbox := metadata.get("mailbox"):
            outlook = {"internet_message_id": message_id, "mailbox": mailbox}
    return {
        "id": str(note.id),
        "title": format_email_title(prefix, (formatted[2] if formatted else None) or subject),
        "subject": subject,
        "sender": metadata.get("sender") or (original[1] if original else ""),
        **({"summary": summary} if summary else {}),
        **({"original_email_url": source_url} if source_url else {}),
        **outlook,
    }


def email_preview_text(preview: dict[str, str]) -> str:
    return " · ".join(" ".join(preview[key].replace("|", "｜").split()) for key in ("title", "subject", "sender") if preview.get(key))
