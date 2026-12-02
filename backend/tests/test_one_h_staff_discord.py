import asyncio
import io
import zipfile
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import HTTPException

from PIL import ImageDraw

from app.services import primeflow_report_delivery as delivery
from app.services.primeflow_report import (
    ReportDocument, ReportUndiscussedNote, build_report_document, notes_only_document, render_docx, render_html, render_plain_text,
    render_png,
)


DAY = date(2026, 11, 30)
TITLE = "DET NGA STAFI PËR GA — DISCORD"


def test_discord_window_is_channel_scoped_and_does_not_duplicate_slot_boundary():
    start = delivery.strike_interval_start(DAY, "11:00")
    end = delivery.strike_interval_end(DAY, "11:00")
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [
        (start.replace(minute=20), "Laurent Hoxha", "Pyetje <test>", [], None, None, None, "42", "50", "51", None, None, None),
        (end, "GA", "Përgjigje", [], "12", "Laurent Hoxha", None, "42", "50", "52", "Pyetja", [], start),
    ])))
    with patch.object(delivery.settings, "DISCORD_GUILD_ID", "42"):
        rows = asyncio.run(delivery._staff_discord_messages(db, DAY, "11:00"))
        statement = db.execute.await_args.args[0].compile()
        assert "ga_discord_channel_messages.created_at >" in str(statement)
        assert "ga_discord_channel_messages.created_at <=" in str(statement)
        assert "ga_discord_channel_messages.parent_channel_id =" in str(statement)
        assert "discord_links" in str(statement)
        assert start in statement.params.values() and end in statement.params.values()
        asyncio.run(delivery._staff_discord_messages(db, DAY, "10:00"))
        assert "ga_discord_channel_messages.created_at >=" in str(db.execute.await_args.args[0].compile())
    assert rows == [
        ("10:20", "LH", "Koment", "Pyetje <test>", ""),
        ("10:00", "LH", "Përgjigje", "Pyetja", "GA · 11:00\nPërgjigje"),
    ]


def test_discord_table_follows_notes_and_keeps_notes_filter_focused():
    note = "Shënim për diskutim"
    document = build_report_document(
        {"items": {}}, DAY, "11:00", undiscussed_notes=[ReportUndiscussedNote(content=note)],
    ).model_copy(update={
        "staff_discord_interval": "10:00–11:00",
        "staff_discord_messages": [("10:20", "Stafi", "Koment", "Pyetje <test>")],
    })
    html = render_html(document)
    assert html.index("COLOR LEGEND") < html.index(note) < html.index(TITLE)
    assert '<colgroup><col width="72"><col width="88"><col width="152"><col></colgroup>' in html
    assert "Pyetje &lt;test&gt;" in html
    plain_text = render_plain_text(document)
    assert plain_text.index(note) < plain_text.index(TITLE)
    assert "Pyetje <test>" in plain_text
    assert TITLE not in render_html(notes_only_document(document))
    assert TITLE in render_html(delivery._regular_recipient_document(document))
    legacy_payload = document.model_dump(exclude={"staff_discord_split_replies"})
    snapshot = ReportDocument.model_validate(legacy_payload)
    assert snapshot.staff_discord_messages == document.staff_discord_messages
    assert "REPLY NGA:" not in render_html(snapshot)
    xml = zipfile.ZipFile(io.BytesIO(render_docx(document))).read("word/document.xml").decode()
    assert xml.index("COLOR LEGEND") < xml.index(note) < xml.index(TITLE)
    with patch.object(ImageDraw.ImageDraw, "text", autospec=True, side_effect=ImageDraw.ImageDraw.text) as draw:
        render_png(document)
    drawn = [call.args[2] for call in draw.call_args_list]
    assert drawn.index("COLOR LEGEND") < drawn.index(note) < drawn.index(f"{TITLE} · 10:00–11:00")
    assert "Pyetje <test>" in drawn


def test_report_only_instance_loads_discord_archive_by_channel_without_guild_setting():
    document = build_report_document({"items": {}}, DAY, "10:00")
    opened = delivery.strike_interval_start(DAY, "10:00")
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [
        (opened, "Stafi", "Mesazh nga arkivi", [{"name": "Foto.png"}], None, None, None, "42", "50", "51", None, None, None),
    ])))
    with patch.object(delivery.settings, "DISCORD_GUILD_ID", None):
        report = asyncio.run(delivery.with_staff_discord_messages(db, document))
    html = render_html(report)
    assert "Mesazh nga arkivi" in html
    assert 'href="https://discord.com/channels/42/50/51"' in html
    assert 'data-report-discord-files="1" data-report-date="2026-11-30" data-report-slot="10:00"' in html
    statement = db.execute.await_args.args[0].compile()
    assert delivery.settings.DISCORD_GA_REPLIES_CHANNEL_ID in statement.params.values()
    assert "ga_discord_channel_messages_1.guild_id = ga_discord_channel_messages.guild_id" in str(statement)


def test_discord_report_renders_user_mentions_as_initials_without_raw_ids():
    opened = delivery.strike_interval_start(DAY, "10:00")
    db = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: [
            (opened, "Stafi", "Për <@123> dhe <@!456>, me <@789>.", [], None, None, None, "42", "50", "51", None, None, None),
        ]),
        SimpleNamespace(all=lambda: [("42", "123", "Laurent Hoxha")]),
    ]))
    with patch.object(delivery.settings, "GA_DISCORD_USER_ID", "456"):
        rows = asyncio.run(delivery._staff_discord_messages(db, DAY, "10:00"))
    assert rows[0][3] == "Për @LH dhe @GA, me @përdorues Discord."
    lookup = db.execute.await_args.args[0].compile()
    assert [("42", "123"), ("42", "456"), ("42", "789")] in lookup.params.values()


def test_discord_report_splits_original_and_reply_with_both_times():
    document = build_report_document({"items": {}}, DAY, "10:00")
    opened = delivery.strike_interval_start(DAY, "10:00")
    db = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: [
            (opened.replace(minute=21), "PGM", "Shikoje edhe njëherë", [{"name": "Përgjigje.png"}],
             "12", "OH", None, "42", "50", "51", "Për <@456>: kolona G <test>", [{"name": "Lista.xlsx"}],
             opened - timedelta(hours=14, minutes=15)),
            (opened, "GA", "U krye", [], "13", None, None, "42", "50", "52", None, None, None),
        ]),
        SimpleNamespace(all=lambda: []),
    ]))
    with patch.object(delivery.settings, "GA_DISCORD_USER_ID", "456"):
        report = asyncio.run(delivery.with_staff_discord_messages(db, document))
    assert report.staff_discord_messages == [
        ("29.11.2026\n17:45", "OH", "Përgjigje", "Për @GA: kolona G <test>\nSkedarë — Lista.xlsx",
         "PGM · 08:21\nShikoje edhe njëherë\nSkedarë — Përgjigje.png"),
        ("", "", "Përgjigje", "Mesazhi origjinal nuk gjendet në arkiv.", "GA · 08:00\nU krye"),
    ]
    for document in (report, delivery._regular_recipient_document(report)):
        html = render_html(document)
        assert 'align="left">REPLY NGA:</th>' in html
        assert "29.11.2026<br>17:45" in html
        assert "Për @GA: kolona G &lt;test&gt;<br>Skedarë — Lista.xlsx</td>" in html
        assert 'PGM · 08:21<br>Shikoje edhe njëherë<br>Skedarë — Përgjigje.png<br><a href=' in html
    preview_html = render_html(report, preview_layout=True)
    assert 'width:100%;max-width:100%;table-layout:fixed;' in preview_html
    assert 'width:100%;max-width:1000px;table-layout:fixed;' in preview_html
    assert 'max-width:1000px;' not in render_html(report)
    snapshot = ReportDocument.model_validate_json(report.model_dump_json())
    assert "29.11.2026 / 17:45 | OH | Përgjigje | Për @GA: kolona G <test> / Skedarë — Lista.xlsx | PGM · 08:21 / Shikoje edhe njëherë" in render_plain_text(snapshot)
    xml = zipfile.ZipFile(io.BytesIO(render_docx(snapshot))).read("word/document.xml").decode()
    assert "REPLY NGA:" in xml and "Për @GA: kolona G &lt;test&gt;" in xml and "PGM · 08:21" in xml
    with patch.object(ImageDraw.ImageDraw, "text", autospec=True, side_effect=ImageDraw.ImageDraw.text) as draw:
        render_png(snapshot)
    drawn = [call.args[2] for call in draw.call_args_list]
    assert {"REPLY NGA:", "Për @GA: kolona G <test>", "PGM · 08:21", "17:45"} <= set(drawn)


def test_staff_attachment_refresh_is_scoped_to_the_report_window_and_archived_author():
    source = SimpleNamespace(channel_id="50", author_discord_id="60", attachments=[{"name": "Foto.png"}])
    result = SimpleNamespace(one_or_none=lambda: source)
    db = SimpleNamespace(execute=AsyncMock(return_value=result))
    with patch("app.services.discord_ga_replies.fetch_discord_message_attachments", new_callable=AsyncMock) as fetch:
        fetch.return_value = [{"filename": "Foto.png", "image": True}]
        files = asyncio.run(delivery.staff_discord_attachment_links(db, DAY, "11:00", "51"))
        assert files == fetch.return_value
        fetch.assert_awaited_once_with("50", "51", "60", bot_token=delivery.settings.GA_DISCORD_MENTIONS_BOT_TOKEN)
        query = db.execute.await_args.args[0].compile()
        assert "ga_discord_channel_messages.parent_channel_id =" in str(query)
        assert delivery.strike_interval_start(DAY, "11:00") in query.params.values()
        assert delivery.strike_interval_end(DAY, "11:00") in query.params.values()
        result.one_or_none = lambda: None
        with pytest.raises(HTTPException) as failure:
            asyncio.run(delivery.staff_discord_attachment_links(db, DAY, "10:00", "51"))
        assert failure.value.status_code == 404
        assert fetch.await_count == 1
