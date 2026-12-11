"""M2 schedule, classification, validation, and Discord reply controls."""
import asyncio
import json
import importlib.util
import os
import unittest
import uuid
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://test:test@127.0.0.1/primeflow_test')
os.environ.setdefault('JWT_SECRET', 'discord-m2-tests-not-for-production')

from fastapi import HTTPException
from app.services import discord_m2 as service
from app.api.routers import discord_m2 as api


class M2RulesTests(unittest.TestCase):
    def test_migration_has_the_model_columns_and_one_head(self):
        from io import StringIO
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from tests.test_migration_graph import migration_scripts
        from app.models.discord_m2_question import DiscordM2Question
        scripts = migration_scripts()
        self.assertEqual(len(scripts.get_heads()), 1)
        self.assertIn('0162_discord_m2_questions', {
            revision.revision for revision in scripts.iterate_revisions(scripts.get_current_head(), 'base')
        })
        migration = scripts.get_revision('0162_discord_m2_questions').module
        output = StringIO()
        operations = Operations(MigrationContext.configure(dialect_name='postgresql', opts={'as_sql': True, 'output_buffer': output}))
        with patch.object(migration, 'op', operations):
            migration.upgrade()
        sync_migration = scripts.get_revision('0168_discord_answer_sync').module
        with patch.object(sync_migration, 'op', operations):
            sync_migration.upgrade()
        for column in DiscordM2Question.__table__.c:
            self.assertIn(column.name, output.getvalue())
        self.assertIn('uq_discord_m2_question', output.getvalue())

    def test_1145_weekday_window_uses_report_timezone(self):
        with patch.object(service, 'report_timezone', return_value=ZoneInfo('Europe/Budapest')):
            for stamp, expected in [('2026-10-26T11:44:59+01:00', False), ('2026-10-26T11:45:00+01:00', True),
                                    ('2026-10-26T11:59:59+01:00', True), ('2026-10-26T12:00:00+01:00', False),
                                    ('2026-10-25T11:45:00+01:00', False), ('2026-10-23T09:45:00+00:00', True)]:
                self.assertEqual(service.collection_open(datetime.fromisoformat(stamp)), expected, stamp)

    def test_postponements_deduplicate_across_sections_and_bind_to_latest_move(self):
        row = {'task_id': str(uuid.uuid4()), 'postponement_kind': 'start_due', 'due_date': '2026-10-27'}
        self.assertEqual(service.question_rows({'postponed': [row], 'postponed_am': [row]}), [('postponed', row)])
        self.assertNotEqual(service.context_key('postponed', row), service.context_key('postponed', {**row, 'last_move_at': 'new'}))
        for kind in ('start', 'due', 'start_due'):
            self.assertIn(kind, service.MOVEMENTS)

    def test_explained_moves_and_done_work_do_not_request_redundant_answers(self):
        row = {'task_id': str(uuid.uuid4()), 'status': 'DONE'}
        self.assertEqual(service.question_rows({'unfinished_priority': [row], 'delivery': [row]}), [('delivery', row)])
        explained = {**row, 'status': 'TODO', 'postponement_explanation': True, 'comment': 'Already explained'}
        self.assertEqual(service.question_rows({'postponed': [explained]}), [])

    def test_due_morning_work_uses_the_discord_question_list(self):
        today = {'task_id': str(uuid.uuid4()), 'status': 'TODO', 'due_label': 'SOT'}
        tracked = {'task_id': str(uuid.uuid4()), 'status': 'IN_PROGRESS', 'due_label': 'SOT',
                   'priority_follow_up': True}
        data = {'unfinished_priority': [today], 'discord_morning_priority': [today, tracked]}
        self.assertEqual(service.question_rows(data), [('unfinished', today), ('unfinished', tracked)])
        self.assertEqual(data['unfinished_priority'], [today])

    def test_no_delivery_requires_explanation_and_reason_codes_are_platform_codes(self):
        for choice in (None, 'JO'):
            with self.assertRaises(ValueError):
                service.validate_answer('delivery', None, '  ', choice)
        self.assertEqual(service.validate_answer('delivery', None, '', 'PO'), (None, '', 'PO'))
        self.assertEqual(service.validate_answer('delivery', None, ' Waiting for QA ', 'JO'), (None, 'Waiting for QA', 'JO'))
        for kind in ('unfinished', 'postponed', 'progress'):
            with self.assertRaises(ValueError):
                service.validate_answer(kind, 'invented', 'Text', None)
            with self.assertRaises(ValueError):
                service.validate_answer(kind, 'OTHER', '', None)
            self.assertEqual(service.validate_answer(kind, 'OTHER', 'Text', None), ('OTHER', 'Text', None))
            self.assertEqual(service.validate_answer(kind, 'PV', '', None), ('PV', '', None))

    def test_paused_rows_do_not_generate_any_m2_task_questions(self):
        paused = {'task_id': str(uuid.uuid4()), 'status': 'TODO', 'is_paused': True}
        active = {'task_id': str(uuid.uuid4()), 'status': 'TODO'}
        for key, kind in [('unfinished_priority', 'unfinished'), ('postponed', 'postponed'),
                          ('ga_progress', 'progress'), ('delivery', 'delivery'), ('pm_continuation', 'continuation')]:
            self.assertEqual(service.question_rows({key: [paused, active]}), [(kind, active)])

    def test_already_sent_m2_answer_and_comment_are_rejected_during_pause(self):
        from app.services.discord_task_status import PAUSED_TASK_MESSAGE

        day = date(2026, 10, 26)
        question = SimpleNamespace(day=day, task_id=uuid.uuid4(), kind='unfinished')
        task = SimpleNamespace(status='TODO', pause_periods=[{'from': day.isoformat(), 'until': day.isoformat()}])
        user = SimpleNamespace(id=uuid.uuid4())
        db = SimpleNamespace(execute=AsyncMock(), commit=AsyncMock())
        actor = dict(discord_user_id='1', guild_id='2', channel_id='3')
        with (
            patch.object(api, 'own_question', AsyncMock(return_value=(question, None, user))),
            patch.object(api, 'task_owned', AsyncMock(return_value=task)),
            patch.object(api.reports, 'locked_report', AsyncMock()),
        ):
            for endpoint, payload in [(api.answer, api.Answer(**actor, comment='Përgjigje')),
                                      (api.add_comment, api.ReportComment(**actor, comment='Koment', request_id='42'))]:
                with self.assertRaises(HTTPException) as raised:
                    asyncio.run(endpoint(uuid.uuid4(), payload, db))
                self.assertEqual((raised.exception.status_code, raised.exception.detail), (409, PAUSED_TASK_MESSAGE))
        db.execute.assert_not_awaited()
        db.commit.assert_not_awaited()

    def test_pm_no_requires_a_list_reason_and_comment(self):
        for reason, comment in ((None, 'Text'), ('invented', 'Text'), ('PV', '   ')):
            with self.assertRaises(ValueError):
                service.validate_answer('continuation', reason, comment, 'JO')
        self.assertEqual(service.validate_answer('continuation', 'PV', ' Text ', 'JO'), ('PV', 'Text', 'JO'))
        self.assertEqual(service.validate_answer('continuation', None, '', 'PO'), (None, '', 'PO'))

    def test_am_actions_require_both_a_list_reason_and_a_comment(self):
        for reason, comment in ((None, 'Shpjegim'), ('invented', 'Shpjegim'), ('PV', '  ')):
            with self.assertRaises(HTTPException) as raised:
                api.validate_am_explanation(reason, comment)
            self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(api.validate_am_explanation('PV', ' Komenti '), 'Komenti')

    def test_m2_reports_keep_distinct_am_reasons_for_shared_tasks(self):
        task_id = uuid.uuid4()
        question = SimpleNamespace(task_id=task_id, kind='unfinished', day=date(2026, 10, 26), context_key='same',
                                   reason_code='TECHNICAL_PROBLEM', comment='Pres QA.')
        second = SimpleNamespace(reason_code='OTHER_URGENCY', comment='Po përfundoj detyrën tjetër.')
        pairs = [(question, SimpleNamespace(full_name='Eva First')), (second, SimpleNamespace(full_name='Second Owner'))]
        db = SimpleNamespace(execute=AsyncMock(side_effect=[SimpleNamespace(all=lambda: pairs), SimpleNamespace(all=list)]))
        report = SimpleNamespace(manual_answers={f'unfinished_reason:{task_id}': 'OTHER'},
                                 data={'unfinished_priority': [{'task_id': str(task_id)}]})
        asyncio.run(api.update_report_answers(db, report, question))
        payload = {'manual_answers': report.manual_answers, 'data': report.data}
        row = report.data['unfinished_priority'][0]
        reason = api.reports.table_value(payload, row, 'reason', 1, '', 'unfinished_priority')
        self.assertIn(f'Eva First: {service.REASON_LABELS["TECHNICAL_PROBLEM"]}', reason)
        self.assertIn(f'Second Owner: {service.REASON_LABELS["OTHER_URGENCY"]}', reason)

    def test_duplicate_submission_does_not_append_comment_again(self):
        question = SimpleNamespace(answered_at=datetime.now(), day=date(2026, 10, 26), task_id=uuid.uuid4(), kind='delivery',
                                   reason_code=None, comment='', choice='PO', platform_answered_at=None)
        db = SimpleNamespace(commit=AsyncMock(), execute=AsyncMock())
        with patch.object(api, 'own_question', AsyncMock(return_value=(question, None, SimpleNamespace(id=uuid.uuid4())))), \
             patch.object(api, 'task_owned', AsyncMock(return_value=SimpleNamespace(status='TODO'))):
            result = asyncio.run(api.answer(uuid.uuid4(), api.Answer(discord_user_id='1', guild_id='2', channel_id='3', choice='PO'), db))
        self.assertTrue(result['ok'])
        db.execute.assert_not_awaited()

    def test_foreign_question_is_rejected_before_task_access(self):
        link = SimpleNamespace(id=uuid.uuid4())
        question = SimpleNamespace(link_id=uuid.uuid4())
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: question)))
        with patch.object(api, 'identity', AsyncMock(return_value=(link, SimpleNamespace()))), \
             patch.object(api, 'task_owned', AsyncMock()) as owned:
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(api.own_question(db, uuid.uuid4(), None))
        self.assertEqual(raised.exception.status_code, 403)
        owned.assert_not_awaited()

    def test_progress_confirmation_saves_once_as_a_comment(self):
        from unittest.mock import Mock

        question = SimpleNamespace(id=uuid.uuid4(), task_id=uuid.uuid4(), day=datetime.now().date(),
                                   kind='unfinished', choice=None)
        user = SimpleNamespace(id=uuid.uuid4())
        task = SimpleNamespace(status='IN_PROGRESS')
        report = SimpleNamespace()
        db = SimpleNamespace(refresh=AsyncMock(), execute=AsyncMock(return_value=SimpleNamespace(
            first=lambda: None, scalar_one_or_none=lambda: None)), add=Mock(), commit=AsyncMock())
        payload = api.ReportComment(discord_user_id='1', guild_id='2', channel_id='3',
                                    comment='Ka vazhduar.', continued=True, request_id='42')
        with patch.object(api, 'own_question', AsyncMock(return_value=(question, None, user))), \
             patch.object(api, 'task_owned', AsyncMock(return_value=task)), \
             patch.object(api.reports, 'locked_report', AsyncMock(return_value=report)), \
             patch.object(api, 'task_model_groups', return_value={'08:00'}), \
             patch.object(api, 'record_report_comment', AsyncMock()) as save:
            self.assertTrue(asyncio.run(api.add_comment(question.id, payload, db))['ok'])
            self.assertTrue(asyncio.run(api.add_comment(question.id, payload, db))['ok'])
        save.assert_awaited_once_with(db, report, question, user, payload, 'Ka vazhduar.')
        self.assertEqual(question.choice, 'PO')
        self.assertIn('Ka vazhduar.', db.add.call_args.args[0].comment)
        db.commit.assert_awaited_once()

    def test_postponement_reply_never_writes_or_overwrites_manual_report_comment(self):
        task_id = uuid.uuid4()
        question = SimpleNamespace(day=datetime.now().date(), task_id=task_id, kind='postponed',
                                   context_key='test', comment='Discord explanation', reason_code='OTHER')
        user = SimpleNamespace(full_name='Rinesa', username='rinesa')
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [(question, user)])))
        for existing in ({}, {f'postponed_comment:{task_id}': 'Independent meeting comment'}):
            report = SimpleNamespace(manual_answers=dict(existing))
            asyncio.run(api.update_report_answers(db, report, question))
            self.assertEqual(report.manual_answers.get(f'postponed_comment:{task_id}'), existing.get(f'postponed_comment:{task_id}'))
            self.assertEqual(report.manual_answers[f'postponed_reason:{task_id}'], 'OTHER')


@unittest.skipUnless(importlib.util.find_spec('discord'), 'discord.py is optional')
class M2DiscordTests(unittest.TestCase):
    def test_note_button_is_available_before_answer_for_system_and_am_tasks(self):
        import discord_m2_client as client
        async def check():
            for kind in ('delivery', 'continuation', 'unfinished'):
                job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': kind,
                    'snapshot': {'title': 'System task', 'task_type': 'SYSTEM'}, 'reasons': [], 'choice': None}
                view = client.controls(job)
                self.assertEqual(sum(c.custom_id == f"pf:m2:note:{job['id']}" for c in view.children), 1)
                interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                    data={'custom_id': f"pf:m2:note:{job['id']}"},
                    response=SimpleNamespace(send_modal=AsyncMock()))
                bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
                await client.handle(bot, interaction)
                self.assertIsInstance(interaction.response.send_modal.call_args.args[0], client.CommentOnlyModal)
                self.assertEqual(bot.bridge.await_count, 1)
        asyncio.run(check())

    def test_unfinished_comment_modal_requires_and_submits_the_reason_and_comment(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'kind': 'unfinished',
                   'reasons': [{'value': 'OTHER_URGENCY', 'label': 'Urgjencë tjetër'}]}
            bot = SimpleNamespace(bridge=AsyncMock(), error_message=str)
            modal = client.CommentOnlyModal(bot, job)
            self.assertTrue(modal.comment.required)
            self.assertEqual([option.value for option in modal.reason.options], ['OTHER_URGENCY'])
            modal.reason._values = ['OTHER_URGENCY']
            modal.comment._value = 'Koment i ri'
            interaction = SimpleNamespace(id=77, guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            await modal.on_submit(interaction)
            path, payload = bot.bridge.call_args.args
            self.assertTrue(path.endswith('/comment'))
            self.assertEqual(payload['comment'], 'Koment i ri')
            self.assertEqual(payload['reason_code'], 'OTHER_URGENCY')
            self.assertNotIn('choice', payload)
            interaction.followup.send.assert_not_awaited()
        asyncio.run(check())

    def test_priority_discord_prompt_and_confirmation_are_specific_to_status(self):
        import discord_m2_client as client

        async def check():
            job = {'id': str(uuid.uuid4()), 'kind': 'unfinished', 'discord_user_id': '3',
                   'reasons': [{'value': 'OTHER', 'label': 'Tjetër'}],
                   'platform_status': service.DUE_DATE_ONLY_MESSAGE,
                   'snapshot': {'title': '08:00 Oferta', 'priority_follow_up': True, 'due_label': '29.10.2026'}}
            self.assertIn(service.DUE_DATE_ONLY_MESSAGE, client.prompt(job))
            self.assertEqual([item.label for item in client.controls(job).children], ['Hap detyrën'])
            job.pop('platform_status')
            job['snapshot'].update(due_label='SOT', am_pm='AM')
            job['task_status'] = 'TODO'
            self.assertIn('Pse nuk ke vazhduar', client.prompt(job))
            self.assertNotIn('Po, ka vazhduar', [getattr(item, 'label', None) for item in client.controls(job).children])
            job['task_status'] = 'IN_PROGRESS'
            self.assertIn('A ke vazhduar sot', client.prompt(job))
            children = client.controls(job).children
            self.assertIn('Po, ka vazhduar', [getattr(item, 'label', None) for item in children])
            self.assertIn(f"pf:m2:reason:{job['id']}", [item.custom_id for item in children])
            self.assertIn('Pse nuk është kryer?', client.prompt(job))
            self.assertIn('Vazhdon në PM', [getattr(item, 'label', None) for item in children])
            interaction = SimpleNamespace(id=77, guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                data={'custom_id': f"pf:m2:worked:{job['id']}"}, message=SimpleNamespace(),
                response=SimpleNamespace(defer=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(side_effect=[job, {'ok': True}, job]))
            with patch.object(client, 'refresh_unfinished', AsyncMock()) as refresh:
                await client.handle(bot, interaction)
            path, payload = bot.bridge.await_args_list[1].args
            self.assertTrue(path.endswith('/comment'))
            self.assertTrue(payload['continued'])
            refresh.assert_awaited_once()

        asyncio.run(check())

    def test_unfinished_close_saves_without_new_messages(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': 'unfinished',
                   'discord_user_id': '3', 'snapshot': {'title': 'AM task'}, 'reasons': []}
            latest = {**job, 'platform_status': 'Detyra u përfundua në PrimeFlow.'}
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                data={'custom_id': f"pf:m2:done:{job['id']}"},
                response=SimpleNamespace(defer=AsyncMock()),
                message=SimpleNamespace(id=99, edit=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(side_effect=[job, latest]),
                current_detail=AsyncMock(return_value={'fingerprint': 'current'}),
                apply=AsyncMock(return_value={'status': 'DONE'}))
            await client.handle(bot, interaction)
            interaction.response.defer.assert_awaited_once_with()
            interaction.message.edit.assert_awaited_once()
            interaction.followup.send.assert_not_awaited()
            self.assertEqual(bot.apply.call_args.args[3][0]['tool'], 'update_task')
            self.assertEqual(json.loads(bot.apply.call_args.args[3][0]['arguments_json']), {'status': 'DONE'})
            closed = interaction.message.edit.call_args.kwargs['view'].children
            self.assertEqual([button.label for button in closed], ['Mbyllur', 'Hap detyrën', 'Koment'])
            self.assertTrue(closed[0].disabled)
            self.assertEqual(closed[0].row, closed[1].row)
        asyncio.run(check())

    def test_unfinished_continue_yes_saves_directly(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'kind': 'unfinished', 'snapshot': {'title': 'AM task'}}
            latest = {**job, 'continuation': {'answered': True, 'choice': 'PO'}}
            message = SimpleNamespace(id=99, edit=AsyncMock())
            interaction = SimpleNamespace(id=77, guild_id=1, channel_id=2, user=SimpleNamespace(id=3), message=message,
                data={'custom_id': f"pf:m2:continue:{job['id']}"},
                response=SimpleNamespace(defer=AsyncMock(), send_modal=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(side_effect=[job, latest]), error_message=str)
            with patch.object(client, 'refresh_unfinished', AsyncMock()) as refresh:
                await client.handle(bot, interaction)
            interaction.response.send_modal.assert_not_awaited()
            path, payload = bot.bridge.await_args.args
            self.assertTrue(path.endswith('/continue-pm'))
            self.assertEqual(payload['choice'], 'PO')
            self.assertNotIn('reason_code', payload)
            self.assertNotIn('comment', payload)
            refresh.assert_awaited_once_with(bot, interaction, latest, message)
        asyncio.run(check())

    def test_unfinished_continue_no_requires_a_reason_and_comment_before_saving(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': 'unfinished',
                'discord_user_id': '3', 'snapshot': {'title': 'AM task'},
                'reasons': [{'value': 'OTHER_URGENCY', 'label': 'Urgjencë tjetër'}]}
            message = SimpleNamespace(id=99, edit=AsyncMock())
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3), message=message,
                data={'custom_id': f"pf:m2:declinepm:{job['id']}"},
                response=SimpleNamespace(defer=AsyncMock(), send_modal=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job), error_message=str)
            await client.handle(bot, interaction)
            modal = interaction.response.send_modal.call_args.args[0]
            self.assertIsInstance(modal, client.ContinuePMModal)
            self.assertTrue(modal.comment.required)
            self.assertEqual([option.value for option in modal.reason.options], ['OTHER_URGENCY'])
            self.assertEqual(bot.bridge.await_count, 1)  # Opening/cancelling never saves PO.
            message.edit.assert_not_awaited()
            modal.comment._value = 'Nuk e preka në AM, po përfundoja detyrën tjetër.'
            modal.reason._values = ['OTHER_URGENCY']
            latest = {**job, 'continuation': {'answered': True, 'choice': 'JO'}}
            bot.bridge.return_value = latest
            submitted = SimpleNamespace(id=77, guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            await modal.on_submit(submitted)
            path, payload = bot.bridge.call_args.args
            self.assertTrue(path.endswith('/continue-pm'))
            self.assertEqual(payload['choice'], 'JO')
            self.assertEqual(payload['comment'], str(modal.comment))
            self.assertEqual(payload['reason_code'], 'OTHER_URGENCY')
            self.assertEqual(payload['request_id'], '77')
            self.assertIsNone(payload['expected_answered_at'])
            self.assertIn('**Nuk vazhdon në PM**', message.edit.call_args.kwargs['content'])
            submitted.followup.send.assert_not_awaited()
        asyncio.run(check())

    def test_unfinished_continue_does_not_mark_card_saved_on_api_failure(self):
        import discord_m2_client as client
        async def check():
            message = SimpleNamespace(edit=AsyncMock())
            job = {'id': str(uuid.uuid4()), 'continuation': {'answered_at': 'previous'},
                   'reasons': [{'value': 'OTHER', 'label': 'Tjetër'}]}
            bot = SimpleNamespace(bridge=AsyncMock(side_effect=ValueError('Shkruaj komentin.')), error_message=str)
            modal = client.ContinuePMModal(bot, job, message)
            modal.comment._value = '   '
            modal.reason._values = ['OTHER']
            interaction = SimpleNamespace(id=77, guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            await modal.on_submit(interaction)
            self.assertEqual(bot.bridge.call_args.args[1]['expected_answered_at'], 'previous')
            message.edit.assert_not_awaited()
            interaction.followup.send.assert_awaited_once()
        asyncio.run(check())

    def test_yes_saves_without_opening_optional_comment(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': 'delivery',
                   'discord_user_id': '3', 'snapshot': {'title': 'Delivery'}, 'answered': True, 'choice': 'JO',
                   'comment': 'Not ready yet', 'answered_at': datetime.now().isoformat()}
            latest = {**job, 'choice': 'PO', 'comment': ''}
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                data={'custom_id': f"pf:m2:reply:{job['id']}:PO"},
                message=SimpleNamespace(content='Original M2 question', edit=AsyncMock()),
                response=SimpleNamespace(send_modal=AsyncMock(), defer=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(side_effect=[job, {'ok': True}, latest]))
            await client.handle(bot, interaction)
            interaction.response.defer.assert_awaited_once_with()
            interaction.response.send_modal.assert_not_awaited()
            interaction.followup.send.assert_not_awaited()
            interaction.message.edit.assert_awaited_once()
            payload = bot.bridge.call_args_list[1].args[1]
            self.assertEqual(payload['choice'], 'PO')
            self.assertEqual(payload['comment'], '')
            self.assertIn('E dorëzuar', interaction.message.edit.call_args.kwargs['content'])
        asyncio.run(check())

    def test_continuation_yes_preserves_comment_and_does_not_prepare_a_form(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'kind': 'continuation', 'choice': 'PO',
                   'comment': 'Existing comment', 'answered_at': 'old'}
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                data={'custom_id': f"pf:m2:reply:{job['id']}:PO"},
                response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            with patch.object(client, 'save_reply', AsyncMock()) as save, \
                 patch.object(client, 'prepare_modal', AsyncMock()) as prepare, \
                 patch.object(client, 'open_modal', AsyncMock()) as open_form:
                await client.handle(bot, interaction)
                prepare.assert_not_awaited()
                open_form.assert_not_awaited()
                save.assert_awaited_once_with(bot, interaction, job, choice='PO', comment='Existing comment')
                interaction.followup.send.assert_not_awaited()
        asyncio.run(check())

    def test_continue_all_refreshes_the_personal_pm_cards_and_confirms_the_count(self):
        import discord_m2_client as client

        async def check():
            def message(message_id, question_id, author=4):
                button = SimpleNamespace(custom_id=f'pf:m2:reply:{question_id}:PO')
                return SimpleNamespace(id=message_id, author=SimpleNamespace(id=author), content='M2',
                    components=[SimpleNamespace(children=[button])], edit=AsyncMock())

            clicked, copy, second, foreign, delivery = (
                message(1, 'first'), message(2, 'first'), message(3, 'second'),
                message(4, 'second', author=6), message(5, 'delivery'),
            )

            async def history(**kwargs):
                for card in (clicked, copy, second, foreign, delivery):
                    yield card

            jobs = [{'id': qid, 'kind': 'continuation', 'discord_user_id': '3',
                     'snapshot': {'title': qid}, 'answered': True, 'choice': 'PO'} for qid in ('first', 'second')]
            bot = SimpleNamespace(user=SimpleNamespace(id=4),
                private_channel=AsyncMock(return_value=SimpleNamespace(history=history)),
                bridge=AsyncMock(return_value={'day': '2026-12-11', 'updates': jobs}))
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3), message=clicked,
                data={'custom_id': 'pf:m2:continueall:first'}, response=SimpleNamespace(defer=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()))
            await client.handle(bot, interaction)

            interaction.response.defer.assert_awaited_once()
            bot.private_channel.assert_awaited_once_with(1, 2, 3)
            bot.bridge.assert_awaited_once_with('/bot/m2/first/continue-all', client.actor(interaction))
            for card in (clicked, copy, second):
                card.edit.assert_awaited_once()
                content = card.edit.call_args.kwargs
                self.assertIn('✅ **Vazhdon në PM**', content['content'])
                self.assertNotIn('Po për të gjitha', [button.label for button in content['view'].children])
            foreign.edit.assert_not_awaited()
            delivery.edit.assert_not_awaited()
            interaction.followup.send.assert_awaited_once_with(
                'U shënua **Po** për vazhdimin në PM te **2** detyra.', ephemeral=True)

        asyncio.run(check())

    def test_yes_comment_is_optional_and_separate_from_the_yes_button(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'kind': 'delivery', 'answered': True, 'choice': 'PO',
                   'comment': 'Delivered later', 'answered_at': datetime.now().isoformat()}
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                data={'custom_id': f"pf:m2:comment:{job['id']}"}, response=SimpleNamespace(send_modal=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
            await client.handle(bot, interaction)
            modal = interaction.response.send_modal.call_args.args[0]
            self.assertEqual(modal.choice, 'PO')
            self.assertFalse(modal.comment.required)
            self.assertEqual(modal.comment.default, 'Delivered later')
            self.assertEqual(modal.comment.label, 'Komenti (opsional)')
            self.assertTrue(client.ReplyModal(bot, {**job, 'choice': 'JO'}, choice='JO').comment.required)
        asyncio.run(check())

    def test_modal_success_updates_question_without_a_success_bubble(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': 'delivery', 'answered': True,
                   'choice': 'PO', 'comment': 'Delivered', 'discord_user_id': '3', 'snapshot': {'title': 'Delivery'}}
            message = SimpleNamespace(content='M2', edit=AsyncMock())
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(side_effect=[{'ok': True}, job]), error_message=str)
            modal = client.ReplyModal(bot, job, choice='PO', source_message=message)
            await modal.on_submit(interaction)
            message.edit.assert_awaited_once()
            interaction.followup.send.assert_not_awaited()
        asyncio.run(check())

    def test_pm_no_opens_a_modal_with_a_reason_select_and_required_comment(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'kind': 'continuation', 'choice': 'JO',
                   'reason_code': 'PV', 'comment': 'Existing comment', 'reasons': [
                       {'value': 'PV', 'label': 'PV'}, {'value': 'OTHER', 'label': 'Tjetër'},
                   ]}
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3),
                data={'custom_id': f"pf:m2:reply:{job['id']}:JO"}, response=SimpleNamespace(send_modal=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
            await client.handle(bot, interaction)
            modal = interaction.response.send_modal.call_args.args[0]
            self.assertEqual([option.value for option in modal.pm_reason.options], ['PV', 'OTHER'])
            self.assertTrue(modal.pm_reason.options[0].default)
            self.assertTrue(modal.comment.required)
            self.assertEqual(modal.comment.default, 'Existing comment')
        asyncio.run(check())

    def test_question_controls_preserve_task_identity_and_platform_reasons(self):
        import discord_m2_client as client
        async def check():
            for kind in ('unfinished', 'postponed', 'progress', 'delivery', 'continuation'):
                job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': kind, 'discord_user_id': '12',
                       'snapshot': {'title': 'Task', 'postponement_kind': 'start_due', 'old_start_date': '2026-10-26',
                                    'start_date': '2026-10-27', 'old_due_date': '2026-10-26', 'due_date': '2026-10-28'},
                       'reasons': [{'value': code, 'label': label} for code, label in service.REASON_LABELS.items()]}
                view = client.controls(job)
                opened = next(item for item in view.children if item.custom_id == f"pf:m2:open:{job['id']}")
                self.assertIsNone(opened.url)
                self.assertNotIn('pf:reports:m2:0', [item.custom_id for item in view.children])
                self.assertTrue(view.is_persistent())
                if kind in {'delivery', 'continuation'}:
                    self.assertEqual(len(view.children), 6 if kind == 'continuation' else 4)
                    if kind == 'continuation':
                        bulk = next(item for item in view.children if item.label == 'Po për të gjitha')
                        self.assertEqual(bulk.custom_id, f"pf:m2:continueall:{job['id']}")
                        self.assertEqual(bulk.row, 1)
                elif kind == 'unfinished':
                    self.assertEqual([item.label for item in view.children],
                        ['Hape', 'Mbylle', 'Shtyje', 'Vazhdon në PM', 'Nuk vazhdon në PM', 'Koment'])
                    self.assertIn('A vazhdon me këtë detyrë në PM?', client.prompt(job))
                else:
                    self.assertEqual({option.value for option in view.children[0].options}, set(service.REASON_LABELS))
                if kind == 'postponed':
                    self.assertIn('Start dhe Due', client.prompt(job))
                    self.assertIn('2026-10-28', client.prompt(job))
        asyncio.run(check())

    def test_answered_and_approved_questions_still_open_in_discord(self):
        import discord_m2_client as client
        async def check():
            job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': 'continuation'}
            for state in ({'platform_status': 'Saved'}, {'postponement': {'status': 'APPROVED'}}):
                view = client.controls(job | state)
                self.assertEqual(len(view.children), 2)
                self.assertEqual(view.children[0].custom_id, f"pf:m2:open:{job['id']}")
                self.assertIsNone(view.children[0].url)
        asyncio.run(check())

    def test_open_and_page_full_task_in_same_message_then_return_to_latest_m2_answer(self):
        import discord_m2_client as client
        import discord_ui as ui
        from unittest.mock import Mock
        async def check():
            job = {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': 'delivery',
                'discord_user_id': '3', 'snapshot': {'title': 'Task'}, 'answered': False}
            detail = {'task': {'id': job['task_id'], 'title': 'Task', 'status': 'TODO'}, 'fingerprint': 'a' * 16,
                'title_points': [{'number': index, 'text': f'Line {index}', 'done': False} for index in range(1, 401)],
                'description_points': []}
            message = SimpleNamespace(content='**TEST M2 · sot, sikur ora 11:50**\nQuestion', edit=AsyncMock())
            interaction = SimpleNamespace(guild_id=1, channel_id=2, user=SimpleNamespace(id=3), message=message,
                data={'custom_id': f"pf:m2:open:{job['id']}"},
                response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=AsyncMock()))
            bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job),
                current_detail=AsyncMock(return_value=detail), remember_task=Mock(), task_cards={})
            await client.handle(bot, interaction)
            interaction.response.defer.assert_awaited_once_with()
            first = message.edit.call_args.kwargs
            self.assertFalse(first['suppress'])
            self.assertTrue(first['content'].startswith('**TEST M2'))
            self.assertTrue(any(button.custom_id == f"pf:m2:return:{job['id']}" for button in first['view'].children))
            self.assertTrue(any(button.label == 'Kërko shtyrje' for button in first['view'].children if hasattr(button, 'label')))
            pages = ui.full_cards(detail['task'], detail)
            self.assertGreater(len(pages), 1)
            rendered = [first['embeds'][0].description]
            for page in range(1, len(pages)):
                interaction.data = {'custom_id': f"pf:m2:detail:{job['id']}:{page}"}
                await client.handle(bot, interaction)
                rendered.append(message.edit.call_args.kwargs['embeds'][0].description)
            self.assertEqual(''.join(rendered).count('⬜ Line '), 400)
            bot.bridge.return_value = job | {'answered': True, 'choice': 'PO', 'comment': 'Saved'}
            interaction.data = {'custom_id': f"pf:m2:return:{job['id']}"}
            await client.handle(bot, interaction)
            restored = message.edit.call_args.kwargs
            self.assertEqual(restored['embeds'], [])
            self.assertIn('E dorëzuar', restored['content'])
            self.assertTrue(restored['content'].startswith('**TEST M2'))
            self.assertTrue(restored['suppress'])
            interaction.followup.send.assert_not_awaited()
            self.assertTrue(all(call.args[0] == f"/bot/m2/{job['id']}/open" for call in bot.bridge.call_args_list))
        asyncio.run(check())
