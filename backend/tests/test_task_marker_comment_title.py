import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services.note_markup import parse_marked_note_content
from app.services.meetings_report import _clean_task_title
from app.services.task_marker import sync_task_marker_comment
from app.services.task_marker_comment_title import (
    insert_below_title_comments, preserve_title_comment_block, task_comment_history, update_comment_in_title,
)
from app.services.tomorrow_print_report import _html_table


def test_new_comment_goes_after_headline_without_replacing_details():
    content = "RA/OH: 9 EVENTE ASISTENT\n\nQëllimi dhe hapat\n1. Hulumto"
    assert update_comment_in_title(content, None, "TEST") == "RA/OH: 9 EVENTE ASISTENT\nCOM: TEST\n\nQëllimi dhe hapat\n1. Hulumto"


def test_unchanged_old_comments_are_not_backfilled():
    content = "Old task\nDetails"
    assert update_comment_in_title(content, "Existing comment", "Existing comment") == content
    assert update_comment_in_title(content, None, None) == content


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
