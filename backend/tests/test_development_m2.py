import asyncio
import io
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from app.api.routers.exports import export_department_internal_meetings_xlsx
from app.models.checklist_item import ChecklistItem
from app.models.development_m2_email_review import DevelopmentM2EmailReview
from app.models.enums import ChecklistItemType, UserRole
from app.services.development_m1 import DEVELOPMENT_CHECKLIST_KEY
from app.services.development_m2 import build_development_m2


def test_development_m2_uses_existing_questions_for_live_answers_and_excel():
    titles = [
        "A KA IMELLA TE REJA IT/STD?",
        "A KA SHENIME TE REJA PF PX NOTES / AI AGENTS TEAMS?",
        "DETYRAT E SECILIT, CKA KEMI PUNU DERI 12:00?",
        "CKA MBETET PER PM?",
        "A KA DICKA QE DUHET T'I DOREZOHET GA PARA PAUZES?",
    ]
    items = [
        ChecklistItem(id=uuid4(), item_type=ChecklistItemType.CHECKBOX, day="M2", title=title,
                      position=index, is_checked=index < 2)
        for index, title in enumerate(titles)
    ]
    items[-1].keyword = "development-m2:delivery"
    items[-1].title = "Dorëzimet"
    db = AsyncMock()
    db.scalar.return_value = SimpleNamespace(id=uuid4())
    async def scalars(statement):
        if statement.column_descriptions[0]["entity"] is DevelopmentM2EmailReview:
            return Mock(**{"all.return_value": [DevelopmentM2EmailReview(
                message_id="mail", is_discussed=True, is_closed=True,
            )]})
        return Mock(**{"all.return_value": items})

    db.scalars.side_effect = scalars
    db.execute.return_value = Mock(**{"scalars.return_value.all.return_value": [SimpleNamespace(items=items)]})
    user = SimpleNamespace(role=UserRole.ADMIN, full_name="Dev Person", username="dev")
    tz = ZoneInfo("Europe/Tirane")
    received = datetime(2026, 11, 25, 10, 30, tzinfo=tz)

    async def download():
        response = await export_department_internal_meetings_xlsx(
            group_key=DEVELOPMENT_CHECKLIST_KEY, title="Development Internal Meetings", db=db, user=user,
        )
        return b"".join([part async for part in response.body_iterator])

    with (
        patch("app.services.development_m2.report_timezone", return_value=tz),
        patch("app.services.development_m2.datetime") as clock,
        patch("app.services.development_m2.load_new_email_mailboxes", new_callable=AsyncMock) as read_mail,
        patch("app.services.development_m2.load_blue_notes", new_callable=AsyncMock) as read_notes,
        patch("app.services.development_m2._delivery_rows", new_callable=AsyncMock) as read_delivery,
        patch("app.services.development_discord_notes.load_development_discord_notes", new_callable=AsyncMock) as read_discord,
        patch("app.api.routers.exports.build_development_m1", new=AsyncMock(return_value=None)),
        patch("app.api.routers.exports.read_development_reorganization", new=AsyncMock(
            return_value="KOMENT: Vetëm M2",
        )) as read_reorg,
        patch("app.api.routers.exports.load_reorganization_reasons", new=AsyncMock(return_value=[])),
    ):
        clock.now.return_value = received.replace(hour=15)
        read_mail.return_value = {"it": {"connected": True, "messages": [{
            "id": "mail", "subject": "Email për projektin", "sender": "Klienti",
            "received_at": "10:30", "received_datetime": received.isoformat(),
            "body": "Teksti i plotë\nRreshti i dytë",
            "original_email_url": "https://outlook.office.com/mail/inbox/id/test",
        }]}}
        read_notes.return_value = [
            ("note", ["1", "NO", "Shënim i ri", "DP", f"{received:%d.%m.%Y} 10:35", "claude"]),
            ("mail-note", ["2", "NO", "EM IT: 08:00 PROJEKTI · Subjekti · Dërguesi", "-", f"{received:%d.%m.%Y} 10:40"]),
            ("info-note", ["3", "NO", "EM INFO PX: 08:00 POROSI", "-", "10:45"]),
        ]
        read_delivery.return_value = [{"id": "task", "title": "Dorëzo projektin", "detail": "", "marker": "M2"}]
        read_discord.return_value = {"rows": [{
            "id": "post", "title": "Autor Discord", "detail": "Shënimi nga zhvillim-text",
            "labels": ["25.11.2026 11:00"], "href": "https://discord.com/channels/1/2/3",
            "attachments": [{"filename": "foto.png", "image": True,
                             "url": "https://cdn.discordapp.com/attachments/2/4/foto.png?ex=1"}],
        }], "message": None}

        report = asyncio.run(build_development_m2(db, user))
        cutoff = received.replace(hour=12, minute=0)
        read_mail.assert_awaited_once_with(cutoff.date(), cutoff, sources=("it",))
        read_notes.assert_awaited_once_with(
            db, created_from=cutoff.replace(hour=8), created_before=cutoff,
            include_source_metadata=True, include_created_date=True,
        )
        data = asyncio.run(download())
        read_reorg.assert_awaited_once_with(db, "m2", cutoff.date())

    assert report["cutoff"] == "12:00"
    assert report["item_sections"] == {
        str(items[0].id): "emails", str(items[1].id): "notes", str(items[4].id): "delivery",
    }
    email, = next(section["rows"] for section in report["sections"] if section["key"] == "emails")
    assert email["email_body"] == "Teksti i plotë\nRreshti i dytë"
    assert email["href"] == "https://outlook.office.com/mail/inbox/id/test"
    assert email["email_review"] == {"is_discussed": True, "is_closed": True}
    note_rows = next(section["rows"] for section in report["sections"] if section["key"] == "notes")
    assert [row["id"] for row in note_rows] == ["note", "mail-note"]
    assert "email_heading" not in note_rows[0]
    assert note_rows[1]["email_heading"] == "EM IT: 08:00 PROJEKTI"
    sheet = load_workbook(io.BytesIO(data)).active
    rows = list(sheet.values)
    assert all("EM INFO PX" not in str(row[1]) for row in rows)
    notes_title = report["item_titles"][str(items[1].id)]
    questions = {row[1]: index for index, row in enumerate(rows) if row[0] in range(1, 6)}
    assert rows[questions[titles[0]]][2] == "✓"
    assert rows[questions[titles[0]] + 1][1] == "Email për projektin\n10:30 · Klienti · Diskutuar · Closed"
    assert rows[questions[notes_title] + 1][1] == f"Shënim i ri [Nga Claude · E palexuar]\nDP · {received:%d.%m.%Y} 10:35"
    assert rows[questions[notes_title] + 2][1] == f"EM IT: 08:00 PROJEKTI · Subjekti · Dërguesi\n- · {received:%d.%m.%Y} 10:40"
    discord_cell = sheet.cell(questions[notes_title] + 5, 2)
    assert "Shënimi nga zhvillim-text" in discord_cell.value
    assert "Skedarë: foto.png" in discord_cell.value
    assert "cdn.discordapp.com" not in discord_cell.value
    assert discord_cell.hyperlink.target == "https://discord.com/channels/1/2/3"
    assert questions[titles[2]] + 1 == questions[titles[3]]
    assert questions[titles[3]] + 1 == questions[items[-1].title]
    assert rows[questions[items[-1].title] + 1][1] == "Dorëzo projektin\nM2"
    assert rows[questions[items[-1].title] + 2][1] == "A KA RIORGANIZIM?"
    assert rows[questions[items[-1].title] + 4][1] == "KOMENT: Vetëm M2"
