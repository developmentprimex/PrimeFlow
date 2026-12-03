"""Manage the server folders exposed by Knowledge PX → Struktura."""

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

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import get_current_user, require_manager_or_admin
from app.config import settings
from app.models.user import User

router = APIRouter()
VISIBLE_ROOTS = {
    "00_PX_BASICS", "01_GA_KNOWLEDGE", "02_PROJECTS", "03_CONTROL_STANDARDS", "04_APPROVALS_AND_REGISTRY", "05_TEST_CASES",
    "07_DEPARTMENTS",
}
# A new folder directly under one of these roots is a knowledge unit (project or
# department). It is created with the standard folders, ready for approved proposals.
UNIT_ROOTS = {"02_projects": "Projekt", "07_departments": "Departament"}
UNIT_ID = re.compile(r"[A-Z0-9][A-Z0-9_\-]{0,79}")
UNIT_FOLDERS = (
    ("01_Instructions/30_TRAJNIME", "Si bëhet puna hap pas hapi"),
    ("01_Instructions/40_DEFINIME", "Çfarë është diçka dhe si realizohet"),
    ("01_Instructions/50_RREGULLORE", "Rregulla të detyrueshme"),
    ("02_Checklists", "Checklista model; plotësohet vetëm kopja"),
    ("03_Templates", "Modelet bazë; nuk punohet mbi origjinalin"),
    ("04_Calculations", "Llogaritjet dhe formulat, vetëm kur nevojiten"),
    ("05_Source_Data", "Origjinalet burimore me indeksin e tyre"),
    ("06_Examples", "Shembuj të miratuar të rezultatit"),
    ("07_Controls", "Kontrollet specifike KO1/KO2"),
    ("08_Prompts", "Prompts të miratuar"),
    ("09_Source_Text", "Teksti i nxjerrë nga burimet"),
)
UNIT_FOLDER_KEYS = {
    key for folder, _ in UNIT_FOLDERS for key in (folder.casefold(), folder.split("/")[0].casefold())
}
# Files managers may add from PrimeFlow; the same formats the Knowledge service reads, plus images.
UPLOAD_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".md", ".txt", ".csv", ".json",
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
}
# The public gateway accepts request bodies of about 32 MiB.
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
# Read-only places: GA Knowledge is written only by GA, through approved proposals; the registry
# belongs to the Knowledge service and the index is maintained with it.
NO_UPLOAD_ROOTS = {"01_ga_knowledge", "04_approvals_and_registry"}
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
SHARED_PATH = "00_PX_BASICS/KNOWLEDGE_GENERAL"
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
        or parts == ["00_px_basics", "knowledge_general"]
        or parts[-1] in {"01_instructions", "approved"}
        # The standard folders of a project or department keep their names.
        or (parts[0] in UNIT_ROOTS and len(parts) >= 3 and "/".join(parts[2:]) in UNIT_FOLDER_KEYS)
    )


def unit_kind(path: str) -> str | None:
    """'Projekt' or 'Departament' when a new folder in ``path`` is a knowledge unit."""
    return UNIT_ROOTS.get(path.casefold()) if "/" not in path else None


def start_here_text(name: str, kind: str) -> str:
    rows = "\n".join(f"| {folder} | {purpose} |" for folder, purpose in UNIT_FOLDERS)
    return (
        f"# {name} — Knowledge\n\n"
        f"Lloji: {kind}. Struktura u krijua nga PrimeFlow → Knowledge PX → Dosjet e serverit.\n"
        "Ky indeks plotësohet kur miratohen materialet e para. Knowledge shtohet përmes "
        "Knowledge PX → Propozo knowledge dhe miratimit nga menaxheri.\n\n"
        "| Folderi | Çfarë ruhet |\n| --- | --- |\n"
        f"{rows}\n\n"
        "Rregulli i projektit ka përparësi ndaj rregullit të departamentit; "
        "rregulli i departamentit ka përparësi ndaj rregullit të përgjithshëm PX.\n"
        "Puna e kryer (raporte, outputet, fast tasks) ruhet në Files, jo këtu. "
        "Fjalëkalime, API keys dhe certifikata personale nuk ruhen kurrë në Knowledge.\n"
    )


def create_unit(parent: Path, name: str, kind: str) -> None:
    """Build the unit in a hidden staging folder, then publish it with one rename."""
    staging = parent / f".{name}.{uuid.uuid4().hex}.tmp"
    try:
        staging.mkdir()
        for folder, _ in UNIT_FOLDERS:
            (staging / folder).mkdir(parents=True)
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
    if path != SHARED_PATH and not path.startswith(SHARED_PATH + "/"):
        raise HTTPException(404, "Shtegu nuk u gjet.")
    return path


@router.get("/shared/structure")
def shared_structure(_: Reader) -> JSONResponse:
    root = structure_root()
    shared = existing_path(root, SHARED_PATH)
    try:
        return JSONResponse(folder_tree(shared.parent, {shared.name}), headers=PRIVATE_HEADERS)
    except OSError:
        raise HTTPException(503, "Knowledge General nuk është i disponueshëm.") from None


@router.get("/shared/structure/files")
def shared_files(path: RelativePath, _: Reader) -> JSONResponse:
    return list_files(shared_path(path), editable=False)


@router.get("/shared/structure/file")
def shared_file(path: RelativePath, _: Reader, preview: bool = False) -> StreamingResponse:
    return send_file(shared_path(path), preview)
