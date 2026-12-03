import asyncio
import csv
import io
from urllib.parse import urlsplit

from fastapi import HTTPException, Response
from fastapi.responses import JSONResponse

from app.schemas.ga_discord_mentions import DiscordAttachmentLink
from app.services.ga_discord_attachment_content import (
    MAX_DOWNLOAD,
    TABLE_EXTENSIONS,
    AttachmentError,
    attachment_extension,
    download_attachment,
    extract_attachment,
)


async def preview_report_attachment(files: list[dict], attachment_id: str) -> Response:
    # The caller already resolved this exact report, message and author. Fetch
    # only the attachment issued by Discord for that authorized message.
    file = next((item for item in files
                 if urlsplit(item["url"]).path.split("/")[3:4] == [attachment_id]), None)
    if file is None:
        raise HTTPException(404, "Skedari nuk gjendet në këtë mesazh.")
    name = file["filename"]
    try:
        suffix = attachment_extension(name)
        if suffix not in TABLE_EXTENSIONS | {".txt", ".docx", ".pdf"}:
            raise AttachmentError("Ky format nuk ka pamje paraprake të dokumentit.")
        data = await download_attachment(DiscordAttachmentLink(name=name, url=file["url"], content_type=None),
                                         limit=MAX_DOWNLOAD)
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise AttachmentError("Skedari nuk është PDF i vlefshëm.")
            return Response(data, media_type="application/pdf", headers={
                "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            })
        preview = await asyncio.to_thread(extract_attachment, data, name, suffix)
    except AttachmentError as exc:
        raise HTTPException(422, str(exc)) from None
    if preview["kind"] == "table":
        for sheet in preview["sheets"]:
            sheet["rows"] = list(csv.reader(io.StringIO(sheet.pop("csv"))))
    return JSONResponse(preview, headers={"Cache-Control": "private, no-store"})
