from __future__ import annotations

from app.services.report_attendance import load_report_attendance

import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.routers.discord_assistant import Actor, identity, require_bot
from app.config import settings
from app.db import get_db
from app.models.audit_log import AuditLog
from app.models.discord_assistant import DiscordLink
from app.models.discord_m2_question import DiscordM2Question as Question
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_daily_rlz_state import TaskDailyRlzState
from app.models.task_user_comment import TaskUserComment
from app.models.user import User
from app.models.discord_m2_postponement import DiscordM2Postponement
from app.services import discord_m2 as service, m2_reporting_points as reports
from app.services import daily_m2_continuation as pm
from app.services.audit import add_audit_log
from app.services.daily_rlz_compliance import REASON_DEFINITIONS, REASON_LABELS
from app.services.discord_task_status import PAUSED_TASK_MESSAGE, is_wfe, question_is_paused, settled_for_questions
from app.services.primeflow_report import report_timezone
from app.services.morning_task_follow_up import task_model_groups
from app.services.report_reorganization_reasons import (
    REORGANIZATION_REASONS, load_reorganization_reasons, preserve_removed_reorganization_reasons,
)

router = APIRouter(dependencies=[Depends(require_bot)])


async def task_owned(db, user_id, task_id):
    task = await db.get(Task, task_id, populate_existing=True)
    assigned = task and (task.assigned_to == user_id or (await db.execute(select(TaskAssignee.task_id).where(
        TaskAssignee.task_id == task_id, TaskAssignee.user_id == user_id))).scalar_one_or_none())
    if not assigned or not task.is_active:
        raise HTTPException(403, "Detyra nuk është më e caktuar për ty ose nuk është aktive.")
    return task


async def data_with_moves(db, day):
    data = await reports.build_task_data(db, day, include_discord_morning=True)
    # Identify the latest date change so an old reply cannot explain a new move.
    ids = {uuid.UUID(row['task_id']) for key in ('postponed', 'postponed_am') for row in data.get(key, [])}
    if ids:
        moves = dict((await db.execute(select(AuditLog.entity_id, func.max(AuditLog.created_at)).where(
            AuditLog.entity_type == 'task', AuditLog.entity_id.in_(ids),
            AuditLog.action.in_(['task.start_date_changed', 'task.due_date_changed']),
        ).group_by(AuditLog.entity_id))).all())
        for section in ('postponed', 'postponed_am'):
            for row in data.get(section, []):
                stamp = moves.get(uuid.UUID(row['task_id']))
                row['last_move_at'] = stamp.isoformat() if stamp else None
    return data


def question_payload(question, link):
    result = {'id': str(question.id), 'task_id': str(question.task_id), 'kind': question.kind,
            'day': question.day.isoformat(), 'snapshot': question.snapshot,
            'discord_user_id': link.discord_user_id, 'guild_id': link.guild_id, 'channel_id': link.channel_id,
            'answered': bool(question.answered_at), 'reason_code': question.reason_code,
            'answered_at': question.answered_at.isoformat() if question.answered_at else None,
            'message_id': question.message_id,
            'comment': question.comment, 'choice': question.choice,
            'reasons': [{'value': code, 'label': label} for code, label in REASON_DEFINITIONS],
            'postponement_reasons': [{'value': code, 'label': label} for code, label in REASON_LABELS.items()]}
    if question.platform_answered_at and (not question.answered_at or question.platform_answered_at > question.answered_at):
        values = question.platform_answer or {}
        result.update(choice=values.get('choice'), reason_code=values.get('reason_code'), comment=values.get('comment', ''),
            answered=bool(values.get('choice') or values.get('comment')), answered_at=question.platform_answered_at.isoformat())
        if result['answered']:
            result['platform_status'] = 'PËRGJIGJA u plotësua në PrimeFlow.'
            result['platform_answered'] = True
    return result


@router.post('/claim')
async def claim(db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    if not service.collection_open(now):
        return {'jobs': []}
    return await collect_questions(db, now=now)


@router.post('/report')
async def personal_report(actor: Actor, db: AsyncSession = Depends(get_db)):
    _, user = await identity(db, actor, lock=True)
    return await collect_questions(db, now=datetime.now(timezone.utc), only_user_id=user.id, manual=True)


async def collect_questions(db: AsyncSession, *, now: datetime, only_user_id: uuid.UUID | None = None, manual=False):
    """Manual reports reuse questions without claiming scheduled notifications."""
    day = now.astimezone(report_timezone()).date()
    report = await reports.locked_report(db, day, wait=manual)
    if report is None:
        return {'jobs': []}
    data = await data_with_moves(db, day)
    data[REORGANIZATION_REASONS] = await load_reorganization_reasons(db, day, now, report="M2")
    report.data = preserve_removed_reorganization_reasons(data, report.data)
    report.generated_at = now
    links_query = select(DiscordLink).join(User, User.id == DiscordLink.user_id).where(
        DiscordLink.enabled.is_(True), DiscordLink.channel_id.is_not(None),
        DiscordLink.guild_id == settings.DISCORD_GUILD_ID, User.is_active.is_(True))
    if only_user_id is not None:
        links_query = links_query.where(DiscordLink.user_id == only_user_id)
    links = (await db.execute(links_query)).scalars().all()
    policy = await load_report_attendance(db, day)
    links = [link for link in links if not policy.excludes(link.user_id)]
    candidates = service.question_rows(data)
    pm_ids = {uuid.UUID(row["task_id"]) for kind, row in candidates if kind == "continuation"}
    web_choices = await pm.daily_answers(db, day, pm_ids) if pm_ids else {}
    ids = {uuid.UUID(row['task_id']) for _, row in candidates}
    task_rows = (await db.execute(select(Task.id, Task.assigned_to, Task.status, Task.pause_periods, Task.title).where(
        Task.id.in_(ids), Task.is_active.is_(True)))).all() if ids else []
    owners = {task_id: {owner} if owner else set() for task_id, owner, _, _, _ in task_rows}
    titles = {task_id: title for task_id, _, _, _, title in task_rows if task_id in pm_ids}
    unavailable = {task_id for task_id, _, status, pauses, _ in task_rows
                   if is_wfe(status) or question_is_paused(status, pauses, day)}
    done = {task_id for task_id, _, status, _, _ in task_rows if str(getattr(status, 'value', status)) == 'DONE'}
    if ids:
        for task_id, owner in (await db.execute(select(TaskAssignee.task_id, TaskAssignee.user_id).where(TaskAssignee.task_id.in_(ids)))).all():
            if task_id in owners:
                owners[task_id].add(owner)
    states = {(state.task_id, state.user_id): state for state in (await db.execute(select(TaskDailyRlzState).where(
        TaskDailyRlzState.day_date == day, TaskDailyRlzState.task_id.in_(ids)))).scalars().all()} if ids else {}
    existing = {(q.link_id, q.kind, q.context_key): q for q in (await db.execute(select(Question).where(Question.day == day))).scalars().all()}
    jobs = []
    for link in links:
        for kind, snapshot in candidates:
            task_id = uuid.UUID(snapshot['task_id'])
            if task_id in unavailable or (kind != 'delivery' and task_id in done):
                continue
            if link.user_id not in owners.get(task_id, set()):
                continue
            state = states.get((task_id, link.user_id))
            if kind == 'postponed' and state and state.reason_code and (state.comment or '').strip():
                move = snapshot.get('last_move_at')
                if move and state.updated_at >= datetime.fromisoformat(move):
                    continue
            key = service.context_key(kind, snapshot)
            question = existing.get((link.id, kind, key))
            web_answer = web_choices.get(task_id, {}).get(link.user_id) if kind == "continuation" else None
            if web_answer:
                continue
            if not manual and question and (question.answered_at or question.sent_at or question.lease_until > now):
                continue
            if kind == 'continuation':
                snapshot = {**snapshot, 'title': service.continuation_title(
                    titles[task_id], is_system_task=bool(snapshot.get('is_system_task')))}
            if question is None:
                question = Question(link_id=link.id, task_id=task_id, day=day, kind=kind,
                                    context_key=key, snapshot=snapshot, lease_until=now)
                db.add(question)
                await db.flush()
                existing[(link.id, kind, key)] = question
            if manual or kind == 'continuation':
                question.snapshot = snapshot
            if manual:
                jobs.append(question_payload(question, link))
            elif len(jobs) < 50:
                question.lease_until = now + timedelta(minutes=2)
                jobs.append(question_payload(question, link))
    if manual:
        from app.services.discord_answer_sync import m2_payload
        included = {job['id'] for job in jobs}
        for link in links:
            for question in existing.values():
                if question.link_id != link.id or str(question.id) in included:
                    continue
                try:
                    await task_owned(db, link.user_id, question.task_id)
                except HTTPException as exc:
                    if exc.status_code == 403:
                        continue
                    raise
                jobs.append(question_payload(question, link))
        by_id = {str(q.id): q for q in existing.values()}
        jobs = [await m2_payload(db, by_id[job['id']],
            next(link for link in links if link.discord_user_id == job['discord_user_id'])) for job in jobs]
        jobs = [job for job in jobs if not job.get('paused')
                and (job['kind'] != 'continuation' or not job.get('my_view_pm_choice'))]
    await db.commit()
    return {'jobs': jobs, 'day': day.isoformat()}


async def own_question(db, question_id, actor):
    link, user = await identity(db, actor, lock=True)
    question = (await db.execute(select(Question).where(Question.id == question_id))).scalar_one_or_none()
    if question is None or question.link_id != link.id:
        raise HTTPException(403, 'Kjo pyetje nuk është për ty.')
    if question.day != datetime.now(report_timezone()).date():
        raise HTTPException(409, 'Kjo pyetje i përket një dite të kaluar.')
    await task_owned(db, user.id, question.task_id)
    return question, link, user


@router.post('/{question_id}/open')
async def open_question(question_id: uuid.UUID, actor: Actor, db: AsyncSession = Depends(get_db)):
    question, link, _ = await own_question(db, question_id, actor)
    from app.services.discord_answer_sync import m2_payload
    result = await m2_payload(db, question, link)
    task = await db.get(Task, question.task_id)
    result['live_dates'] = {field: getattr(task, field).isoformat() if getattr(task, field) else None for field in ('start_date', 'due_date')}
    if question.kind == 'continuation':
        request = (await db.execute(select(DiscordM2Postponement).where(
            DiscordM2Postponement.question_id == question.id).order_by(DiscordM2Postponement.created_at.desc()).limit(1))).scalar_one_or_none()
        if request:
            result['postponement'] = {'id': str(request.id), 'status': request.status}
    return result


class Comment(Actor):
    comment: str = Field(min_length=1, max_length=4000)
    request_id: str = Field(pattern=r'^\d{1,32}$')


class ReportComment(Comment):
    continued: bool = False
    reason_code: str | None = Field(default=None, max_length=40)


class ContinuePM(Actor):
    request_id: str = Field(pattern=r'^\d{1,32}$')
    choice: Literal['PO', 'JO'] = 'PO'
    reason_code: str | None = Field(default=None, max_length=40)
    comment: str = Field(default='', max_length=4000)
    expected_answered_at: datetime | None = None


def validate_am_explanation(reason_code: str | None, comment: str) -> str:
    if reason_code not in REASON_LABELS:
        raise HTTPException(422, 'Zgjidh arsyen nga lista.')
    if not (text := comment.strip()):
        raise HTTPException(422, 'Plotëso komentin për AM.')
    return text


async def has_comment_request(db, question, user, request_id):
    return (await db.execute(select(AuditLog.id).where(AuditLog.entity_type == 'task',
        AuditLog.entity_id == question.task_id, AuditLog.actor_user_id == user.id,
        AuditLog.action.in_(['task.discord_m2_comment', 'task.discord_m2_answer']),
        AuditLog.after['question_id'].astext == str(question.id),
        AuditLog.after['request_id'].astext == request_id))).first() is not None


async def save_daily_explanation(db, question, user, reason, comment):
    state = insert(TaskDailyRlzState).values(task_id=question.task_id, user_id=user.id,
        day_date=question.day, reason_code=reason, comment=comment, updated_at=question.answered_at)
    await db.execute(state.on_conflict_do_update(constraint='uq_task_daily_rlz_state_task_user_day',
        set_={'reason_code': reason, 'comment': comment, 'updated_at': question.answered_at}))


async def record_am_explanation(db, report, question, user, request_id, reason, comment):
    question.reason_code, question.comment = reason, comment
    question.answered_at = datetime.now(timezone.utc)
    await save_daily_explanation(db, question, user, reason, comment)
    await db.flush()
    await update_report_answers(db, report, question)
    report.updated_by, report.status, report.last_error = user.id, 'DRAFT', None
    add_audit_log(db=db, actor_user_id=user.id, entity_type='task', entity_id=question.task_id,
        action='task.discord_m2_answer', after={'question_id': str(question.id), 'request_id': request_id,
            'kind': question.kind, 'day': question.day.isoformat(), 'reason_code': reason,
            'comment': comment, 'choice': question.choice, 'context': question.snapshot})


@router.post('/{question_id}/continue-pm')
async def continue_unfinished(question_id: uuid.UUID, payload: ContinuePM, db: AsyncSession = Depends(get_db)):
    source, link, user = await own_question(db, question_id, payload)
    if source.kind != 'unfinished':
        raise HTTPException(422, 'Ky veprim vlen vetëm për detyrën AM të pambyllur.')
    try:
        reason, comment = pm.validate_pm_explanation(payload.choice, payload.reason_code, payload.comment)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    # Lock order matches ordinary M2 answers; no task fields are changed here.
    await reports.locked_report(db, source.day)
    task = await task_owned(db, user.id, source.task_id)
    if question_is_paused(task.status, getattr(task, 'pause_periods', None), source.day):
        raise HTTPException(409, PAUSED_TASK_MESSAGE)
    if await has_comment_request(db, source, user, payload.request_id):
        return await open_question(source.id, payload, db)
    saved = await pm.daily_answers(db, source.day, [source.task_id], user.id)
    if user.id in saved.get(source.task_id, {}):
        raise HTTPException(409, 'PËRGJIGJA për PM është ruajtur në My View. Rifresko mesazhin.')
    data = await data_with_moves(db, source.day)
    current = next((row for row in data.get('unfinished_priority', [])
                    if row['task_id'] == str(source.task_id)), None)
    if current is None:
        raise HTTPException(409, 'Detyra nuk është më në listën AM të pambyllur.')
    key = service.context_key('continuation', current)
    question = (await db.execute(select(Question).where(Question.link_id == link.id,
        Question.day == source.day, Question.kind == 'continuation', Question.context_key == key))).scalar_one_or_none()
    if question is None:
        question = Question(link_id=link.id, task_id=source.task_id, day=source.day,
            kind='continuation', context_key=key, snapshot={**current, 'continued_from_am': True},
            lease_until=datetime.now(timezone.utc))
        db.add(question)
        await db.flush()
    elif not reports.select_task_sections([await db.get(Task, source.task_id)], [], source.day)['pm_continuation']:
        question.snapshot = {**question.snapshot, 'continued_from_am': True}
    effective = question_payload(question, link)
    if payload.choice == 'PO' and effective.get('choice') == 'PO':
        comment = effective.get('comment') or ''
    expected = (payload.expected_answered_at if 'expected_answered_at' in payload.model_fields_set
                else effective.get('answered_at'))
    await answer(question.id, Answer(**{key: getattr(payload, key) for key in Actor.model_fields},
        choice=payload.choice, reason_code=reason, comment=comment, expected_answered_at=expected), db)
    return await open_question(source.id, payload, db)


class Receipt(Actor):
    message_id: str = Field(pattern=r'^\d{1,32}$')


@router.post('/{question_id}/ack')
async def ack(question_id: uuid.UUID, payload: Receipt, db: AsyncSession = Depends(get_db)):
    question, _, _ = await own_question(db, question_id, payload)
    question.sent_at, question.message_id = datetime.now(timezone.utc), payload.message_id
    await db.commit()
    return {'ok': True}


class Answer(Actor):
    reason_code: str | None = Field(default=None, max_length=40)
    comment: str = Field(default='', max_length=4000)
    choice: Literal['PO', 'JO'] | None = None
    expected_answered_at: datetime | None = None


@router.post('/{question_id}/comment')
async def add_comment(question_id: uuid.UUID, payload: ReportComment, db: AsyncSession = Depends(get_db)):
    question, _, user = await own_question(db, question_id, payload)
    continued = getattr(payload, 'continued', False)
    comment = 'Ka vazhduar.' if continued else payload.comment.strip()
    if not comment:
        raise HTTPException(422, 'Shkruaj komentin.')
    report = await reports.locked_report(db, question.day)
    task = await task_owned(db, user.id, question.task_id)
    if question_is_paused(task.status, getattr(task, 'pause_periods', None), question.day):
        raise HTTPException(409, PAUSED_TASK_MESSAGE)
    reason = None
    if question.kind == 'unfinished' and not continued:
        reason = payload.reason_code
        comment = validate_am_explanation(reason, comment)
    if continued:
        await db.refresh(question)
        if (question.kind != 'unfinished' or getattr(task.status, 'value', task.status) != 'IN_PROGRESS'
                or not task_model_groups(task, question.day, include_planned_days=True)):
            raise HTTPException(409, 'Konfirmimi vlen për detyrat 08:00 ose Deadline AM që janë në progres.')
        if question.choice == 'PO':
            return {'ok': True}
    if await has_comment_request(db, question, user, payload.request_id):
        return {'ok': True}
    body = f'M2 {question.day:%d.%m.%Y} — Koment\n' + (f'{REASON_LABELS[reason]}\n' if reason else '') + comment
    existing = (await db.execute(select(TaskUserComment).where(TaskUserComment.task_id == question.task_id,
        TaskUserComment.user_id == user.id).with_for_update())).scalar_one_or_none()
    if existing:
        existing.comment = '\n\n'.join(part for part in (existing.comment, body) if part)
    else:
        db.add(TaskUserComment(task_id=question.task_id, user_id=user.id, comment=body))
    if reason:
        await record_am_explanation(db, report, question, user, payload.request_id, reason, comment)
    else:
        await record_report_comment(db, report, question, user, payload, comment)
    if continued:
        question.choice = 'PO'
    await db.commit()
    return {'ok': True}


async def record_report_comment(db, report, question, user, payload, comment):
    duplicate = (await db.execute(select(AuditLog.id).where(AuditLog.entity_type == 'task',
        AuditLog.entity_id == question.task_id, AuditLog.actor_user_id == user.id,
        AuditLog.action == 'task.discord_m2_comment', AuditLog.after['request_id'].astext == payload.request_id))).first()
    if duplicate:
        return
    prefix = {'unfinished': 'unfinished_comment', 'progress': 'progress_comment',
        'postponed': 'postponed_comment', 'delivery': 'delivery', 'continuation': 'pm_comment'}[question.kind]
    key = f'{prefix}:{question.task_id}'
    answers = dict(report.manual_answers or {})
    answers[key] = '\n'.join(part for part in (answers.get(key, ''), f'{user.full_name or user.username}: {comment}') if part)
    report.manual_answers, report.updated_by = answers, user.id
    report.status, report.last_error = 'DRAFT', None
    add_audit_log(db=db, actor_user_id=user.id, entity_type='task', entity_id=question.task_id,
        action='task.discord_m2_comment', after={'question_id': str(question.id), 'request_id': payload.request_id,
            'day': question.day.isoformat(), 'kind': question.kind, 'comment': comment,
            **({'continued': True} if getattr(payload, 'continued', False) else {})})


async def update_report_answers(db, report, question):
    pairs = (await db.execute(select(Question, User).join(DiscordLink, DiscordLink.id == Question.link_id)
        .join(User, User.id == DiscordLink.user_id).where(Question.day == question.day,
        Question.task_id == question.task_id, Question.kind == question.kind,
        Question.context_key == question.context_key, Question.answered_at.is_not(None))
        .order_by(Question.answered_at, Question.id))).all()
    answers = dict(report.manual_answers or {})
    replies = []
    for reply, owner in pairs:
        text = reply.comment or ''
        if question.kind == 'continuation' and reply.choice == 'JO':
            text = pm.format_pm_explanation(reply.reason_code, text)
        if question.kind == 'continuation' and not text:
            continue
        replies.append(f'{owner.full_name or owner.username}: {text or "Dorëzuar"}')
    comment = '\n'.join(replies)
    if question.kind != 'postponed':
        # Standalone notes survive a later Po/Jo answer on the same question.
        notes = (await db.execute(select(AuditLog, User).join(User, User.id == AuditLog.actor_user_id).where(
            AuditLog.entity_type == 'task', AuditLog.entity_id == question.task_id,
            AuditLog.action == 'task.discord_m2_comment', AuditLog.after['day'].astext == question.day.isoformat(),
            AuditLog.after['kind'].astext == question.kind).order_by(AuditLog.created_at, AuditLog.id))).all()
        comment = '\n'.join(part for part in (comment, *[
            f"{person.full_name or person.username}: {note.after['comment']}" for note, person in notes]) if part)
        prefix = {'unfinished': 'unfinished_comment', 'progress': 'progress_comment', 'delivery': 'delivery', 'continuation': 'pm_comment'}[question.kind]
        answers[f'{prefix}:{question.task_id}'] = comment
    if question.kind == 'continuation':
        daily = (await pm.daily_answers(db, question.day, [question.task_id])).get(question.task_id, {})
        choices = pm.combine_answers(daily, [(reply, owner.id) for reply, owner in pairs])
        answers[f'pm_choice:{question.task_id}'] = pm.report_choice(choices)
    if question.kind == 'delivery':
        # For shared tasks, keep each person's answer visible; any JO wins.
        pending = (await db.execute(select(Question.id).join(DiscordLink, DiscordLink.id == Question.link_id).where(
            Question.day == question.day, Question.task_id == question.task_id, Question.kind == 'delivery',
            Question.context_key == question.context_key, Question.answered_at.is_(None), DiscordLink.enabled.is_(True)))).first()
        answers[f'delivery_choice:{question.task_id}'] = 'JO' if any(q.choice == 'JO' for q, _ in pairs) else '' if pending else 'PO'
    if question.kind == 'progress':
        reasons = {q.reason_code for q, _ in pairs}
        answers[f'progress_reason:{question.task_id}'] = next(iter(reasons)) if len(reasons) == 1 else 'OTHER'
    elif question.kind == 'unfinished':
        reasons = {q.reason_code for q, _ in pairs if q.reason_code}
        reason_key = f'unfinished_reason:{question.task_id}'
        if len(reasons) == 1:
            answers[reason_key] = next(iter(reasons))
        elif reasons:
            answers.pop(reason_key, None)
            reason = '\n'.join(f'{owner.full_name or owner.username}: {REASON_LABELS.get(reply.reason_code, reply.reason_code)}'
                               for reply, owner in pairs if reply.reason_code)
            report.data = {**(report.data or {}), 'unfinished_priority': [
                {**row, 'reason': reason} if row['task_id'] == str(question.task_id) else row
                for row in (report.data or {}).get('unfinished_priority', [])
            ]}
    elif question.kind == 'postponed':
        reasons = {q.reason_code for q, _ in pairs}
        answers[f'{question.kind}_reason:{question.task_id}'] = next(iter(reasons)) if len(reasons) == 1 else 'OTHER'
    report.manual_answers = answers


@router.post('/{question_id}/continue-all')
async def continue_all(question_id: uuid.UUID, actor: Actor, db: AsyncSession = Depends(get_db)):
    source, link, user = await own_question(db, question_id, actor)
    if source.kind != 'continuation':
        raise HTTPException(422, 'Ky veprim vlen vetëm për pyetjet M2 për vazhdimin në PM.')
    report = await reports.locked_report(db, source.day)
    questions = (await db.scalars(select(Question).where(
        Question.link_id == link.id, Question.day == source.day, Question.kind == 'continuation',
        Question.answered_at.is_(None), Question.choice.is_(None),
    ).order_by(Question.task_id, Question.id).execution_options(populate_existing=True))).all()
    daily = await pm.daily_answers(db, source.day, [question.task_id for question in questions], user.id)
    requests = dict((await db.execute(select(DiscordM2Postponement.question_id, DiscordM2Postponement.status)
        .where(DiscordM2Postponement.question_id.in_([question.id for question in questions]))
        .distinct(DiscordM2Postponement.question_id)
        .order_by(DiscordM2Postponement.question_id, DiscordM2Postponement.created_at.desc(),
                  DiscordM2Postponement.id.desc()))).all())
    updates = []
    for question in questions:
        if (user.id in daily.get(question.task_id, {}) or question_payload(question, link)['answered']
                or requests.get(question.id) in {'PENDING', 'APPROVED'}):
            continue
        try:
            task = await task_owned(db, user.id, question.task_id)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            continue
        if (settled_for_questions(task.status) or question_is_paused(task.status, task.pause_periods, question.day)
                or not await current_choice_task(db, question, task)):
            continue
        await record_answer(db, report, question, user, None, (question.comment or '').strip(), 'PO')
        updates.append(question_payload(question, link))
    await db.commit()
    return {'day': source.day.isoformat(), 'updates': updates}


async def current_choice_task(db, question, task):
    section = 'delivery' if question.kind == 'delivery' else 'pm_continuation'
    current = next(iter(reports.select_task_sections([task], [], question.day)[section]), None)
    if current is None and question.kind == 'continuation' and question.snapshot.get('continued_from_am'):
        source = (await db.execute(select(Question.id).where(Question.link_id == question.link_id,
            Question.day == question.day, Question.task_id == question.task_id, Question.kind == 'unfinished'))).first()
        if source:
            data = await data_with_moves(db, question.day)
            current = next((row for row in data.get('unfinished_priority', [])
                            if row['task_id'] == str(question.task_id)), None)
    return current


@router.post('/{question_id}/answer')
async def answer(question_id: uuid.UUID, payload: Answer, db: AsyncSession = Depends(get_db)):
    question, link, user = await own_question(db, question_id, payload)
    task = await task_owned(db, user.id, question.task_id)
    if question_is_paused(task.status, getattr(task, 'pause_periods', None), question.day):
        raise HTTPException(409, PAUSED_TASK_MESSAGE)
    if is_wfe(task.status):
        raise HTTPException(409, 'Detyra është WFE; nuk kërkohet përgjigje në Discord.')
    if question.kind != 'delivery' and str(getattr(task.status, 'value', task.status)) == 'DONE':
        raise HTTPException(409, 'Detyra është përfunduar ndërkohë.')
    try:
        reason, comment, choice = service.validate_answer(question.kind, payload.reason_code, payload.comment, payload.choice)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    report = None
    if question.kind == 'continuation':
        report = await reports.locked_report(db, question.day)
        await db.flush()
        await db.refresh(question)
    platform_newer = question.platform_answered_at and (not question.answered_at or question.platform_answered_at > question.answered_at)
    if platform_newer and any((question.platform_answer or {}).get(key) for key in ('choice', 'comment')):
        raise HTTPException(409, 'Pyetja është plotësuar në PrimeFlow. Rifresko mesazhin.')
    if not platform_newer and question.answered_at and (question.reason_code, question.comment, question.choice) == (reason, comment, choice):
        return {'ok': True, 'message': 'PËRGJIGJA është ruajtur tashmë.'}
    effective_stamp = question.platform_answered_at if platform_newer else question.answered_at
    if 'expected_answered_at' in payload.model_fields_set and payload.expected_answered_at != effective_stamp:
        raise HTTPException(409, 'PËRGJIGJA ka ndryshuar ndërkohë. Hape përsëri formularin.')
    if question.kind in {'unfinished', 'progress', 'postponed'}:
        state = (await db.execute(select(TaskDailyRlzState).where(TaskDailyRlzState.task_id == question.task_id,
            TaskDailyRlzState.user_id == user.id, TaskDailyRlzState.day_date == question.day))).scalar_one_or_none()
        latest_question_stamp = max(value for value in (question.sent_at, question.answered_at) if value) if (question.sent_at or question.answered_at) else None
        if state and state.reason_code and (state.comment or '').strip() and (not latest_question_stamp or state.updated_at > latest_question_stamp):
            raise HTTPException(409, 'Arsyeja dhe komenti janë plotësuar në PrimeFlow. Rifresko mesazhin.')
    if report is None:
        report = await reports.locked_report(db, question.day)
    if question.kind in {'delivery', 'continuation'}:
        # These choices change only the person's answer, not the task's dates or
        # progress. Validate the actual task with the report's selector without
        # rebuilding every section for the entire company twice per click.
        current = await current_choice_task(db, question, task)
    else:
        data = await data_with_moves(db, question.day)
        current = next((row for kind, row in service.question_rows(data)
                        if kind == question.kind and service.context_key(kind, row) == question.context_key), None)
    if current is None:
        raise HTTPException(409, 'Detyra ka ndryshuar ose është përfunduar. Rifresko raportin M2.')
    await record_answer(db, report, question, user, reason, comment, choice)
    await db.commit()
    return {'ok': True, 'message': 'U ruajt te detyra dhe raporti M2 në PrimeFlow.'}


async def record_answer(db, report, question, user, reason, comment, choice):
    previous = {'reason_code': question.reason_code, 'comment': question.comment, 'choice': question.choice,
                'answered_at': question.answered_at.isoformat() if question.answered_at else None}
    question.reason_code, question.comment, question.choice = reason, comment, choice
    question.answered_at = datetime.now(timezone.utc)
    if question.kind not in {'delivery', 'continuation'}:
        await save_daily_explanation(db, question, user, reason, comment)
    # Keep the existing personal task comment and append the M2 response.
    label = service.KINDS[question.kind]
    body = f'M2 {question.day:%d.%m.%Y} — {label}\n' + (f'{REASON_LABELS[reason]}\n' if reason else '')
    choice_label = 'Vazhdon në PM' if question.kind == 'continuation' else 'Dorëzuar'
    body += (f'{choice_label}: {choice}\n' if choice else '') + comment
    existing = (await db.execute(select(TaskUserComment).where(TaskUserComment.task_id == question.task_id,
        TaskUserComment.user_id == user.id).with_for_update())).scalar_one_or_none()
    if existing:
        existing.comment = '\n\n'.join(part for part in (existing.comment, body) if part)
    else:
        db.add(TaskUserComment(task_id=question.task_id, user_id=user.id, comment=body))
    await db.flush()
    if question.kind not in {'delivery', 'continuation'} or question.snapshot.get('continued_from_am'):
        data = await data_with_moves(db, question.day)
        if question.snapshot.get('continued_from_am'):
            data = await reports.with_am_continuations(db, data, question.day)
        generated_at = datetime.now(timezone.utc)
        data[REORGANIZATION_REASONS] = await load_reorganization_reasons(db, question.day, generated_at, report="M2")
        report.data = preserve_removed_reorganization_reasons(data, report.data)
        report.generated_at = generated_at
    report.updated_by = user.id
    report.status, report.last_error = 'DRAFT', None
    await update_report_answers(db, report, question)
    add_audit_log(db=db, actor_user_id=user.id, entity_type='task', entity_id=question.task_id,
        action='task.discord_m2_answer', before=previous, after={'question_id': str(question.id), 'kind': question.kind,
        'day': question.day.isoformat(), 'reason_code': reason, 'comment': comment, 'choice': choice,
        'context': question.snapshot})
