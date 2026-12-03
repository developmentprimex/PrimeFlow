"""Remove the blocked Gmail address from Primeflow recipient settings."""

from alembic import op

revision = "0232_block_130_email_recipient"
down_revision = "0231_ga_meeting_attendance"
branch_labels = None
depends_on = None


def _blocked(value: str) -> str:
    return (
        f"lower(btrim({value})) ~ "
        r"'^1\.*3\.*0\.*p\.*r\.*i\.*m\.*e\.*x\.*e\.*u\.*([+][^@]*)?@(gmail|googlemail)[.]com$'"
    )


def _clean_array(value: str) -> str:
    return f"""(
        SELECT COALESCE(jsonb_agg(entry ORDER BY position), '[]'::jsonb)
        FROM jsonb_array_elements_text({value}) WITH ORDINALITY AS address(entry, position)
        WHERE NOT ({_blocked("entry")})
    )"""


def _clean_map(table: str, column: str, condition: str = "TRUE", key: str = "id") -> None:
    for kind in ("to", "cc", "bcc"):
        value = f"{column}->'{kind}'"
        # A draft may have an empty recipient object or inherit its settings.
        op.execute(f"""
            UPDATE {table} AS target
            SET {column} = jsonb_set(target.{column}, '{{{kind}}}', cleaned.filtered)
            FROM (
                SELECT {key}, CASE WHEN jsonb_typeof({value}) = 'array'
                    THEN {_clean_array(value)} END AS filtered
                FROM {table} WHERE {condition}
            ) AS cleaned
            WHERE target.{key} = cleaned.{key} AND cleaned.filtered <> target.{value}
        """)


def upgrade() -> None:
    op.execute(f"DELETE FROM primeflow_report_recipients WHERE {_blocked('email')}")

    for table in (
        "morning_report_settings", "after_break_report_settings", "meetings_report_settings",
        "end_week_bz_report_settings", "today_print_report_settings",
        "tomorrow_print_report_settings",
    ):
        _clean_map(table, "recipients")
    # reporting_points_settings has one row per report type and no id column.
    _clean_map("reporting_points_settings", "recipients", key="report_type")
    _clean_map("reporting_points_settings", "manual_recipients", key="report_type")

    for table in (
        "morning_report_drafts", "after_break_report_drafts",
        "meetings_report_drafts", "end_week_bz_report_drafts",
    ):
        _clean_map(table, "recipients", "status <> 'SENT'")

    for kind in ("to", "cc", "bcc"):
        column = f"recipients_{kind}"
        cleaned = _clean_array(column)
        op.execute(f"""
            UPDATE weekly_planning_audit_settings
            SET {column} = {cleaned}
            WHERE {column} <> {cleaned}
        """)


def downgrade() -> None:
    # Removed recipients cannot be restored without recreating their old settings.
    pass
