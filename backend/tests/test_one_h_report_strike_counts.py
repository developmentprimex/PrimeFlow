import asyncio
import io
import uuid
import zipfile
from xml.etree import ElementTree
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.services.primeflow_report import (
    BLOCKED_SECTION_TITLE_PREFIX, ReportDocument, ReportSection, SLOTS, build_report_document, render_docx,
    render_html, render_plain_text, render_png,
)
from app.services.primeflow_report_delivery import generate_fresh, strike_interval_start, strike_interval_end
from app.services.task_strike_events import point_key


DAY = date(2026, 10, 23)


def test_slot_status_activity_uses_status_history_and_ignores_other_edits():
    from app.services.primeflow_report_delivery import _slot_status_changes

    started, reopened, ordinary_edit, legacy_done = [uuid.uuid4() for _ in range(4)]
    start, end = strike_interval_start(DAY, "11:50"), strike_interval_end(DAY, "11:50")
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [
        (started, "task.status_changed", {"value": "TODO"}, {"value": "IN_PROGRESS"}),
        (reopened, "task.reopened", {"value": "DONE"}, {"value": "TODO"}),
        (ordinary_edit, "updated", {"status": "TODO"}, {"status": "TODO"}),
        (legacy_done, "updated", {"status": "IN_PROGRESS"}, {"status": "DONE"}),
    ])))
    result = asyncio.run(_slot_status_changes(db, {started, reopened, ordinary_edit, legacy_done}, start, end))
    assert result == {str(started), str(reopened), str(legacy_done)}
    query = db.execute.await_args.args[0].compile()
    assert "audit_logs.created_at >" in str(query) and "audit_logs.created_at <=" in str(query)
    assert start in query.params.values() and end in query.params.values()


def fresh_document(slot="11:00", *, include_earlier_task=False, planned_slot=None):
    start, end = strike_interval_start(DAY, slot), strike_interval_end(DAY, slot)
    task_id, empty_id = uuid.uuid4(), uuid.uuid4()
    title = "Hourly task\n[[done]]1. Earlier title[[/done]]\n[[done]]2. Current title[[/done]]"
    description = "[[done]]1. At end[[/done]]\n2. Reopened\n[[done]]3. Later interval[[/done]]"

    def event(text, field, at, action="STRUCK"):
        return SimpleNamespace(id=uuid.uuid4(), field_name=field, point_text=text,
            point_key=point_key(text, field_name=field), occurred_at=at, action=action)

    events = [
        event("1. Earlier title", "TITLE", start),
        event("2. Current title", "TITLE", start + timedelta(minutes=1)),
        event("1. At end", "DESCRIPTION", end),
        event("2. Reopened", "DESCRIPTION", start + timedelta(minutes=2)),
        event("2. Reopened", "DESCRIPTION", start + timedelta(minutes=3), "UNSTRUCK"),
        event("3. Later interval", "DESCRIPTION", end + timedelta(minutes=1)),
    ]
    source_slot = "14:20" if slot == "14:10" else slot
    shared = {"task_id": str(task_id), "date": DAY.isoformat(),
              "slot": source_slot if planned_slot is None else planned_slot,
              "title": "Stale Common View title", "description": "Stale description", "status": "TODO"}
    data = {"items": {"oneH": [
        {**shared, "id": "display-alice", "person": "Alice Person"},
        {**shared, "id": "display-bob", "person": "Bob Person"},
        {**shared, "task_id": str(empty_id), "id": "display-empty", "person": "Alice Person", "title": "Open task"},
    ]}}
    rows = [(task_id, "Old task title", description, title, None, strike)
            for strike in events if strike.occurred_at <= end]
    rows.append((empty_id, "Open task", "1. Open", None, None, None))
    if include_earlier_task:
        earlier_id = uuid.uuid4()
        morning = strike_interval_end(DAY, "10:00")
        data["items"]["oneH"].extend([
            {**shared, "id": "earlier-strike", "task_id": str(earlier_id), "slot": "10:00",
             "person": "Alice Person", "status": "DONE", "completed_at": morning.isoformat()},
            {**shared, "id": "earlier-without-strike", "task_id": str(uuid.uuid4()), "slot": "10:00",
             "person": "Alice Person", "status": "DONE", "completed_at": morning.isoformat()},
        ])
        rows.append((earlier_id, "Morning task", "[[done]]1. Morning point[[/done]]", None, None,
                     event("1. Morning point", "DESCRIPTION", morning)))

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def execute(self, _query):
            return SimpleNamespace(all=lambda: rows)

    with patch("app.services.primeflow_report_delivery.SessionLocal", return_value=Session()), \
         patch("app.services.primeflow_report_delivery._slot_status_changes", new=AsyncMock(return_value=set())), \
         patch("app.services.primeflow_report_delivery.load_1h_reminder_questions", new=AsyncMock(return_value=[])), \
         patch("app.services.primeflow_report_delivery.load_undiscussed_notes", new=AsyncMock(return_value=[])), \
         patch("app.services.morning_task_follow_up.load_follow_up_comments", new=AsyncMock(return_value={})), \
         patch("app.services.morning_task_follow_up.load_morning_task_rows", new=AsyncMock(return_value=[])):
        document = asyncio.run(generate_fresh(DAY, slot, {"to": ["preview@example.com"]}, data=data))
    expected = 2
    return document, task_id, expected


@pytest.mark.parametrize(("planned_slot", "label"), [("11:50", "Sloti i planifikuar: 11:50"), ("", "Pa slot")])
def test_generator_includes_other_slot_when_a_strike_is_recorded_in_the_window(planned_slot, label):
    document, shared_id, _ = fresh_document("10:00", planned_slot=planned_slot)
    activity = next(section for section in document.sections if section.title == "AKTIVITET NGA SLOTET E TJERA")
    assert document.task_count == 1
    [task] = [task for employee in activity.employees for task in employee.tasks]
    assert task.task_id == str(shared_id)
    assert task.planned_slot == planned_slot
    assert "Open task" not in render_plain_text(document)
    assert f"[{label}]\n{task.display_title()[0]}" in render_plain_text(document)
    assert label not in task.display_title()[1]
    html = render_html(document)
    assert html.count('data-task-planned-slot="true"') == 1
    assert f">{label}</span></div><div" in html
    with zipfile.ZipFile(io.BytesIO(render_docx(document))) as docx:
        xml = docx.read("word/document.xml")
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    slot_run = next(run for run in ElementTree.fromstring(xml).findall(".//w:r", ns)
                    if run.findtext("w:t", namespaces=ns) == label)
    assert slot_run.find("w:rPr/w:b", ns) is not None
    assert slot_run.find("w:rPr/w:color", ns).get(f"{{{ns['w']}}}val") == "1E40AF"

    from PIL import ImageDraw
    original_text = ImageDraw.ImageDraw.text
    slot_draws = []

    def draw_text(draw, xy, content, *args, **kwargs):
        if content == label:
            slot_draws.append(kwargs["fill"])
        return original_text(draw, xy, content, *args, **kwargs)

    with patch.object(ImageDraw.ImageDraw, "text", new=draw_text):
        assert render_png(document).startswith(b"\x89PNG")
    assert slot_draws == ["#172554"]


@pytest.mark.parametrize("slot", SLOTS)
def test_every_report_counts_the_slot_and_deduplicates_shared_tasks(slot):
    document, shared_id, expected = fresh_document(slot)
    cards = [task for section in document.sections for employee in section.employees for task in employee.tasks]
    # The morning baseline can repeat a shared task for both owners; other
    # reports already merge those cards before rendering.
    shared_cards = 2 if slot == "10:00" else 1
    assert sorted(task.strike_count for task in cards) == [0] + [expected] * shared_cards
    assert sum(task.task_id == str(shared_id) for task in cards) == shared_cards
    assert document.strike_total == expected
    assert document.strike_interval == f"{strike_interval_start(DAY, slot):%H:%M}–{strike_interval_end(DAY, slot):%H:%M}"
    assert ReportDocument.model_validate(document.model_dump(mode="json")).strike_total == expected
    shared_card = next(task for task in cards if task.task_id == str(shared_id))
    assert shared_card.slot_strike_count == 2
    assert "[[done:green]]1. Earlier title[[/done]]" in shared_card.marked_title
    assert "[[done:blue]]2. Current title[[/done]]" in shared_card.marked_title


def test_done_total_uses_the_slot_window_and_counts_each_task_once():
    day_start = strike_interval_start(DAY, "10:00")
    slot_start = strike_interval_start(DAY, "14:10")
    end = strike_interval_end(DAY, "14:10")

    def task(task_id, completion, *, status="DONE", display_id=None):
        return {
            "task_id": task_id, "id": display_id or task_id, "date": DAY.isoformat(),
            "slot": "10:00", "title": task_id, "person": "Alice Person",
            "status": status, "completed_at": completion,
        }

    earlier = task("earlier", (day_start + timedelta(minutes=1)).isoformat())
    at_end = task("at-end", end.isoformat())
    data = {"items": {
        "oneH": [
            earlier, {**earlier, "id": "second-copy", "person": "Bob Person"},
            task("at-start", day_start.isoformat()),
            task("after", (end + timedelta(seconds=1)).isoformat()),
            task("no-timestamp", None), task("bad-timestamp", "invalid"),
            task("open", end.isoformat(), status="TODO"),
        ],
        "blocked": [at_end],
        "personal": [{**at_end, "id": "personal-copy"}],
    }}
    document = build_report_document(
        data, DAY, "14:10", completion_window_start=slot_start,
        completion_window_end=end, strike_window_start=slot_start,
    )
    assert document.done_total == 1
    assert document.strike_interval == "11:50–14:20"
    assert all(card.task_id != "earlier" for section in document.sections
               for employee in section.employees for card in employee.tasks)
    assert ReportDocument.model_validate(document.model_dump(mode="json")).done_total == 1


def test_counts_are_visible_in_preview_email_text_word_and_png():
    document, _, _ = fresh_document()
    output = render_html(document)
    assert "Total strikes: 2 · 10:00–11:00" in output
    assert "Total done: 0 · 10:00–11:00" in output
    assert output.count('data-report-strike-total="true"') == 1
    assert output.count('data-task-strike-count="true"') == 2
    assert output.count("Strikes: 2 · 10:00–11:00") == 1
    assert "Strikes: 0 · 10:00–11:00" in output
    word_xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode()
    assert 'color:#16a34a;text-decoration:line-through;text-decoration-thickness:2px;">1. Earlier title</span>' in output
    word_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ns = {"w": word_ns}
    runs = ElementTree.fromstring(word_xml).findall(".//w:r", ns)
    earlier_run = next(run for run in runs if run.findtext("w:t", namespaces=ns) == "1. Earlier title")
    assert earlier_run.find("w:rPr/w:color", ns).get(f"{{{word_ns}}}val") == "16A34A"
    for rendered in (render_plain_text(document), word_xml):
        assert "Total strikes: 2 · 10:00–11:00" in rendered
        assert "Total done: 0 · 10:00–11:00" in rendered
        assert "Strikes: 2 · 10:00–11:00" in rendered
        assert "Strikes: 0 · 10:00–11:00" in rendered
    from PIL import ImageDraw
    original_text = ImageDraw.ImageDraw.text
    labels = []
    colours = {}

    def draw_text(draw, xy, text, *args, **kwargs):
        labels.append(text)
        colours[text] = kwargs.get("fill")
        return original_text(draw, xy, text, *args, **kwargs)

    with patch.object(ImageDraw.ImageDraw, "text", new=draw_text):
        assert render_png(document).startswith(b"\x89PNG")
    assert "Total strikes: 2 · 10:00–11:00" in labels
    assert "Total done: 0 · 10:00–11:00" in labels
    assert labels.count("Strikes: 2 · 10:00–11:00") == 1
    assert colours["1. Earlier title"] == "#16a34a"
    assert colours["1. At end"] == "#2563eb"
    assert colours["2. Reopened"] == "#64748b"


def test_bll_table_also_displays_its_strike_count():
    document, _, _ = fresh_document("14:10")
    document.sections.append(ReportSection(
        title=BLOCKED_SECTION_TITLE_PREFIX, employees=document.sections[0].employees,
    ))
    output = render_html(document).split('data-bll-task-table="true"', 1)[1]
    assert 'data-task-strike-count="true"' in output
    assert "Strikes: 2 · 11:50–14:20" in output
    assert 'data-slot-strike-count="2"' in output
    assert 'color:#16a34a;text-decoration:line-through;text-decoration-thickness:2px;">1. Earlier title</span>' in output


def test_a_counted_strike_keeps_its_colour_after_display_text_is_cleaned():
    raw_title = "Example task\n1. Two  spaces 09:15 23.10\n2. Still open"
    marked_title = "Example task\n[[done:blue]]1. Two  spaces 09:15 23.10[[/done]]\n2. Still open"
    row = {"task_id": "example", "date": DAY.isoformat(), "slot": "10:00",
           "title": raw_title, "status": "TODO", "person": "Example"}
    document = build_report_document(
        {"items": {"oneH": [row]}}, DAY, "10:00",
        title_overrides={"example": (raw_title, marked_title)},
        completion_window_end=strike_interval_end(DAY, "10:00"),
        strike_window_start=strike_interval_start(DAY, "10:00"),
    )

    output = render_html(document)
    assert 'data-slot-strike-count="1"' in output
    assert "Strikes: 1" in output
    assert 'color:#2563eb;text-decoration:line-through;text-decoration-thickness:2px;">1. Two spaces</span>' in output
    assert "09:15 23.10" not in output

    with zipfile.ZipFile(io.BytesIO(render_docx(document))) as archive:
        word = ElementTree.fromstring(archive.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    struck_runs = [run for run in word.findall(".//w:r", ns)
                   if run.find("w:rPr/w:strike[@w:val='0']", ns) is None
                   and run.find("w:rPr/w:strike", ns) is not None]
    assert any(run.findtext("w:t", namespaces=ns) == "1. Two spaces"
               and run.find("w:rPr/w:color[@w:val='2563EB']", ns) is not None for run in struck_runs)


@pytest.mark.parametrize("slot", ("11:00", "16:00"))
def test_earlier_activity_is_excluded_from_slot_totals(slot):
    document, _, expected = fresh_document(slot, include_earlier_task=True)
    assert 'data-report-daily-strikes="true"' not in render_html(document)
    assert document.task_count == 2
    assert document.strike_total == expected
    assert document.done_total == 0


def test_report_keeps_only_current_slot_and_tasks_with_current_activity():
    def task(task_id, slot, status="TODO", **values):
        return {"task_id": task_id, "id": task_id, "date": DAY.isoformat(), "slot": slot,
                "title": task_id, "person": "Alice Person", "status": status, **values}

    start = strike_interval_start(DAY, "10:00")
    end = strike_interval_end(DAY, "10:00")
    data = {"items": {"oneH": [
        task("current", "10:00"), task("inactive-future-slot", "11:50"),
        task("struck", "11:50"), task("started", "16:00", "IN_PROGRESS"),
        task("closed", "14:20", "DONE", completed_at=end.isoformat()),
        task("unchanged", "11:00", "IN_PROGRESS"), task("unscheduled", None),
    ]}}
    document = build_report_document(
        data, DAY, "10:00", completion_window_start=start, completion_window_end=end,
        slot_activity_task_ids={"struck", "started"},
    )
    assert [[card.task_id for employee in section.employees for card in employee.tasks]
            for section in document.sections if section.employees] == [
                ["current"], ["started", "struck", "closed"],
            ]


def test_old_saved_reports_keep_unknown_counts_hidden():
    document, _, _ = fresh_document()
    saved = document.model_dump(mode="json")
    saved.pop("strike_interval")
    saved.pop("cumulative_strike_total")
    saved.pop("slot_strike_total")
    saved.pop("done_total")
    for section in saved["sections"]:
        for employee in section["employees"]:
            for task in employee["tasks"]:
                task.pop("task_id")
                task.pop("strike_count")
    restored = ReportDocument.model_validate(saved)
    assert restored.strike_total is None
    assert "data-report-strike-total" not in render_html(restored)
    assert "data-task-strike-count" not in render_html(restored)


def test_empty_new_report_displays_zero_total():
    document = build_report_document({"items": {}}, DAY, "11:00",
        completion_window_start=strike_interval_start(DAY, "11:00"),
        completion_window_end=strike_interval_end(DAY, "11:00"))
    assert document.strike_total == 0
    assert "Total strikes: 0 · 10:00–11:00" in render_html(document)


def test_preview_provides_filterable_cards_without_embedded_controls():
    from app.api.routers import primeflow_1h_reports as router
    document, _, _ = fresh_document()
    email_html = render_html(document)
    with patch.object(router, "_recipient_map", new=AsyncMock(return_value=document.recipients)), \
         patch.object(router, "load_common_view", new=AsyncMock(return_value={})), \
         patch.object(router, "generate_fresh", new=AsyncMock(return_value=document)), \
         patch.object(router, "with_staff_discord_messages", new=AsyncMock(return_value=document)), \
         patch.object(router, "render_ga_recipient_email_html", new=AsyncMock(return_value=email_html)):
        result = asyncio.run(router.preview(router.PreviewRequest(report_date=DAY, report_slot="11:00"), None, None))
        export = asyncio.run(router.preview(router.PreviewRequest(report_date=DAY, report_slot="11:00", format="html"), None, None))
    assert 'id="one-h-strikes-filter"' not in result["html"]
    assert 'id="one-h-strikes-filter"' not in export.body.decode()
    assert 'id="one-h-strikes-filter"' not in render_html(document)
    assert result["task_count"] == document.task_count
    assert result["slot_strike_interval"] == "10:00–11:00"
    assert result["document"]["slot_strike_total"] == 2
    assert result["document"]["done_total"] == 0
    assert 'data-strike-count="2"' in result["html"]
    assert 'data-strike-count="0"' in result["html"]
    assert 'font:700 14px/1.5 Arial,sans-serif' in result["html"]
