import sqlalchemy as sa

from app.api.routers.marker_comments import inbox_task


def test_done_comments_are_available_only_when_requested():
    metadata = sa.MetaData()
    tasks = sa.Table(
        "tasks", metadata,
        sa.Column("id", sa.Integer),
        sa.Column("is_active", sa.Boolean),
        sa.Column("status", sa.String),
        sa.Column("one_h_marker_comment", sa.String),
        sa.Column("marker_discussed_at", sa.String),
    )
    engine = sa.create_engine("sqlite://")
    with engine.begin() as db:
        metadata.create_all(db)
        db.connection.driver_connection.create_function("btrim", 1, lambda value: value.strip() if value else value)
        db.execute(tasks.insert(), [
            {"id": index, "is_active": active, "status": status,
             "one_h_marker_comment": comment, "marker_discussed_at": discussed}
            for index, (active, status, comment, discussed) in enumerate([
                (True, "IN_PROGRESS", "Open", None),
                (True, "DONE", "Completed work", None),
                (True, "DONE", "  ", None),
                (True, "DONE", None, None),
                (False, "DONE", "Archived", None),
                (True, "WAITING_CLIENT", "Waiting", None),
                (True, "DONE", "Discussed", "2026-12-08"),
            ])
        ])
        query = sa.select(tasks.c.id).order_by(tasks.c.id)
        assert db.scalars(query.where(inbox_task(tasks.c))).all() == [0, 6]
        assert db.scalars(query.where(inbox_task(tasks.c, include_done=True))).all() == [0, 1, 6]
