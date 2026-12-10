"""Seed the NT tab (Friday TAK INT NEW TESTINGS/ZHV, 16:00) in Development internal meetings.

The tab lives next to M1/M2/M3 in the same checklist; items use day = "NT".
Defaults are inserted once, only when the checklist has no NT item yet, so
points the team later edits or deletes are never recreated.
"""

from alembic import op

revision = "0245_nt_reporting_points"
down_revision = "0244_mira_prompt_versions"
branch_labels = None
depends_on = None

DEFAULT_ITEMS = ("Çka kemi zhvillime të reja?", "Probleme", "AI TOOLS të reja")


def upgrade():
    values = ", ".join(f"({position}, $${title}$$)" for position, title in enumerate(DEFAULT_ITEMS))
    op.execute(
        "INSERT INTO checklist_items (id, checklist_id, item_type, position, title, day, is_checked)\n"
        "SELECT gen_random_uuid(), c.id, 'CHECKBOX', d.position, d.title, 'NT', false\n"
        "FROM checklists c\n"
        f"CROSS JOIN (VALUES {values}) AS d(position, title)\n"
        "WHERE c.group_key = 'development_internal_meetings'\n"
        "  AND NOT EXISTS (SELECT 1 FROM checklist_items ci WHERE ci.checklist_id = c.id AND ci.day = 'NT')"
    )


def downgrade():
    titles = ", ".join(f"$${title}$$" for title in DEFAULT_ITEMS)
    op.execute(
        "DELETE FROM checklist_items ci USING checklists c\n"
        "WHERE ci.checklist_id = c.id AND c.group_key = 'development_internal_meetings'\n"
        f"  AND ci.day = 'NT' AND ci.title IN ({titles})"
    )
