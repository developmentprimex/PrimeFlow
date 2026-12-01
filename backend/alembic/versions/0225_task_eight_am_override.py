"""Store the manual 08:00 choice for a task."""

from alembic import op
import sqlalchemy as sa

revision = "0225_task_eight_am_override"
down_revision = "0224_mira_task_comments"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tasks", sa.Column("eight_am_override", sa.Boolean(), nullable=True))


def downgrade():
    op.drop_column("tasks", "eight_am_override")
