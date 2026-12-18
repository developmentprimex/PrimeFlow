"""Store whether Claude created a PX Note or task."""
from alembic import op
import sqlalchemy as sa

revision = "0263_claude_creation_source"
down_revision = "0262_staff_leave_manual_hours"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("ga_notes", "tasks"):
        op.add_column(table, sa.Column("from_claude", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    for table in ("tasks", "ga_notes"):
        op.drop_column(table, "from_claude")
