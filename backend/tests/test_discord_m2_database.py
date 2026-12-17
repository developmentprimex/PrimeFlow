"""Exercise M2 transactions in an isolated, disposable PostgreSQL schema."""
import asyncio
import copy
import os
import unittest
import uuid
from datetime import datetime, time, timedelta, timezone
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://test:test@127.0.0.1/primeflow_test')
os.environ.setdefault('JWT_SECRET', 'discord-m2-database-tests-not-for-production')

from fastapi import HTTPException
from sqlalchemy import select, text, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app import models
from app.db import Base
from app.config import settings
from app.api.routers import discord_m2 as api
from app.models.discord_m2_question import DiscordM2Question as Question
from app.models.discord_assistant import DiscordLink
from app.models.task import Task
from app.models.task_assignee import TaskAssignee
from app.models.task_user_comment import TaskUserComment
from app.models.task_daily_rlz_state import TaskDailyRlzState
from app.models.m2_reporting_points import M2ReportingPointsReport
from app.models.user import User
from app.models.department import Department
from app.models.audit_log import AuditLog
from app.models.common_entry import CommonEntry
from app.models.discord_m2_postponement import DiscordM2Postponement
from app.services.primeflow_report import report_timezone


@unittest.skipUnless(os.getenv('M2_TEST_DATABASE_URL'), 'Set M2_TEST_DATABASE_URL for isolated-schema PostgreSQL checks')
class M2DatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = 'discord_m2_test_' + uuid.uuid4().hex
        self.engine = create_async_engine(os.environ['M2_TEST_DATABASE_URL'], connect_args={
            'server_settings': {'search_path': self.schema}})
        tables = {Question.__table__, M2ReportingPointsReport.__table__, TaskDailyRlzState.__table__, CommonEntry.__table__,
                  TaskUserComment.__table__, TaskAssignee.__table__, AuditLog.__table__, DiscordM2Postponement.__table__}
        tables.update(getattr(self, 'extra_tables', set()))
        if getattr(self, 'full_schema', False):
            # Explicit external schemas (e.g. ga_personal) are independent of
            # these disposable task/report schemas and must not leak into them.
            tables = {table for table in Base.metadata.tables.values() if table.schema is None}
        while True:
            expanded = tables | {fk.column.table for table in tables for fk in table.foreign_keys}
            if expanded == tables:
                break
            tables = expanded
        async with self.engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA {self.schema}'))
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=list(tables)))
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.day = datetime.now(report_timezone()).date()
        self.uid, self.uid2, self.task_id, self.link_id = [uuid.uuid4() for _ in range(4)]
        self.actor = api.Actor(discord_user_id='11', guild_id='22', channel_id='33')
        async with self.sessions() as db:
            department = Department(name='M2 test', code='M2TEST')
            db.add(department)
            await db.flush()
            db.add_all([User(id=self.uid, username='m2one', email='m2one@example.test', password_hash='test',
                             full_name='First Person', department_id=department.id),
                        User(id=self.uid2, username='m2two', email='m2two@example.test', password_hash='test',
                             full_name='Second Person', department_id=department.id)])
            await db.flush()
            db.add(Task(id=self.task_id, title='Test M2', assigned_to=self.uid, status='TODO', is_active=True,
                        start_date=datetime.combine(self.day, time(8), report_timezone()),
                        due_date=datetime.combine(self.day, time(16), report_timezone()),
                        finish_period='AM', one_h_marker='M2'))
            await db.flush()
            db.add(DiscordLink(id=self.link_id, user_id=self.uid, discord_user_id='11', guild_id='22', channel_id='33'))
            db.add(DiscordLink(user_id=self.uid2, discord_user_id='44', guild_id='22', channel_id='55'))
            db.add(TaskUserComment(task_id=self.task_id, user_id=self.uid, comment='Existing task comment'))
            await db.commit()
        self.data = {'unfinished_priority': [{'task_id': str(self.task_id), 'title': 'Test M2', 'status': 'TODO'}]}
        original_lock = api.reports.locked_report
        async def isolated_test_lock(db, day, *, wait=True):
            # Advisory locks are database-wide even with an isolated search_path.
            # Wait for an unrelated schema's short report transaction instead of
            # treating that contention as an empty test collector result.
            return await original_lock(db, day, wait=True)
        self.patchers = [patch.object(settings, 'DISCORD_GUILD_ID', '22'),
                         patch.object(api.service, 'collection_open', return_value=True),
                         patch.object(api.reports, 'locked_report', new=isolated_test_lock),
                         patch.object(api, 'data_with_moves', new=self.fresh_data)]
        for patcher in self.patchers:
            patcher.start()

    async def fresh_data(self, *args):
        return copy.deepcopy(self.data)

    async def asyncTearDown(self):
        for patcher in reversed(self.patchers):
            patcher.stop()
        async with self.engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA {self.schema} CASCADE'))
        await self.engine.dispose()

    async def claim(self):
        async with self.sessions() as db:
            return (await api.claim(db))['jobs']

    async def reply(self, qid, **fields):
        async with self.sessions() as db:
            return await api.answer(uuid.UUID(qid), api.Answer(**self.actor.model_dump(), **fields), db)

    def continuation(self, **fields):
        return api.ContinuePM(**self.actor.model_dump(), **{
            'request_id': '123456', **fields})

    async def test_pm_card_uses_task_heading_instead_of_completed_point(self):
        heading = 'EF/RA/OH: FRG SHTO TICKET'
        point = 'EF: DERGO EMAIL LEIF'
        async with self.sessions() as db:
            task = await db.get(Task, self.task_id)
            task.title = f'EF/RA/OH: FRG [[added]]SHTO TICKET[[/added]]\n[[done]][[added]]{point}[[/added]][[/done]]'
            task.finish_period = 'PM'
            await db.commit()
        self.data = {'pm_continuation': [{'task_id': str(self.task_id), 'title': point, 'status': 'TODO'}]}

        jobs = await self.claim()

        self.assertEqual([(job['kind'], job['snapshot']['title']) for job in jobs], [('continuation', heading)])
        async with self.sessions() as db:
            report = await db.scalar(select(M2ReportingPointsReport))
            self.assertEqual(report.data['pm_continuation'][0]['title'], point)

    async def test_delivery_comment_does_not_confirm_delivery_and_survives_yes(self):
        self.data = {'delivery': [{'task_id': str(self.task_id), 'title': 'System task', 'status': 'TODO'}]}
        qid = uuid.UUID((await self.claim())[0]['id'])
        async with self.sessions() as db:
            await api.add_comment(qid, api.Comment(**self.actor.model_dump(), comment='Koment për sistemoren', request_id='98765'), db)
            question = await db.get(Question, qid)
            self.assertIsNone(question.choice)
            self.assertIsNone(question.answered_at)
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertNotIn(f'delivery_choice:{self.task_id}', report.manual_answers)
        await self.reply(str(qid), choice='PO')
        async with self.sessions() as db:
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertIn('Koment për sistemoren', report.manual_answers[f'delivery:{self.task_id}'])
            self.assertEqual(report.manual_answers[f'delivery_choice:{self.task_id}'], 'PO')

    async def test_daily_report_and_discord_merge_per_assignee_pm_choices(self):
        from app.api.routers import m2_reporting_points as web
        from app.services import report_attendance

        row = {"task_id": str(self.task_id), "title": "Test M2", "status": "TODO"}
        async with self.sessions() as db:
            task = await db.get(Task, self.task_id)
            task.finish_period = "PM"
            db.add(TaskAssignee(task_id=self.task_id, user_id=self.uid2))
            db.add(M2ReportingPointsReport(report_date=self.day, status="DRAFT",
                                           data={"pm_continuation": [row]}, manual_answers={}))
            other_link = await db.scalar(select(DiscordLink).where(DiscordLink.user_id == self.uid2))
            questions = [Question(
                link_id=link_id, day=self.day, task_id=self.task_id, kind="continuation",
                context_key=api.service.context_key("continuation", row),
                snapshot=row, lease_until=datetime.now(timezone.utc),
            ) for link_id in (self.link_id, other_link.id)]
            db.add_all(questions)
            await db.commit()
            own_question_id, other_question_id = [question.id for question in questions]

        with patch.object(report_attendance, "load_report_attendance",
                          return_value=report_attendance.ReportAttendance()):
            async with self.sessions() as db:
                user = await db.get(User, self.uid)
                assert await web.daily_pm_continuations(self.day, db, user) == {str(self.task_id): None}
                for choice in ("JO", "JO"):
                    reply = await web.save_daily_pm_continuation(
                        self.task_id, web.DailyPmChoice(report_date=self.day, choice=choice,
                            reason_code="OTHER", comment="Arsye nga My View"), db, user,
                    )
                    assert reply == {"choice": "JO"}
                assert await web.daily_pm_continuations(self.day, db, user) == {str(self.task_id): "JO"}
                question = await db.get(Question, own_question_id)
                assert question.platform_answer["choice"] == "JO"
                assert question.platform_answer["reason_code"] == "OTHER"
                assert await db.scalar(select(func.count()).where(AuditLog.action == web.pm.DAILY_PM_ANSWER)) == 1
                queued = await api.open_question(own_question_id, self.actor, db)
                assert queued["my_view_pm_choice"] == "JO"

        self.data = {"pm_continuation": [row]}
        with patch.object(api, "load_report_attendance", return_value=report_attendance.ReportAttendance()):
            jobs = await self.claim()
            assert [(job["id"], job["discord_user_id"]) for job in jobs] == [(str(other_question_id), "44")]
            async with self.sessions() as db:
                assert (await api.personal_report(self.actor, db))["jobs"] == []

        async with self.sessions() as db:
            await api.answer(other_question_id, api.Answer(
                discord_user_id="44", guild_id="22", channel_id="55",
                choice="JO", reason_code="TECHNICAL_PROBLEM", comment="Koment nga Discord",
            ), db)
            report = await db.scalar(select(M2ReportingPointsReport))
            assert report.manual_answers[f"pm_choice:{self.task_id}"] == "JO"
            assert "Problem teknik · Koment nga Discord" in report.manual_answers[f"pm_comment:{self.task_id}"]
            assert "Arsye nga My View" in report.manual_answers[f"pm_my_view_comment:{self.task_id}:{self.uid}"]
            assert (await db.get(Task, self.task_id)).finish_period == "PM"

    async def test_continue_all_saves_only_unanswered_pm_questions_for_today_and_this_person(self):
        from app.api.routers import m2_reporting_points as web
        from app.services import discord_answer_sync, report_attendance

        now = datetime.now(timezone.utc)
        cases = ('first', 'second', 'no', 'web', 'paused', 'moved', 'pending', 'delivery', 'old', 'unasked')
        async with self.sessions() as db:
            other_link = await db.scalar(select(DiscordLink).where(DiscordLink.user_id == self.uid2))
            tasks = {case: Task(id=uuid.uuid4(), title=case, assigned_to=self.uid,
                status='PAUSED' if case == 'paused' else 'TODO', is_active=True,
                start_date=datetime.combine(self.day, time(8), report_timezone()),
                due_date=datetime.combine(self.day, time(16), report_timezone()),
                finish_period='AM' if case == 'moved' else 'PM') for case in cases}
            db.add_all(tasks.values())
            await db.flush()
            db.add(TaskAssignee(task_id=tasks['first'].id, user_id=self.uid2))
            rows = {case: {'task_id': str(task.id), 'title': task.title, 'status': 'TODO'}
                    for case, task in tasks.items()}
            questions = {case: Question(id=uuid.uuid4(), link_id=self.link_id,
                day=self.day - timedelta(days=1) if case == 'old' else self.day, task_id=task.id,
                kind='delivery' if case == 'delivery' else 'continuation', context_key=case,
                snapshot=rows[case], lease_until=now) for case, task in tasks.items() if case != 'unasked'}
            questions['shared'] = Question(id=uuid.uuid4(), link_id=other_link.id, day=self.day,
                task_id=tasks['first'].id, kind='continuation', context_key='first',
                snapshot=rows['first'], lease_until=now)
            questions['first'].sent_at, questions['first'].message_id = now, '555'
            db.add_all(questions.values())
            await db.flush()
            db.add(DiscordM2Postponement(question_id=questions['pending'].id, requester_link_id=self.link_id,
                approver_user_id=self.uid2, task_id=tasks['pending'].id, day=self.day, request_id='987',
                status='PENDING', change_kind='due', proposed_dates={}, original_tasks=[], reason_code='OTHER',
                comment='Pending request', lease_until=now))
            db.add(M2ReportingPointsReport(report_date=self.day, status='DRAFT', manual_answers={},
                data={'pm_continuation': [rows[case] for case in ('first', 'second', 'no', 'web')]}))
            db.add(TaskUserComment(task_id=tasks['first'].id, user_id=self.uid, comment='Existing note'))
            await db.commit()

        await self.reply(str(questions['no'].id), choice='JO', reason_code='OTHER', comment='Përgjigje individuale')
        with patch.object(report_attendance, 'load_report_attendance', return_value=report_attendance.ReportAttendance()):
            async with self.sessions() as db:
                user = await db.get(User, self.uid)
                await web.save_daily_pm_continuation(tasks['web'].id,
                    web.DailyPmChoice(report_date=self.day, choice='JO', reason_code='OTHER', comment='Nga My View'), db, user)

            async def confirm():
                async with self.sessions() as db:
                    return await api.continue_all(questions['first'].id, self.actor, db)

            results = await asyncio.gather(confirm(), confirm())
            assert sorted(len(result['updates']) for result in results) == [0, 2]
            assert {job['snapshot']['title'] for result in results for job in result['updates']} == {'first', 'second'}

            async with self.sessions() as db:
                user = await db.get(User, self.uid)
                choices = await web.daily_pm_continuations(self.day, db, user)
                assert [choices[str(tasks[case].id)] for case in ('first', 'second', 'no', 'web')] == ['PO', 'PO', 'JO', 'JO']
                assert choices[str(tasks['unasked'].id)] is None
                for case in ('paused', 'moved', 'pending', 'delivery', 'old', 'shared'):
                    assert (await db.get(Question, questions[case].id)).answered_at is None
                report = await db.scalar(select(M2ReportingPointsReport))
                assert report.manual_answers[f'pm_choice:{tasks["first"].id}'] == 'PO'
                assert 'Përgjigje individuale' in report.manual_answers[f'pm_comment:{tasks["no"].id}']
                assert 'Nga My View' in report.manual_answers[f'pm_my_view_comment:{tasks["web"].id}:{self.uid}']
                exported = api.reports.export_blocks(api.reports.report_payload(report))
                pm_table = next(block for block in exported if block['kind'] == 'table'
                                and any(column == 'choice' for column, _, _ in block['columns']))
                assert [row[-2]['text'] for row in pm_table['rows']] == ['PO', 'PO', 'JO', 'JO']
                note = await db.scalar(select(TaskUserComment.comment).where(TaskUserComment.task_id == tasks['first'].id))
                assert note.startswith('Existing note') and note.count('Vazhdon në PM: PO') == 1
                stored = await db.get(Question, questions['first'].id)
                link = await db.get(DiscordLink, self.link_id)
                sync_job = await discord_answer_sync.make_job(db, 'm2', stored, link)
                assert sync_job['message_id'] == '555' and sync_job['payload']['choice'] == 'PO'

    async def test_am_comment_saves_the_daily_explanation_once_without_changing_task_planning(self):
        qid = uuid.UUID((await self.claim())[0]['id'])
        value = api.ReportComment(**self.actor.model_dump(), reason_code='TECHNICAL_PROBLEM',
                                  comment='Koment për AM', request_id='12345')
        async with self.sessions() as db:
            task = await db.get(Task, self.task_id)
            before = (task.status, task.finish_period, task.start_date, task.due_date)
            await api.add_comment(qid, value, db)
            await api.add_comment(qid, value, db)
            question = await db.get(Question, qid)
            self.assertIsNone(question.choice)
            self.assertIsNotNone(question.answered_at)
            self.assertEqual(question.reason_code, 'TECHNICAL_PROBLEM')
            self.assertEqual((task.status, task.finish_period, task.start_date, task.due_date), before)
            personal = (await db.execute(select(TaskUserComment))).scalar_one().comment
            self.assertIn('Existing task comment', personal)
            self.assertEqual(personal.count('Koment për AM'), 1)
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            state = (await db.execute(select(TaskDailyRlzState))).scalar_one()
            self.assertEqual((state.day_date, state.user_id, state.reason_code, state.comment),
                             (self.day, self.uid, 'TECHNICAL_PROBLEM', 'Koment për AM'))
            self.assertEqual(report.manual_answers[f'unfinished_reason:{self.task_id}'], state.reason_code)
            self.assertEqual(report.manual_answers[f'unfinished_comment:{self.task_id}'].count('Koment për AM'), 1)
        await self.reply(str(qid), reason_code='OTHER', comment='PËRGJIGJA tjetër')
        async with self.sessions() as db:
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertEqual(report.manual_answers[f'unfinished_reason:{self.task_id}'], 'OTHER')
            self.assertIn('PËRGJIGJA tjetër', report.manual_answers[f'unfinished_comment:{self.task_id}'])

    async def test_unfinished_continues_in_pm_once_and_keeps_task_planning(self):
        qid = (await self.claim())[0]['id']
        async with self.sessions() as db:
            task = await db.get(Task, self.task_id)
            before = (task.status, task.finish_period, task.start_date, task.due_date)
            result = await api.continue_unfinished(uuid.UUID(qid), self.continuation(), db)
            self.assertEqual(result['continuation']['choice'], 'PO')
            related_id = result['continuation']['id']
            self.assertIsNone(result['continuation']['message_id'])
        async with self.sessions() as db:
            repeated = await api.continue_unfinished(uuid.UUID(qid), self.continuation(), db)
            self.assertEqual(repeated['continuation']['id'], related_id)
            task = await db.get(Task, self.task_id)
            self.assertEqual((task.status, task.finish_period, task.start_date, task.due_date), before)
            self.assertEqual((await db.execute(select(func.count()).select_from(Question))).scalar_one(), 2)
            comment = (await db.execute(select(TaskUserComment))).scalar_one().comment
            self.assertEqual(comment.count('Vazhdon në PM: PO'), 1)
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertNotIn(f'unfinished_comment:{self.task_id}', report.manual_answers)
            self.assertFalse(report.manual_answers[f'pm_comment:{self.task_id}'])
            self.assertEqual(report.manual_answers[f'pm_choice:{self.task_id}'], 'PO')
            self.assertIsNone((await db.get(Question, uuid.UUID(qid))).answered_at)
            self.assertIsNone((await db.execute(select(TaskDailyRlzState))).scalar_one_or_none())
            payload = api.reports.report_payload(report)
            row = self.data['unfinished_priority'][0]
            self.assertEqual(api.reports.table_value(payload, row, 'choice', 1, '', 'pm_continuation'), 'PO')
            self.assertEqual([row['task_id'] for row in report.data['pm_continuation']], [str(self.task_id)])
            # The report/email builder keeps the explicit AM choice, but never duplicates it.
            data = await api.reports.with_am_continuations(db, copy.deepcopy(self.data), self.day)
            await api.reports.with_am_continuations(db, data, self.day)
            self.assertEqual(len(data['pm_continuation']), 1)

    async def test_unfinished_continue_reuses_the_existing_pm_question(self):
        row = self.data['unfinished_priority'][0]
        self.data['pm_continuation'] = [row]
        jobs = await self.claim()
        source = next(job for job in jobs if job['kind'] == 'unfinished')
        related = next(job for job in jobs if job['kind'] == 'continuation')
        async with self.sessions() as db:
            q = await db.get(Question, uuid.UUID(related['id']))
            q.message_id = '999'
            await db.commit()
            result = await api.continue_unfinished(uuid.UUID(source['id']), self.continuation(), db)
            self.assertEqual(result['continuation']['id'], related['id'])
            self.assertEqual(result['continuation']['message_id'], '999')
            self.assertEqual(result['continuation']['choice'], 'PO')

    async def test_unfinished_continue_rejects_other_people_and_closed_tasks(self):
        qid = uuid.UUID((await self.claim())[0]['id'])
        other = self.continuation().model_copy(update={'discord_user_id': '44', 'channel_id': '55'})
        async with self.sessions() as db:
            with self.assertRaises(HTTPException) as error:
                await api.continue_unfinished(qid, other, db)
            self.assertEqual(error.exception.status_code, 403)
        async with self.sessions() as db:
            # Prepare an already-closed fixture; exercise the action's guard,
            # not unrelated ORM completion hooks in this minimal schema.
            await db.execute(text('UPDATE tasks SET status = :status WHERE id = :id'),
                {'status': 'DONE', 'id': self.task_id})
            await db.commit()
            with self.assertRaises(HTTPException) as error:
                await api.continue_unfinished(qid, self.continuation(), db)
            self.assertEqual(error.exception.status_code, 409)
            await db.rollback()
            self.assertEqual((await db.execute(select(func.count()).select_from(Question))).scalar_one(), 1)

    async def test_unfinished_continue_no_requires_explanation_and_saves_it_in_pm_report(self):
        qid = uuid.UUID((await self.claim())[0]['id'])
        async with self.sessions() as db:
            for reason, comment in ((None, 'Koment'), ('OTHER', ' \n ')):
                with self.assertRaises(HTTPException) as error:
                    await api.continue_unfinished(qid, self.continuation(choice='JO', reason_code=reason, comment=comment), db)
                self.assertEqual(error.exception.status_code, 422)
            self.assertEqual((await db.execute(select(func.count()).select_from(Question))).scalar_one(), 1)
            self.assertEqual((await db.execute(select(func.count()).select_from(AuditLog))).scalar_one(), 0)
            result = await api.continue_unfinished(qid, self.continuation(choice='JO', reason_code='OTHER_URGENCY',
                comment='Po përfundoj detyrën urgjente.'), db)
            self.assertEqual(result['continuation']['choice'], 'JO')
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertEqual(report.manual_answers[f'pm_choice:{self.task_id}'], 'JO')
            self.assertIn(api.REASON_LABELS['OTHER_URGENCY'], report.manual_answers[f'pm_comment:{self.task_id}'])
            self.assertIn('Po përfundoj detyrën urgjente.', report.manual_answers[f'pm_comment:{self.task_id}'])
            self.assertIn('Po përfundoj detyrën urgjente.', str(api.reports.export_blocks(api.reports.report_payload(report))))
            switched = await api.continue_unfinished(qid, self.continuation(request_id='123457', choice='PO'), db)
            self.assertEqual(switched['continuation']['choice'], 'PO')
            self.assertEqual(report.manual_answers[f'pm_comment:{self.task_id}'], '')

    async def test_unfinished_continue_stale_form_leaves_pm_answer_intact(self):
        qid = uuid.UUID((await self.claim())[0]['id'])
        async with self.sessions() as db:
            result = await api.continue_unfinished(qid, self.continuation(expected_answered_at=None), db)
            related_id = uuid.UUID(result['continuation']['id'])
        async with self.sessions() as db:
            with self.assertRaises(HTTPException) as error:
                await api.continue_unfinished(qid, self.continuation(request_id='123457',
                    choice='JO', reason_code='OTHER', comment='Stale comment', expected_answered_at=None), db)
            self.assertEqual(error.exception.status_code, 409)
            await db.rollback()
        async with self.sessions() as db:
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertNotIn('Stale comment', str(report.manual_answers))
            self.assertEqual((await db.get(Question, related_id)).comment, self.continuation().comment)
            self.assertIsNone((await db.execute(select(TaskDailyRlzState))).scalar_one_or_none())
            self.assertEqual((await db.execute(select(func.count()).select_from(AuditLog)
                .where(AuditLog.action == 'task.discord_m2_answer', AuditLog.after['kind'].astext == 'continuation'))).scalar_one(), 1)

    async def test_claim_is_durable_and_concurrent_replies_append_once(self):
        jobs = await self.claim()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(await self.claim(), [])
        qid = jobs[0]['id']
        await asyncio.gather(*(self.reply(qid, reason_code='MISSING_INFORMATION', comment='Need dimensions') for _ in range(2)))
        async with self.sessions() as db:
            comment = (await db.execute(select(TaskUserComment.comment))).scalar_one()
            self.assertEqual(comment.count('Need dimensions'), 1)
            self.assertTrue(comment.startswith('Existing task comment'))
            evidence = (await db.execute(select(TaskDailyRlzState))).scalar_one()
            self.assertEqual(evidence.reason_code, 'MISSING_INFORMATION')
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertIn('First Person: Need dimensions', report.manual_answers[f'unfinished_comment:{self.task_id}'])
            self.assertEqual((await db.execute(select(func.count()).select_from(AuditLog))).scalar_one(), 1)

    async def test_reassignment_and_old_postponement_cannot_receive_a_reply(self):
        self.data = {'postponed': [{'task_id': str(self.task_id), 'title': 'Moved', 'status': 'TODO',
                                  'postponement_kind': 'due', 'old_due_date': str(self.day), 'due_date': '2099-01-01'}]}
        qid = (await self.claim())[0]['id']
        self.data['postponed'][0]['due_date'] = '2099-01-02'
        with self.assertRaises(HTTPException) as raised:
            await self.reply(qid, reason_code='OTHER', comment='Old move')
        self.assertEqual(raised.exception.status_code, 409)
        async with self.sessions() as db:
            task = await db.get(Task, self.task_id)
            task.assigned_to = self.uid2
            await db.commit()
        with self.assertRaises(HTTPException) as raised:
            await self.reply(qid, reason_code='OTHER', comment='No longer mine')
        self.assertEqual(raised.exception.status_code, 403)

    async def test_shared_delivery_waits_for_every_person_and_no_requires_comment(self):
        self.data = {'delivery': [{'task_id': str(self.task_id), 'title': 'Delivery', 'status': 'TODO'}]}
        async with self.sessions() as db:
            db.add(TaskAssignee(task_id=self.task_id, user_id=self.uid2))
            await db.commit()
        jobs = await self.claim()
        self.assertEqual(len(jobs), 2)
        qid = next(item['id'] for item in jobs if item['discord_user_id'] == '11')
        with self.assertRaises(HTTPException) as raised:
            await self.reply(qid, choice='JO')
        self.assertEqual(raised.exception.status_code, 422)
        await self.reply(qid, choice='PO')
        async with self.sessions() as db:
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertEqual(report.manual_answers[f'delivery_choice:{self.task_id}'], '')
        self.actor = api.Actor(discord_user_id='44', guild_id='22', channel_id='55')
        qid = next(item['id'] for item in jobs if item['discord_user_id'] == '44')
        await self.reply(qid, choice='JO', comment='Awaiting review')
        async with self.sessions() as db:
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertEqual(report.manual_answers[f'delivery_choice:{self.task_id}'], 'JO')
            self.assertIn('Second Person: Awaiting review', report.manual_answers[f'delivery:{self.task_id}'])

    async def test_delivery_can_change_from_no_to_yes_and_preserves_history(self):
        self.data = {'delivery': [{'task_id': str(self.task_id), 'title': 'Delivery', 'status': 'TODO'}]}
        qid = (await self.claim())[0]['id']
        await self.reply(qid, choice='JO', comment='Not ready yet', expected_answered_at=None)
        async with self.sessions() as db:
            previous_stamp = (await db.get(Question, uuid.UUID(qid))).answered_at
        with patch.object(api, 'data_with_moves', side_effect=AssertionError('Delivery must not rebuild the company report')):
            await self.reply(qid, choice='PO', comment='', expected_answered_at=previous_stamp)
        # A repeated submit is harmless, but an old form cannot undo the newer answer.
        await self.reply(qid, choice='PO', comment='', expected_answered_at=previous_stamp)
        with self.assertRaises(HTTPException) as raised:
            await self.reply(qid, choice='JO', comment='Stale form', expected_answered_at=previous_stamp)
        self.assertEqual(raised.exception.status_code, 409)
        async with self.sessions() as db:
            question = await db.get(Question, uuid.UUID(qid))
            self.assertEqual(question.choice, 'PO')
            report = (await db.execute(select(M2ReportingPointsReport))).scalar_one()
            self.assertEqual(report.manual_answers[f'delivery_choice:{self.task_id}'], 'PO')
            self.assertNotIn('Not ready yet', report.manual_answers[f'delivery:{self.task_id}'])
            comment = (await db.execute(select(TaskUserComment.comment))).scalar_one()
            self.assertIn('Not ready yet', comment)
            self.assertEqual(comment.count('Dorëzuar: PO'), 1)
            events = (await db.execute(select(AuditLog).order_by(AuditLog.created_at))).scalars().all()
            self.assertEqual(len(events), 2)
            self.assertEqual(events[-1].before['choice'], 'JO')
            self.assertEqual(events[-1].after['choice'], 'PO')

    async def test_delivery_rechecks_current_task_membership_without_a_report_rebuild(self):
        self.data = {'delivery': [{'task_id': str(self.task_id), 'title': 'Delivery', 'status': 'TODO'}]}
        qid = (await self.claim())[0]['id']
        async with self.sessions() as db:
            task = await db.get(Task, self.task_id)
            task.one_h_marker = 'M3'
            await db.commit()
        with patch.object(api, 'data_with_moves', side_effect=AssertionError('Must use current task selector')):
            with self.assertRaises(HTTPException) as raised:
                await self.reply(qid, choice='PO')
        self.assertEqual(raised.exception.status_code, 409)
