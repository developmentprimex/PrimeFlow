"""Link GA's second Discord account to the "Gane new" user and seed its mentions.

Data only. The link uses the guild of GA's main Discord link, so the migration
does nothing where that link or the "Gane new" user does not exist (test and
development databases). Mentions of the new account that the staff channel
archive already holds become GA mentions; the bot adds the rest on its backfill.
"""
from alembic import op
import sqlalchemy as sa

revision = "0258_ga_new_discord_link"
down_revision = "0257_pv_employment_start_date"
branch_labels = None
depends_on = None

GA_DISCORD_ID = "1491822714862698598"
GA_NEW_DISCORD_ID = "1542857493657550870"
GA_NEW_EMAIL = "ganew@primexeu.com"


def upgrade():
    params = {"ga": GA_DISCORD_ID, "ga_new": GA_NEW_DISCORD_ID, "email": GA_NEW_EMAIL}
    op.get_bind().execute(sa.text("""
        INSERT INTO discord_links (id, user_id, discord_user_id, guild_id, enabled)
        SELECT gen_random_uuid(), u.id, :ga_new, ga.guild_id, true
        FROM users u
        JOIN LATERAL (
            SELECT guild_id FROM discord_links WHERE discord_user_id = :ga ORDER BY created_at LIMIT 1
        ) ga ON true
        WHERE lower(trim(u.email)) = :email
          AND NOT EXISTS (SELECT 1 FROM discord_links WHERE user_id = u.id)
          AND NOT EXISTS (
              SELECT 1 FROM discord_links WHERE guild_id = ga.guild_id AND discord_user_id = :ga_new
          )
    """), params)
    op.get_bind().execute(sa.text("""
        INSERT INTO ga_discord_mentions (
            id, guild_id, channel_id, channel_name, author_discord_id, author_name, author_user_id,
            created_at, edited_at, content, jump_url, attachments, reasons, reply_to_message_id,
            reactions, reactions_synced_at
        )
        SELECT m.id, m.guild_id, m.channel_id, m.channel_name, m.author_discord_id, m.author_name, link.user_id,
               m.created_at, m.edited_at, m.content, m.jump_url, m.attachments, '["mention"]'::jsonb,
               m.reply_to_message_id, m.reactions, m.reactions_synced_at
        FROM ga_discord_channel_messages m
        LEFT JOIN discord_links link
          ON link.guild_id = m.guild_id AND link.discord_user_id = m.author_discord_id
        WHERE (m.content LIKE '%<@' || :ga_new || '>%' OR m.content LIKE '%<@!' || :ga_new || '>%')
          AND m.author_discord_id NOT IN (:ga, :ga_new)
          AND EXISTS (SELECT 1 FROM discord_links WHERE guild_id = m.guild_id AND discord_user_id = :ga_new)
        ON CONFLICT (id) DO NOTHING
    """), params)


def downgrade():
    # The seeded mentions may since carry GA's status changes; keep them. Remove only the link.
    op.get_bind().execute(sa.text("""
        DELETE FROM discord_links
        WHERE discord_user_id = :ga_new
          AND user_id IN (SELECT id FROM users WHERE lower(trim(email)) = :email)
    """), {"ga_new": GA_NEW_DISCORD_ID, "email": GA_NEW_EMAIL})
