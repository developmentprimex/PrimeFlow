"""Scheduling, task selection, ownership, and complete Discord M3 controls."""
import asyncio
import os
import unittest
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from zoneinfo import ZoneInfo

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://test:test@127.0.0.1/test')
os.environ.setdefault('JWT_SECRET', 'm3-tests-not-production')
from fastapi import HTTPException
from app.services import discord_m3 as rules
from app.api.routers import discord_m3 as api


def task(**fields):
    defaults = dict(id=uuid.uuid4(), title='Detyrë', status='TODO', phase='MEETINGS', is_active=True,
        completed_at=None, start_date=date(2026, 10, 27), due_date=date(2026, 10, 28), created_at=date(2026, 10, 26),
        system_template_origin_id=None, system_task_slot_id=None, origin_run_at=None,
        fast_task_group_id=None, is_deadline_important=False, is_1h_report=True, is_r1=False, one_h_report_slot=None)
    return SimpleNamespace(**(defaults | fields))


class M3RulesTests(unittest.TestCase):
    def test_realization_questions_start_at_capture_and_have_department_identity(self):
        before = datetime.fromisoformat('2026-10-27T16:14:59+01:00')
        at = datetime.fromisoformat('2026-10-27T16:15:00+01:00')
        self.assertFalse(rules.realization_collection_due(before))
        self.assertTrue(rules.realization_collection_due(at))
        self.assertNotEqual(rules.context_key('realization', {'department': 'GD'}),
                            rules.context_key('realization', {'department': 'PCM'}))
        self.assertEqual(rules.regular_delivery_at(at.date(), 'realization'), at)

    def test_early_test_does_not_consume_regular_delivery_or_its_future_lease(self):
        now = datetime.fromisoformat('2026-10-28T15:50:00+01:00')
        q = SimpleNamespace(day=now.date(), sent_at=now.replace(hour=11, minute=25),
            lease_until=now + timedelta(minutes=2), answered_at=None)
        self.assertTrue(rules.delivery_is_pending(q, now, 'm3'))
        q.sent_at = now
        self.assertFalse(rules.delivery_is_pending(q, now, 'm3'))
        q.sent_at = now.replace(hour=11)
        q.answered_at = now.replace(hour=12)
        self.assertFalse(rules.delivery_is_pending(q, now, 'm3'))
        q.answered_at, q.sent_at = None, now.replace(hour=16, minute=5)
        self.assertTrue(rules.delivery_is_pending(q, now.replace(hour=16, minute=10), 'tomorrow'))

    def test_schedule_boundaries_weekends_and_dst(self):
        with patch.object(rules, 'report_timezone', return_value=ZoneInfo('Europe/Budapest')):
            for stamp, expected in [('2026-10-27T15:49:59+01:00', None), ('2026-10-27T15:50:00+01:00', 'm3'),
                ('2026-10-27T16:09:59+01:00', 'm3'), ('2026-10-27T16:10:00+01:00', 'tomorrow'),
                ('2026-10-27T17:00:00+01:00', None), ('2026-10-24T16:10:00+02:00', None),
                ('2026-10-23T13:50:00+00:00', 'm3')]:
                self.assertEqual(rules.collection_phase(datetime.fromisoformat(stamp)), expected, stamp)
        self.assertEqual(rules.target_day(date(2026, 10, 30)), date(2026, 11, 2))

    def test_tomorrow_keeps_all_task_types_date_overrides_and_due_flags(self):
        day = date(2026, 10, 28)
        items = [task(), task(system_template_origin_id=uuid.uuid4(), is_deadline_important=True),
                 task(is_1h_report=False), task(status='DONE'), task(start_date=day + timedelta(days=1), due_date=day + timedelta(days=2)),
                 task(due_date=day - timedelta(days=1)), task(is_active=False)]
        rows = rules.tomorrow_rows(items, day, {items[0].id: '11:00'})
        self.assertEqual({row['task_id'] for row in rows}, {str(item.id) for item in items[:3]})
        self.assertEqual(next(row for row in rows if row['task_id'] == str(items[0].id))['slot'], '11:00')
        self.assertTrue(all(row['due_tomorrow'] for row in rows))
        self.assertTrue(any(row['is_system_task'] and row['deadline_important'] for row in rows))

    def test_missing_and_conflicting_slots_use_logical_groups_not_titles(self):
        group = uuid.uuid4()
        items = [task(fast_task_group_id=group, one_h_report_slot='11:00'),
                 task(fast_task_group_id=group, one_h_report_slot='10:00'),
                 task(one_h_report_slot='14:20'), task(), task(is_1h_report=False)]
        rows = rules.tomorrow_rows(items, date(2026, 10, 28), {})
        owners = {str(item.id): {f'uid{i}'} for i, item in enumerate(items)}
        questions = rules.slot_questions(rows, owners, {'uid0': 'RA', 'uid1': 'DV'})
        self.assertEqual({row['task_id'] for row in questions}, {str(items[i].id) for i in (0, 1, 3)})
        ra = next(row for row in questions if row['task_id'] == str(items[0].id))
        self.assertEqual(ra['peers'], [{'task_id': str(items[1].id), 'slot': '10:00', 'people': 'DV'}])
        self.assertFalse(ra['missing_slot'])
        items[1].one_h_report_slot = '11:00'
        questions = rules.slot_questions(rules.tomorrow_rows(items, date(2026, 10, 28), {}), owners, {})
        self.assertEqual([row['task_id'] for row in questions], [str(items[3].id)])

    def test_choices_require_comments_and_reject_wrong_action_and_invalid_dates(self):
        actor = dict(discord_user_id='1', guild_id='2', channel_id='3')
        for kind, action in [('delivery', 'JO'), ('untouched', 'done'), ('untouched', 'progress'), ('meeting', 'canceled')]:
            with self.assertRaises(HTTPException):
                api.validate_answer(SimpleNamespace(kind=kind), api.Answer(**actor, action=action))
        with self.assertRaises(HTTPException):
            api.validate_answer(SimpleNamespace(kind='delivery'), api.Answer(**actor, action='done', comment='x'))
        api.validate_answer(SimpleNamespace(kind='delivery'), api.Answer(**actor, action='PO'))
        with self.assertRaises(HTTPException):
            api.validate_answer(SimpleNamespace(kind='tomorrow_task'), api.Answer(**actor, action='postpone', comment='why'))

    def test_every_untouched_task_requires_a_reason_and_checks_comment_by_reason(self):
        actor = dict(discord_user_id='1', guild_id='2', channel_id='3')
        for row in ({}, {'eight_am': True}, {'deadline_important': True, 'am_pm': 'AM'}):
            question = SimpleNamespace(kind='untouched', snapshot=row)
            with self.assertRaisesRegex(HTTPException, 'Zgjidh arsyen'):
                api.validate_answer(question, api.Answer(**actor, action='comment', comment='Mungesë materiali'))
            with self.assertRaisesRegex(HTTPException, 'Plotëso komentin'):
                api.validate_answer(question, api.Answer(**actor, action='comment', reason_code='MISSING_INFORMATION'))
            api.validate_answer(question, api.Answer(**actor, action='comment', reason_code='MISSING_INFORMATION', comment='Mungesë materiali'))
            for reason in ('PV', 'WEEKLY_PLANNING'):
                api.validate_answer(question, api.Answer(**actor, action='comment', reason_code=reason))
                api.validate_answer(question, api.Answer(**actor, action='comment', reason_code=reason, comment='Shpjegim'))

    def test_migration_has_one_head_and_all_model_columns(self):
        from io import StringIO
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from tests.test_migration_graph import migration_scripts
        from app.models.discord_m3_question import DiscordM3Question
        scripts = migration_scripts()
        self.assertEqual(len(scripts.get_heads()), 1)
        migration = scripts.get_revision('0169_discord_m3_questions').module
        output = StringIO()
        ops = Operations(MigrationContext.configure(dialect_name='postgresql', opts={'as_sql': True, 'output_buffer': output}))
        with patch.object(migration, 'op', ops):
            migration.upgrade()
        for column in DiscordM3Question.__table__.c:
            self.assertIn(column.name, output.getvalue())


class M3ControlsTests(unittest.IsolatedAsyncioTestCase):
    async def test_existing_m3_task_cards_resolve_without_actions_during_pause(self):
        import discord_m3_client as client
        from app.services.discord_task_status import PAUSED_TASK_MESSAGE

        day = date(2026, 10, 28)
        paused = task(progress_percentage=0, pause_periods=[{'from': str(day), 'until': str(day)}])
        link = SimpleNamespace(discord_user_id='11', guild_id='22', channel_id='33')
        user = SimpleNamespace(id=uuid.uuid4())
        with patch.object(api, 'task_owned', AsyncMock(return_value=paused)):
            for kind in ('untouched', 'delivery'):
                q = SimpleNamespace(id=uuid.uuid4(), day=day, target_date=day, kind=kind, task_id=paused.id,
                    meeting_id=None, snapshot={'title': paused.title}, answer=None, comment=None, answered_at=None, message_id=None)
                result = await api.live_payload(None, q, link, user)
                self.assertTrue(result['paused'])
                self.assertEqual(result['resolved'], PAUSED_TASK_MESSAGE)
                self.assertNotIn('?', client.prompt(result))
                self.assertEqual([button.label for button in client.controls(result).children], ['Hap detyrën', 'Raporti M3'])

    async def test_untouched_reason_picker_only_prompts_for_a_comment_when_required(self):
        import discord_m3_client as client

        job = self.job('untouched', daily_reason_code='MISSING_INFORMATION')
        click = SimpleNamespace(user=SimpleNamespace(id=11), guild_id=22, channel_id=33, edit_original_response=AsyncMock(),
            response=SimpleNamespace(defer=AsyncMock(), send_modal=AsyncMock(), edit_message=AsyncMock()))
        action = SimpleNamespace(user=click.user, message=object(), response=SimpleNamespace(send_message=AsyncMock()))
        bot = SimpleNamespace(error_message=str, bridge=AsyncMock(return_value=job))
        await client.choose_untouched_reason(bot, action, job, 'comment', deferred=False)
        picker = action.response.send_message.await_args.kwargs['view'].children[0]
        assert any(option.value == 'MISSING_INFORMATION' and option.default for option in picker.options)

        for reason in ('PV', 'WEEKLY_PLANNING'):
            with (
                patch.object(type(picker), 'values', new_callable=PropertyMock, return_value=[reason]),
                patch.object(client, 'save', AsyncMock()) as save,
            ):
                await picker.callback(click)
            save.assert_awaited_once_with(bot, click, job, 'comment', '',
                                         source_message=action.message, reason_code=reason)
        click.response.send_modal.assert_not_awaited()

        with patch.object(type(picker), 'values', new_callable=PropertyMock, return_value=['MISSING_INFORMATION']):
            await picker.callback(click)
        modal = click.response.send_modal.await_args.args[0]
        assert modal.reason_code == 'MISSING_INFORMATION'
        assert modal.comment.required

        from app.services.discord_task_status import PAUSED_TASK_MESSAGE
        click.response.send_modal.reset_mock()
        bot.bridge.return_value = {**job, 'resolved': PAUSED_TASK_MESSAGE, 'paused': True}
        with patch.object(type(picker), 'values', new_callable=PropertyMock, return_value=['MISSING_INFORMATION']):
            await picker.callback(click)
        click.response.send_modal.assert_not_awaited()
        click.response.edit_message.assert_awaited_once_with(content=PAUSED_TASK_MESSAGE, view=None)

    async def test_ordinary_untouched_answer_updates_daily_evidence_and_m3_report(self):
        day = date(2026, 10, 28)
        item, user = task(is_1h_report=False, progress_percentage=0), SimpleNamespace(id=uuid.uuid4())
        question = SimpleNamespace(id=uuid.uuid4(), day=day, target_date=day, kind='untouched',
                                   task_id=item.id, answer=None, answered_at=None)
        report = SimpleNamespace(data={}, manual_answers={})
        sections = {'untouched': [{'task_id': str(item.id), 'reason': 'Problem teknik', 'comment': 'Nuk punon platforma'}]}
        db = SimpleNamespace(execute=AsyncMock(return_value=Mock(scalar_one_or_none=Mock(return_value=None))),
                             add=Mock(), flush=AsyncMock(), commit=AsyncMock())
        value = api.Answer(discord_user_id='1', guild_id='2', channel_id='3', action='comment',
                           reason_code='TECHNICAL_PROBLEM', comment=' Nuk punon platforma ')

        with (
            patch.object(api, 'own_question', AsyncMock(return_value=(question, None, user, report))),
            patch.object(api, 'task_owned', AsyncMock(return_value=item)),
            patch.object(api, 'live_payload', AsyncMock(return_value={})),
            patch.object(api.reports, 'build_task_data', AsyncMock(return_value=sections)),
            patch.object(api, 'load_reorganization_reasons', AsyncMock(return_value={})),
        ):
            assert (await api.answer(question.id, value, db))['ok']

        stored = db.execute.await_args_list[1].args[0].compile().params
        assert (stored['task_id'], stored['user_id'], stored['day_date']) == (item.id, user.id, day)
        assert (stored['reason_code'], stored['comment']) == ('TECHNICAL_PROBLEM', 'Nuk punon platforma')
        assert report.data['untouched'] == sections['untouched']
        assert not report.manual_answers
        db.commit.assert_awaited_once()

    async def test_postponing_untouched_task_submits_dates_reason_and_comment_together(self):
        import discord_m3_client as client

        job = self.job('untouched', comment='Mungesë materiali')
        bot = SimpleNamespace(error_message=str)
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      followup=SimpleNamespace(send=AsyncMock()))
        modal = client.AnswerModal(bot, job, 'postpone', reason_code='MISSING_INFORMATION')
        with patch.object(client, 'save', AsyncMock()) as save:
            await modal.on_submit(interaction)
        save.assert_awaited_once()
        assert save.await_args.kwargs['reason_code'] == 'MISSING_INFORMATION'
        assert save.await_args.kwargs['expected_dates'] == job['live_dates']
        assert save.await_args.args[4] == 'Mungesë materiali'
        interaction.followup.send.assert_not_awaited()

    async def test_realization_routes_departments_to_linked_managers_and_skips_existing_comments(self):
        from unittest.mock import MagicMock
        now = datetime.fromisoformat('2026-10-27T16:15:00+01:00')
        laurent, diellza = uuid.uuid4(), uuid.uuid4()
        results = MagicMock()
        results.all.return_value = [('laurent.hoxha', laurent), ('diellza.veliu', diellza)]
        db = SimpleNamespace(execute=AsyncMock(return_value=results))
        report = SimpleNamespace(report_date=now.date(), realization_captured_at=now,
            manual_answers={'realization_comment:GD': 'Ruajtur në PrimeFlow'},
            realization={'departments': [{'code': code, 'percent': percent} for code, percent in
                [('DEV', 49.9), ('GD', 10), ('PCM', 0), ('FIN', 20), ('GAP', None)]]})
        links = [SimpleNamespace(user_id=uid) for uid in (laurent, diellza)]
        candidates = await api.realization_candidates(db, report, now, links)
        self.assertEqual([(uid, row['department'], day) for uid, _, row, day in candidates],
                         [(laurent, 'DEV', now.date()), (diellza, 'PCM', now.date())])
        api.reports.record_realization_capture(report, {'departments': [
            {'code': 'DEV', 'percent': 55}, {'code': 'PCM', 'percent': 32},
        ]}, now + timedelta(minutes=5))
        repeated = await api.realization_candidates(db, report, now + timedelta(minutes=5), links)
        self.assertEqual(repeated, candidates)

    async def test_realization_card_and_reply_update_the_m3_department_comment(self):
        import discord_m3_client as client
        qid, uid = uuid.uuid4(), uuid.uuid4()
        today = datetime.fromisoformat('2026-10-27T16:15:00+01:00').date()
        snapshot = {'title': 'Realizimi · GD', 'department': 'GD', 'percent': 32.9}
        question = SimpleNamespace(id=qid, day=today, target_date=today, kind='realization', snapshot=snapshot,
            task_id=None, meeting_id=None, answer=None, comment=None, answered_at=None, message_id=None)
        link = SimpleNamespace(discord_user_id='11', guild_id='22', channel_id='33')
        job = api.question_payload(question, link)
        self.assertIn('**32.9%**', client.prompt(job))
        self.assertIn('Pse ishte nën 50%?', client.prompt(job))
        self.assertEqual(client.controls(job).children[0].custom_id, f'pf:m3:comment:{qid}')
        report = SimpleNamespace(manual_answers={'realization_comment:PCM': 'Tjetër'}, status='SENT', last_error=None)
        db = SimpleNamespace(flush=AsyncMock(), commit=AsyncMock(), add=Mock())
        value = api.Answer(discord_user_id='11', guild_id='22', channel_id='33', action='comment', comment=' Pritje e materialeve ')
        with patch.object(api, 'own_question', new=AsyncMock(return_value=(question, link, SimpleNamespace(id=uid), report))):
            await api.answer(qid, value, db)
        self.assertEqual(report.manual_answers, {'realization_comment:PCM': 'Tjetër',
                                                  'realization_comment:GD': 'Pritje e materialeve'})
        self.assertEqual(report.updated_by, uid)
        self.assertEqual(question.comment, 'Pritje e materialeve')
        db.commit.assert_awaited_once()

    async def test_pending_postponement_is_not_shown_as_already_postponed(self):
        import discord_m3_client as client
        for kind in ('tomorrow_task', 'untouched'):
            job = self.job(kind, answered=True, answer={'action': 'postpone'},
                postponement={'id':str(uuid.uuid4()), 'status':'PENDING', 'status_label':'Në pritje të Diellzës'})
            self.assertIn('Në pritje të Diellzës', client.prompt(job))
            self.assertNotIn('U shty', client.prompt(job))
            self.assertEqual([c.label for c in client.controls(job).children], ['Hap detyrën','Raporti M3'])
    def job(self, kind, **values):
        return {'id': str(uuid.uuid4()), 'task_id': str(uuid.uuid4()), 'kind': kind,
            'target_date': '2026-10-28', 'discord_user_id': '11', 'snapshot': {'title': 'RA: Detyrë',
                'slot': '11:00', 'peers': [{'slot': '10:00', 'people': 'DV'}], 'due_tomorrow': True},
            'live_dates': {'start_date': '2026-10-27T08:00:25+01:00', 'due_date': '2026-10-28T16:00:00+01:00'}, **values}

    async def test_footer_has_only_bulk_yes_and_task_cards_have_four_actions(self):
        import discord_m3_client as client
        rows = rules.tomorrow_rows([task(title='x' * 500) for _ in range(63)], date(2026, 10, 28), {})
        job = self.job('tomorrow', snapshot={'title': 'Plani', 'tasks': rows}, task_id=None)
        self.assertLessEqual(len(client.prompt(job)), 2000)
        view = client.controls(job)
        self.assertEqual([item.label for item in view.children], ['Po për të gjitha', 'Raporti M3'])
        self.assertTrue(view.is_persistent())
        for due in (False, True):
            item = self.job('tomorrow_task')
            item['snapshot']['due_tomorrow'] = due
            text = client.prompt(item)
            self.assertNotIn('\n', text)
            self.assertIn('RA: Detyrë', text)
            self.assertEqual([button.label for button in client.controls(item).children],
                ['Po, kryhet' if due else 'Po, punohet', 'Jo — shtyje', 'Hap detyrën', 'Koment', 'Raporti M3'])

    async def test_m3_open_button_follows_postpone_in_same_row_and_stays_in_discord(self):
        import discord_m3_client as client
        for kind in ('untouched', 'delivery', 'tomorrow_task', 'slot'):
            for resolved in (None, 'Detyra është përfunduar.'):
                with self.subTest(kind=kind, resolved=resolved):
                    job = self.job(kind, resolved=resolved)
                    buttons = client.controls(job).children
                    opened = next(button for button in buttons if getattr(button, 'label', None) == 'Hap detyrën')
                    self.assertEqual(opened.custom_id, f"pf:m3:open:{job['id']}")
                    self.assertIsNone(opened.url)
                    self.assertEqual(opened.row, 2 if kind == 'slot' else 0)
                    postpone = next((button for button in buttons if getattr(button, 'custom_id', '') == f"pf:m3:postpone:{job['id']}"), None)
                    if postpone:
                        self.assertIs(buttons[buttons.index(postpone) + 1], opened)

    async def test_compact_task_shows_only_clean_first_line_and_link(self):
        import discord_m3_client as client
        job = self.job('tomorrow_task', comment='Long comment\n' * 100, answered=True, answer={'action': 'PO'})
        job['snapshot']['title'] = 'EH:[[added]]LH:[[/added]] 8/6 VS DIGITALIZIM\n[[done]]\nVery long task body'
        content = client.prompt(job)
        self.assertNotIn('\n', content)
        self.assertNotIn('[[added]]', content)
        self.assertNotIn('Very long', content)
        self.assertNotIn('Long comment', content)
        self.assertIn('8/6 VS DIGITALIZIM', content)
        self.assertIn('/tasks/' + job['task_id'], content)
        self.assertIn('](<', content)
        self.assertIn('>)', content)
        self.assertTrue(all(item.row == 0 for item in client.controls(job).children[:-1]))
        self.assertEqual(client.controls(job).children[-1].custom_id, 'pf:reports:m3:0')

    async def test_open_task_pages_all_text_in_original_message_without_new_replies(self):
        import discord_m3_client as client
        job = self.job('untouched')
        from app.services.discord_task_tools import text_points
        title = 'Title\n' + '\n'.join(f'{index}. Full text {index}' for index in range(1, 401))
        description = 'Description first line\nDescription last line'
        detail = {'task': {'id': job['task_id'], 'title': title, 'description': description}, 'fingerprint': 'a' * 16,
            'title_points': text_points(title, 'title'), 'description_points': text_points(description, 'description')}
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': f"pf:m3:open:{job['id']}"}
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        interaction.message.edit = AsyncMock()
        interaction.message.content = '**TEST M3 · Rinesa Ahmedi · sikur ora 15:50**\nReport'
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job),
            current_detail=AsyncMock(return_value=detail), remember_task=Mock(), task_cards={})
        await client.handle(bot, interaction)
        bot.current_detail.assert_awaited_once_with(interaction, job['task_id'])
        interaction.response.defer.assert_awaited_once_with()
        cards = client.task_ui.full_cards(detail['task'] | {'id': job['task_id']}, detail)
        self.assertGreater(len(cards), 1)
        first = interaction.message.edit.call_args.kwargs
        self.assertFalse(first['suppress'])
        self.assertTrue(first['content'].startswith('**TEST M3'))
        self.assertTrue(any(button.custom_id == f"pf:m3:return:{job['id']}" for button in first['view'].children))
        rendered = [first['embeds'][0].description]
        for page in range(1, len(cards)):
            interaction.data = {'custom_id': f"pf:m3:detail:{job['id']}:{page}"}
            await client.handle(bot, interaction)
            rendered.append(interaction.message.edit.call_args.kwargs['embeds'][0].description)
        combined = ''.join(rendered)
        self.assertEqual(combined.count('Full text'), 400)
        self.assertIn('Description first line', combined)
        self.assertIn('Description last line', combined)
        for card in cards:
            self.assertLessEqual(len(card.description), 4000)
            self.assertLessEqual(len(card), 6000)
        interaction.followup.send.assert_not_awaited()
        self.assertEqual(interaction.message.edit.await_count, len(cards))

    async def test_return_to_m3_restores_latest_answer_and_removes_expanded_card(self):
        import discord_m3_client as client
        job = self.job('tomorrow_task', answered=True, answer={'action': 'PO'}, comment='Saved')
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': f"pf:m3:return:{job['id']}"}
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        interaction.message.edit = AsyncMock()
        interaction.message.content = ''
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
        await client.handle(bot, interaction)
        restored = interaction.message.edit.call_args.kwargs
        self.assertEqual(restored['content'], client.prompt(job))
        self.assertEqual(restored['embeds'], [])
        self.assertTrue(restored['suppress'])
        self.assertIn('✅ Po', restored['content'])
        self.assertTrue(any(button.custom_id == f"pf:m3:open:{job['id']}" for button in restored['view'].children))
        interaction.followup.send.assert_not_awaited()
        bot.bridge.assert_awaited_once_with(f"/bot/m3/{job['id']}/open", {'discord_user_id': '11', 'guild_id': '22', 'channel_id': '33'})

    async def test_date_form_autofills_both_and_preserves_untouched_instant(self):
        import discord_m3_client as client
        job = self.job('untouched')
        modal = client.AnswerModal(None, job, 'postpone', reason_code='PV')
        self.assertEqual(modal.dates['start_date'].default, '27.10.2026')
        self.assertEqual(modal.dates['due_date'].default, '28.10.2026')
        self.assertEqual(client.form_date(modal.dates['start_date'].default, job['live_dates']['start_date']), job['live_dates']['start_date'])
        self.assertEqual(client.form_date(modal.dates['due_date'].default, job['live_dates']['due_date']), job['live_dates']['due_date'])
        self.assertEqual(client.form_date('30.10.2026', job['live_dates']['due_date']), '2026-10-30T16:00:00+01:00')
        self.assertIsNone(modal.comment)
        self.assertEqual(len(modal.children), 2)
        progress = client.AnswerModal(None, job, 'progress', reason_code='WEEKLY_PLANNING')
        self.assertIsNone(progress.comment)
        self.assertEqual(progress.children, [progress.progress])

    async def test_slot_buttons_parse_colons_and_allow_keep_or_peer(self):
        import discord_m3_client as client
        job = self.job('slot')
        view = client.controls(job)
        self.assertEqual([item.label for item in view.children[:2]], ['Konfirmoj 11:00', 'Si kolegu: 10:00'])
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': view.children[1].custom_id}
        interaction.response.defer = AsyncMock()
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
        with patch.object(client, 'save', AsyncMock()) as save:
            await client.handle(bot, interaction)
        self.assertEqual(bot.bridge.call_args.args[0], f"/bot/m3/{job['id']}/open")
        self.assertEqual(save.call_args.kwargs['slot'], '10:00')

    async def test_matching_slot_from_conflict_retries_the_same_report_card(self):
        import discord_m3_client as client
        job = self.job('slot')
        message = SimpleNamespace(edit=AsyncMock())
        interaction = SimpleNamespace(id=1, guild_id=22, channel_id=33, user=SimpleNamespace(id=11), message=message)
        click = SimpleNamespace(id=2, guild_id=22, channel_id=33, user=interaction.user)
        conflict = {'reporting_choice': {'confirmation_field': 'slot', 'peers': [{'value': '10:00'}]}}
        bot = SimpleNamespace(bridge=AsyncMock(side_effect=[conflict, {'ok': True}, job]), show_reporting_choice=AsyncMock())
        confirmations = {'slot': {'key': 'old', 'reason': 'Different slot'}}
        await client.save(bot, interaction, job, 'slot', slot='11:50', reporting_choice_confirmations=confirmations)
        await bot.show_reporting_choice.await_args.kwargs['on_slot'](click, '10:00')
        first, retry, opened = bot.bridge.await_args_list
        self.assertEqual(retry.args[0], first.args[0])
        self.assertEqual(retry.args[1]['slot'], '10:00')
        self.assertEqual(retry.args[1]['reporting_choice_confirmations'], {})
        self.assertFalse(retry.args[1]['continue_with_16'])
        self.assertTrue(opened.args[0].endswith('/open'))
        message.edit.assert_awaited_once()

    async def test_postpone_opens_modal_immediately_without_date_kind_question(self):
        import discord_m3_client as client
        job = self.job('tomorrow_task')
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': f"pf:m3:postpone:{job['id']}"}
        interaction.response.send_modal = AsyncMock()
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
        await client.handle(bot, interaction)
        self.assertEqual(set(interaction.response.send_modal.call_args.args[0].dates), {'start_date', 'due_date'})

    async def test_old_no_button_also_opens_postponement_form(self):
        import discord_m3_client as client
        job = self.job('tomorrow_task')
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': f"pf:m3:JO:{job['id']}"}
        interaction.response.send_modal = AsyncMock()
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
        await client.handle(bot, interaction)
        modal = interaction.response.send_modal.call_args.args[0]
        self.assertEqual(modal.action, 'postpone')
        self.assertEqual(set(modal.dates), {'start_date', 'due_date'})
        self.assertTrue(modal.comment.required)

    async def test_yes_saves_silently_for_delivery_and_tomorrow_cards(self):
        import discord_m3_client as client
        for kind in ('delivery', 'tomorrow', 'tomorrow_task'):
            with self.subTest(kind=kind):
                job = self.job(kind)
                interaction = Mock()
                interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
                interaction.data = {'custom_id': f"pf:m3:PO:{job['id']}"}
                interaction.response.defer = AsyncMock()
                interaction.response.send_modal = AsyncMock()
                interaction.edit_original_response = AsyncMock()
                interaction.followup.send = AsyncMock()
                bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
                with patch.object(client, 'save', AsyncMock(return_value=job)) as save, \
                     patch.object(client, 'prepare_modal', AsyncMock()) as prepare, \
                     patch.object(client, 'open_modal', AsyncMock()) as open_form:
                    await client.handle(bot, interaction)
                self.assertEqual(save.call_args.args[3], 'PO')
                interaction.response.defer.assert_awaited_once_with()
                prepare.assert_not_awaited()
                open_form.assert_not_awaited()
                interaction.response.send_modal.assert_not_awaited()
                interaction.edit_original_response.assert_not_awaited()
                interaction.followup.send.assert_not_awaited()

    async def test_comment_button_still_opens_optional_form(self):
        import discord_m3_client as client
        job = self.job('tomorrow_task')
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': f"pf:m3:yescomment:{job['id']}"}
        interaction.response.send_modal = AsyncMock()
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
        with patch.object(client, 'save', AsyncMock(return_value=job)) as save:
            await client.handle(bot, interaction)
        save.assert_not_awaited()
        self.assertEqual(interaction.response.send_modal.call_args.args[0].action, 'PO')
        self.assertFalse(interaction.response.send_modal.call_args.args[0].comment.required)

    async def test_held_meeting_saves_with_one_click(self):
        import discord_m3_client as client
        job = self.job('meeting')
        interaction = Mock()
        interaction.guild_id, interaction.channel_id, interaction.user.id = 22, 33, 11
        interaction.data = {'custom_id': f"pf:m3:held:{job['id']}"}
        interaction.response.defer = AsyncMock()
        bot = SimpleNamespace(private_channel=AsyncMock(), bridge=AsyncMock(return_value=job))
        with patch.object(client, 'save', AsyncMock()) as save:
            await client.handle(bot, interaction)
        self.assertEqual(save.call_args.args[3], 'held')
        interaction.response.send_modal.assert_not_called()
