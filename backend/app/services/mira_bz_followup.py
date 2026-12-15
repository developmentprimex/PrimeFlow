"""Track actual task changes and carry acknowledgements into the next 1H."""

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, or_, select, update

from app.config import settings
from app.db import SessionLocal
from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink
from app.models.discord_voice_meeting import DiscordVoiceMeeting as Meeting
from app.models.enums import NotificationType
from app.models.mira_bz_followup import MiraBzFollowUp as FollowUp, MiraBzRun as Run
from app.models.task import Task
from app.models.user import User
from app.services import mira_bz_report as reports, mira_task_comments as comments
from app.services.notifications import add_notification, notification_task_preview, publish_notification

log = logging.getLogger(__name__)
FIELDS = ("title", "description", "internal_notes", "checklist", "comments", "due_date",
          "priority", "status", "assignees")
DISCORD_LEASE = timedelta(minutes=2)
RUN_LEASE = timedelta(minutes=5)
CHECK_INTERVAL = timedelta(minutes=3)
CLOSED_AT = datetime(9999, 1, 1, tzinfo=timezone.utc)


def utcnow():
    return datetime.now(timezone.utc)


def report_url(meeting_id):
    return f"/mira?tab=takimet&meeting={meeting_id}&source=discord&view=bz"


async def capture(db, meeting, user):
    if not settings.MIRA_BZ_AUTOMATIC_ENABLED or not (comments.is_one_h(meeting) or meeting.recorder == "ai_agent"):
        return
    ids = list(await db.scalars(select(Task.id).where(Task.is_active.is_(True), comments.task_scope(meeting, user),
        or_(Task.status != "DONE", Task.completed_at >= utcnow() - timedelta(days=7)))))
    snapshot = await reports.task_snapshots(db, meeting, user, ids)
    db.add(Run(meeting_id=meeting.id, baseline={str(key): value for key, value in snapshot.items()}))


def changes_for(baseline, current, captured_at):
    if baseline is None:
        if datetime.fromisoformat(current["created_at"]) < captured_at:
            return None
        return {"kind": "new", "fields": {key: {"before": None, "after": current[key]}
                                         for key in FIELDS if current.get(key)}}
    fields = {key: {"before": baseline.get(key), "after": current.get(key)}
              for key in FIELDS if baseline.get(key) != current.get(key)}
    return {"kind": "updated", "fields": fields} if fields else None


def fingerprint(change, current):
    fields = {name: {"before": diff["before"], "after": diff["after"]}
              for name, diff in change["fields"].items()}
    contents = {**change, "fields": fields, "assignees": current["assignees"]}
    return hashlib.sha256(json.dumps(contents, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


async def add_audit_sources(db, changes, captured_at):
    by_task = {UUID(change["task_id"]): change for change, _ in changes}
    if not by_task:
        return
    events = (await db.execute(select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.entity_type == "task", AuditLog.entity_id.in_(by_task),
               AuditLog.created_at >= captured_at, AuditLog.action.in_(("created", "updated")))
        .order_by(AuditLog.created_at.desc(), AuditLog.id))).all()
    for event, actor in events:
        for field, diff in by_task[event.entity_id]["fields"].items():
            key = "assigned_to" if field == "assignees" else field
            before, after = event.before or {}, event.after or {}
            if "audit" not in diff and key in after and before.get(key) != after[key]:
                value = diff["after"]
                if after[key] == value or (field == "assignees" and after[key] in (value or [])):
                    diff["audit"] = {"actor": actor, "at": event.created_at.isoformat()}


async def update_followups(db, run, changes):
    existing = (await db.scalars(select(FollowUp).where(FollowUp.meeting_id == run.meeting_id)
                                .with_for_update())).all()
    indexed = {(str(row.task_id), str(row.user_id), row.fingerprint): row for row in existing}
    present = set()
    notices = {}
    for change, current in changes:
        key = fingerprint(change, current)
        for assignee in current["assignees"]:
            item = (change["task_id"], assignee, key)
            present.add(item)
            if item in indexed:
                if indexed[item].status == "superseded":
                    indexed[item].status = "pending"
                continue
            row = FollowUp(meeting_id=run.meeting_id, task_id=UUID(change["task_id"]),
                           user_id=UUID(assignee), fingerprint=key,
                           data={"title": change["title"], "kind": change["kind"],
                                 "fields": {name: value for name, value in change["fields"].items()
                                            if name != "assignees"}})
            db.add(row)
            notices.setdefault(row.user_id, []).append(notification_task_preview(change["title"]))
    for item, row in indexed.items():
        if item not in present and row.status in ("pending", "clarify"):
            row.status = "superseded"
    notifications = []
    for user_id, titles in notices.items():
        task_ids = [task["task_id"] for task, current in changes if str(user_id) in current["assignees"]]
        notification = add_notification(db=db, user_id=user_id, type=NotificationType.status_change,
                         title="Mira · Ndryshime për BZ në 1H",
                         body="\n".join(title for title in titles if title),
                         data={"open_url": f"/tasks/{task_ids[0]}", "report_url": report_url(run.meeting_id),
                               "meeting_id": str(run.meeting_id), "task_ids": task_ids})
        notifications.append((user_id, notification))
    return notifications


async def analyze_run(meeting_id, lease):
    async with SessionLocal() as db:
        run = await db.get(Run, meeting_id)
        meeting = await db.get(Meeting, meeting_id)
        user = await db.get(User, meeting.user_id)
        if not user or not user.is_active:
            await db.execute(update(Run).where(Run.meeting_id == meeting_id, Run.lease == lease)
                             .values(lease=None, next_check_at=CLOSED_AT))
            await db.commit()
            return
        latest = run.report
        baseline, capture_time = run.baseline, run.captured_at
        following = await db.scalar(select(Meeting.id).where(comments.one_h_scope(), Meeting.guild_id == meeting.guild_id,
            Meeting.created_at > (meeting.stopped_at or meeting.created_at),
            Meeting.status.in_(comments.FINISHED)).limit(1))
        closed = following or utcnow() - (meeting.stopped_at or meeting.created_at) > timedelta(hours=24)
        next_check = CLOSED_AT if closed else utcnow() + CHECK_INTERVAL
        points = [reports.Point(**{key: row[key] for key in reports.Point.model_fields})
                  for row in latest["points"]] if latest else None
        new_candidate = False
        if latest:
            ids = {point.task_id for point in points if point.task_id}
            snapshots = await reports.task_snapshots(db, meeting, user, ids)
            since = datetime.fromisoformat(latest["generated_at"])
            new_candidate = any(not point.task_id for point in points) and await db.scalar(
                select(Task.id).where(Task.created_at > since, comments.task_scope(meeting, user)).limit(1))
            if not new_candidate and latest.get("snapshot_hash") == snapshot_hash(snapshots):
                await db.execute(update(Run).where(Run.meeting_id == meeting_id, Run.lease == lease)
                                 .values(lease=None, attempts=0, next_check_at=next_check))
                await db.commit()
                return
        # Rerun extraction while the task still has to be identified. Once all
        # links are established, retain the original points and only compare.
        if points and new_candidate:
            points = None
        result = await reports.report(db, meeting_id, user, points)
        if latest and points is not None:
            result["info"] = latest["info"]
        run = await db.scalar(select(Run).where(Run.meeting_id == meeting_id, Run.lease == lease)
                              .with_for_update().execution_options(populate_existing=True))
        if run is None:
            return
        ids = {UUID(row["task_id"]) for row in result["points"] if row["task_id"] and row["task_title"]}
        snapshots = await reports.task_snapshots(db, meeting, user, ids)
        changes = []
        for task_id, current in snapshots.items():
            prior = changes_for(baseline.get(str(task_id)), current, capture_time)
            if prior is not None:
                changes.append(({**prior, "task_id": str(task_id), "title": current["title"]}, current))
        await add_audit_sources(db, changes, capture_time)
        assignee_ids = {UUID(assignee) for change, _ in changes
                        for value in change["fields"].get("assignees", {}).values() for assignee in (value or [])}
        names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(assignee_ids)))).all()) if assignee_ids else {}
        result.update(changes=[change for change, _ in changes], captured_at=capture_time.isoformat(),
                      assignees={str(key): value for key, value in names.items()}, snapshot_hash=snapshot_hash(snapshots),
                      generated_at=utcnow().isoformat(), before_unavailable=[
                          str(task_id) for task_id, current in snapshots.items()
                          if str(task_id) not in baseline and datetime.fromisoformat(current["created_at"]) < capture_time
                      ])
        notifications = await update_followups(db, run, changes)
        # Make one last comparison when the following 1H finishes. Pending
        # acknowledgements can still carry forward with this report frozen.
        run.report = result
        run.lease = None
        run.attempts = 0
        run.next_check_at = next_check
        await db.commit()
        for user_id, notification in notifications:
            try:
                await publish_notification(user_id=user_id, notification=notification)
            except Exception as exc:
                log.warning("Mira BZ notification id=%s error=%s", notification.id, type(exc).__name__)


def snapshot_hash(snapshots):
    data = {str(key): value for key, value in snapshots.items()}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


async def process():
    if not settings.MIRA_BZ_AUTOMATIC_ENABLED:
        return
    async with SessionLocal() as db:
        run = await db.scalar(select(Run).join(Meeting, Meeting.id == Run.meeting_id)
            .where(Run.next_check_at <= utcnow(), Meeting.status.in_(comments.FINISHED))
            .order_by(Run.next_check_at, Run.meeting_id).limit(1).with_for_update(of=Run, skip_locked=True))
        if not run:
            return
        meeting_id, lease = run.meeting_id, uuid4()
        run.lease = lease
        run.next_check_at = utcnow() + RUN_LEASE
        run.attempts += 1
        attempts = run.attempts
        await db.commit()
    try:
        await analyze_run(meeting_id, lease)
    except Exception as exc:
        log.warning("Mira BZ meeting=%s error=%s", meeting_id, type(exc).__name__)
        async with SessionLocal() as db:
            # Back off repeated provider failures. Leave the previous report intact.
            await db.execute(update(Run).where(Run.meeting_id == meeting_id, Run.lease == lease).values(
                lease=None, next_check_at=utcnow() + timedelta(minutes=min(60, 2 ** min(attempts, 6)))))
            await db.commit()


async def agenda_meeting(db, meeting_id):
    current = await db.get(Meeting, meeting_id)
    if not current or not comments.is_one_h(current) or current.status == "FAILED":
        raise HTTPException(404, "Takimi 1H nuk u gjet.")
    return current


async def live_meeting(db):
    if not settings.MIRA_BZ_AUTOMATIC_ENABLED:
        return None
    return await db.scalar(select(Meeting.id).where(comments.one_h_scope(), Meeting.status == "LISTENING",
        Meeting.guild_id == settings.DISCORD_GUILD_ID).order_by(Meeting.started_at.desc()).limit(1))


def pending_for(current, user):
    return select(FollowUp, Meeting.title).join(Meeting, FollowUp.meeting_id == Meeting.id).where(
        FollowUp.user_id == user.id, Meeting.guild_id == current.guild_id,
        Meeting.stopped_at.is_not(None), Meeting.stopped_at <= (current.started_at or current.created_at),
    )


async def agenda(db, meeting_id, user):
    current = await agenda_meeting(db, meeting_id)
    rows = (await db.execute(pending_for(current, user).where(or_(
        FollowUp.status.in_(("pending", "clarify")),
        and_(FollowUp.status == "confirmed", FollowUp.reviewed_meeting_id == current.id),
    )).order_by(Meeting.created_at, FollowUp.task_id))).all()
    return [{"meeting_id": str(row.meeting_id), "task_id": str(row.task_id), "fingerprint": row.fingerprint,
             "title": row.data["title"], "kind": row.data["kind"], "source": title, "status": row.status,
             "fields": row.data.get("fields", {})}
            for row, title in rows]


async def confirm(db, meeting_id, user, source, task, key, status):
    current = await agenda_meeting(db, meeting_id)
    result = (await db.execute(pending_for(current, user).where(
        FollowUp.meeting_id == source, FollowUp.task_id == task, FollowUp.fingerprint == key,
    ).with_for_update(of=FollowUp))).one_or_none()
    if not result or result[0].status == "superseded":
        raise HTTPException(409, "Ndryshimi nuk është më në listën e barazimit.")
    row = result[0]
    if row.status != "confirmed":
        row.status = status
        row.reviewed_at = utcnow()
        row.reviewed_meeting_id = current.id
        await db.commit()
    return await agenda(db, meeting_id, user)


async def claim_discord(db):
    if not settings.MIRA_BZ_AUTOMATIC_ENABLED:
        return []
    stamp = utcnow()
    rows = (await db.execute(select(FollowUp, DiscordLink.discord_user_id, DiscordLink.channel_id, DiscordLink.guild_id,
                                   Meeting.created_at)
        .join(Meeting, Meeting.id == FollowUp.meeting_id)
        .join(DiscordLink, and_(DiscordLink.user_id == FollowUp.user_id, DiscordLink.guild_id == Meeting.guild_id))
        .join(User, User.id == FollowUp.user_id)
        .where(DiscordLink.enabled.is_(True), DiscordLink.channel_id.is_not(None), User.is_active.is_(True),
            FollowUp.status.in_(("pending", "clarify")), or_(FollowUp.discord_at.is_(None),
                and_(FollowUp.discord_claim.is_not(None), FollowUp.discord_at <= stamp - DISCORD_LEASE)))
        .order_by(Meeting.created_at, FollowUp.meeting_id, FollowUp.task_id)
        .limit(20).with_for_update(of=FollowUp, skip_locked=True))).all()
    grouped = {}
    for row, discord_id, channel_id, guild_id, created_at in rows:
        key = (row.meeting_id, discord_id, channel_id, guild_id)
        group = grouped.setdefault(key, {"claim": uuid4(), "discord_user_id": discord_id, "channel_id": channel_id,
                                        "guild_id": guild_id, "since": created_at, "items": []})
        row.discord_claim = group["claim"]
        row.discord_at = stamp
        group["items"].append({"task": str(row.task_id), "title": notification_task_preview(row.data["title"], limit=70),
                               "marker": f"{row.meeting_id.hex}:{row.fingerprint}"})
    await db.commit()
    return list(grouped.values())


async def acknowledge_discord(db, claim):
    await db.execute(update(FollowUp).where(FollowUp.discord_claim == claim)
                     .values(discord_claim=None, discord_at=utcnow()))
    await db.commit()
