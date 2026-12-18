from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from app.api.routers.checklist_items import _reorder_checklist_item


class TestMstTemplateOrder(IsolatedAsyncioTestCase):
    async def test_inserts_and_moves_among_different_paths(self):
        checklist_id = uuid4()
        rows = [
            SimpleNamespace(id=uuid4(), checklist_id=checklist_id, path=f"PATH {n}", position=n)
            for n in range(1, 21)
        ]
        new_row = SimpleNamespace(id=uuid4(), checklist_id=checklist_id, path="NEW PATH", position=12)
        result = Mock()
        db = SimpleNamespace(execute=AsyncMock(return_value=result), refresh=AsyncMock())

        result.scalars.return_value.all.return_value = [*rows[:11], new_row, *rows[11:]]
        await _reorder_checklist_item(db, new_row, 12, across_product_template=True)

        self.assertEqual(new_row.position, 12)
        self.assertEqual([row.position for row in rows], [*range(1, 12), *range(13, 22)])
        statement = db.execute.await_args.args[0]
        self.assertNotIn("checklist_items.path =", str(statement))

        result.scalars.return_value.all.return_value = [*rows[:11], new_row, *rows[11:]]
        await _reorder_checklist_item(db, rows[0], 12, across_product_template=True)

        self.assertEqual(rows[0].position, 12)
        self.assertEqual(new_row.position, 11)
        self.assertEqual([row.position for row in rows[11:]], list(range(13, 22)))

    async def test_project_edit_uses_visible_order_for_legacy_positions(self):
        first, second, moved = [
            SimpleNamespace(id=uuid4(), checklist_id=uuid4(), position=1)
            for _ in range(3)
        ]
        result = Mock()
        result.scalars.return_value.all.return_value = [second, moved, first]
        db = SimpleNamespace(execute=AsyncMock(return_value=result), refresh=AsyncMock())

        await _reorder_checklist_item(
            db, moved, 2,
            product_project_id=uuid4(),
            product_order=[first.id, second.id, moved.id],
        )

        self.assertEqual([first.position, moved.position, second.position], [1, 2, 3])
        statement = db.execute.await_args.args[0]
        self.assertIn("checklists.project_id", str(statement))
        self.assertIn("checklist_items.path NOT IN", str(statement))
