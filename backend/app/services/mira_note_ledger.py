"""BZ i shënimeve: every follow-up point Mira heard on a day, and where it was placed.

A point counts as placed when it was written into a task, a task comment or a PX Note,
when a meeting closed it, or when a person confirms it by hand.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.models.discord_assistant import DiscordLink
from app.models.discord_voice_meeting import (DiscordVoiceMeeting as Meeting, DiscordVoiceSegment as Segment,
    MiraMeetingTaskComments)
from app.models.ga_note import GaNote
from app.models.mira_memory import MiraMemoryEvent as Event, MiraMemoryItem as Item, MiraNotePlacement as Placement
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_user_comment import TaskUserComment
from app.models.user import User
from app.services import mira_memory, mira_prompts
from app.services.mira_development_name import meeting_title
from app.services.mira_memory import normalized, now

log = logging.getLogger(__name__)
PLACED_KINDS = ('TASK', 'TASK_COMMENT', 'PX_NOTE', 'MANUAL')
CANDIDATE_LIMIT = 200
TEXT_LIMIT = 400


def zone():
    return ZoneInfo(settings.APP_TIMEZONE)


def day_bounds(day: date):
    start = datetime.combine(day, time.min, zone())
    return start, start + timedelta(days=1)


def initials(name: str) -> str:
    from app.services.tomorrow_print_report import _initials
    return _initials(name or '')


def meeting_group(meeting) -> str:
    if (meeting.request_id or '').startswith('auto1h-'):
        return '1H'
    return 'AI_AGENT' if meeting.recorder == 'ai_agent' else 'OTHER'


def meeting_card(meeting) -> dict:
    group = meeting_group(meeting)
    title = meeting.mira_title or (meeting_title(meeting.title) if group == 'AI_AGENT' else meeting.title)
    return {'id': str(meeting.id), 'source': 'discord', 'title': title, 'group': group,
        'recorder': meeting.recorder, 'has_custom_title': bool(meeting.mira_title),
        'started_at': (meeting.started_at or meeting.created_at).isoformat()}


def first_line(text: str | None, limit=120) -> str:
    line = next((part.strip() for part in (text or '').splitlines() if part.strip()), '')
    return line if len(line) <= limit else line[:limit - 1] + '…'


class People:
    """Resolve the names Mira heard to PrimeFlow users."""

    def __init__(self, users, discord_links):
        self.users = {user.id: user for user in users}
        self.by_discord = dict(discord_links)
        self.by_name, self.by_initials = defaultdict(set), defaultdict(set)
        for user in users:
            for value in (user.full_name, user.username):
                if value:
                    self.by_name[normalized(value)].add(user.id)
            first = normalized(user.full_name or '').split()
            if first:
                self.by_name[first[0]].add(user.id)
            self.by_initials[initials(user.full_name or '')].add(user.id)

    def match(self, name: str | None):
        if not name:
            return None
        key = normalized(name)
        found = self.by_name.get(key) or (self.by_initials.get(name.strip().upper())
            if 2 <= len(name.strip()) <= 4 and name.strip().isalpha() else None)
        return next(iter(found)) if found and len(found) == 1 else None

    def label(self, user_id) -> str:
        user = self.users.get(user_id)
        return initials(user.full_name or user.username or '') if user else ''


async def collect(db, day: date) -> dict:
    """All follow-up points from the day's recorded meetings with their placement state."""
    start, end = day_bounds(day)
    started = Meeting.started_at.is_not(None)
    meetings = (await db.scalars(select(Meeting).where(Meeting.status.in_(mira_memory.RECORD_STATUSES),
        ((started & (Meeting.started_at >= start) & (Meeting.started_at < end))
         | (~started & (Meeting.created_at >= start) & (Meeting.created_at < end)))))).all()
    if not meetings:
        return {'meetings': {}, 'items': [], 'people': None}
    meetings = sorted(meetings, key=lambda row: (row.started_at or row.created_at, str(row.id)))
    by_meeting = {row.id: row for row in meetings}
    rows = (await db.execute(select(Event, Item).join(Item, Item.id == Event.item_id)
        .where(Event.meeting_id.in_(list(by_meeting)), Event.kind.in_(mira_memory.HISTORY),
            Item.status != 'WRONG', Item.kind.in_(mira_memory.FOLLOW_UP_KINDS))
        .order_by(Event.created_at, Event.id))).all()
    segments = {(session_id, sequence): (segment_id, speaker_id) for segment_id, session_id, sequence, speaker_id in
        await db.execute(select(Segment.id, Segment.session_id, Segment.sequence, Segment.speaker_id)
            .where(Segment.session_id.in_(list(by_meeting))))}
    segment_keys = {segment_id: key for key, (segment_id, _) in segments.items()}
    users = (await db.scalars(select(User).where(User.is_active.is_(True), User.non_service_filter()))).all()
    links = (await db.execute(select(DiscordLink.discord_user_id, DiscordLink.user_id))).all()
    people = People(users, links)

    items = {}
    for event, item in rows:
        entry = items.setdefault(item.id, {'item': item, 'meetings': [], 'refs': set(), 'speaker_ids': [],
            'assignee': None, 'project': None, 'deadline_text': None, 'text': event.text})
        if event.meeting_id not in entry['meetings']:
            entry['meetings'].append(event.meeting_id)
        details = event.details or {}
        for field in ('assignee', 'project', 'deadline_text'):
            if details.get(field):
                entry[field] = details[field]
        entry['text'] = event.text
        for ref in event.refs or []:
            entry['refs'].add((event.meeting_id, ref))
            speaker = segments.get((event.meeting_id, ref), (None, None))[1]
            if speaker and speaker not in entry['speaker_ids']:
                entry['speaker_ids'].append(speaker)

    # Mira's task-comment proposals cite transcript segments; a point citing the same segment is that update.
    links_by_item = {}
    proposal_rows = (await db.execute(select(MiraMeetingTaskComments.meeting_id, MiraMeetingTaskComments.proposals)
        .where(MiraMeetingTaskComments.meeting_id.in_(list(by_meeting))))).all()
    for _, proposals in proposal_rows:
        for proposal in proposals or []:
            if proposal.get('dismissed_at'):
                continue
            keys = {segment_keys.get(_uuid(proposal.get(name))) for name in ('segment_id', 'reference_segment_id')} - {None}
            task_id = proposal.get('saved_task_id') or proposal.get('suggested_task_id')
            if not keys or not task_id:
                continue
            for item_id, entry in items.items():
                if entry['refs'] & keys:
                    current = links_by_item.get(item_id)
                    if current is None or (proposal.get('saved_task_id') and not current['saved']):
                        links_by_item[item_id] = {'task_id': _uuid(task_id), 'saved': bool(proposal.get('saved_task_id'))}

    placements = {row.item_id: row for row in await db.scalars(select(Placement).where(Placement.item_id.in_(list(items))))} \
        if items else {}
    task_ids = {link['task_id'] for link in links_by_item.values()} | {row.task_id for row in placements.values()}
    task_ids.discard(None)
    tasks = {row.id: row for row in await db.execute(select(Task.id, Task.title, Task.assigned_to)
        .where(Task.id.in_(task_ids)))} if task_ids else {}
    task_people = defaultdict(set)
    if task_ids:
        for task_id, user_id in await db.execute(select(TaskAssignee.task_id, TaskAssignee.user_id)
                .where(TaskAssignee.task_id.in_(task_ids))):
            task_people[task_id].add(user_id)
        for task in tasks.values():
            if task.assigned_to:
                task_people[task.id].add(task.assigned_to)
    note_ids = {row.ga_note_id for row in placements.values() if row.ga_note_id}
    notes = dict((await db.execute(select(GaNote.id, GaNote.content).where(GaNote.id.in_(note_ids)))).all()) \
        if note_ids else {}

    result = []
    for item_id, entry in items.items():
        item = entry['item']
        owner = people.match(entry['assignee'])
        owners = [owner] if owner else [user for speaker in entry['speaker_ids']
            if (user := people.by_discord.get(speaker))]
        owners = list(dict.fromkeys(owners))
        link = links_by_item.get(item_id)
        placement = placements.get(item_id)
        task = tasks.get(link['task_id']) if link else None
        if placement and placement.kind:
            state = 'manual' if placement.source == 'MANUAL' else 'auto'
            placed_task = tasks.get(placement.task_id)
            where = {'kind': placement.kind,
                'task': {'id': str(placed_task.id), 'title': first_line(placed_task.title)} if placed_task else None,
                'note': {'id': str(placement.ga_note_id), 'title': first_line(notes.get(placement.ga_note_id))}
                    if placement.ga_note_id in notes else None,
                'by': people.label(placement.placed_by_user_id) or None,
                'at': placement.placed_at.isoformat() if placement.placed_at else None}
        elif link and link['saved'] and task:
            state, where = 'auto', {'kind': 'TASK_COMMENT', 'task': {'id': str(task.id), 'title': first_line(task.title)},
                'note': None, 'by': None, 'at': None}
        elif item.status == 'CLOSED':
            state, where = 'closed', {'kind': 'CLOSED', 'task': None, 'note': None, 'by': None, 'at': None}
        else:
            state, where = 'open', None
        result.append({
            'id': str(item.id), 'title': item.title, 'description': item.description, 'kind': item.kind,
            'project': entry['project'], 'deadline_text': entry['deadline_text'],
            'group': 'existing' if task else 'new',
            'task': {'id': str(task.id), 'title': first_line(task.title)} if task else None,
            'owners': [people.label(user_id) for user_id in owners if people.label(user_id)]
                or ([initials(entry['assignee'])] if entry['assignee'] else []),
            'owner_ids': [str(user_id) for user_id in owners],
            'task_people': [str(user_id) for user_id in task_people.get(task.id, ())] if task else [],
            'meetings': [str(meeting_id) for meeting_id in entry['meetings']],
            'state': state, 'placement': where,
            '_checked_at': placement.checked_at if placement else None,
            '_first_at': by_meeting[entry['meetings'][0]].started_at or by_meeting[entry['meetings'][0]].created_at,
        })
    return {'meetings': {str(row.id): meeting_card(row) for row in meetings}, 'items': result, 'people': people}


def _uuid(value):
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


async def day_ledger(db, user, day: date) -> dict:
    data = await collect(db, day)
    items = []
    for item in data['items']:
        public = {key: value for key, value in item.items() if not key.startswith('_')}
        public['mine'] = str(user.id) in item['owner_ids'] or str(user.id) in item['task_people']
        items.append(public)
    order = {'open': 0, 'manual': 1, 'auto': 2, 'closed': 3}
    meeting_order = list(data['meetings'])
    items.sort(key=lambda row: (order[row['state']], meeting_order.index(row['meetings'][0]), row['title']))
    counts = {'total': len(items), 'open': sum(row['state'] == 'open' for row in items),
        'manual': sum(row['state'] == 'manual' for row in items),
        'auto': sum(row['state'] in ('auto', 'closed') for row in items)}
    return {'day': day.isoformat(), 'meetings': list(data['meetings'].values()), 'items': items, 'counts': counts}


async def _placement_for_update(db, item_id):
    if await db.get(Item, item_id) is None:
        raise HTTPException(404, 'Pika nuk u gjet.')
    await db.execute(insert(Placement).values(item_id=item_id).on_conflict_do_nothing(index_elements=['item_id']))
    return await db.get(Placement, item_id, with_for_update=True, populate_existing=True)


async def mark_placed(db, user, item_id) -> dict:
    row = await _placement_for_update(db, item_id)
    if row.kind is None:
        row.kind, row.source, row.placed_by_user_id, row.placed_at = 'MANUAL', 'MANUAL', user.id, now()
        row.task_id = row.ga_note_id = row.evidence = None
    await db.commit()
    return {'id': str(item_id), 'state': 'manual' if row.source == 'MANUAL' else 'auto'}


async def unmark_placed(db, user, item_id) -> dict:
    row = await db.get(Placement, item_id, with_for_update=True, populate_existing=True)
    if row is None or row.source != 'MANUAL':
        raise HTTPException(409, 'Vetëm shënimet e vendosura manualisht mund të kthehen.')
    row.kind = row.source = row.placed_by_user_id = row.placed_at = None
    await db.commit()
    return {'id': str(item_id), 'state': 'open'}


# --- Automatic placement -------------------------------------------------------------------------

MATCH_RULES = """Ke pikat që Mira dëgjoi në takimet e sotme dhe detyrat, komentet e detyrave dhe PX Notes
që njerëzit shkruan sot pas takimit. Për secilën pikë gjej kandidatin që e regjistron të njëjtën kërkesë ose
të njëjtin veprim konkret: i njëjti klient ose projekt dhe e njëjta punë. Mos çifto vetëm sepse përmendet i njëjti
klient, person ose fjalë e përgjithshme. Një çiftim i gabuar është më keq se asnjë; kur ke dyshim, lëre pa çiftuar.
Çdo pikë merr më së shumti një kandidat. Te evidence vendos një citim fjalë për fjalë nga teksti i kandidatit
që e dëshmon çiftimin. Kthe matches bosh kur nuk ka çiftime të sigurta."""


async def candidates(db, start, end) -> list[dict]:
    rows = []
    for task_id, title, created_at in await db.execute(select(Task.id, Task.title, Task.created_at)
            .where(Task.is_active.is_(True), Task.created_at >= start, Task.created_at < end)
            .order_by(Task.created_at.desc()).limit(CANDIDATE_LIMIT)):
        rows.append({'kind': 'TASK', 'task_id': task_id, 'note_id': None, 'text': title[:TEXT_LIMIT], 'at': created_at})
    for task_id, title, comment, updated_at in await db.execute(
            select(TaskUserComment.task_id, Task.title, TaskUserComment.comment, TaskUserComment.updated_at)
            .join(Task, Task.id == TaskUserComment.task_id)
            .where(Task.is_active.is_(True), TaskUserComment.comment.is_not(None),
                TaskUserComment.updated_at >= start, TaskUserComment.updated_at < end)
            .order_by(TaskUserComment.updated_at.desc()).limit(CANDIDATE_LIMIT)):
        rows.append({'kind': 'TASK_COMMENT', 'task_id': task_id, 'note_id': None,
            'text': f'{first_line(title)} — {comment}'[:TEXT_LIMIT], 'at': updated_at})
    for note_id, content, created_at in await db.execute(select(GaNote.id, GaNote.content, GaNote.created_at)
            .where(GaNote.created_at >= start, GaNote.created_at < end, GaNote.knowledge_type.is_(None),
                ~GaNote.from_mira)
            .order_by(GaNote.created_at.desc()).limit(CANDIDATE_LIMIT)):
        rows.append({'kind': 'PX_NOTE', 'task_id': None, 'note_id': note_id, 'text': content[:TEXT_LIMIT], 'at': created_at})
    return rows


async def ask_matches(points: list[dict], options: list[dict]) -> list[dict]:
    from app.services import discord_voice_openai as ai

    point_keys = [f'P{index}' for index in range(1, len(points) + 1)]
    option_keys = [f'K{index}' for index in range(1, len(options) + 1)]
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['matches'], 'properties': {
        'matches': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
            'required': ['point', 'candidate', 'evidence'], 'properties': {
                'point': {'type': 'string', 'enum': point_keys},
                'candidate': {'type': 'string', 'enum': option_keys},
                'evidence': {'type': 'string'}}}}}}
    content = json.dumps({
        'pikat': [{'id': key, **point} for key, point in zip(point_keys, points)],
        'kandidatet': [{'id': key, 'lloji': option['kind'], 'teksti': option['text']}
            for key, option in zip(option_keys, options)]}, ensure_ascii=False)
    payload = {'model': settings.DISCORD_AI_MODEL, 'store': False, 'input': [
        {'role': 'system', 'content': await mira_prompts.text('note_ledger')}, {'role': 'user', 'content': content}],
        'text': {'format': {'type': 'json_schema', 'name': 'mira_note_placements', 'strict': True, 'schema': schema}}}
    response = await ai.with_retries('responses', timeout=60, attempts=2, max_wait=3, json=payload)
    return json.loads(ai.output_text(response))['matches']


async def auto_place(db, day: date, *, asker=ask_matches) -> dict:
    """Place today's open points that match a task, task comment or PX Note written after the meeting."""
    stats = {'checked': 0, 'placed': 0}
    data = await collect(db, day)
    open_items = [item for item in data['items'] if item['state'] == 'open']
    if not open_items:
        return stats
    _, end = day_bounds(day)
    start = min(item['_first_at'] for item in open_items)
    options = await candidates(db, start, end)
    if not options:
        return stats
    newest = max(option['at'] for option in options)
    pending = [item for item in open_items if item['_checked_at'] is None or item['_checked_at'] < newest]
    if not pending:
        return stats
    points = [{'titulli': item['title'], 'pershkrimi': item['description'][:TEXT_LIMIT],
        'projekti': item['project'], 'personat': item['owners']} for item in pending]
    matches = await asker(points, options)
    chosen = {}
    for match in matches:
        point, option = int(match['point'][1:]) - 1, int(match['candidate'][1:]) - 1
        if not (0 <= point < len(pending) and 0 <= option < len(options)) or point in chosen:
            continue
        evidence = normalized(match.get('evidence') or '')
        if len(evidence) < 6 or evidence not in normalized(options[option]['text']):
            continue
        candidate_at = options[option]['at']
        if candidate_at < pending[point]['_first_at']:
            continue
        chosen[point] = (options[option], match['evidence'].strip()[:TEXT_LIMIT])
    moment = now()
    for index, item in enumerate(pending):
        row = await _placement_for_update(db, _uuid(item['id']))
        row.checked_at = moment
        if index in chosen and row.kind is None:
            option, evidence = chosen[index]
            row.kind, row.source, row.placed_at = option['kind'], 'AUTO', moment
            row.task_id, row.ga_note_id, row.evidence = option['task_id'], option['note_id'], evidence
            stats['placed'] += 1
    stats['checked'] = len(pending)
    await db.commit()
    return stats
