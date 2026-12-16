"""GA may read Mira Discord meeting sections; only Diellza Veliu may save private edits."""
import inspect
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.routers import mira
from app.config import settings


def user(username, email):
    return SimpleNamespace(username=username, email=email, is_active=True)


def ga():
    return user("gane.arifaj", settings.GA_USER_EMAIL)


@pytest.mark.parametrize("reader", [ga(), user("diellza.veliu", "dv@example.com")])
def test_ga_and_diellza_can_read(reader):
    assert mira.require_mira_meeting_reader(reader) is reader


def test_other_users_cannot_read():
    with pytest.raises(HTTPException) as error:
        mira.require_mira_meeting_reader(user("someone", "someone@example.com"))
    assert error.value.status_code == 403


def test_ga_still_cannot_save_private_edits():
    with pytest.raises(HTTPException) as error:
        mira.require_private_mira_editor(ga())
    assert error.value.status_code == 403


def dependency(endpoint):
    return inspect.signature(endpoint).parameters["user"].default.dependency


def test_endpoints_use_the_right_check():
    assert dependency(mira.private_meeting_search) is mira.require_mira_meeting_reader
    assert dependency(mira.read_private_meeting) is mira.require_mira_meeting_reader
    assert dependency(mira.save_private_meeting) is mira.require_private_mira_editor
