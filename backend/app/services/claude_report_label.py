CLAUDE_SOURCE_LABEL = "Nga Claude"
CLAUDE_SOURCE_TOKEN = f"[{CLAUDE_SOURCE_LABEL}]"


def append_claude_source(text: str, from_claude: bool) -> str:
    return f"{text} {CLAUDE_SOURCE_TOKEN}".strip() if from_claude else text


def report_claude_title(task, title: str) -> str:
    return append_claude_source(title, bool(getattr(task, "from_claude", False)))


def claude_source_badge(from_claude: bool) -> str:
    if not from_claude:
        return ""
    return (
        ' <span data-claude-source="true" style="display:inline-block;border:1px solid #7dd3fc;border-radius:10px;'
        'background-color:#e0f2fe;color:#0c4a6e;padding:1px 5px;font-size:10px;'
        f'font-weight:600;white-space:nowrap;">{CLAUDE_SOURCE_LABEL}</span>'
    )
