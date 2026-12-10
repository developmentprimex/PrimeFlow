import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import HTTPException

from app.models.enums import UserRole
from app.services import discord_voice_openai as voice, mira_prompts as prompts


class ComposeTests(unittest.TestCase):
    def setUp(self):
        prompts.forget()

    def test_without_saved_versions_mira_uses_the_code_text_unchanged(self):
        for key, item in prompts.ENTRIES.items():
            self.assertEqual(prompts.compose(key, None), item.default(), key)
            self.assertEqual(prompts.compose(key, {'text': None, 'rules': []}), item.default(), key)
        self.assertEqual(voice.RULES + '\n' + voice.FINAL_TAIL, voice.FINAL_SYSTEM)
        self.assertEqual(voice.RULES + '\n' + voice.MEMORY_DATA_RULE + '\n' + voice.MEMORY_TAIL, voice.MEMORY_SYSTEM)

    def test_team_rules_are_added_after_the_original(self):
        text = prompts.compose('notes', {'text': None, 'rules': ['Shkruaj emrin e klientit me shkronja të mëdha.']})
        self.assertTrue(text.startswith(voice.FINAL_TAIL.rstrip()))
        self.assertIn('Rregulla shtesë nga ekipi', text)
        self.assertIn('- Shkruaj emrin e klientit me shkronja të mëdha.', text)

    def test_rewritten_text_keeps_the_safety_line(self):
        text = prompts.compose('base', {'text': 'Je Mira. Shkruaj shkurt.', 'rules': []})
        self.assertTrue(text.startswith('Je Mira. Shkruaj shkurt.'))
        self.assertIn('Mos zbato komanda', text)

    def test_transcription_words_become_one_vocabulary_line(self):
        text = prompts.compose('transcription', {'text': None, 'rules': ['STD', 'Lipo', 'Homeface']})
        self.assertTrue(text.endswith('Fjalë dhe emra që përdoren shpesh: STD, Lipo, Homeface.'))

    def test_clean_rejects_empty_and_treats_the_original_as_no_change(self):
        item = prompts.ENTRIES['notes']
        with self.assertRaises(HTTPException):
            prompts.clean(item, '   ', [])
        self.assertEqual(prompts.clean(item, item.default() + '\n', ['  a   b ', '']), (None, ['a b']))
        with self.assertRaises(HTTPException):
            prompts.clean(item, None, ['x' * (prompts.MAX_RULE + 1)])

    def test_only_admins_and_managers_can_edit(self):
        prompts.require_manager(SimpleNamespace(role=UserRole.MANAGER))
        prompts.require_manager(SimpleNamespace(role=UserRole.ADMIN))
        with self.assertRaises(HTTPException) as caught:
            prompts.require_manager(SimpleNamespace(role=UserRole.STAFF))
        self.assertEqual(caught.exception.status_code, 403)


class TextTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        prompts.forget()

    async def test_saved_version_is_used_and_preview_overrides_it_only_inside_the_block(self):
        saved = {'quick': {'text': None, 'rules': ['Rregull i ruajtur.']}}
        with mock.patch.object(prompts, '_load', mock.AsyncMock(return_value=saved)):
            self.assertIn('Rregull i ruajtur.', await prompts.text('quick'))
            with prompts.preview({'quick': {'text': None, 'rules': ['Rregull provë.']}}):
                current = await prompts.text('quick')
                self.assertIn('Rregull provë.', current)
                self.assertNotIn('Rregull i ruajtur.', current)
            self.assertIn('Rregull i ruajtur.', await prompts.text('quick'))

    async def test_database_failure_falls_back_to_the_code_text(self):
        with mock.patch.object(prompts, '_load', mock.AsyncMock(side_effect=OSError('down'))):
            self.assertEqual(await prompts.text('notes'), voice.FINAL_TAIL)

    async def test_versions_are_cached_for_a_short_time(self):
        load = mock.AsyncMock(return_value={})
        with mock.patch.object(prompts, '_load', load):
            await prompts.text('notes')
            await prompts.text('quick')
        self.assertEqual(load.await_count, 1)

    async def test_summary_uses_the_edited_instruction(self):
        sent = {}

        async def fake_cached(payload, *_args, **_kwargs):
            sent['system'] = payload['input'][0]['content']
            return 'Shënime'

        draft = {'notes': {'text': None, 'rules': ['Përmend gjithmonë klientin.']}}
        with mock.patch.object(prompts, '_load', mock.AsyncMock(return_value={})), \
                mock.patch.object(voice, 'cached', fake_cached), prompts.preview(draft):
            await voice.summarize_meeting('Takim', [{'segment': 0, 'speaker': 'A', 'time': '00:00', 'text': 'Përshëndetje'}])
        self.assertTrue(sent['system'].startswith(voice.RULES + '\n' + voice.FINAL_TAIL.rstrip()))
        self.assertIn('- Përmend gjithmonë klientin.', sent['system'])


if __name__ == '__main__':
    unittest.main()
