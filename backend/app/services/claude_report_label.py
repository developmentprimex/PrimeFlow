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
    border, background, color = ("#cbd5e1", "#f8fafc", "#334155") if read else ("#7dd3fc", "#e0f2fe", "#0c4a6e")
    label = CLAUDE_SOURCE_LABEL if read is None else claude_note_token(read)[1:-1]
    return (
        f' <span data-claude-source="true" style="display:inline-block;border:1px solid {border};border-radius:10px;'
        f'background-color:{background};color:{color};padding:1px 5px;font-size:10px;'
        f'font-weight:600;white-space:nowrap;">{label}</span>'
    )


def render_claude_report_badges(html: str) -> str:
    return (html.replace(CLAUDE_NOTE_READ_TOKEN, claude_source_badge(True, read=True))
            .replace(CLAUDE_NOTE_UNREAD_TOKEN, claude_source_badge(True, read=False))
            .replace(CLAUDE_SOURCE_TOKEN, claude_source_badge(True)))
