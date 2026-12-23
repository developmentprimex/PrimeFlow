import os
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost/test")
os.environ.setdefault("JWT_SECRET", "test-secret")

from app.api.routers.departments import _clients_path_for_department
from app.config import settings
from app.models.department import Department


@pytest.mark.parametrize(
    "code,name,folder",
    [
        ("DEV", "Development", "development"),
        ("GD", "Graphic Design", "shared"),
        ("PCM", "Product Content", "shared"),
        ("FIN", "Finance", None),
    ],
)
def test_department_client_paths(monkeypatch, tmp_path: Path, code, name, folder):
    monkeypatch.setattr(settings, "DEVELOPMENT_CLIENTS_PATH", str(tmp_path / "development"))
    monkeypatch.setattr(settings, "PRODUCT_CLIENTS_PATH", str(tmp_path / "shared"))
    monkeypatch.delenv(f"CLIENTS_PATH_{code}", raising=False)
    department = Department(code=code, name=name)
    assert _clients_path_for_department(department) == (tmp_path / folder if folder else None)

    monkeypatch.setenv(f"CLIENTS_PATH_{code}", str(tmp_path / "override"))
    assert _clients_path_for_department(department) == tmp_path / "override"
