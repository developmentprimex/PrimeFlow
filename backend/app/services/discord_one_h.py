"""The three conditional 1H questions, durable answers and Mira history.

Task writes still pass through the existing actor-scoped Discord command API.
The frozen plan survives later date/slot edits; a new slot never inherits all TODOs.
"""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.config import settings
from app.models.discord_assistant import DiscordLink, DiscordReminder
from app.models.user import User
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_user_comment import TaskUserComment
from app.models.task_one_h_report_slot import TaskOneHReportSlot
from app.services.discord_task_tools import plain_text
from app.services.discord_task_status import question_is_paused, settled_for_questions
from app.services.morning_task_follow_up import (
    FOLLOW_UP_BY_SLOT, discord_follow_up_groups, is_open_follow_up, local_task_day, morning_priority_groups,
)
from app.services.task_pause import pause_label_on_day

SLOTS = ('10:00', '11:00', '11:50', '14:20', '16:00')
FOLLOW_UP_ONLY_SLOTS = frozenset({'11:50', '16:00'})
INVITATION_SLOTS = frozenset(SLOTS) - FOLLOW_UP_ONLY_SLOTS
NEXT_QUESTION = 'Me çka ke me vazhdu në slotin tjetër?'


def task_type(task):
    return ' · '.join(label for flag, label in (
        ('is_personal', 'Personalisht'), ('is_bllok', 'Bllok'), ('is_r1', 'R1')) if task.get(flag)) or (
            '1H' if task.get('is_1h_report') or task.get('one_h_report_slot') in SLOTS else 'Detyrë')


def matches_period(task, slot):
    period = str(task.get('finish_period') or '').upper()
    # An unset finish_period means all-day work in PrimeFlow.
    wanted = 'AM' if slot in {'10:00', '11:00', '11:50'} else 'PM'
    return period in {'', 'AM/PM', wanted}


def due_today(due_date, day):
    return day is not None and local_task_day(due_date) == day


def report_day(report):
    value = report.get('created_at')
    return datetime.fromisoformat(value).astimezone(ZoneInfo(settings.APP_TIMEZONE)).date() if value else None


def question(status, title, due_date=None, day=None):
    title = next((line.strip() for line in title.splitlines() if line.strip()), 'detyrën')[:180]
    if status == 'IN_PROGRESS':
        return f'A ke me vazhdu me {title}?' + (' Kur pritet me u kry?' if due_today(due_date, day) else '')
    if status == 'TODO':
        return f'Pse s’ke vazhdu me {title}? Kur vazhdon?'
    return None


def planned_tasks(tasks, day, slot):
    tasks = [task for task in tasks if not question_is_paused(task.get('status'), task.get('pause_periods'), day)]
    priority = [t for t in tasks if discord_follow_up_groups(t, day, slot)]
    if slot in FOLLOW_UP_ONLY_SLOTS:
        return priority
    priority_ids = {t['id'] for t in priority}
    return priority + [t for t in tasks if t.get('one_h_report_slot') == slot and t['id'] not in priority_ids]


def item_question(item, day):
    if not item.get('available') or item.get('pause_label') or question_is_paused(item['status'], None, day):
        return None
    if (item.get('is_morning_priority') or item.get('follow_up')) and not due_today(item.get('due_date'), day):
        return None
    if item.get('follow_up'):
        if item.get('carried_only') and not is_open_follow_up(item):
            return None
        if item['status'] == 'DONE':
            return 'Detyra figuron e përfunduar. Çfarë u përfundua dhe a ke ndonjë koment?'
        prompt = ('Pse nuk është punuar ende në këtë detyrë?' if item['status'] == 'TODO'
                  else 'Çfarë progresi ka sot në këtë detyrë?')
        if due_today(item.get('due_date'), day):
            prompt += ' Meqë sot është afati, pse nuk është kryer?'
        return prompt
    return question(item['status'], item['title'], item.get('due_date'), day)


def item_asks_completion(item, day):
    return not item.get('follow_up') and due_today(item.get('due_date'), day)


def next_options(tasks, slot):
    """Only the owner's active daily plan, deduplicated and ordered for selection."""
    options = {}
    current = SLOTS.index(slot)
    for task in tasks:
        scheduled = task.get('one_h_report_slot')
        status = task.get('status')
        if status not in {'TODO', 'IN_PROGRESS'} or task.get('is_active') is False:
            continue
        if not matches_period(task, slot):
            continue
        if scheduled not in SLOTS:
            scheduled, group = None, 'UNSCHEDULED'
        else:
            rank = SLOTS.index(scheduled)
            group = 'CURRENT' if rank <= current and status == 'IN_PROGRESS' else (
                'LATER' if rank > current else 'UNSTARTED' if status == 'TODO' else None)
        if group:
            options[str(task['id'])] = {'id': str(task['id']), 'title': plain_text(task.get('title') or 'Detyrë'),
                                      'slot': scheduled, 'status': status, 'group': group, 'task_type': task_type(task)}
    return sorted(options.values(), key=lambda t: ({'CURRENT': 0, 'LATER': 1, 'UNSTARTED': 2, 'UNSCHEDULED': 3}[t['group']], t['slot'] or '', t['title']))


def next_options_key(report):
    return sha256(','.join(f'{t["id"]}:{t["slot"]}:{t["status"]}' for t in report.get('next_options', [])).encode()).hexdigest()[:16]


def is_morning_priority_row(task):
    return bool(morning_priority_groups(
        title=task.get('task_title') or task.get('title'),
        is_system_task=bool(task.get('is_system_task') or task.get('system_template_origin_id') or task.get('system_task_slot_id')),
        deadline_important=task.get('is_deadline_important'), finish_period=task.get('finish_period'),
    ))


def snapshot(tasks, at, *, slot='10:00'):
    report = {'created_at': at.isoformat(), 'slot': slot,
              'next_options': [] if slot in FOLLOW_UP_ONLY_SLOTS else next_options(tasks, slot), 'tasks': [
        {'id': str(t['id']), 'title': plain_text(t.get('title') or 'Detyrë'),
         'planned_status': t['status'], 'status': t['status'], 'available': True,
         'due_date': t.get('due_date'),
         'start_date': t.get('start_date'),
         'completed_at': t.get('completed_at'),
         'task_type': task_type(t),
         'is_morning_priority': is_morning_priority_row(t),
         'pause_label': pause_label_on_day(t.get('pause_periods'), at.date()),
         **({'follow_up': ' / '.join(groups), 'carried_only': FOLLOW_UP_BY_SLOT.get(slot) not in groups}
            if (groups := discord_follow_up_groups(t, at.date(), slot)) else {}),
         'progress_percentage': t.get('progress_percentage'), 'comment': t.get('user_comment'),
         'answer': None, 'expected_at': None, 'skipped': False, 'history': []}
        for t in tasks], 'next': {'answer': None, 'expected_at': None, 'selected_tasks': [], 'selection_kind': None, 'history': []}}
    for item in report['tasks']:
        item['question'] = item_question(item, at.date())
    return report


def refresh(report, tasks, *, slot=None):
    result = deepcopy(report)
    report_day = local_task_day(result.get('created_at'))
    result['slot'] = slot or result.get('slot', '10:00')
    result['next_options'] = [] if result['slot'] in FOLLOW_UP_ONLY_SLOTS else next_options(tasks, result['slot'])
    current = {str(t['id']): t for t in tasks}
    for entry in result['tasks']:
        task = current.get(entry['id'])
        entry['available'] = task is not None and task.get('is_active') is not False
        if task:
            entry.setdefault('planned_title', entry['title'])
            entry['title'] = plain_text(task.get('title') or 'Detyrë')
            entry['status'] = task['status']
            entry['due_date'] = task.get('due_date')
            entry['start_date'] = task.get('start_date')
            entry['completed_at'] = task.get('completed_at')
            entry['task_type'] = task_type(task)
            entry['is_morning_priority'] = is_morning_priority_row(task)
            if report_day is not None:
                entry['pause_label'] = pause_label_on_day(task.get('pause_periods'), report_day)
            entry['progress_percentage'] = task.get('progress_percentage')
            entry['comment'] = task.get('user_comment')
    if 'continued_tasks' in result['next']:
        following = result['next']
        old_ids = {t['id'] for t in following['continued_tasks']}
        live = {t['id']: t for t in result['next_options']}
        anchors = [{**t, 'title': plain_text(current[t['id']].get('title') or 'Detyrë'),
                    'status': current[t['id']]['status']} for t in following['continued_tasks']
                   if t['id'] in current and current[t['id']].get('is_active') is not False
                   and current[t['id']]['status'] in {'TODO', 'IN_PROGRESS'}]
        following['continued_tasks'] = anchors
        following['selected_tasks'] = anchors + [live[t['id']] for t in following.get('selected_tasks', [])
            if t['id'] not in old_ids and t['id'] in live]
        following['answer'] = '\n'.join(t['title'] for t in following['selected_tasks']) or None
        anchor_ids = {t['id'] for t in anchors}
        result['next_options'] = [t for t in result['next_options'] if t['id'] not in anchor_ids]
    return result


async def sync_jobs(db, at):
    """Read revisions for today's sent cards; preparation still verifies each actor.

    No task, answer or delivery state is changed by this scan. Fingerprinting IDs
    as well as timestamps detects deletes/reassignment, without a task-write hook.
    """
    rows = (await db.execute(select(DiscordReminder, DiscordLink).join(
        DiscordLink, DiscordLink.id == DiscordReminder.link_id).join(User, User.id == DiscordLink.user_id).where(
        DiscordReminder.day == at.date(), DiscordReminder.bucket.in_(SLOTS),
        DiscordReminder.one_h_report.is_not(None), DiscordReminder.sent_at.is_not(None),
        DiscordReminder.message_ids.is_not(None), DiscordLink.enabled.is_(True),
        DiscordLink.channel_id.is_not(None), DiscordLink.guild_id == settings.DISCORD_GUILD_ID,
        User.is_active.is_(True)).order_by(DiscordReminder.id))).all()
    revisions, jobs = {}, []
    for reminder, link in rows:
        if not reminder.message_ids:
            continue
        if link.user_id not in revisions:
            owned = or_(Task.assigned_to == link.user_id, Task.id.in_(select(TaskAssignee.task_id).where(
                TaskAssignee.user_id == link.user_id)))
            owned_ids = select(Task.id).where(owned)
            tasks = (await db.execute(select(Task.id, Task.updated_at, Task.status, Task.is_active).where(
                owned).order_by(Task.id))).all()
            comments = (await db.execute(select(TaskUserComment.task_id, TaskUserComment.updated_at).where(
                TaskUserComment.user_id == link.user_id, TaskUserComment.task_id.in_(owned_ids))
                .order_by(TaskUserComment.task_id))).all()
            slots = (await db.execute(select(TaskOneHReportSlot.task_id, TaskOneHReportSlot.updated_at,
                TaskOneHReportSlot.one_h_report_slot).where(TaskOneHReportSlot.report_date == at.date(),
                TaskOneHReportSlot.task_id.in_(owned_ids)).order_by(TaskOneHReportSlot.task_id))).all()
            revisions[link.user_id] = repr((tasks, comments, slots))
        revision = sha256((revisions[link.user_id] + json.dumps(reminder.one_h_report, sort_keys=True,
            default=str) + repr(reminder.message_ids)).encode()).hexdigest()
        jobs.append({'id': str(reminder.id), 'bucket': reminder.bucket, 'revision': revision,
                     'message_ids': reminder.message_ids, 'discord_user_id': link.discord_user_id,
                     'guild_id': link.guild_id, 'channel_id': link.channel_id})
    return jobs


def all_done(report):
    return bool(report['tasks']) and all(settled_for_questions(t['status']) for t in report['tasks'])


def report_state(report):
    day = report_day(report)
    eligible = [t for t in report['tasks'] if item_question(t, day)]
    outstanding = [t for t in eligible if not t['answer']]
    needs_next = report.get('slot') not in FOLLOW_UP_ONLY_SLOTS and not report['next']['answer']
    if not outstanding and not needs_next:
        return 'DONE'
    if any(t['answer'] or t['history'] for t in report['tasks']) or report['next']['answer']:
        return 'PARTIAL'
    return 'WAITING'


def presentation(reminder, requested=None):
    report = reminder.one_h_report
    candidates = [{**t, 'question': prompt, 'asks_completion': item_asks_completion(t, reminder.day)}
                  for t in report['tasks'] if (prompt := item_question(t, reminder.day))]
    next_question = {'id': 'next', 'title': 'Slotin tjetër', 'status': 'DONE', 'question': NEXT_QUESTION, **report['next']}
    selected = next((t for t in candidates if t['id'] == requested), None) if requested else None
    selected = selected or next((t for t in candidates if not t.get('answer') and not t.get('skipped')), None)
    return {'id': str(reminder.id), 'date': reminder.day.isoformat(), 'bucket': reminder.bucket,
            'state': report_state(report), 'tasks': report['tasks'],
            'questions': candidates if reminder.bucket in FOLLOW_UP_ONLY_SLOTS else [*candidates, next_question],
            'current': selected, 'next': report['next'], 'next_options': report.get('next_options', []),
            'next_options_key': next_options_key(report), 'message_ids': getattr(reminder, 'message_ids', None) or []}


def save_answer(report, item_id, text, expected_at, request_id, at, *, skip=False, question_status=None, asks_completion=None, continuation=None):
    result = deepcopy(report)
    item = result['next'] if item_id == 'next' else next((t for t in result['tasks'] if t['id'] == item_id), None)
    if item is None:
        raise HTTPException(404, 'Detyra nuk është pjesë e këtij raportimi.')
    if any(h.get('request_id') == request_id for t in [*result['tasks'], result['next']] for h in t['history']):
        return result
    prompt = NEXT_QUESTION if item_id == 'next' else item_question(item, report_day(result))
    if not prompt:
        raise HTTPException(409, 'Gjendja e detyrave ndryshoi. Rifresko raportimin.')
    if question_status and item_id != 'next' and question_status != item['status']:
        raise HTTPException(409, 'Gjendja e detyrës ndryshoi. Rifresko raportimin.')
    if asks_completion is not None and item_id != 'next' and item['status'] == 'IN_PROGRESS' and asks_completion != item_asks_completion(item, report_day(result)):
        raise HTTPException(409, 'Afati i detyrës ndryshoi. Rifresko raportimin.')
    if not skip and not text.strip():
        raise HTTPException(422, 'Shkruaj përgjigjen.')
    item['skipped'] = skip
    if not skip:
        item['answer'], item['expected_at'] = text.strip(), expected_at.strip() or None
        if item_id == 'next':
            item['selected_tasks'], item['selection_kind'] = [], 'OTHER'
            item.pop('continued_tasks', None)
    item['history'].append({'kind': 'SKIP' if skip else 'ANSWER', 'request_id': request_id,
                            'question': prompt, 'answer': text.strip(), 'expected_at': expected_at.strip() or None,
                            'at': at.isoformat()})
    if not skip and item_id != 'next' and continuation and continuation.strip():
        following = result['next']
        following.update(answer=continuation.strip(), expected_at=None, selected_tasks=[], selection_kind='OTHER')
        following.pop('continued_tasks', None)
        following['history'].append({'kind': 'ANSWER', 'request_id': request_id,
                                    'question': NEXT_QUESTION, 'answer': continuation.strip(),
                                    'expected_at': None, 'at': at.isoformat()})
    return result


def save_continue(report, item_id, request_id, at, *, question_status=None, asks_completion=None):
    if any(h.get('request_id') == request_id for t in [*report['tasks'], report['next']] for h in t['history']):
        return report
    item = next((t for t in report['tasks'] if t['id'] == item_id), None)
    if item is None:
        raise HTTPException(404, 'Detyra nuk është pjesë e këtij raportimi.')
    if item.get('follow_up'):
        raise HTTPException(409, 'Përdor Koment për t’iu përgjigjur pyetjes së detyrës.')
    if any(t['id'] == item_id for t in report['next'].get('continued_tasks', [])):
        return report
    result = save_answer(report, item_id, 'Po, vazhdoj.', item.get('expected_at') or '', request_id, at,
        question_status=question_status, asks_completion=asks_completion)
    selected = next((t for t in result.get('next_options', []) if t['id'] == item_id), None) or {
        'id': item_id, 'title': item['title'], 'status': item['status'], 'slot': result['slot'],
        'group': 'CURRENT', 'task_type': item.get('task_type', '1H')}
    following = result['next']
    anchors = following.get('continued_tasks', []) + [deepcopy(selected)]
    following['continued_tasks'] = anchors
    ids = {t['id'] for t in anchors}
    chosen = anchors + [t for t in following.get('selected_tasks', []) if t['id'] not in ids]
    answer = '\n'.join(t['title'] for t in chosen)
    following.update(answer=answer, selected_tasks=chosen, selection_kind='TASKS', skipped=False, expected_at=None)
    following['history'].append({'kind': 'ANSWER', 'request_id': request_id, 'question': NEXT_QUESTION,
        'answer': answer, 'selected_tasks': deepcopy(chosen), 'selection_kind': 'TASKS', 'at': at.isoformat()})
    result['next_options'] = [t for t in result.get('next_options', []) if t['id'] not in ids]
    return result


async def save_report_comment(db, user, reminder, item_id, request_id, at):
    """Append the accepted answer through task permissions, before the report commits."""
    from app.api.routers.tasks import TaskCommentUpdate, update_task_user_comment_in_session
    item = next(t for t in reminder.one_h_report['tasks'] if t['id'] == item_id)
    lines = [f'1H {reminder.day:%d.%m.%Y} · {reminder.bucket}', item['answer']]
    if item.get('expected_at'):
        lines.append('Afati i planifikuar: ' + item['expected_at'])
    following = reminder.one_h_report['next']
    if any(h.get('request_id') == request_id for h in following['history']):
        lines.append('Vazhdimi: ' + following['answer'])
    await update_task_user_comment_in_session(uuid.UUID(item_id), TaskCommentUpdate(comment='\n'.join(lines)),
                                             db, user, append=True)


def save_next_choices(report, task_ids, request_id, at, *, page=0, none=False, options_key=None):
    result = deepcopy(report)
    item = result['next']
    if any(h.get('request_id') == request_id for t in [*result['tasks'], item] for h in t['history']):
        return result
    if not none and options_key is not None and options_key != next_options_key(result):
        raise HTTPException(409, 'Lista e detyrave ndryshoi. Rifresko vazhdimin.')
    options = result.get('next_options', [])
    page_ids = {t['id'] for t in options[page * 25:(page + 1) * 25]}
    if not none and (not page_ids or not set(task_ids) <= page_ids):
        raise HTTPException(409, 'Lista e detyrave ndryshoi. Rifresko vazhdimin.')
    keep = {t['id'] for t in item.get('selected_tasks', [])} - page_ids
    chosen = [] if none else [*item.get('continued_tasks', []), *[t for t in options if t['id'] in keep | set(task_ids)]]
    if none:
        item.pop('continued_tasks', None)
    answer = 'Nuk kam vazhdim të planifikuar.' if none else '\n'.join(t['title'] for t in chosen) or None
    item.update(answer=answer, expected_at=None, selected_tasks=chosen,
                selection_kind='NONE' if none else 'TASKS', skipped=False)
    item['history'].append({'kind': 'ANSWER', 'request_id': request_id, 'question': NEXT_QUESTION,
                            'answer': answer or '', 'selected_tasks': deepcopy(chosen),
                            'selection_kind': item['selection_kind'], 'at': at.isoformat()})
    return result


async def reminder_for(db, reminder_id, link, at, *, lock=False):
    row = await db.get(DiscordReminder, reminder_id, with_for_update=lock, populate_existing=True)
    if not row or row.link_id != link.id or row.bucket not in SLOTS or row.day != at.date():
        raise HTTPException(404, 'Ky raportim nuk është i disponueshëm. Përdor /detyrat.')
    return row


async def capture_action(db, link, action, at):
    """Keep outcomes as outcomes, not as answers or invented successful writes."""
    rows = (await db.execute(select(DiscordReminder).where(
        DiscordReminder.link_id == link.id, DiscordReminder.day == at.date(),
        DiscordReminder.bucket.in_(SLOTS), DiscordReminder.one_h_report.is_not(None),
    ).order_by(DiscordReminder.bucket.desc()).with_for_update())).scalars().all()
    row = next((r for r in rows if any(t['id'] == str(action.task_id) for t in r.one_h_report['tasks'])), None)
    if not row:
        return
    report = deepcopy(row.one_h_report)
    item = next((t for t in report['tasks'] if t['id'] == str(action.task_id)), None)
    if not item or any(h.get('request_id') == action.id for h in item['history']):
        return
    result = action.result or {}
    reply = result.get('reply', {})
    after = reply.get('task')
    if after:
        item['status'] = after['status']
        item['comment'] = after.get('user_comment')
        item['progress_percentage'] = after.get('progress_percentage')
    item['history'].append({'kind': 'ACTION', 'request_id': action.id, 'at': at.isoformat(),
                            'instruction': action.instruction, 'status': action.status,
                            'message': reply.get('message'),
                            'operations': result.get('operations', [])})
    row.one_h_report = report


def slot_id(day, slot):
    return uuid.uuid5(uuid.NAMESPACE_URL, f'primeflow:discord-1h:{day}:{slot}')


async def slot_groups(db):
    rows = (await db.execute(select(DiscordReminder.day, DiscordReminder.bucket).join(
        DiscordLink, DiscordLink.id == DiscordReminder.link_id).where(
        DiscordReminder.one_h_report.is_not(None), DiscordReminder.bucket.in_(SLOTS),
        DiscordLink.guild_id == settings.DISCORD_GUILD_ID,
    ).distinct().order_by(DiscordReminder.day.desc(), DiscordReminder.bucket.desc()))).all()
    return [(day, slot) for day, slot in rows]


async def reports_for(db, day, slot):
    from app.models.discord_m2_postponement import DiscordM2Postponement
    from app.services.discord_m2_postponements import STATUS_LABELS
    rows = (await db.execute(select(DiscordReminder, User.full_name, User.id).join(
        DiscordLink, DiscordLink.id == DiscordReminder.link_id).join(User, User.id == DiscordLink.user_id).where(
        DiscordReminder.day == day, DiscordReminder.bucket == slot,
        DiscordReminder.one_h_report.is_not(None), DiscordLink.guild_id == settings.DISCORD_GUILD_ID,
    ).order_by(User.full_name))).all()
    results = [{'id': str(row.id), 'user_id': str(uid), 'name': name,
             'state': report_state(row.one_h_report), 'sent_at': row.sent_at.isoformat() if row.sent_at else None,
             **deepcopy(row.one_h_report)} for row, name, uid in rows]
    links = {str(row.id): row.link_id for row, _, _ in rows}
    requests = (await db.execute(select(DiscordM2Postponement).where(
        DiscordM2Postponement.day == day, DiscordM2Postponement.requester_link_id.in_(list(links.values())),
    ).order_by(DiscordM2Postponement.created_at))).scalars().all() if links else []
    for report in results:
        for item in report['tasks']:
            item['postponements'] = [{'id': str(r.id), 'status': r.status, 'label': STATUS_LABELS[r.status],
                'comment': r.comment, 'proposed_dates': r.proposed_dates, 'at': r.created_at.isoformat()}
                for r in requests if r.requester_link_id == links[report['id']] and str(r.task_id) == item['id']]
    return results


def virtual_meeting(day, slot):
    return {'id': str(slot_id(day, slot)), 'date': day.isoformat(), 'slot': slot, 'status': 'DISCORD_REPORT',
            'started_at': None, 'staff_started_at': None, 'ended_at': None, 'duration_minutes': None,
            'summary_status': None, 'has_summary': False, 'error': None, 'people': []}
