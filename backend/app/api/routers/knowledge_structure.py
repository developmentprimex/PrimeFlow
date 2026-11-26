"""Read-only directory names for the Knowledge PX structure view."""

import os
import stat
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.api.deps import require_manager_or_admin
from app.config import settings
from app.models.user import User

router = APIRouter()
VISIBLE_ROOTS = {"00_PX_BASICS", "02_PROJECTS", "04_APPROVALS_AND_REGISTRY", "05_TEST_CASES"}
MAX_DEPTH = 20
MAX_FOLDERS = 2500


def directory_names(parent: Path):
    with os.scandir(parent) as entries:
        directories = [
            entry.name
            for entry in entries
            if entry.is_dir(follow_symlinks=False)
            and not getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ]
    return sorted(directories, key=str.casefold)


def folder_tree(root: Path):
    count = 0
    truncated = False

    def walk(parent, depth):
        nonlocal count, truncated
        nodes = []
        names = directory_names(parent)
        if depth == 0:
            names = [name for name in names if name in VISIBLE_ROOTS]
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
def knowledge_structure(_: Annotated[User, Depends(require_manager_or_admin)]) -> JSONResponse:
    root = Path(settings.KNOWLEDGE_STRUCTURE_ROOT)
    if not root.is_absolute():
        raise HTTPException(503, "Struktura e Knowledge PX nuk është konfiguruar.")
    try:
        result = folder_tree(root)
    except OSError as exc:
        raise HTTPException(503, "Folderët e Knowledge PX nuk janë të disponueshëm.") from exc
    return JSONResponse(result, headers={"Cache-Control": "no-store"})
