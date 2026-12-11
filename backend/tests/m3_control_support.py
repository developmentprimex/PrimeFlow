"""In-memory async session for M3 Control tests.

Serves ORM objects by entity and evaluates the simple parts of a WHERE clause
(``column <op> literal`` and ``column IN (literals)``). Anything it cannot
evaluate (subqueries, OR, functions, JSON paths) is treated as true, so tests
keep their fixtures consistent with the filters the code applies in SQL.
Writes are refused: any ``add``/``flush``/``commit`` raises, which proves the
service never writes.
"""
from __future__ import annotations

import operator
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import BinaryExpression, BindParameter, BooleanClauseList, ClauseList, Grouping
from sqlalchemy.sql.schema import Column

from app.models.department import Department
from app.models.meeting import Meeting, MeetingParticipant
from app.models.task import Task
from app.models.user import User
from app.models.enums import UserRole

UTC = timezone.utc

_OPS = {
    operators.eq: operator.eq, operators.ne: operator.ne, operators.ge: operator.ge,
    operators.gt: operator.gt, operators.le: operator.le, operators.lt: operator.lt,
}


class WriteAttempted(AssertionError):
    pass


def _normalize(value: Any) -> Any:
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _value(row: Any, column: Column) -> Any:
    return _normalize(getattr(row, column.key, None))


def _matches(row: Any, clause: Any) -> bool:
    if clause is None:
        return True
    if isinstance(clause, Grouping):
        return _matches(row, clause.element)
    if isinstance(clause, BooleanClauseList) or isinstance(clause, ClauseList):
        if getattr(clause, "operator", None) is operators.and_ or clause.operator is operators.comma_op:
            return all(_matches(row, item) for item in clause.clauses)
        return True  # OR and other lists are not evaluated
    if isinstance(clause, BinaryExpression) and isinstance(clause.left, Column):
        table = clause.left.table
        if getattr(row, "__table__", None) is not table:
            return True
        left = _value(row, clause.left)
        if isinstance(clause.right, BindParameter):
            right = clause.right.effective_value
            if clause.operator in _OPS:
                if left is None or right is None:
                    return clause.operator is operators.ne and left != right
                try:
                    return _OPS[clause.operator](left, _normalize(right))
                except TypeError:
                    return True
            if clause.operator is operators.in_op:
                return left in {_normalize(item) for item in (right or [])}
            if clause.operator is operators.not_in_op:
                return left not in {_normalize(item) for item in (right or [])}
        if clause.operator in (operators.is_, operators.is_not):
            right = {"true": True, "false": False}.get(type(clause.right).__name__.lower().rstrip("_"))
            same = (left is None) if right is None else (bool(left) is right)
            return same if clause.operator is operators.is_ else not same
    return True


class _Scalars:
    def __init__(self, rows):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class _Result:
    def __init__(self, rows, tuples=False):
        self._rows = list(rows)
        self._tuples = tuples

    def scalars(self):
        return _Scalars(row[0] if self._tuples and len(row) == 1 else row for row in self._rows)

    def all(self):
        return list(self._rows)

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def first(self):
        return self._rows[0] if self._rows else None


class FakeSession:
    def __init__(self, *objects: Any):
        self.objects: list[Any] = list(objects)
        self.statements: list[str] = []
        self.rolled_back = False

    def add_objects(self, *objects: Any) -> None:
        self.objects.extend(objects)

    def _rows(self, entity: type) -> list[Any]:
        return [obj for obj in self.objects if isinstance(obj, entity)]

    async def execute(self, statement, *args, **kwargs):
        text = str(getattr(statement, "text", "")) if not hasattr(statement, "column_descriptions") else None
        if text is not None:
            self.statements.append(text)
            return _Result([])
        descriptions = statement.column_descriptions
        where = statement.whereclause
        entities = [d.get("entity") for d in descriptions]
        if len(descriptions) == 1 and descriptions[0]["expr"] is descriptions[0]["entity"]:
            return _Result([row for row in self._rows(descriptions[0]["entity"]) if _matches(row, where)])
        if (MeetingParticipant in entities and User in entities):
            users = {user.id: user for user in self._rows(User)}
            rows = []
            for participant in self._rows(MeetingParticipant):
                if not _matches(participant, where):
                    continue
                user = users.get(participant.user_id)
                values = []
                for d in descriptions:
                    source = participant if d["entity"] is MeetingParticipant else user
                    values.append(getattr(source, d["name"], None))
                rows.append(tuple(values))
            return _Result(rows, tuples=True)
        entity = entities[0]
        rows = [tuple(getattr(row, d["name"], None) for d in descriptions)
                for row in self._rows(entity) if _matches(row, where)]
        return _Result(rows, tuples=True)

    async def scalars(self, statement):
        return (await self.execute(statement)).scalars()

    async def get(self, entity, key):
        return next((obj for obj in self._rows(entity) if getattr(obj, "id", None) == key
                     or getattr(obj, "recording_id", None) == key), None)

    @asynccontextmanager
    async def _nested(self):
        yield

    def begin_nested(self):
        return self._nested()

    def add(self, *_):
        raise WriteAttempted("M3 Control must not add rows")

    async def flush(self, *_):
        raise WriteAttempted("M3 Control must not flush")

    async def commit(self):
        raise WriteAttempted("M3 Control must not commit")

    async def rollback(self):
        self.rolled_back = True


def at(day: date, hour: int = 9, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def make_department(code: str = "DEV") -> Department:
    return Department(id=uuid.uuid4(), name=code, code=code)


def make_user(name: str, department: Department | None = None, *, email: str | None = None,
              role: UserRole = UserRole.STAFF, username: str | None = None) -> User:
    return User(id=uuid.uuid4(), full_name=name, username=username or name.lower().replace(" ", "."),
                email=email or f"{name.lower().replace(' ', '.')}@example.test", role=role,
                department_id=department.id if department else None, is_active=True)


def make_task(title: str, owner: User | None, *, start: date | None = None, due: date | None = None,
              status: str = "TODO", **fields: Any) -> Task:
    created = fields.pop("created_at", None) or at(start or due or date(2026, 12, 1), 7)
    # Rows loaded from the database carry every column; mirror that for transient objects.
    for column in Task.__table__.columns:
        if column.key not in fields and column.key not in {"id", "title", "status", "assigned_to", "department_id",
                                                           "start_date", "due_date", "created_at", "is_active", "priority"}:
            fields[column.key] = False if column.key.startswith(("is_", "resumed_")) else None
    return Task(
        id=fields.pop("id", None) or uuid.uuid4(), title=title, status=status,
        assigned_to=owner.id if owner else None, department_id=fields.pop("department_id", owner.department_id if owner else None),
        start_date=at(start) if start else None, due_date=at(due, 15) if due else None,
        created_at=created, is_active=True, priority=fields.pop("priority", "NORMAL"),
        **fields,
    )


def make_meeting(title: str, day: date, *, hour: int = 10, meeting_type: str = "internal", **fields: Any) -> Meeting:
    return Meeting(id=uuid.uuid4(), title=title, starts_at=at(day, hour), ends_at=at(day, hour + 1),
                   meeting_type=meeting_type, all_participants=fields.pop("all_participants", False),
                   calendar_imported=False, **fields)
