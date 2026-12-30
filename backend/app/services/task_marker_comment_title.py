"""Keep newly written symbol comments immediately below the task headline."""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import noload

from app.models.ga_note import GaNote
from app.models.plan_note import PlanNote
from app.services.note_markup import NOTE_MARK_TOKEN_RE, parse_marked_note_content

CLAUDE_TASK_NOTE_PREFIX = "Shtuar nga Claude · "


def claude_step_title(title: str) -> str:
    return CLAUDE_TASK_NOTE_PREFIX + title.strip().removeprefix(CLAUDE_TASK_NOTE_PREFIX)


def comment_title_line(comment: str | None) -> str | None:
    text = " ".join((comment or "").split())
    return f"COM: {text}" if text else None


def update_comment_in_title(
    content: str, previous_comment: str | None, comment: str | None, *, keep_history: bool = False,
) -> str:
    """Replace only the matching COM annotation; preserve all other note text.

    Called for a new/changed comment, never when merely reading or changing
    the symbol of an existing comment. Historical comments are not backfilled.
    """
    old_line, new_line = comment_title_line(previous_comment), comment_title_line(comment)
    if old_line == new_line:
        return content
    newline = "\r\n" if "\r\n" in content else "\n"
    lines = content.split(newline)
    if old_line:
        first_comment = len(split_title_comment_block(content)[0]) if keep_history else None
        remaining = []
        carry = ""
        for index, line in enumerate(lines):
            if (keep_history and index != first_comment) or NOTE_MARK_TOKEN_RE.sub("", line).strip() != old_line:
                remaining.append(carry + line)
                carry = ""
                continue
            # Preserve marks that span this line and adjacent note text.
            tokens = list(NOTE_MARK_TOKEN_RE.finditer(line))
            counts = {kind: sum((1 if match.group(1) else -1) for match in tokens
                                if (match.group(1) or match.group(2)).lower() == kind)
                      for kind in ("added", "done")}
            if any(counts.values()):
                carry += "".join(match.group(0) for match in tokens)
        if carry:
            remaining.append(carry)
        lines = remaining
    if new_line and (keep_history or not any(NOTE_MARK_TOKEN_RE.sub("", line).strip() == new_line for line in lines)):
        first = next((index for index, line in enumerate(lines) if NOTE_MARK_TOKEN_RE.sub("", line).strip()), None)
        if first is not None:
            lines.insert(first + 1, new_line)
    return newline.join(lines)


def split_title_comment_block(content: str) -> tuple[list[str], list[str], list[str]]:
    lines = content.splitlines()
    start = next((index + 1 for index, line in enumerate(lines) if NOTE_MARK_TOKEN_RE.sub("", line).strip()), len(lines))
    end = start
    while end < len(lines) and NOTE_MARK_TOKEN_RE.sub("", lines[end]).strip().startswith("COM: "):
        end += 1
    return lines[:start], lines[start:end], lines[end:]


def insert_below_title_comments(title: str, text: str) -> str:
    head, comments, _ = split_title_comment_block(title)
    lines = title.splitlines(keepends=True)
    boundary = sum(map(len, lines[:len(head) + len(comments)]))
    newline = "\r\n" if "\r\n" in title else "\n"
    prefix, suffix = title[:boundary], title[boundary:]
    addition = newline.join(text.splitlines())
    if prefix and not prefix.endswith(("\r", "\n")):
        return prefix + newline + addition
    return prefix + addition + newline + suffix


def attributed_title_lines(content: str) -> list[str]:
    return [line.strip() for line in content.splitlines()
            if NOTE_MARK_TOKEN_RE.sub("", line).lstrip().startswith(CLAUDE_TASK_NOTE_PREFIX)
            or (line.lstrip().startswith(("[[added]]Mira BZ · ", "[[added]]Nga Takimet · "))
                and line.rstrip().endswith("[[/added]]"))]


def claude_task_note_lines(content: str) -> list[str]:
    return [line.strip() for line in content.splitlines()
            if NOTE_MARK_TOKEN_RE.sub("", line).lstrip().startswith(CLAUDE_TASK_NOTE_PREFIX)]


def preserve_claude_task_notes(previous: str, content: str) -> str:
    def point_key(line: str) -> str:
        parsed = parse_marked_note_content(line)
        stamp = re.search(r" \d{2}:\d{2} \d{2}\.\d{2}\s*$", parsed.text)
        text = parsed.text[:stamp.start()] if stamp and any(end == stamp.start() for _, end in parsed.done_ranges) else parsed.text
        text = text.strip().removeprefix(CLAUDE_TASK_NOTE_PREFIX)
        return re.sub(r"^\d+[.)]\s+", "", " ".join(text.split()))

    existing = {point_key(line) for line in claude_task_note_lines(content)}
    missing = [line for line in dict.fromkeys(claude_task_note_lines(previous)) if point_key(line) not in existing]
    return insert_below_title_comments(content, "\n".join(missing)) if missing else content


def add_claude_task_note(title: str, text: str) -> str:
    existing = set(claude_task_note_lines(title))
    additions = dict.fromkeys(
        f"[[added]]{CLAUDE_TASK_NOTE_PREFIX}{' '.join(line.split())}[[/added]]"
        for line in NOTE_MARK_TOKEN_RE.sub("", text).splitlines()
        if line.strip()
    )
    missing = [line for line in additions if line not in existing]
    return insert_below_title_comments(title, "\n".join(missing)) if missing else title


def annotate_claude_insertions(previous: str, content: str) -> str:
    """Attribute Claude's additions and keep the heading comments together."""
    def plain_line(line: str) -> str:
        return NOTE_MARK_TOKEN_RE.sub("", line).strip().removeprefix(CLAUDE_TASK_NOTE_PREFIX)

    previous_heading, previous_comment_block, previous_body = split_title_comment_block(previous)
    current_heading, _, _ = split_title_comment_block(content)
    old_lines = previous.splitlines()[len(previous_heading):]
    lines = content.splitlines(keepends=True)
    heading = lines[:len(current_heading)]
    lines = lines[len(current_heading):]

    def match_key(line: str) -> str:
        # Inserting a numbered point often renumbers the rest of the list.
        return re.sub(r"^\d+[.)]\s+", "", " ".join(plain_line(line).split()))

    old_text = [match_key(line) for line in old_lines]
    new_text = [match_key(line) for line in lines]
    previous_comments = Counter(line for line in old_text if line.startswith("COM: "))
    seen_comments = Counter()
    duplicates = set()
    movable_points = set()
    # Moving or removing a line enclosed by a mark that spans multiple
    # lines could move the mark onto unrelated text.
    active_marks = Counter()
    standalone = []
    for line in lines:
        starts_inside_mark = any(active_marks.values())
        for match in NOTE_MARK_TOKEN_RE.finditer(line):
            kind = (match.group(1) or match.group(2)).lower()
            active_marks[kind] = max(0, active_marks[kind] + (1 if match.group(1) else -1))
        standalone.append(not starts_inside_mark and not any(active_marks.values()))
    old_occurrences = Counter(old_text)
    new_occurrences = Counter(new_text) - old_occurrences
    previously_attributed = {
        key for key, line in zip(old_text, old_lines)
        if NOTE_MARK_TOKEN_RE.sub("", line).lstrip().startswith(CLAUDE_TASK_NOTE_PREFIX)
    }
    previous_leading_points = set()
    for line in previous_body if previous_comment_block else ():
        if not NOTE_MARK_TOKEN_RE.sub("", line).lstrip().startswith(CLAUDE_TASK_NOTE_PREFIX):
            break
        previous_leading_points.add(match_key(line))
    for operation, old_start, old_end, start, end in SequenceMatcher(
        None, old_text, new_text, autojunk=False,
    ).get_opcodes():
        for index in range(start, end):
            key = new_text[index]
            if key.startswith("COM: "):
                seen_comments[key] += 1
                if seen_comments[key] > max(1, previous_comments[key]) and standalone[index]:
                    duplicates.add(index)
                continue
            if not key:
                continue
            # A single replace block can include both edits and adjacent additions.
            # Leave revisions of an existing line unmarked.
            is_new_point = operation in ("insert", "replace") and bool(new_occurrences[key])
            if is_new_point:
                if operation == "replace":
                    # Compare aligned positions from either end, so a large pasted
                    # list doesn't require pairwise comparisons of every line.
                    positions = {old_start + index - start, old_end - (end - index)}
                    if any(
                        old_start <= pos < old_end and old_text[pos]
                        and SequenceMatcher(None, old_text[pos][:512], new_text[index][:512]).ratio() >= 0.75
                        for pos in positions
                    ):
                        continue
                new_occurrences[new_text[index]] -= 1
            elif not (
                # Moving a point around a comment can turn an equal opcode
                # into an insert even when the point itself is unchanged.
                (old_occurrences[key] == 1 and key in previously_attributed)
                or (
                    operation == "equal" and NOTE_MARK_TOKEN_RE.sub(
                        "", old_lines[old_start + index - start],
                    ).lstrip().startswith(CLAUDE_TASK_NOTE_PREFIX)
                )
            ):
                continue
            raw = lines[index].rstrip("\r\n")
            if standalone[index] and (is_new_point or key in previous_leading_points):
                movable_points.add(index)
            if NOTE_MARK_TOKEN_RE.sub("", raw).lstrip().startswith(CLAUDE_TASK_NOTE_PREFIX):
                continue
            lines[index] = f"[[added]]{CLAUDE_TASK_NOTE_PREFIX}{raw.strip()}[[/added]]{lines[index][len(raw):]}"

    # Treat new Claude points as additions to the body even if the client
    # submitted them between two comments directly under the title.
    comments = []
    body_start = len(lines)
    for index, line in enumerate(lines):
        if index in duplicates:
            continue
        if new_text[index].startswith("COM: "):
            comments.append(line)
        elif index not in movable_points:
            body_start = index
            break
    moved = movable_points if comments else {index for index in movable_points if index < body_start}
    points = [lines[index] for index in sorted(moved)]
    ordered = heading + comments + points + [
        line for index, line in enumerate(lines[body_start:], start=body_start)
        if index not in duplicates and index not in moved
    ]
    # A moved final line may have had no line ending in the submitted text.
    newline = "\r\n" if "\r\n" in content else "\n"
    result = "".join(line if line.endswith(("\r", "\n")) else line + newline for line in ordered)
    return result if content.endswith(("\r", "\n")) else result.removesuffix(newline)


def preserve_title_comment_block(previous: str, content: str) -> str:
    _, comments, _ = split_title_comment_block(previous)
    if not comments:
        return content
    head, incoming, tail = split_title_comment_block(content)
    remaining = incoming.copy()
    missing = False
    for line in comments:
        if line in remaining:
            remaining.remove(line)
        else:
            missing = True
    if not missing:
        return content
    newline = "\r\n" if "\r\n" in content else "\n"
    return newline.join([*head, *comments, *remaining, *tail]) + (newline if content.endswith(newline) else "")


def task_comment_history(title: str, active_comment: str | None) -> list[str]:
    _, lines, _ = split_title_comment_block(title)
    comments = [NOTE_MARK_TOKEN_RE.sub("", line).strip() for line in lines]
    current = comment_title_line(active_comment)
    if comments and comments[0] == current:
        comments = comments[1:]
    return [line.removeprefix("COM: ") for line in comments]


async def sync_comment_title(db, tasks, previous_comment, comment, *, source_note=None, update_notes=True):
    if comment_title_line(previous_comment) == comment_title_line(comment):
        return
    for task in tasks:
        task.title = update_comment_in_title(task.title, previous_comment, comment)
    if not update_notes:
        return
    for model, origin in ((GaNote, "ga_note_origin_id"), (PlanNote, "plan_note_origin_id")):
        ids = {getattr(task, origin, None) for task in tasks} - {None}
        if source_note is not None and isinstance(source_note, model):
            ids.add(source_note.id)
        if not ids:
            continue
        notes = (await db.execute(select(model).options(noload(model.attachments)).where(model.id.in_(ids)))).scalars().all()
        for note in notes:
            # Knowledge text has its own meaning; its task still gets COM.
            if getattr(note, "knowledge_type", None) in ("PROMPT", "DEFINITION", "REGULATION"):
                continue
            note.content = update_comment_in_title(note.content, previous_comment, comment)
