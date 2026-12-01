import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.services import mira_task_comments as comments
from app.services import discord_voice_openai as ai


def candidate(title, assigned_to):
    return {'id': uuid4(), 'title': title, 'assigned_to': assigned_to,
            'project': None, 'assignee': 'Zhvilluesja'}


def test_same_title_for_two_people_keeps_the_speakers_task():
    speaker = uuid4()
    own = candidate('[[added]]RUAJTJA NË FILES[[/added]]\nTestim', speaker)
    other = candidate('RUAJTJA NE FILES', uuid4())
    proposal = {'reference': 'ruajtja në files', 'evidence': 'Ruajtja në files është gati për testim.'}
    options, exact = comments.match(proposal, [other, own], speaker)
    assert options[0]['id'] == str(own['id'])
    assert exact == [own]


def test_duplicate_task_and_unclear_reference_stay_for_review():
    speaker = uuid4()
    active = candidate('Weekly Planner Short', speaker)
    duplicate = candidate('Weekly Planner Short', speaker)
    evidence = 'Weekly Planner Short është nisur.'
    _, exact = comments.match({'reference': 'Weekly Planner Short', 'evidence': evidence},
                              [active, duplicate], speaker)
    assert len(exact) == 2
    options, exact = comments.match({'reference': 'Weekly Planner', 'evidence': evidence}, [active], speaker)
    assert options and exact == []


def test_extract_requires_evidence_from_the_actual_segment(monkeypatch):
    segment = SimpleNamespace(sequence=4, id=uuid4(), speaker_id='123', speaker_name='A',
                              start_ms=1800, transcript='RUAJTJA NE FILES është në pritje të testimit.')
    grounded = {'segment': 4, 'reference': 'RUAJTJA NE FILES', 'evidence': segment.transcript,
                'comment': 'Në pritje të testimit.'}
    response = {'updates': [grounded, grounded, {**grounded, 'segment': 5},
                            {**grounded, 'evidence': 'Sqarim që nuk u tha asnjëherë.', 'comment': 'Afat i ri.'}]}
    mock = AsyncMock(return_value={'output': [{'type': 'message', 'content': [
        {'type': 'output_text', 'text': json.dumps(response)},
    ]}]})
    monkeypatch.setattr(ai, 'with_retries', mock)
    result = asyncio.run(comments.extract([segment], '2026-12-01'))
    assert len(result) == 1
    assert result[0]['segment_id'] == str(segment.id)
    assert result[0]['comment'] == grounded['comment']
    assert mock.call_args.kwargs['json']['store'] is False
