import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from app.api.routers import ga_notes
from app.schemas.ga_note import GaNoteUpdate
from app.services.note_markup import parse_marked_note_content
from app.services.meetings_report import _clean_task_title
from app.services.task_marker import sync_task_marker_comment
from app.services.task_marker_comment_title import (
    add_claude_task_note, annotate_claude_insertions, attributed_title_lines, claude_task_note_lines, claude_step_title,
    insert_below_title_comments, preserve_claude_task_notes, preserve_title_comment_block,
    task_comment_history, update_comment_in_title,
)
from app.services.tomorrow_print_report import _html_table


def test_html_report_distinguishes_claude_points_from_whole_note():
    from app.services.claude_report_label import render_claude_report_badges

    html = render_claude_report_badges("Shtuar nga Claude · 1. Expo<br>[Nga Claude · E lexuar]")
    assert html.count('data-claude-source="true"') == 2
    assert html.startswith('1. Expo <span role="img" title="Shtuar nga Claude"')
    assert "✳</span><br>" in html
    assert "Nga Claude · E lexuar</span>" in html
    assert render_claude_report_badges(html) == html


def test_new_comment_goes_after_headline_without_replacing_details():
    content = "RA/OH: 9 EVENTE ASISTENT\n\nQëllimi dhe hapat\n1. Hulumto"
    assert update_comment_in_title(content, None, "TEST") == "RA/OH: 9 EVENTE ASISTENT\nCOM: TEST\n\nQëllimi dhe hapat\n1. Hulumto"


def test_unchanged_old_comments_are_not_backfilled():
    content = "Old task\nDetails"
    assert update_comment_in_title(content, "Existing comment", "Existing comment") == content
    assert update_comment_in_title(content, None, None) == content


def test_claude_full_edit_attributes_each_new_point_and_keeps_existing_lines():
    previous = "Task\r\nCOM: Earlier\r\n[[added]]Old point[[/added]]\r\nLast point"
    content = "Renamed task\r\nCOM: Earlier\r\n[[added]]First point[[/added]]\r\nSecond point\r\n[[added]]Old point[[/added]]\r\nLast point"
    updated = annotate_claude_insertions(previous, content)
    assert parse_marked_note_content(updated).text.splitlines() == [
        "Renamed task", "COM: Earlier", "Shtuar nga Claude · First point",
        "Shtuar nga Claude · Second point", "Old point", "Last point",
    ]
    assert updated.count("\r\n") == content.count("\r\n")
    assert annotate_claude_insertions(updated, content) == updated


def test_claude_full_edit_keeps_heading_comments_above_points_and_ignores_their_copies():
    previous = "SMM\nCOM: Test 23.12\nCOM: Lidh edhe lajme\n[[done]]Existing point[[/done]]"
    draft = (
        "SMM\nCOM: Test 23.12\n1. LinkedIn\nCOM: Lidh edhe lajme\n2. Dashboard\n"
        "COM: Lidh edhe lajme\n[[done]]Existing point[[/done]]\nCOM: Lidh edhe lajme\n3. Last addition"
    )
    saved = annotate_claude_insertions(previous, draft)
    assert parse_marked_note_content(saved).text.splitlines() == [
        "SMM", "COM: Test 23.12", "COM: Lidh edhe lajme",
        "Shtuar nga Claude · 1. LinkedIn", "Shtuar nga Claude · 2. Dashboard",
        "Shtuar nga Claude · 3. Last addition", "Existing point",
    ]
    assert saved.endswith("[[done]]Existing point[[/done]]")
    assert annotate_claude_insertions(saved, draft) == saved


def test_claude_full_edit_preserves_comments_already_repeated_in_history():
    previous = "Task\nCOM: Same text\nCOM: Another discussion\nCOM: Same text\nDetails"
    draft = previous + "\nCOM: Same text"
    assert annotate_claude_insertions(previous, draft) == previous


def test_claude_step_annotations_distinguish_new_points_from_reordered_text():
    previous = "Task\nPoint A\nPoint B"
    assert annotate_claude_insertions(previous, "Task\nPoint B\nPoint A") == "Task\nPoint B\nPoint A"
    updated = add_claude_task_note(previous, "Next A\n\nNext B")
    assert len(claude_task_note_lines(updated)) == 2
    assert add_claude_task_note(updated, "Next A\nNext B") == updated


def test_claude_point_is_not_duplicated_when_struck_or_reopened():
    original = "[[added]]Shtuar nga Claude · 2. Kontrollo porositë[[/added]]"
    struck = "[[done]][[added]]Shtuar nga Claude · 2. Kontrollo porositë[[/added]][[/done]] 10:00 30.12"
    assert claude_task_note_lines(struck) == [struck]
    assert attributed_title_lines(struck) == [struck]
    assert preserve_claude_task_notes(original, struck) == struck
    assert preserve_claude_task_notes(struck, original) == original


def test_claude_mixed_edit_and_numbered_insertions():
    old = "SMM AGENT\n1. FAZA\n2. Kontrollo faqen"
    new = "SMM AGENT\n1. FAZA 5\n2. LIDH DASHBOARD\n3. SHTO EVENTET\n4. Kontrollo faqen"
    result = annotate_claude_insertions(old, new)
    assert parse_marked_note_content(result).text.splitlines() == [
        "SMM AGENT", "1. FAZA 5", "Shtuar nga Claude · 2. LIDH DASHBOARD",
        "Shtuar nga Claude · 3. SHTO EVENTET", "4. Kontrollo faqen",
    ]
    assert annotate_claude_insertions(result, new) == result


def test_claude_step_label_is_idempotent():
    title = claude_step_title(" Presim ofertën ")
    assert title == "Shtuar nga Claude · Presim ofertën"
    assert claude_step_title(title) == title


def test_history_recovery_requires_proven_source_and_unchanged_title():
    from scripts.backfill_claude_attribution import recovered_title

    before = {"title": "Task"}
    title = "Task\nNew point"
    after = {"source": "claude", "title": title}
    assert len(claude_task_note_lines(recovered_title(title, before, after))) == 1
    assert recovered_title(title, before, {"title": title}) == title
    assert recovered_title(title, None, after) == title
    assert recovered_title(title + " edited", before, after) == title + " edited"


def test_px_note_edit_attributes_claude_points_without_changing_note_origin():
    async def edit(via_claude):
        note = SimpleNamespace(id=uuid4(), content="Task\nExisting point", from_claude=False, knowledge_type=None)
        linked_task = SimpleNamespace(id=uuid4(), title=note.content, description=note.content)
        db = AsyncMock()
        db.add = Mock()
        db.execute.side_effect = [
            SimpleNamespace(scalar_one_or_none=lambda: note),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [linked_task])),
        ]
        with (
            patch.object(ga_notes, "_ensure_note_access", new_callable=AsyncMock),
            patch.object(ga_notes, "_note_out", side_effect=lambda note: note),
            patch.object(ga_notes, "_with_short_assignments", new=AsyncMock(return_value=[note])),
            patch.object(ga_notes, "refresh_note_summary", new_callable=AsyncMock) as refresh_summary,
            patch.object(ga_notes, "record_title_strike_events"),
            patch.object(ga_notes, "record_description_strike_events"),
        ):
            await ga_notes.update_ga_note(
                note.id, GaNoteUpdate(content=f"{note.content}\nNext A\nNext B"),
                db, SimpleNamespace(id=uuid4()), via_claude=via_claude,
            )
        assert note.from_claude is False
        refresh_summary.assert_awaited_once_with(db, note.id)
        assert db.add.call_count == int(via_claude)
        if via_claude:
            assert db.add.call_args.args[0].after["source"] == "claude"
        assert linked_task.title == note.content
        assert len(claude_task_note_lines(note.content)) == (2 if via_claude else 0)

    asyncio.run(edit(True))
    asyncio.run(edit(False))


def test_bz_title_addition_preserves_the_heading_and_existing_content():
    assert insert_below_title_comments("Task", "New point") == "Task\nNew point"
    content = "\r\nTask\r\n[[added]]COM: Symbol[[/added]]\r\nCOM: Earlier\r\n\r\nDetails\r\n"
    assert insert_below_title_comments(content, "New point\nNext point") == (
        "\r\nTask\r\n[[added]]COM: Symbol[[/added]]\r\nCOM: Earlier\r\nNew point\r\nNext point\r\n\r\nDetails\r\n"
    )


def test_email_note_title_keeps_the_mira_addition_and_can_keep_per_task_com():
    from app.api.routers.ga_notes import _title_for_note_task

    addition = "[[added]]Mira BZ · Shto afatin.[[/added]]"
    meeting_point = "[[added]]Nga Takimet · External review · 16.12.2025 · First point[[/added]]"
    content = f"EM INFO PX: 08:00 POROSIA\n{addition}\n{meeting_point}\nPërshkrimi i emailit"
    title = _title_for_note_task(SimpleNamespace(), content)
    assert title == f"EM INFO PX: 08:00 POROSIA\n{addition}\n{meeting_point}"
    assert preserve_title_comment_block("Titulli\nCOM: Koment personal", title) == (
        f"EM INFO PX: 08:00 POROSIA\nCOM: Koment personal\n{addition}\n{meeting_point}"
    )


def test_comment_updates_and_removal_preserve_other_com_notes():
    content = "Task\nCOM: Old\n\nCOM: Separate manual note\nDetails"
    updated = update_comment_in_title(content, "Old", "New")
    assert updated == "Task\nCOM: New\n\nCOM: Separate manual note\nDetails"
    assert update_comment_in_title(updated, "New", None) == "Task\n\nCOM: Separate manual note\nDetails"
    assert update_comment_in_title(updated, None, "New") == updated


def test_long_comments_remain_one_line_and_windows_line_breaks_are_preserved():
    assert update_comment_in_title("Task\r\nDetails", None, "First\nSecond") == "Task\r\nCOM: First Second\r\nDetails"


def test_replacing_a_marked_comment_does_not_break_adjacent_formatting():
    content = "Task\n[[added]]COM: Old\nDetails[[/added]]"
    updated = update_comment_in_title(content, "Old", "New")
    parsed = parse_marked_note_content(updated)
    assert "COM: Old" not in parsed.text
    assert "Task\nCOM: New" in parsed.text
    assert any(parsed.text[start:end] == "Details" for start, end in parsed.added_ranges)
    standalone = "[[added]]Task[[/added]]\n[[added]]COM: Old[[/added]]\n[[done]]Finished[[/done]]"
    updated = update_comment_in_title(standalone, "Old", "New")
    assert updated == "[[added]]Task[[/added]]\nCOM: New\n[[done]]Finished[[/done]]"


def test_discussed_comments_stay_in_order_even_if_a_later_comment_repeats_the_text():
    title = "Task\nCOM: First\nDetails"
    title = update_comment_in_title(title, None, "Second", keep_history=True)
    title = update_comment_in_title(title, None, "First", keep_history=True)
    assert title == "Task\nCOM: First\nCOM: Second\nCOM: First\nDetails"
    assert task_comment_history(title, "First") == ["Second", "First"]
    assert task_comment_history(title, None) == ["First", "Second", "First"]
    assert update_comment_in_title(title, "First", None, keep_history=True) == "Task\nCOM: Second\nCOM: First\nDetails"
    assert preserve_title_comment_block(title, "Edited heading\nUpdated details") == (
        "Edited heading\nCOM: First\nCOM: Second\nCOM: First\nUpdated details"
    )


def test_report_titles_and_active_comments_do_not_include_discussed_history():
    title = "Task headline\nCOM: Discussed earlier"
    assert _clean_task_title(title) == "Task headline"
    html = _html_table([("1H 10:00", [{"task_id": "task", "title": title}], False)])
    assert "Task headline" in html
    assert "Discussed earlier" not in html


def test_follow_up_restores_a_legacy_hidden_comment_and_starts_a_new_receipt(monkeypatch):
    task = SimpleNamespace(title="Task headline", one_h_marker_comment="Old comment", one_h_marker="QUESTION",
                           marker_discussed_at=True, marker_discussed_by="reader", marker_discussed_title=True)
    record = AsyncMock()
    monkeypatch.setattr("app.services.marker_comments.record_marker_change", record)
    asyncio.run(sync_task_marker_comment(None, task, "Follow-up"))
    assert task.title == "Task headline\nCOM: Follow-up\nCOM: Old comment"
    assert task.marker_discussed_at is None
    assert record.await_args.kwargs["starts_new_comment"]

    asyncio.run(sync_task_marker_comment(None, task, "Edited follow-up"))
    assert task.title == "Task headline\nCOM: Edited follow-up\nCOM: Old comment"
    assert not record.await_args.kwargs["starts_new_comment"]
