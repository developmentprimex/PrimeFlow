import json
import os
import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://test:test@127.0.0.1/primeflow_test')
os.environ.setdefault('JWT_SECRET', 'weekly-planner-short-tests')

from app.api.routers.weekly_planner_short import get_discussions
from app.services import weekly_planner_short_transcript as transcript
from app.services.weekly_planner_short_agenda import planner_url, recording_window_for_plan_week


def response(items):
    return {'output': [{'type': 'message', 'content': [
        {'type': 'output_text', 'text': json.dumps({'items': items})},
    ]}]}


class PlannerShortTranscriptTests(IsolatedAsyncioTestCase):
    async def test_agenda_mapping_keeps_points_six_and_seven_and_caches_matching_sources(self):
        parts = [{'segment': 3, 'text': 'Takimi i radhës është në 10:15.'},
                 {'segment': 5, 'text': 'Për anulim vendosim javën tjetër.'}]
        expected = [{'point': 6, 'segment': 3, 'summary': 'Takimi në 10:15.'},
                    {'point': 7, 'segment': 5, 'summary': 'Anulimi u la i hapur.'}]
        cache = {}
        checkpoint = AsyncMock()
        with patch.object(transcript.provider, 'with_retries', AsyncMock(return_value=response(expected))) as request:
            self.assertEqual(await transcript.match_discussion(parts, cache, checkpoint), expected)
            self.assertEqual(await transcript.match_discussion(parts, cache, checkpoint), expected)
        request.assert_awaited_once()
        agenda = json.loads(request.await_args.kwargs['json']['input'][1]['content'])['agenda']
        self.assertEqual(set(agenda), {str(point) for point in range(1, 19)})
        checkpoint.assert_awaited_once()

    async def test_unknown_source_is_rejected(self):
        items = [{'point': 6, 'segment': 99, 'summary': 'Takimi në 10:15.'}]
        with patch.object(transcript.provider, 'with_retries', AsyncMock(return_value=response(items))):
            with self.assertRaisesRegex(ValueError, 'invalid_planner_short_source'):
                await transcript.match_discussion([{'segment': 3, 'text': 'Takimi në 10:15.'}], {}, None)

    async def test_read_api_resolves_source_uuid_and_uses_local_week(self):
        meeting_id, segment_id = uuid.uuid4(), uuid.uuid4()
        started_at = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)
        items = [{'point': 6, 'segment': 3, 'summary': 'Takimi në 10:15.'}]
        db = SimpleNamespace(execute=AsyncMock(side_effect=[
            Mock(**{'all.return_value': [(meeting_id, started_at, 'READY', True, items)]}),
            Mock(**{'all.return_value': [(meeting_id, 3, segment_id)]}),
        ]))
        with patch.object(transcript.settings, 'APP_TIMEZONE', 'Europe/Budapest'):
            results = await get_discussions(date(2026, 12, 7), db, object())
            self.assertTrue(planner_url(started_at).endswith('?week=2026-12-07'))
            bounds = [value.astimezone(timezone.utc) for value in db.execute.await_args_list[0].args[0].compile().params.values()
                      if isinstance(value, datetime)]
            self.assertEqual(bounds, [
                datetime(2026, 11, 29, 23, tzinfo=timezone.utc),
                datetime(2026, 12, 6, 23, tzinfo=timezone.utc),
            ])
        self.assertEqual(results[0].items[0].segment_id, segment_id)
        self.assertTrue(results[0].partial)

    def test_thursday_meeting_opens_following_monday(self):
        meeting = datetime(2026, 12, 10, 10, 30, tzinfo=timezone.utc)
        self.assertTrue(planner_url(meeting).endswith('?week=2026-12-14'))
        start, end = recording_window_for_plan_week(date(2026, 12, 14))
        self.assertTrue(start <= meeting < end)
        _, previous_end = recording_window_for_plan_week(date(2026, 12, 7))
        self.assertGreater(meeting, previous_end)
