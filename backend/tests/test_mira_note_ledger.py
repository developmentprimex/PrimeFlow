"""BZ i shënimeve: the day's Mira points and where each one was placed (disposable PostgreSQL schema)."""
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.db import Base
from app.models.discord_voice_meeting import DiscordVoiceSegment as Segment, MiraMeetingTaskComments
from app.models.ga_note import GaNote
from app.models.mira_memory import MiraMemoryEvent as Event, MiraNotePlacement as Placement
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_user_comment import TaskUserComment
from app.models.user import User
from app.services import discord_voice_meetings as voice
from app.services import mira_note_ledger as ledger
from tests import test_mira_memory_service as memory_tests


class NoteLedgerTests(memory_tests.MemoryServiceTests):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        tables = {Placement.__table__, TaskAssignee.__table__, TaskUserComment.__table__,
            MiraMeetingTaskComments.__table__, Task.__table__}
        while True:
            expanded = tables | {fk.column.table for t in tables for fk in t.foreign_keys}
            if expanded == tables:
                break
            tables = expanded
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=list(tables), checkfirst=True))
        self.day = voice.now().astimezone(ledger.zone()).date()

    async def point(self, meeting, title, *, kind='TASK', status='OPEN', refs=(0,), **details):
        item = await self.item(title, status=status)
        async with self.sessions() as db:
            (await db.get(type(item), item.id)).kind = kind
            db.add(Event(id=uuid.uuid4(), item_id=item.id, kind='MENTION', text=f'U tha: {title}',
                meeting_id=meeting.id, refs=list(refs), details=details or None,
                created_at=meeting.started_at))
            await db.commit()
        return item

    async def segment(self, meeting, sequence=0, speaker_id='12'):
        row = Segment(id=uuid.uuid4(), session_id=meeting.id, sequence=sequence, speaker_id=speaker_id,
            speaker_name='Mira Test', start_ms=sequence * 1000, end_ms=sequence * 1000 + 900, content_hash='h',
            status='DONE', transcript='Tekst')
        async with self.sessions() as db:
            db.add(row)
            await db.commit()
        return row

    async def task(self, title, *, minutes_ago=0):
        row = Task(id=uuid.uuid4(), title=title, assigned_to=self.uid, department_id=self.did,
            created_at=voice.now() - timedelta(minutes=minutes_ago))
        async with self.sessions() as db:
            db.add(row)
            await db.commit()
        return row

    async def ledger(self, user_id=None):
        async with self.sessions() as db:
            user = await db.get(User, user_id or self.uid)
            return await ledger.day_ledger(db, user, self.day)

    async def test_lists_todays_follow_up_points_with_meeting_and_owner(self):
        today = await self.meeting(minutes_ago=30, title='1H 10:00')
        async with self.sessions() as db:
            (await db.get(type(today), today.id)).request_id = 'auto1h-202612101000'
            await db.commit()
        old = await self.meeting(minutes_ago=60 * 24 * 3, title='1H e vjetër')
        await self.point(today, 'STD – Klienti Lipo', assignee='Mira Test', project='STD')
        await self.point(today, 'Vetëm informacion', kind='INFO')
        await self.point(today, 'E gabuar', status='WRONG')
        await self.point(old, 'Nga dita tjetër')
        result = await self.ledger()
        self.assertEqual([row['title'] for row in result['items']], ['STD – Klienti Lipo'])
        item = result['items'][0]
        self.assertEqual((item['state'], item['group'], item['owners'], item['project'], item['mine']),
            ('open', 'new', ['MT'], 'STD', True))
        self.assertEqual(item['meetings'], [str(today.id)])
        self.assertEqual(result['meetings'][0]['group'], '1H')
        self.assertEqual(result['counts'], {'total': 1, 'open': 1, 'manual': 0, 'auto': 0})

    async def test_owner_falls_back_to_the_speaker_discord_link(self):
        meeting = await self.meeting(minutes_ago=10)
        await self.segment(meeting, 0, speaker_id='12')
        await self.point(meeting, 'Pa përgjegjës')
        self.assertEqual((await self.ledger())['items'][0]['owners'], ['MT'])

    async def test_manual_mark_and_undo(self):
        meeting = await self.meeting(minutes_ago=10)
        item = await self.point(meeting, 'Thirre klientin')
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            self.assertEqual((await ledger.mark_placed(db, user, item.id))['state'], 'manual')
        result = await self.ledger()
        self.assertEqual(result['items'][0]['state'], 'manual')
        self.assertEqual(result['items'][0]['placement']['by'], 'MT')
        self.assertEqual(result['counts']['manual'], 1)
        async with self.sessions() as db:
            user = await db.get(User, self.uid)
            await ledger.mark_placed(db, user, item.id)
            await ledger.unmark_placed(db, user, item.id)
        self.assertEqual((await self.ledger())['items'][0]['state'], 'open')

    async def test_only_manual_placements_can_be_undone(self):
        meeting = await self.meeting(minutes_ago=10)
        item = await self.point(meeting, 'Oferta')
        async with self.sessions() as db:
            db.add(Placement(item_id=item.id, kind='TASK', source='AUTO', placed_at=voice.now()))
            await db.commit()
            user = await db.get(User, self.uid)
            with self.assertRaises(HTTPException) as raised:
                await ledger.unmark_placed(db, user, item.id)
        self.assertEqual(raised.exception.status_code, 409)

    async def test_task_comment_proposals_on_the_same_segment_place_or_suggest(self):
        meeting = await self.meeting(minutes_ago=10)
        first, second = await self.segment(meeting, 0), await self.segment(meeting, 1)
        saved_task, suggested_task = await self.task('Website – kontakti'), await self.task('STD – Porositë e Lipos')
        await self.point(meeting, 'Numri i telefonit', refs=(0,))
        await self.point(meeting, 'Klienti Lipo, bëje këtë', refs=(1,))
        async with self.sessions() as db:
            db.add(MiraMeetingTaskComments(meeting_id=meeting.id, proposals=[
                {'id': 'a', 'segment_id': str(first.id), 'saved_task_id': str(saved_task.id)},
                {'id': 'b', 'segment_id': str(second.id), 'suggested_task_id': str(suggested_task.id)}]))
            await db.commit()
        items = {row['title']: row for row in (await self.ledger())['items']}
        self.assertEqual(items['Numri i telefonit']['state'], 'auto')
        self.assertEqual(items['Numri i telefonit']['placement']['kind'], 'TASK_COMMENT')
        suggested = items['Klienti Lipo, bëje këtë']
        self.assertEqual((suggested['state'], suggested['group'], suggested['task']['title']),
            ('open', 'existing', 'STD – Porositë e Lipos'))

    async def test_closed_in_meeting_counts_as_done(self):
        meeting = await self.meeting(minutes_ago=10)
        await self.point(meeting, 'U dërgua', status='CLOSED')
        result = await self.ledger()
        self.assertEqual(result['items'][0]['state'], 'closed')
        self.assertEqual(result['counts'], {'total': 1, 'open': 0, 'manual': 0, 'auto': 1})

    async def test_auto_place_accepts_only_quoted_matches_after_the_meeting(self):
        meeting = await self.meeting(minutes_ago=30)
        lipo = await self.point(meeting, 'Oferta për Lipon')
        mobi = await self.point(meeting, 'Takim me Mobin')
        task = await self.task('STD: Përgatit ofertën për Lipon deri të premten', minutes_ago=5)
        await self.task('Detyrë e vjetër për Mobin', minutes_ago=120)
        calls = []

        async def asker(points, options):
            calls.append((points, options))
            lipo_key = next(i for i, p in enumerate(points, 1) if p['titulli'] == 'Oferta për Lipon')
            mobi_key = next(i for i, p in enumerate(points, 1) if p['titulli'] == 'Takim me Mobin')
            task_key = next(i for i, o in enumerate(options, 1) if o['task_id'] == task.id)
            return [{'point': f'P{lipo_key}', 'candidate': f'K{task_key}', 'evidence': 'ofertën për Lipon'},
                {'point': f'P{mobi_key}', 'candidate': f'K{task_key}', 'evidence': 'nuk ekziston'}]

        async with self.sessions() as db:
            stats = await ledger.auto_place(db, self.day, asker=asker)
        self.assertEqual(stats, {'checked': 2, 'placed': 1})
        self.assertEqual(len(calls[0][1]), 1)  # the task created before the meeting is not a candidate
        async with self.sessions() as db:
            rows = {row.item_id: row for row in await db.scalars(select(Placement))}
        self.assertEqual((rows[lipo.id].kind, rows[lipo.id].source, rows[lipo.id].task_id), ('TASK', 'AUTO', task.id))
        self.assertIsNone(rows[mobi.id].kind)
        self.assertIsNotNone(rows[mobi.id].checked_at)
        async with self.sessions() as db:
            self.assertEqual(await ledger.auto_place(db, self.day, asker=asker), {'checked': 0, 'placed': 0})
        self.assertEqual(len(calls), 1)

    async def test_auto_place_reads_px_notes_but_not_mira_meeting_notes(self):
        meeting = await self.meeting(minutes_ago=30)
        await self.point(meeting, 'Kampionët')
        async with self.sessions() as db:
            note = GaNote(id=uuid.uuid4(), content='Furnitori dërgoi kampionët', created_by=self.uid)
            mira_note = GaNote(id=uuid.uuid4(), content='Shënimet e takimit: kampionët', created_by=self.uid)
            db.add_all([note, mira_note])
            await db.flush()
            meeting_row = await db.get(type(meeting), meeting.id)
            meeting_row.saved_note_id = mira_note.id
            await db.commit()
        seen = []

        async def asker(points, options):
            seen.extend(options)
            return [{'point': 'P1', 'candidate': 'K1', 'evidence': 'dërgoi kampionët'}]

        async with self.sessions() as db:
            self.assertEqual(await ledger.auto_place(db, self.day, asker=asker), {'checked': 1, 'placed': 1})
        self.assertEqual([option['note_id'] for option in seen], [note.id])


# The inherited meeting and memory tests already run in their own modules.
for _name in dir(memory_tests.MemoryServiceTests):
    if _name.startswith('test_') and _name not in NoteLedgerTests.__dict__:
        setattr(NoteLedgerTests, _name, None)
