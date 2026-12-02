import asyncio
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.deps import get_current_user
from app.api.routers.mira import router
from app.models.enums import UserRole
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


def test_one_h_reason_is_verified_and_remains_a_proposal(monkeypatch):
    segment = SimpleNamespace(sequence=1, id=uuid4(), speaker_id='1', speaker_name='A',
        start_ms=0, transcript="Nuk vazhdova me XXXLutz sepse nuk po punon webi.")
    update = dict(segment=1, reference='XXXLutz', evidence=segment.transcript,
        comment='Puna nuk vazhdoi pasi faqja nuk punon.', reason='TECHNICAL_PROBLEM', continuation='')
    response = {'output': [{'type': 'message', 'content': [
        {'type': 'output_text', 'text': json.dumps({'updates': [update]})},
    ]}]}
    model = AsyncMock(return_value=response)
    monkeypatch.setattr(ai, 'with_retries', model)
    proposals = asyncio.run(comments.extract([segment], '2026-12-01', one_h=True, slot='10:00'))
    assert model.await_count == 2
    assert proposals[0]['reason'] == 'TECHNICAL_PROBLEM'
    assert proposals[0]['slot'] == '10:00'
    assert 'saved_task_id' not in proposals[0]


def test_one_h_short_answer_uses_question_as_task_evidence(monkeypatch):
    question = SimpleNamespace(sequence=1, id=uuid4(), speaker_id='manager', speaker_name='M',
        start_ms=1000, transcript='A vazhdove me importin e produkteve te XXXLutz?')
    answer = SimpleNamespace(sequence=2, id=uuid4(), speaker_id='staff', speaker_name='A',
        start_ms=5000, transcript='Jo, ende jo.')
    update = dict(segment=2, reference='importin e produkteve te XXXLutz', evidence=answer.transcript,
        comment='Importi ende nuk vazhdoi.', reference_segment=1, reference_evidence=question.transcript,
        reason='', continuation='')
    response = {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(
        {'updates': [update, {**update, 'reference': 'PURIS', 'comment': 'PURIS nuk vazhdoi.'}]}
    )}]}]}
    monkeypatch.setattr(ai, 'with_retries', AsyncMock(return_value=response))
    proposals = asyncio.run(comments.extract([question, answer], '2026-12-01', one_h=True, slot='10:00', period='AM'))
    assert len(proposals) == 1
    assert proposals[0]['reference_segment_id'] == str(question.id)
    assert proposals[0]['segment_id'] == str(answer.id)
    assert proposals[0]['speaker_id'] == 'staff'
    assert comments.choose_one_h_task(proposals[0], [
        candidate('XXXLutz kontrolli i çmimeve', None),
        target := candidate('XXXLutz import produkte', None),
    ]) == target


def test_one_h_slot_disambiguates_only_tasks_with_a_spoken_reference():
    task = candidate('XXXLutz', None)
    morning = {**task, 'finish_period': 'AM', 'one_h_report_slot': '10:00'}
    afternoon = {**candidate('XXXLutz', None), 'finish_period': 'PM', 'one_h_report_slot': '14:20'}
    all_day = {**candidate('XXXLutz', None), 'finish_period': None, 'one_h_report_slot': None}
    report = {'slot': '10:00', 'period': 'AM', 'reference': 'XXXLutz'}
    assert comments.choose_one_h_task(report, [afternoon, morning]) == morning
    assert comments.choose_one_h_task(report, [morning, all_day]) is None
    assert comments.choose_one_h_task({**report, 'reference': 'faqja'}, [morning]) is None
    assert comments.choose_one_h_task({**report, 'reference': ''}, [morning]) is None


def test_one_h_approval_cannot_replace_the_linked_task(monkeypatch):
    meeting = SimpleNamespace(recorder='primary', request_id='auto1h-202612010958')
    info = {'id': 'p', 'suggested_task_id': str(uuid4())}
    monkeypatch.setattr(comments, 'get_meeting', AsyncMock(return_value=meeting))
    write = AsyncMock()
    monkeypatch.setattr(comments, 'append_comment', write)
    db = SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(proposals=[info])))
    with pytest.raises(HTTPException) as error:
        asyncio.run(comments.save(db, uuid4(), 'p', uuid4(), object()))
    assert error.value.status_code == 409
    write.assert_not_awaited()


def test_one_h_inbox_and_dismissal_require_a_signed_in_user():
    paths = {'/report-proposals', '/report-proposals/{meeting_id}/{proposal_id}/dismiss'}
    endpoints = [route for route in router.routes if route.path in paths]
    assert len(endpoints) == len(paths)
    assert all(get_current_user in [dependency.call for dependency in route.dependant.dependencies]
               for route in endpoints)


def test_staff_can_approve_linked_one_h_task_from_another_department(monkeypatch):
    meeting = SimpleNamespace(recorder='primary', request_id='auto1h-202612021149')
    task = uuid4()
    info = {'id': 'p', 'suggested_task_id': str(task)}
    record = SimpleNamespace(proposals=[info])
    staff = SimpleNamespace(id=uuid4(), role=UserRole.STAFF)
    db = SimpleNamespace(get=AsyncMock(return_value=record), scalar=AsyncMock(return_value=task), commit=AsyncMock())
    monkeypatch.setattr(comments, 'get_meeting', AsyncMock(return_value=meeting))
    assert asyncio.run(comments.save(db, uuid4(), 'p', task, staff)) == {'saved_task_id': str(task)}
    scope = str(db.scalar.call_args.args[0])
    assert 'assigned_to' not in scope
    assert record.proposals[0]['approved_by'] == str(staff.id)
    db.commit.assert_awaited_once()


def test_same_approval_fills_both_points_reports_without_overwriting_manual_answers(monkeypatch):
    task_id = uuid4()
    approved = {'reason': 'TECHNICAL_PROBLEM', 'comment': 'Faqja nuk punon.',
        'continuation': 'PO', 'source_url': '/mira#segment'}
    monkeypatch.setattr(comments, 'approved_for_day', AsyncMock(return_value={task_id: approved}))
    row = {'task_id': str(task_id), 'reason': '-', 'comment': '-'}
    m2 = {'data': {'unfinished_priority': [row], 'pm_continuation': [row]},
          'manual_answers': {f'pm_choice:{task_id}': 'JO'}}
    m3 = {'data': {'untouched': [{**row, 'comment': 'Koment i ruajtur'}]}, 'manual_answers': {}}
    day = date(2026, 12, 1)
    m2 = asyncio.run(comments.with_approved_points(None, m2, day, 'M2'))
    m3 = asyncio.run(comments.with_approved_points(None, m3, day, 'M3'))
    assert m2['data']['unfinished_priority'][0]['comment'] == 'Faqja nuk punon.'
    assert m2['manual_answers'][f'pm_choice:{task_id}'] == 'JO'
    assert f'pm_comment:{task_id}' not in m2['manual_answers']
    assert m3['data']['untouched'][0]['reason'] == 'Problem teknik'
    assert m3['data']['untouched'][0]['comment'] == 'Koment i ruajtur'
