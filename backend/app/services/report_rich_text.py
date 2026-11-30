"""Rich note runs shared by reporting-point email and native exports."""
from __future__ import annotations

import html
import re
from difflib import SequenceMatcher
from app.services.note_markup import MarkedText, parse_marked_note_content


def project_title_strikes(display: str, source: str | None, *, first_line_only: bool = False) -> str:
    """Carry strike ranges through a report's title cleanup and prefixes."""
    if not source or "[done]]" not in source.lower():
        return display
    parsed = parse_marked_note_content(source)
    if not parsed.done_ranges:
        return display
    # Reports collapse whitespace and may replace a table delimiter.
    text = parsed.text
    offset = 0
    if first_line_only:
        stripped = text.lstrip()
        offset = len(text) - len(stripped)
        text = next(iter(stripped.splitlines()), "")
    positions = [offset + match.start() for match in re.finditer(r"\s+|\S", text)]
    normalized = "".join(
        " " if parsed.text[index].isspace() else parsed.text[index].replace("|", "¦")
        for index in positions
    )
    comparable = display.replace("|", "¦")
    mask = [False] * len(display)
    for source_start, display_start, length in SequenceMatcher(None, normalized, comparable, autojunk=False).get_matching_blocks():
        for offset in range(length):
            position = positions[source_start + offset]
            mask[display_start + offset] = any(start <= position < end for start, end in parsed.done_ranges)
    parts = []
    cursor = 0
    for match in re.finditer("1+", "".join("1" if done else "0" for done in mask)):
        start, end = match.span()
        selected = display[start:end]
        if not selected.strip():
            continue
        parts.extend((display[cursor:start], "[[done]]", selected, "[[/done]]"))
        cursor = end
    parts.append(display[cursor:])
    return "".join(parts)


def following_struck_title_lines(source: str | None, *, after: int) -> list[str]:
    if not source or "[done]]" not in source.lower():
        return []
    parsed = parse_marked_note_content(source)
    result = []
    for match in re.finditer(r"[^\r\n]+", parsed.text):
        if match.start() <= after or not match.group().strip():
            continue
        parts = _title_line_runs(parsed, match.start(), match.end())
        if any(part.get("strike") for part in parts):
            fragment = _serialize_strike_runs(parts)
            result.append(project_title_strikes(re.sub(r"\s+", " ", match.group()).strip(), fragment))
    return result


def _title_line_runs(parsed: MarkedText, start: int, end: int) -> list[dict]:
    parts = []
    cursor = start
    for left, right in parsed.done_ranges:
        left, right = max(left, start), min(right, end)
        if right <= left:
            continue
        if cursor < left:
            parts.append({"text": parsed.text[cursor:left]})
        parts.append({"text": parsed.text[left:right], "strike": True})
        cursor = right
    if cursor < end:
        parts.append({"text": parsed.text[cursor:end]})
    return parts


def _serialize_strike_runs(parts: list[dict]) -> str:
    return "".join(f"[[done]]{part['text']}[[/done]]" if part.get("strike") else part["text"] for part in parts)


def mark_wrapped_title_lines(value: str, lines: list[str]) -> list[str]:
    if "[done]]" not in value:
        return lines
    parsed = parse_marked_note_content(value)
    normalized = re.sub(r"\s+", " ", parsed.text)
    marked = project_title_strikes(normalized, value)
    return [_serialize_strike_runs(line) for line in wrapped_runs(marked_note_runs(marked), tuple(lines))]


def marked_note_runs(content: str | None) -> list[dict]:
    parsed = parse_marked_note_content(content)
    boundaries = sorted({0, len(parsed.text), *(pos for pair in (*parsed.done_ranges, *parsed.added_ranges) for pos in pair)})
    runs = []
    for start, end in zip(boundaries, boundaries[1:]):
        done = any(a <= start and end <= b for a, b in parsed.done_ranges)
        added = any(a <= start and end <= b for a, b in parsed.added_ranges)
        style = {"strike": True, "fill": "#DBEAFE", "color": "#064E3B"} if done and added else (
            {"fill": "#BFDBFE", "color": "#172554"} if added else
            {"strike": True, "fill": "#D1FAE5", "color": "#065F46"} if done else {})
        runs.append({"text": parsed.text[start:end], **style})
    return runs


def runs_html(runs: list[dict]) -> str:
    parts = []
    for run in runs:
        text = html.escape(run["text"]).replace("\n", "<br>")
        style = ";".join(value for value in (
            f"background:{run['fill']}" if run.get("fill") else "",
            f"color:{run['color']}" if run.get("color") else "",
            "text-decoration:line-through;text-decoration-thickness:2px" if run.get("strike") else "",
        ) if value)
        parts.append(f'<span style="{style}">{text}</span>' if style else text)
    return "".join(parts)


def wrapped_runs(runs: list[dict], lines: tuple[str, ...]) -> list[list[dict]]:
    """Apply marks to the existing measured wrapping, including skipped spaces."""
    expanded, column = [], 0
    for run in runs:
        chars = []
        for char in run["text"]:
            if char == "\t":
                spaces = 4 - column % 4
                chars.append(" " * spaces)
                column += spaces
            else:
                chars.append(char)
                column = 0 if char in "\r\n" else column + 1
        expanded.append({**run, "text": "".join(chars)})
    text = "".join(run["text"] for run in expanded)
    ranges, offset = [], 0
    for run in expanded:
        ranges.append((offset, offset + len(run["text"]), run))
        offset += len(run["text"])
    cursor, result = 0, []
    for line in lines:
        start = text.find(line, cursor) if line else cursor
        if start < 0:
            raise ValueError("Rich report text does not match wrapped lines")
        end = start + len(line)
        result.append([{**run, "text": text[max(start, a):min(end, b)]}
                       for a, b, run in ranges if b > start and a < end])
        cursor = end + (1 if not line and text[cursor:cursor + 1] == "\n" else 0)
    return result
