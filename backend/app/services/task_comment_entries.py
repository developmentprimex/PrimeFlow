"""Attributed task comments for MCP task and agenda results."""
import re
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import Text, cast, column, func, select, true
from sqlalchemy.dialects.postgresql import ARRAY

from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink, DiscordReminder
from app.models.discord_m2_question import DiscordM2Question
from app.models.discord_m3_question import DiscordM3Question
from app.models.morning_report_draft import MorningReportDraft
from app.models.task import Task
from app.models.task_marker_comment_inbox import TaskMarkerCommentInbox as Inbox
from app.models.task_plan_feedback import TaskPlanFeedback
from app.models.task_user_comment import TaskUserComment
from app.models.user import User
from app.services.ga_discord_mentions import initials
from app.services.ga_identity import is_ga_user

TASK_ACTIONS = {
    "GA_ASSISTANT_COMMENT": "ga",
    "task.discord_m2_comment": "m2",
    "task.discord_m2_answer": "m2",
    "discord.m3_answer": "m3",
}
REPORT_KEYS = {
    "m2_reporting_points": ("m2", ("delivery", "postponed_comment", "unfinished_comment", "pm_comment", "progress_comment")),
    "m3_reporting_points": ("m3", ("untouched_comment",)),
}
M1_FEEDBACK = "task_feedback_overrides"
MIRROR_HEADER = re.compile(r"^(1H|M2|M3) \d{2}\.\d{2}\.\d{4} [·—] ")


def parse_time(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def load_task_comment_entries(db, task_ids):
    ids = list(dict.fromkeys(task_ids))
    if not ids:
        return {}
    entries = defaultdict(list)
    known = defaultdict(list)
    seen = defaultdict(set)

    def add(task_id, user, at, text, source, *, saved_initials=None, saved_name=None):
        if not isinstance(text, str) or not (text := text.strip()):
            return
        name = (user.full_name or user.username) if user else saved_name
        stamp = parse_time(at)
        author = {"name": name, "initials": saved_initials or (initials(name) if name else None)}
        key = (user.id if user else (saved_name, saved_initials), stamp, text, source)
        if key in seen[task_id]:
            return
        seen[task_id].add(key)
        entries[task_id].append({"author": author, "at": stamp.isoformat() if stamp else None,
                                 "text": text, "source": source})
        if user:
            known[task_id, user.id].append((source, text))

    audit_rows = (await db.execute(select(AuditLog, User).outerjoin(User, User.id == AuditLog.actor_user_id).where(
        AuditLog.entity_id.in_(ids), AuditLog.action.in_(TASK_ACTIONS),
        AuditLog.entity_type.in_(("task", "ga_assistant")),
    ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()))).all()
    ga_additions = defaultdict(list)
    for log, user in audit_rows:
        source = TASK_ACTIONS[log.action]
        value = (log.after or {}).get("comment")
        if source == "ga":
            if user and isinstance(value, str) and value.strip():
                ga_additions[log.entity_id, user.id].append((log.created_at, value.strip()))
        else:
            add(log.entity_id, user, log.created_at, value, source)

    for model, source in ((DiscordM2Question, "m2"), (DiscordM3Question, "m3")):
        replies = (await db.execute(select(model, User).join(DiscordLink, DiscordLink.id == model.link_id)
                                    .join(User, User.id == DiscordLink.user_id)
                                    .where(model.task_id.in_(ids), model.comment.is_not(None)))).all()
        for row, user in replies:
            if (source, row.comment.strip()) not in known[row.task_id, user.id]:
                add(row.task_id, user, row.answered_at, row.comment, source)

    feedback = (await db.execute(select(TaskPlanFeedback, User).join(User, User.id == TaskPlanFeedback.user_id)
                                 .where(TaskPlanFeedback.task_id.in_(ids), TaskPlanFeedback.comment.is_not(None)))).all()
    for row, user in feedback:
        add(row.task_id, user, row.updated_at, row.comment, "m1")

    feedback_keys = {f"{group} TASKS:{task_id}": task_id for group in ("GA", "HV", "DV") for task_id in ids}
    overrides = MorningReportDraft.generated_snapshot[M1_FEEDBACK]
    saved_comments = []
    for snapshot, in (await db.execute(select(overrides).where(
        overrides.has_any(cast(list(feedback_keys), ARRAY(Text))),
    ))).all():
        for key, value in snapshot.items():
            if key in feedback_keys and isinstance(value, dict) and value.get("comment"):
                saved_comments.append((feedback_keys[key], value))
    if saved_comments:
        names_by_initials = defaultdict(set)
        for name, username in (await db.execute(select(User.full_name, User.username))).all():
            label = name or username
            if label:
                names_by_initials[initials(label)].add(label)
        for task_id, value in saved_comments:
            by = value.get("comment_by", value.get("updated_by"))
            names = names_by_initials.get(by, set())
            name = value.get("comment_author_name") or (next(iter(names)) if len(names) == 1 else None)
            add(task_id, None, value.get("comment_updated_at", value.get("updated_at")),
                value["comment"], "m1", saved_initials=by, saved_name=name)

    report_keys = {
        f"{prefix}:{task_id}": (task_id, source)
        for source, prefixes in REPORT_KEYS.values() for prefix in prefixes for task_id in ids
    }
    report_rows = (await db.execute(select(AuditLog, User).outerjoin(User, User.id == AuditLog.actor_user_id).where(
        AuditLog.entity_type.in_(REPORT_KEYS), AuditLog.action == "SAVE_ANSWERS",
        AuditLog.after.has_any(cast(list(report_keys), ARRAY(Text))),
    ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()))).all()
    report_seen = set()
    for log, user in report_rows:
        for key, value in (log.after or {}).items():
            if key not in report_keys or (log.before or {}).get(key) == value:
                continue
            version = (log.entity_type, log.entity_id, key)
            if version in report_seen:
                continue
            report_seen.add(version)
            task_id, source = report_keys[key]
            add(task_id, user, log.created_at, value, source)

    items = func.jsonb_array_elements(DiscordReminder.one_h_report["tasks"]).table_valued(
        column("value", DiscordReminder.one_h_report.type),
    ).lateral()
    ids_by_text = {str(task_id): task_id for task_id in ids}
    one_h = (await db.execute(select(items.c.value, User).select_from(DiscordReminder)
        .join(DiscordLink, DiscordLink.id == DiscordReminder.link_id).join(User, User.id == DiscordLink.user_id)
        .join(items, true()).where(items.c.value["id"].astext.in_(ids_by_text)))).all()
    for item, user in one_h:
        for event in item.get("history") or []:
            if event.get("kind") == "ANSWER":
                add(ids_by_text[item["id"]], user, event.get("at"), event.get("answer"), "1h")

    current = select(Inbox.author_id, Inbox.updated_at).where(
        Inbox.task_id == Task.id, Inbox.comment == func.btrim(Task.one_h_marker_comment),
        Inbox.marker == func.coalesce(Task.one_h_marker, ""),
    ).order_by(Inbox.updated_at.desc(), Inbox.id).limit(1).lateral()
    marker_rows = (await db.execute(select(Task.id, Task.one_h_marker_comment, current.c.updated_at, User)
        .select_from(Task).outerjoin(current, true()).outerjoin(User, User.id == current.c.author_id)
        .where(Task.id.in_(ids), Task.one_h_marker_comment.is_not(None), Task.marker_discussed_at.is_(None)))).all()
    for task_id, value, at, user in marker_rows:
        add(task_id, user, at, value, "1h")

    personal_rows = (await db.execute(select(TaskUserComment, User).join(User, User.id == TaskUserComment.user_id)
                                      .where(TaskUserComment.task_id.in_(ids)))).all()
    for row, user in personal_rows:
        value = (row.comment or "").strip()
        for at, addition in ga_additions[row.task_id, user.id]:
            if value == addition or value.endswith("\n\n" + addition):
                add(row.task_id, user, at, addition, "ga")
                value = value[:-len(addition)].rstrip()
        parts = split_personal_comment(value, known[row.task_id, user.id])
        for source, body in parts:
            add(row.task_id, user, row.updated_at, body, source or ("ga" if is_ga_user(user) else "task"))

    for comments in entries.values():
        comments.sort(key=lambda entry: (parse_time(entry["at"]) or datetime.min.replace(tzinfo=timezone.utc),
                                         entry["source"], entry["author"]["name"] or "", entry["text"]), reverse=True)
    return dict(entries)


def split_personal_comment(value, known):
    """Drop a copied report block only when the original attributed entry is available."""
    blocks = []
    for paragraph in value.split("\n\n"):
        match = MIRROR_HEADER.match(paragraph)
        if match or not blocks:
            blocks.append((match[1].lower() if match else None, paragraph))
        else:
            source, text = blocks[-1]
            blocks[-1] = source, text + "\n\n" + paragraph
    return [
        (source, text) for source, text in blocks
        if not (source and any(origin == source and (
            text.endswith("\n" + original) or "\n" + original + "\nAfati i planifikuar:" in text
            or "\n" + original + "\nVazhdimi:" in text
        ) for origin, original in known))
    ]
