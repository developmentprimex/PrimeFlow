"""Manage the server folders exposed by Knowledge PX → Struktura."""

import json
import os
import re
import shutil
import stat
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import get_current_user, require_manager_or_admin
from app.config import settings
from app.models.user import User

router = APIRouter()
# PX (for everyone), projects (one folder per PrimeFlow project) and departments.
VISIBLE_ROOTS = {"00_PX_BASICS", "02_PROJECTS", "07_DEPARTMENTS"}
# A new folder directly under one of these roots is a knowledge unit (project or
# department). It is created with the standard folders, ready for approved proposals.
# Every unit, 00_PX_BASICS included, keeps one folder per knowledge type; an approved
# proposal lands in the folder of its type. VS/VL or other topics go inside a type folder.
UNIT_ROOTS = {"02_projects": "Projekt", "07_departments": "Departament"}
UNIT_ID = re.compile(r"[A-Z0-9][A-Z0-9_\-]{0,79}")
UNIT_FOLDERS = (
    ("01_DEFINIME", "DEF", "Çfarë është diçka dhe si funksionon"),
    ("02_RREGULLORE", "RR", "Rregulla që duhen ndjekur"),
    ("03_CHECKLISTA", "CHK", "Si punohet një detyrë hap pas hapi, përfshirë KO1/KO2"),
    ("04_TRAJNIME", "TRJ", "Materiale për të mësuar punën"),
    ("05_PROMPTS", "PRM", "Prompts të miratuar për AI"),
    ("06_TEMPLATES", "TPL", "Modelet bazë; nuk punohet mbi origjinalin"),
    ("07_BURIME", "BRM", "Burime, të dhëna, llogaritje dhe shembuj; lexohen, por nuk janë rregull"),
)
UNIT_FOLDER_KEYS = {folder.casefold() for folder, _, _ in UNIT_FOLDERS}
# Files managers may add from PrimeFlow; the same formats the Knowledge service reads, plus images.
UPLOAD_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".md", ".txt", ".csv", ".json",
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
}
# The public gateway accepts request bodies of about 32 MiB.
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
# Roots where PrimeFlow never adds or deletes files (none since the GA and registry folders left Files).
NO_UPLOAD_ROOTS: frozenset[str] = frozenset()
PROTECTED_FILES = {"00_start_here.txt"}
TRASH = ".deleted"
MAX_DEPTH = 20
MAX_FOLDERS = 2500
MAX_FILES = 1000
MAX_PREVIEW_BYTES = 20 * 1024 * 1024
MAX_TEXT_BYTES = 1024 * 1024
PRIVATE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
PREVIEW_TYPES = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".txt": "text/plain", ".md": "text/plain", ".csv": "text/plain",
    ".json": "text/plain", ".log": "text/plain", ".tsv": "text/plain",
}
WINDOWS_DEVICE = re.compile(r"(?i)(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])")
Reviewer = Annotated[User, Depends(require_manager_or_admin)]
Reader = Annotated[User, Depends(get_current_user)]
RelativePath = Annotated[str, Query(min_length=1, max_length=4096)]
SHARED_PATH = "00_PX_BASICS"  # opened first; every user reads all of PX, the projects and departments
_mutation_lock = Lock()


class FolderChange(BaseModel, extra="forbid"):
    path: str = Field(min_length=1, max_length=4096)
    name: str = Field(min_length=1, max_length=255)


def visible_name(name: str) -> bool:
    return (
        bool(name) and name.isprintable() and not name.startswith((".", "~$")) and not name.endswith((".", " "))
        and not any(char in name for char in '/\\:*?"<>|')
        and not WINDOWS_DEVICE.fullmatch(name.split(".", 1)[0].rstrip())
    )


def ordinary(info: os.stat_result, kind) -> bool:
    return kind(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def structure_root() -> Path:
    root = Path(settings.KNOWLEDGE_STRUCTURE_ROOT)
    if not root.is_absolute():
        raise HTTPException(503, "Struktura e Knowledge PX nuk është konfiguruar.")
    try:
        if ordinary(root.lstat(), stat.S_ISDIR) and root.resolve(strict=True) == root:
            return root
    except OSError:
        pass
    raise HTTPException(503, "Folderët e Knowledge PX nuk janë të disponueshëm.")


def existing_path(root: Path, relative: str, *, file: bool = False) -> Path:
    parts = relative.split("/")
    if len(parts) > MAX_DEPTH + file or parts[0] not in VISIBLE_ROOTS or not all(map(visible_name, parts)):
        raise HTTPException(404, "Shtegu nuk u gjet.")
    path = root
    try:
        for index, part in enumerate(parts):
            path /= part
            kind = stat.S_ISREG if file and index == len(parts) - 1 else stat.S_ISDIR
            if not ordinary(path.lstat(), kind):
                raise HTTPException(404, "Shtegu nuk u gjet.")
        if path.resolve(strict=True) != path:
            raise HTTPException(404, "Shtegu nuk u gjet.")
    except (FileNotFoundError, NotADirectoryError):
        raise HTTPException(404, "Shtegu nuk u gjet.") from None
    except OSError:
        raise HTTPException(503, "Shtegu nuk është i disponueshëm.") from None
    return path


def directory_names(parent: Path):
    with os.scandir(parent) as entries:
        directories = [
            entry.name
            for entry in entries
            if visible_name(entry.name) and entry.is_dir(follow_symlinks=False)
            and ordinary(entry.stat(follow_symlinks=False), stat.S_ISDIR)
        ]
    return sorted(directories, key=str.casefold)


def folder_tree(root: Path, visible_roots=VISIBLE_ROOTS):
    count = 0
    truncated = False

    def walk(parent, depth):
        nonlocal count, truncated
        nodes = []
        names = directory_names(parent)
        if depth == 0:
            names = [name for name in names if name in visible_roots]
        for name in names:
            if depth >= MAX_DEPTH or count >= MAX_FOLDERS:
                truncated = True
                break
            count += 1
            nodes.append({"name": name, "children": walk(parent / name, depth + 1)})
        return nodes

    folders = walk(root, 0)
    return {"name": root.name, "folders": folders, "truncated": truncated}


@router.get("/structure")
def knowledge_structure(_: Reviewer) -> JSONResponse:
    try:
        result = folder_tree(structure_root())
    except OSError as exc:
        raise HTTPException(503, "Folderët e Knowledge PX nuk janë të disponueshëm.") from exc
    return JSONResponse(result, headers=PRIVATE_HEADERS)


def protected_folder(path: str) -> bool:
    parts = [part.casefold() for part in path.split("/")]
    return (
        len(parts) == 1
        or (parts[0] in UNIT_ROOTS and len(parts) == 2)
        or parts[-1] == "approved"
        # The type folders of PX, a project or a department keep their names.
        or (parts[0] == "00_px_basics" and len(parts) == 2 and parts[1] in UNIT_FOLDER_KEYS)
        or (parts[0] in UNIT_ROOTS and len(parts) == 3 and parts[2] in UNIT_FOLDER_KEYS)
    )


def unit_kind(path: str) -> str | None:
    """'Projekt' or 'Departament' when a new folder in ``path`` is a knowledge unit."""
    return UNIT_ROOTS.get(path.casefold()) if "/" not in path else None


def start_here_text(name: str, kind: str) -> str:
    rows = "\n".join(f"| {folder} | {code} | {purpose} |" for folder, code, purpose in UNIT_FOLDERS)
    return (
        f"# {name} — Knowledge\n\n"
        f"Lloji: {kind}. Knowledge shtohet përmes PrimeFlow → Knowledge PX → Propozo knowledge "
        "dhe miratimit nga menaxheri. Dokumenti i miratuar ruhet vetë në dosjen e llojit të tij.\n\n"
        "| Folderi | ID | Çfarë ruhet |\n| --- | --- | --- |\n"
        f"{rows}\n\n"
        "VS/VL ose nën-tema të tjera hapen brenda dosjes së llojit. AI lexon fillimisht PX, pastaj "
        "departamentin, pastaj projektin; rregulli më specifik ka përparësi.\n"
        "Puna e kryer (raporte, outputet, fast tasks) ruhet në Files, jo këtu. "
        "Fjalëkalime, API keys dhe certifikata personale nuk ruhen kurrë në Knowledge.\n"
    )


def create_unit(parent: Path, name: str, kind: str) -> None:
    """Build the unit in a hidden staging folder, then publish it with one rename."""
    staging = parent / f".{name}.{uuid.uuid4().hex}.tmp"
    try:
        staging.mkdir()
        for folder, _, _ in UNIT_FOLDERS:
            (staging / folder).mkdir()
        (staging / "00_START_HERE.txt").write_text(start_here_text(name, kind), encoding="utf-8")
        staging.rename(parent / name)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def change_folder(change: FolderChange, *, rename: bool) -> JSONResponse:
    name = change.name.strip()
    if not visible_name(name) or name != change.name:
        raise HTTPException(422, "Emri i dosjes nuk është i vlefshëm.")
    kind = None if rename else unit_kind(change.path)
    if kind and not UNIT_ID.fullmatch(name):
        raise HTTPException(
            422,
            f"Emri i {kind.lower()}it përdoret si ID: vetëm shkronja të mëdha, numra, _ ose -, "
            "p.sh. GD ose AMAZON_FEINKOST.",
        )
    root = structure_root()
    with _mutation_lock:
        source = existing_path(root, change.path)
        if rename and protected_folder(change.path):
            raise HTTPException(409, "Kjo dosje ka një shteg të rezervuar.")
        if not rename and len(source.relative_to(root).parts) >= MAX_DEPTH:
            raise HTTPException(422, "Dosja ka arritur nivelin maksimal.")
        parent = source.parent if rename else source
        target = parent / name
        try:
            with os.scandir(parent) as siblings:
                collision = any(entry.name.casefold() == name.casefold() for entry in siblings)
            if collision:
                raise HTTPException(409, "Ky emër ekziston në këtë dosje.")
            if rename:
                with os.scandir(source) as children:
                    if next(children, None) is not None:
                        raise HTTPException(409, "Mund të riemërtosh vetëm dosje bosh.")
                source.rename(target)
            elif kind:
                create_unit(parent, name, kind)
            else:
                target.mkdir()
        except FileExistsError:
            raise HTTPException(409, "Ky emër ekziston në këtë dosje.") from None
        except PermissionError:
            raise HTTPException(403, "PrimeFlow nuk ka leje shkrimi në këtë dosje.") from None
        except OSError:
            raise HTTPException(503, "Ndryshimi i dosjes nuk u ruajt.") from None
    return JSONResponse({"path": target.relative_to(root).as_posix()}, status_code=200 if rename else 201,
                        headers=PRIVATE_HEADERS)


@router.post("/structure/folders")
def create_folder(change: FolderChange, _: Reviewer) -> JSONResponse:
    return change_folder(change, rename=False)


@router.patch("/structure/folders")
def rename_folder(change: FolderChange, _: Reviewer) -> JSONResponse:
    return change_folder(change, rename=True)


def preview_type(path: Path, size: int) -> str | None:
    media = PREVIEW_TYPES.get(path.suffix.casefold())
    limit = MAX_TEXT_BYTES if media == "text/plain" else MAX_PREVIEW_BYTES
    return media if size <= limit else None


@router.get("/structure/files")
def structure_files(path: RelativePath, _: Reviewer) -> JSONResponse:
    return list_files(path, editable=True)


def can_change_files(path: str) -> bool:
    parts = [part.casefold() for part in path.split("/")]
    return len(parts) >= 2 and parts[0] not in NO_UPLOAD_ROOTS


def list_files(path: str, *, editable: bool) -> JSONResponse:
    directory = existing_path(structure_root(), path)
    files = []
    folders = []
    empty = True
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                empty = False
                if not visible_name(entry.name):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if ordinary(entry.stat(follow_symlinks=False), stat.S_ISDIR):
                        folders.append(entry.name)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                info = entry.stat(follow_symlinks=False)
                if ordinary(info, stat.S_ISREG):
                    files.append({"name": entry.name, "size": info.st_size,
                                  "preview": preview_type(Path(entry.name), info.st_size),
                                  "can_delete": editable and can_change_files(path)
                                  and entry.name.casefold() not in PROTECTED_FILES})
                if len(files) > MAX_FILES:
                    break
    except OSError:
        raise HTTPException(503, "Skedarët nuk janë të disponueshëm.") from None
    files.sort(key=lambda item: item["name"].casefold())
    folders.sort(key=str.casefold)
    return JSONResponse({"files": files[:MAX_FILES], "truncated": len(files) > MAX_FILES,
                         "folders": folders[:MAX_FOLDERS],
                         "can_rename": editable and not protected_folder(path) and empty,
                         "can_upload": editable and can_change_files(path)},
                        headers=PRIVATE_HEADERS)


@router.post("/structure/upload", status_code=201)
def upload_file(_: Reviewer, path: str = Form(..., min_length=1, max_length=4096),
                file: UploadFile = File(...)) -> JSONResponse:
    """Add a file to a Knowledge folder. Existing files are never overwritten."""
    name = (file.filename or "").strip()
    if not visible_name(name) or name != file.filename or len(name) > 255:
        raise HTTPException(422, "Emri i skedarit nuk është i vlefshëm.")
    if Path(name).suffix.casefold() not in UPLOAD_EXTENSIONS:
        raise HTTPException(415, "Lejohen PDF, Word, Excel, PowerPoint, tekst, CSV, JSON dhe imazhe.")
    if not can_change_files(path):
        raise HTTPException(403, "Në këtë dosje nuk shtohen skedarë.")
    root = structure_root()
    directory = existing_path(root, path)
    target = directory / name
    staging = directory / f".{name}.{uuid.uuid4().hex}.tmp"
    try:
        with staging.open("xb") as handle:
            size = 0
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Skedari kalon kufirin prej 30 MB.")
                handle.write(chunk)
        if size == 0:
            raise HTTPException(422, "Skedari është bosh.")
        with _mutation_lock:
            with os.scandir(directory) as siblings:
                if any(entry.name.casefold() == name.casefold() for entry in siblings):
                    raise HTTPException(409, "Një skedar me këtë emër ekziston. Riemërtoje dhe provo përsëri.")
            staging.rename(target)
    except PermissionError:
        raise HTTPException(403, "PrimeFlow nuk ka leje shkrimi në këtë dosje.") from None
    except OSError:
        raise HTTPException(503, "Skedari nuk u ruajt.") from None
    finally:
        staging.unlink(missing_ok=True)
        file.file.close()
    return JSONResponse({"path": target.relative_to(root).as_posix(), "size": size},
                        status_code=201, headers=PRIVATE_HEADERS)


# Videos are saved byte for byte, sent in parts that fit the gateway limit.
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".wmv", ".mpg", ".mpeg"}
MAX_VIDEO_BYTES = 8 * 1024**3
VIDEO_CHUNK_BYTES = 8 * 1024 * 1024
VIDEO_UPLOADS = ".uploads"
VIDEO_UPLOAD_ID = re.compile(r"[0-9a-f]{32}")
STALE_UPLOAD_SECONDS = 2 * 24 * 3600
_video_lock = Lock()


class VideoStart(BaseModel, extra="forbid"):
    path: str = Field(min_length=1, max_length=4096)
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)


def uploads_dir(root: Path) -> Path:
    folder = root / VIDEO_UPLOADS
    folder.mkdir(exist_ok=True)
    if not ordinary(folder.lstat(), stat.S_ISDIR):
        raise HTTPException(503, "Ngarkimi i videos nuk është i disponueshëm.")
    return folder


def remove_stale_uploads(folder: Path) -> None:
    limit = datetime.now().timestamp() - STALE_UPLOAD_SECONDS
    for item in folder.iterdir():
        try:
            if item.is_file() and item.stat().st_mtime < limit:
                item.unlink()
        except OSError:
            pass


def user_key(user: User) -> str:
    return str(getattr(user, "id", "") or "")


def video_upload(root: Path, upload_id: str, user: User) -> tuple[dict, Path, Path]:
    if not VIDEO_UPLOAD_ID.fullmatch(upload_id):
        raise HTTPException(404, "Ngarkimi nuk u gjet.")
    folder = root / VIDEO_UPLOADS
    meta_path, part = folder / f"{upload_id}.json", folder / f"{upload_id}.part"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        received = part.stat().st_size
    except (OSError, ValueError):
        raise HTTPException(404, "Ngarkimi nuk u gjet ose ka skaduar. Fillo përsëri.") from None
    if meta.get("user") != user_key(user):
        raise HTTPException(404, "Ngarkimi nuk u gjet.")
    meta["received"] = received
    return meta, meta_path, part


def name_taken(directory: Path, name: str) -> bool:
    with os.scandir(directory) as siblings:
        return any(entry.name.casefold() == name.casefold() for entry in siblings)


@router.post("/structure/videos", status_code=201)
def start_video(change: VideoStart, user: Reviewer) -> JSONResponse:
    """Open an upload; the video arrives in parts and is published unchanged on finish."""
    name = change.name.strip()
    if not visible_name(name) or name != change.name:
        raise HTTPException(422, "Emri i videos nuk është i vlefshëm.")
    if Path(name).suffix.casefold() not in VIDEO_EXTENSIONS:
        raise HTTPException(415, "Lejohen video MP4, MOV, M4V, WEBM, AVI, MKV, WMV dhe MPG.")
    if change.size > MAX_VIDEO_BYTES:
        raise HTTPException(413, "Videoja kalon kufirin prej 8 GB.")
    if not can_change_files(change.path):
        raise HTTPException(403, "Në këtë dosje nuk shtohen skedarë.")
    root = structure_root()
    directory = existing_path(root, change.path)
    upload_id = uuid.uuid4().hex
    try:
        if name_taken(directory, name):
            raise HTTPException(409, "Një skedar me këtë emër ekziston. Riemërtoje dhe provo përsëri.")
        folder = uploads_dir(root)
        remove_stale_uploads(folder)
        (folder / f"{upload_id}.part").touch(exist_ok=False)
        meta = {"path": change.path, "name": name, "size": change.size, "user": user_key(user)}
        (folder / f"{upload_id}.json").write_text(json.dumps(meta), encoding="utf-8")
    except PermissionError:
        raise HTTPException(403, "PrimeFlow nuk ka leje shkrimi në këtë dosje.") from None
    except OSError:
        raise HTTPException(503, "Ngarkimi i videos nuk filloi.") from None
    return JSONResponse({"id": upload_id, "chunk_size": VIDEO_CHUNK_BYTES, "received": 0},
                        status_code=201, headers=PRIVATE_HEADERS)


def append_part(root: Path, upload_id: str, user: User, offset: int, data: bytes) -> JSONResponse:
    with _video_lock:
        meta, _meta_path, part = video_upload(root, upload_id, user)
        if offset != meta["received"]:
            return JSONResponse({"detail": "Pjesa nuk përputhet; vazhdo nga madhësia e ruajtur.",
                                 "received": meta["received"]}, status_code=409, headers=PRIVATE_HEADERS)
        if offset + len(data) > meta["size"]:
            raise HTTPException(422, "Videoja është më e madhe se sa u deklarua.")
        try:
            with part.open("ab") as handle:
                handle.write(data)
        except OSError:
            raise HTTPException(503, "Pjesa e videos nuk u ruajt.") from None
    return JSONResponse({"received": offset + len(data)}, headers=PRIVATE_HEADERS)


@router.put("/structure/videos/{upload_id}")
async def upload_video_part(upload_id: str, request: Request, user: Reviewer,
                            offset: int = Query(ge=0)) -> JSONResponse:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > VIDEO_CHUNK_BYTES:
            raise HTTPException(413, "Pjesa e videos është shumë e madhe.")
    if not data:
        raise HTTPException(422, "Pjesa e videos është bosh.")
    return await run_in_threadpool(append_part, structure_root(), upload_id, user, offset, bytes(data))


@router.post("/structure/videos/{upload_id}/finish", status_code=201)
def finish_video(upload_id: str, user: Reviewer) -> JSONResponse:
    root = structure_root()
    with _video_lock:
        meta, meta_path, part = video_upload(root, upload_id, user)
        if meta["received"] != meta["size"]:
            return JSONResponse({"detail": "Videoja nuk është ngarkuar e plotë.", "received": meta["received"]},
                                status_code=409, headers=PRIVATE_HEADERS)
        with _mutation_lock:
            directory = existing_path(root, meta["path"])
            target = directory / meta["name"]
            try:
                if name_taken(directory, meta["name"]):
                    raise HTTPException(409, "Një skedar me këtë emër ekziston. Riemërtoje dhe provo përsëri.")
                part.rename(target)
                meta_path.unlink(missing_ok=True)
            except PermissionError:
                raise HTTPException(403, "PrimeFlow nuk ka leje shkrimi në këtë dosje.") from None
            except OSError:
                raise HTTPException(503, "Videoja nuk u ruajt.") from None
    return JSONResponse({"path": target.relative_to(root).as_posix(), "size": meta["size"]},
                        status_code=201, headers=PRIVATE_HEADERS)


@router.delete("/structure/videos/{upload_id}")
def cancel_video(upload_id: str, user: Reviewer) -> JSONResponse:
    root = structure_root()
    with _video_lock:
        _meta, meta_path, part = video_upload(root, upload_id, user)
        part.unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)
    return JSONResponse({"cancelled": upload_id}, headers=PRIVATE_HEADERS)


@router.delete("/structure/file")
def delete_file(path: RelativePath, _: Reviewer) -> JSONResponse:
    """Move a file to the hidden .deleted folder, so it can be restored from the server."""
    folder, _sep, name = path.rpartition("/")
    if not folder or not can_change_files(folder) or name.casefold() in PROTECTED_FILES:
        raise HTTPException(403, "Ky skedar nuk mund të fshihet nga PrimeFlow.")
    root = structure_root()
    with _mutation_lock:
        source = existing_path(root, path, file=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = root / TRASH / stamp / Path(path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
        except PermissionError:
            raise HTTPException(403, "PrimeFlow nuk ka leje shkrimi në këtë dosje.") from None
        except OSError:
            raise HTTPException(503, "Skedari nuk u fshi.") from None
    return JSONResponse({"deleted": path, "kept_in": f"{TRASH}/{stamp}/{path}"}, headers=PRIVATE_HEADERS)


def valid_preview(media: str, prefix: bytes) -> bool:
    return (
        media == "text/plain"
        or (media == "application/pdf" and prefix.startswith(b"%PDF-"))
        or (media == "image/png" and prefix.startswith(b"\x89PNG\r\n\x1a\n"))
        or (media == "image/jpeg" and prefix.startswith(b"\xff\xd8\xff"))
        or (media == "image/gif" and prefix.startswith((b"GIF87a", b"GIF89a")))
        or (media == "image/webp" and prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP")
    )


@router.get("/structure/file")
def structure_file(path: RelativePath, _: Reviewer, preview: bool = False) -> StreamingResponse:
    return send_file(path, preview)


def send_file(path: str, preview: bool) -> StreamingResponse:
    root = structure_root()
    file = existing_path(root, path, file=True)
    handle = None
    try:
        handle = file.open("rb")
        info = os.fstat(handle.fileno())
        if not ordinary(info, stat.S_ISREG) or not os.path.samestat(info, existing_path(root, path, file=True).lstat()):
            raise HTTPException(404, "Skedari nuk u gjet.")
        media = preview_type(file, info.st_size) if preview else "application/octet-stream"
        if preview:
            if not media or not valid_preview(media, handle.read(12)):
                raise HTTPException(415, "Parapamja nuk është e disponueshme për këtë skedar.")
            handle.seek(0)
    except (OSError, HTTPException) as exc:
        if handle is not None:
            handle.close()
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(404, "Skedari nuk u hap.") from None

    def chunks():
        with closing(handle):
            remaining = info.st_size
            while remaining and (data := handle.read(min(128 * 1024, remaining))):
                remaining -= len(data)
                yield data

    disposition = "inline" if preview else "attachment"
    headers = {**PRIVATE_HEADERS, "Content-Length": str(info.st_size),
               "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(file.name, safe='')}"}
    return StreamingResponse(chunks(), media_type=media, headers=headers)


def shared_path(path: str) -> str:
    if path.split("/", 1)[0] not in VISIBLE_ROOTS:
        raise HTTPException(404, "Shtegu nuk u gjet.")
    return path


@router.get("/shared/structure")
def shared_structure(_: Reader) -> JSONResponse:
    try:
        return JSONResponse(folder_tree(structure_root()), headers=PRIVATE_HEADERS)
    except OSError:
        raise HTTPException(503, "Knowledge General nuk është i disponueshëm.") from None


@router.get("/shared/structure/files")
def shared_files(path: RelativePath, _: Reader) -> JSONResponse:
    return list_files(shared_path(path), editable=False)


@router.get("/shared/structure/file")
def shared_file(path: RelativePath, _: Reader, preview: bool = False) -> StreamingResponse:
    return send_file(shared_path(path), preview)
