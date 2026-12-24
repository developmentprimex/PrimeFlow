import re


CLAUDE_SOURCE_LABEL = "Nga Claude"
CLAUDE_SOURCE_TOKEN = f"[{CLAUDE_SOURCE_LABEL}]"
CLAUDE_NOTE_UNREAD_TOKEN = "[Nga Claude · E palexuar]"
CLAUDE_NOTE_READ_TOKEN = "[Nga Claude · E lexuar]"


def append_claude_source(text: str, from_claude: bool) -> str:
    return f"{text} {CLAUDE_SOURCE_TOKEN}".strip() if from_claude else text


def report_claude_title(task, title: str) -> str:
    return append_claude_source(title, bool(getattr(task, "from_claude", False)))


def claude_note_token(read: bool) -> str:
    return CLAUDE_NOTE_READ_TOKEN if read else CLAUDE_NOTE_UNREAD_TOKEN


def claude_source_badge(from_claude: bool, *, read: bool | None = None) -> str:
    if not from_claude:
        return ""
    label = CLAUDE_SOURCE_LABEL if read is None else claude_note_token(read)[1:-1]
    return _badge(label, read)


def _badge(label: str, read: bool | None = None) -> str:
    border, background, color = ("#fdba74", "#fff7ed", "#7c2d12") if read else ("#fb923c", "#ffedd5", "#7c2d12")
    return (
        f' <span data-claude-source="true" style="display:inline-block;border:1px solid {border};border-radius:10px;'
        f'background-color:{background};color:{color};padding:1px 5px;font-size:10px;'
        f'font-weight:700;white-space:nowrap;print-color-adjust:exact;">{label}</span>'
    )


def claude_point_icons(value: str) -> str:
    return re.sub(r"(?m)^Shtuar nga Claude · ([^\r\n]+)", r"\1 ✳", value)


def render_claude_report_badges(html: str) -> str:
    if "Shtuar nga Claude · " in html:
        icon = _badge("✳").replace("<span ", '<span role="img" title="Shtuar nga Claude" aria-label="Shtuar nga Claude" ')
        html = re.sub(r"(^|>|\n)Shtuar nga Claude · ([^<\r\n]+)",
                      lambda m: m[1] + m[2] + icon, html)
    return (html
            .replace(CLAUDE_NOTE_READ_TOKEN, claude_source_badge(True, read=True))
            .replace(CLAUDE_NOTE_UNREAD_TOKEN, claude_source_badge(True, read=False))
            .replace(CLAUDE_SOURCE_TOKEN, claude_source_badge(True)))
