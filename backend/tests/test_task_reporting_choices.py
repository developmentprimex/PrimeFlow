import asyncio
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import task_reporting_choices as choices

DAY = date(2026, 11, 25)


@pytest.mark.parametrize("markers, expected_positions", [
    (("F", None, None), [0]),
    (("F", "FLAG", None), [0, 1]),
    ((None, None, None), [1]),
])
def test_save_group_marker_comment_preserves_individual_symbols(monkeypatch, markers, expected_positions):
    tasks = [
        SimpleNamespace(id=uuid4(), is_active=True, one_h_marker=marker, one_h_marker_comment=None)
        for marker in markers
    ]
    user = SimpleNamespace(id=uuid4(), email="author@example.org")
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=({task.id: set() for task in tasks}, {})))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={}))
    save = AsyncMock()
    monkeypatch.setattr("app.services.task_marker.sync_task_marker_comment", save)

    saved = asyncio.run(choices.save_group_marker_comment(None, tasks[1], tasks, user, "shared comment", DAY))

    assert saved == [tasks[index] for index in expected_positions]
    assert [call.args[1] for call in save.await_args_list] == saved
    assert all(call.args[2] == "shared comment" for call in save.await_args_list)
    assert tuple(task.one_h_marker for task in tasks) == markers


def test_save_group_marker_comment_keeps_legacy_personal_marker_details(monkeypatch):
    first, second = uuid4(), uuid4()
    task = SimpleNamespace(id=uuid4(), is_active=True, one_h_marker=None, one_h_marker_comment=None)
    user = SimpleNamespace(id=uuid4(), email="author@example.org")
    old_state = {"value": "F", "marker_by_ga": True, "personal": True, "owner_id": str(first)}
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=({task.id: {first, second}}, {})))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={
        (task.id, str(first), "marker"): old_state,
        (task.id, str(second), "marker"): {"value": None},
    }))
    save = AsyncMock()
    monkeypatch.setattr("app.services.task_marker.sync_task_marker_comment", save)
    audit = Mock()
    monkeypatch.setattr(choices, "add_audit_log", audit)

    asyncio.run(choices.save_group_marker_comment(None, task, [task], user, "shared comment", DAY))

    audit.assert_called_once()
    state = audit.call_args.kwargs["after"]
    assert state["value"] == "F" and state["marker_by_ga"] is True
    assert state["marker_comment"] == "shared comment"
    save.assert_awaited_once_with(None, task, "shared comment", actor_email=user.email)


def test_slot_differences_compare_current_choices_and_drop_resolved_history(monkeypatch):
    first, second = uuid4(), uuid4()
    group_id = uuid4()
    tasks = [
        SimpleNamespace(id=uuid4(), assigned_to=owner, fast_task_group_id=group_id,
                        title="Detyrë e përbashkët", one_h_report_slot=None, one_h_marker=None, is_active=True)
        for owner in (first, second)
    ]
    names = {first: "First Person", second: "Second Person"}
    owners = {task.id: {task.assigned_to} for task in tasks}
    now = datetime(2026, 11, 25, 14, tzinfo=timezone.utc)
    history = SimpleNamespace(
        id=uuid4(), entity_id=tasks[0].id, action="slot", before={"value": "09:00"}, created_at=now,
        after={"date": DAY.isoformat(), "owner_id": str(first), "person": names[first],
               "field": "slot", "value": "10:00", "label": "10:00", "reason": "Arsye e vjetër",
               "peers": [{"person": names[second], "label": "11:00"}]},
    )
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(owners, names)))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={}))
    slots = {tasks[0].id: "14:20", tasks[1].id: "11:00"}
    monkeypatch.setattr(choices, "slot_values", AsyncMock(return_value=slots))

    async def run_report():
        db = SimpleNamespace(scalars=AsyncMock(side_effect=[
            SimpleNamespace(all=lambda: [history]), SimpleNamespace(all=lambda: tasks),
        ]))
        return await choices.reporting_differences(db, DAY, now, marker_day=DAY, slot_day=DAY)

    rows = asyncio.run(run_report())
    assert {(row["person"], row["label"]) for row in rows} == {
        (names[first], "14:20"), (names[second], "11:00"),
    }
    assert all(row["previous"] is None and not row["reason"] for row in rows)
    assert rows[0]["peers"] == [{"person": names[second], "label": "11:00"}]

    slots[tasks[0].id] = "10:00"
    assert asyncio.run(run_report())[0]["reason"] == history.after["reason"]

    slots[tasks[0].id] = "14:20"
    slots[tasks[1].id] = "14:20"
    assert asyncio.run(run_report()) == []


def test_shared_task_assignees_reads_active_siblings_by_identity(monkeypatch):
    first, second, unrelated = uuid4(), uuid4(), uuid4()
    group_id = uuid4()
    task = SimpleNamespace(id=uuid4(), assigned_to=first, fast_task_group_id=group_id)
    sibling = SimpleNamespace(id=uuid4(), assigned_to=second, fast_task_group_id=group_id)
    other = SimpleNamespace(id=uuid4(), assigned_to=unrelated, fast_task_group_id=uuid4())
    db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [task, sibling, other])))
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(
        {task.id: {first}, sibling.id: {second}, other.id: {unrelated}},
        {first: "Haxhere Spahiu", second: "Gane Arifaj", unrelated: "Other"},
    )))

    result = asyncio.run(choices.shared_task_assignee_ids(db, [task]))

    assert set(result[task.id]) == {first, second}
    assert "tasks.is_active IS true" in str(db.scalars.await_args.args[0])


@pytest.mark.parametrize("report_day", [DAY, date(2026, 11, 24)])
def test_task_type_differences_compare_only_linked_copies(monkeypatch, report_day):
    first, second, third = uuid4(), uuid4(), uuid4()
    names = {first: "First Person", second: "Second Person", third: "Third Person"}
    group_id, project_id = uuid4(), uuid4()
    tasks = [
        SimpleNamespace(id=uuid4(), assigned_to=owner, is_active=True, fast_task_group_id=group,
                        project_id=project_id, title="Detyrë e përbashkët", one_h_report_slot=None,
                        one_h_marker=None, is_bllok=bllok, is_1h_report=not bllok)
        for owner, group, bllok in (
            (first, group_id, True), (second, group_id, False), (third, uuid4(), False),
        )
    ]
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(
        {task.id: {task.assigned_to} for task in tasks}, names,
    )))
    monkeypatch.setattr(choices, "slot_values", AsyncMock(return_value={}))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={}))
    now = datetime(2026, 11, 25, 14, tzinfo=timezone.utc)
    history = SimpleNamespace(
        id=uuid4(), entity_id=tasks[1].id, action="task_type", created_at=now,
        after={"date": report_day.isoformat(), "owner_id": str(second), "value": "1H", "reason": "Për raportim"},
    )

    def run():
        db = SimpleNamespace(scalars=AsyncMock(side_effect=[
            SimpleNamespace(all=lambda: [history]), SimpleNamespace(all=lambda: tasks),
        ]))
        return [row for row in asyncio.run(
            choices.reporting_differences(db, report_day, now, marker_day=DAY, slot_day=report_day),
        ) if row["field"] == "task_type"]

    rows = run()
    assert {(row["person"], row["label"], row["date"]) for row in rows} == {
        (names[first], "BLL", report_day.isoformat()), (names[second], "1H", report_day.isoformat()),
    }
    assert next(row["reason"] for row in rows if row["person"] == names[second]) == "Për raportim"

    tasks[0].is_bllok = False
    tasks[0].is_1h_report = True
    assert run() == []


@pytest.mark.parametrize("email", ["staff@example.org", "ga@primexeu.com"])
def test_slot_difference_requires_reason_and_keeps_the_first_assignees_slot(monkeypatch, email):
    first, second = uuid4(), uuid4()
    task = SimpleNamespace(id=uuid4(), title="Detyra e përbashkët", assigned_to=first, is_active=True,
                           one_h_report_slot=None, one_h_marker=None)
    actor = SimpleNamespace(id=second, full_name="Punonjësi i dytë", email=email)
    owners = {task.id: {first, second}}
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(owners, {first: "Endi Hyseni", second: "Punonjësi i dytë"})))
    monkeypatch.setattr(choices, "slot_values", AsyncMock(return_value={}))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={
        (task.id, str(first), "slot"): {"value": "10:00"},
    }))
    saved = []
    db = SimpleNamespace(add=saved.append)

    async def change(confirmation=None):
        return await choices.record_choice(
            db, task, [task], actor, field="slot", value="11:00", day=DAY, confirmation=confirmation,
        )

    with pytest.raises(HTTPException) as conflict:
        asyncio.run(change())
    detail = conflict.value.detail
    assert conflict.value.status_code == 409
    assert detail["peers"][0]["person"] == "Endi Hyseni"
    assert detail["peers"][0]["value"] == "10:00"
    assert not saved

    with pytest.raises(HTTPException):
        asyncio.run(change({"key": detail["key"], "reason": "   "}))
    assert not saved
    assert asyncio.run(change({"key": detail["key"], "reason": "Takim deri në 10:30"})) is True
    assert task.one_h_report_slot is None
    assert saved[0].after["owner_id"] == str(second)
    assert saved[0].after["reason"] == "Takim deri në 10:30"


def test_marker_removal_from_one_copy_warns_and_display_applies_explicit_null(monkeypatch):
    first, second = uuid4(), uuid4()
    one = SimpleNamespace(id=uuid4(), assigned_to=first, is_active=True, one_h_marker="M2")
    two = SimpleNamespace(id=uuid4(), assigned_to=second, is_active=True, one_h_marker="M3", title="Dorëzimi")
    actor = SimpleNamespace(id=second)
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(
        {one.id: {first}, two.id: {second}}, {first: "Endi Hyseni", second: "Personi tjetër"},
    )))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={}))
    with pytest.raises(HTTPException) as conflict:
        asyncio.run(choices.record_choice(None, two, [one, two], actor, field="marker", value=None, day=DAY))
    assert conflict.value.detail["label"] == "Pa simbol"
    assert conflict.value.detail["peers"][0]["label"] == "M2"

    dto = SimpleNamespace(id=two.id, one_h_marker="M3", one_h_report_slot="10:00")
    choices.apply_personal_choices(dto, {
        (two.id, str(second), "marker"): {"value": None},
        (two.id, str(second), "slot"): {"value": None},
    }, second)
    assert dto.one_h_marker is None
    assert dto.one_h_report_slot is None


@pytest.mark.parametrize("marker", ["KA", None])
def test_ga_can_change_a_conflicting_marker_without_a_reason(monkeypatch, marker):
    first, second = uuid4(), uuid4()
    sibling = SimpleNamespace(id=uuid4(), assigned_to=first, is_active=True, one_h_marker="M2")
    task = SimpleNamespace(id=uuid4(), assigned_to=second, is_active=True, one_h_marker="M3", title="Dorëzimi")
    actor = SimpleNamespace(id=uuid4(), email="ga@primexeu.com")
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(
        {sibling.id: {first}, task.id: {second}}, {first: "Kolegu", second: "Përgjegjësi"},
    )))
    monkeypatch.setattr(choices, "personal_choices", AsyncMock(return_value={}))
    db = Mock()

    personal = asyncio.run(choices.record_choice(
        db, task, [sibling, task], actor, field="marker", value=marker, day=DAY,
        marker_comment="Komenti ekzistues", marker_by_ga=marker is not None,
    ))

    assert personal is False
    audit = db.add.call_args.args[0]
    assert audit.after["value"] == marker and audit.after["reason"] == ""
    assert audit.after["marker_comment"] == "Komenti ekzistues"
    assert sibling.one_h_marker == "M2"


def test_changing_one_copy_requires_a_reason_for_the_other_task_type(monkeypatch):
    first, second = uuid4(), uuid4()
    task = SimpleNamespace(id=uuid4(), title="Punë e përbashkët", assigned_to=first, is_active=True)
    peer = SimpleNamespace(id=uuid4(), assigned_to=second, is_active=True, is_bllok=True)
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(
        {task.id: {first}, peer.id: {second}}, {first: "First Person", second: "Second Person"},
    )))
    saved = []
    db = SimpleNamespace(add=saved.append)
    actor = SimpleNamespace(id=first, full_name="First Person")

    async def change(confirmation=None):
        return await choices.check_task_type_change(
            db, task, [task, peer], actor, {"is_1h_report": True}, DAY, confirmation,
        )

    with pytest.raises(HTTPException) as error:
        asyncio.run(change())
    assert error.value.detail["peers"][0]["label"] == "BLL"
    assert saved == []
    asyncio.run(change({"key": error.value.detail["key"], "reason": "Raportohet në 11:00."}))
    assert saved[0].after["reason"] == "Raportohet në 11:00."


def test_note_bundle_confirms_each_divergent_choice_without_reasking_for_unchanged_fields(monkeypatch):
    from app.schemas.ga_note import GaNoteTaskBundleUpdate

    first, second = uuid4(), uuid4()
    note = uuid4()
    tasks = [
        SimpleNamespace(id=uuid4(), assigned_to=owner, is_active=True, ga_note_origin_id=note,
                        project_id=None, title="Punë e përbashkët", one_h_report_slot="10:00",
                        one_h_marker="M2", is_1h_report=True)
        for owner in (first, second)
    ]
    monkeypatch.setattr(choices, "choice_members", AsyncMock(return_value=(
        {task.id: {task.assigned_to} for task in tasks}, {first: "First", second: "Second"},
    )))
    monkeypatch.setattr(choices, "slot_values", AsyncMock(return_value={}))
    payload = GaNoteTaskBundleUpdate(assignee_states=[{
        "assignee_id": first, "status": "TODO", "one_h_report_slot": "11:50",
        "one_h_marker": "M3", "is_1h_report": True,
    }])
    actor = SimpleNamespace(id=first, full_name="First")

    for field, expected in (("slot", "10:00"), ("marker", "M2")):
        with pytest.raises(HTTPException) as error:
            asyncio.run(choices.check_note_reporting_choices(SimpleNamespace(add=lambda _: None), tasks, payload, actor))
        detail = error.value.detail
        assert detail["confirmation_field"] == f"{field}:{first}"
        assert detail["peers"][0]["label"] == expected
        payload.reporting_choice_confirmations[detail["confirmation_field"]] = {
            "key": detail["key"], "reason": "Rregullimi i raportimit",
        }
    saved = []
    asyncio.run(choices.check_note_reporting_choices(SimpleNamespace(add=saved.append), tasks, payload, actor))
    assert [row.action for row in saved] == ["slot", "marker"]
