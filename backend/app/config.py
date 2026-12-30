from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from pydantic import AwareDatetime, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://192.168.15.118:3000",
    "http://192.168.15.117:3000",
    "http://primeflow.primexeu.com",
    "https://primeflow.primexeu.com",
    "https://www.primeflow.primexeu.com",
]
DEFAULT_CORS_ORIGINS_CSV = ",".join(DEFAULT_CORS_ORIGINS)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True,  extra="ignore")

    DATABASE_URL: str
    DB_TRANSACTION_READ_ONLY: bool | None = None
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    MEETING_RECORDINGS_ROOT: str = "uploads/meeting-recordings"
    MEETING_RECORDINGS_FILES_ENABLED: bool = True
    # Fixed activation boundary; restarts must not move it or backfill old media.
    MEETING_RECORDINGS_FILES_FROM: AwareDatetime = datetime(2026, 10, 23, 9, 55, 36, tzinfo=timezone.utc)
    MEETING_RECORDINGS_FILES_SUBDIR: str = (
        "10_ZHVILLIM/04_PROJECTS/26_PRIMEFLOW/08_TAKIMET"
    )
    MEETING_RECORDINGS_MAX_CHUNK_BYTES: int = 32 * 1024 * 1024
    MEETING_RECORDINGS_MAX_SESSION_BYTES: int = 20 * 1024 * 1024 * 1024
    MEETING_RECORDINGS_MAX_DURATION_SECONDS: int = 12 * 60 * 60
    MEETING_RECORDINGS_MAX_OPEN_SESSIONS: int = 3
    MEETING_RECORDINGS_FFMPEG: str = "ffmpeg"
    MEETING_RECORDINGS_FFPROBE: str = "ffprobe"
    RECORDING_ANALYSIS_ENABLED: bool = True
    RECORDING_TIMING_ENABLED: bool = False
    RECORDING_TIMING_PYTHON: str = ""
    RECORDING_TIMING_MODEL_CACHE: str = "private-data/alignment-pilot/model-cache"
    RECORDING_ANALYSIS_MODEL: str = "gpt-6-luna"
    RECORDING_TRANSCRIBE_MODEL: str = "gpt-transcribe"
    # When configured, recorded audio is transcribed by Soniox instead.
    SONIOX_API_KEY: str | None = None
    # Sends the chosen language code to the transcription API; disable if a model rejects it.
    RECORDING_TRANSCRIBE_LANGUAGE_HINT: bool = True
    # Product and client terms added to transcription prompts, next to staff and department names.
    RECORDING_TRANSCRIPTION_VOCABULARY: str = "PrimeFlow, PrimEx, PX, Mendex, MX, GA, PX Notes, Mira"
    REDIS_ENABLED: bool = True
    REDIS_URL: str = "redis://localhost:6379/0"
    APP_TIMEZONE: str = "Europe/Budapest"
    FRAGMENTO_PRIMEFLOW_M1_API_KEY: SecretStr | None = None
    # Read-only key for FinEx (staff, absences, annual leave); at least 32 characters, empty = off.
    FINEX_API_KEY: SecretStr | None = None
    # The GA (CEO) account identity. Every lookup of "the GA user" reads these
    # two values through app.services.ga_identity; the defaults keep the
    # historical behaviour (username first, then email).
    GA_USER_EMAIL: str = "ga@primexeu.com"
    GA_USERNAME: str = "gane.arifaj"
    # Other PrimeFlow accounts of the GA (comma-separated emails). Their Discord
    # links count as the GA in the Discord mentions feed, and they are not
    # company staff: work rosters and staff reports leave them out.
    GA_ALIAS_EMAILS: str = "ganew@primexeu.com"
    # Timezone used by the GA assistant agenda (MCP assistant profile).
    GA_TIMEZONE: str = "Europe/Belgrade"
    # MCP assistant / OAuth 2.1 authorization server for the remote connector.
    MCP_ASSISTANT_ENABLED: bool = False
    MCP_ASSISTANT_ALLOWED_EMAILS: str = ""
    MCP_ASSISTANT_RESOURCE_URL: str = "https://mcp-flow.primexeu.com/mcp"
    MCP_ASSISTANT_INTERNAL_SECRET: str | None = None
    # M3 Control (read-only MCP tools). Access is limited to the GA account and the
    # explicitly authorized M3 controllers listed here (comma-separated emails).
    # Roles alone (ADMIN/MANAGER) never grant access.
    M3_CONTROL_ALLOWED_EMAILS: str = ""
    # Optional German federal state (ISO 3166-2 suffix, e.g. "BW", "BY") whose
    # holidays apply. Holidays are read from holidays.country_code "DE" (national)
    # and "DE-<state>" (state). Kosovo uses "XK".
    M3_CONTROL_GERMANY_STATE: str = ""
    # Stored report data older than this (minutes) is flagged as stale for today.
    M3_CONTROL_STALE_MINUTES: int = 30
    MCP_KNOWLEDGE_ENABLED: bool = False
    MCP_KNOWLEDGE_RESOURCE_URL: str = ""
    MCP_KNOWLEDGE_ALLOWED_REDIRECT_URIS: str = "https://claude.ai/api/mcp/auth_callback"
    MCP_KNOWLEDGE_INTROSPECTION_SECRET: SecretStr | None = None
    MCP_KNOWLEDGE_INTROSPECTION_SECRET_FILE: str = ""
    KNOWLEDGE_PROPOSALS_INTERNAL_URL: str = ""
    KNOWLEDGE_PROPOSALS_INTERNAL_SECRET: SecretStr = SecretStr("")
    KNOWLEDGE_PROPOSALS_INTERNAL_SECRET_FILE: str = ""
    KNOWLEDGE_STRUCTURE_ROOT: str = ""
    OAUTH_ISSUER_URL: str = "https://api-flow.primexeu.com"
    OAUTH_ALLOWED_REDIRECT_URIS: str = "https://claude.ai/api/mcp/auth_callback"
    OAUTH_ACCESS_TOKEN_MINUTES: int = 60
    OAUTH_REFRESH_TOKEN_DAYS: int = 30
    OAUTH_AUTH_CODE_SECONDS: int = 300
    OAUTH_PENDING_REQUEST_SECONDS: int = 900
    # Read-only Discord bot that stores server messages mentioning the GA (discord_ga_mentions.py).
    # Its token lives only in backend/.env; without it the bot process is not started.
    GA_DISCORD_MENTIONS_BOT_TOKEN: str | None = None
    # Optional override of the GA's Discord user id (default: her PrimeFlow Discord link).
    GA_DISCORD_USER_ID: str | None = None
    GA_DISCORD_MENTIONS_BACKFILL_HOURS: int = 72
    # Reactions that count as "reviewed" (ready_for_ga). Other emoji are shown but do not count.
    GA_DISCORD_APPROVAL_EMOJIS: str = "✅,👍,✔️,☑️"
    # The private channel where ga_discord_post writes (#px-rlz-ditor-javor), by ID. The aliases
    # (comma separated, first one is the label) also select it. Its messages are never collected.
    GA_DISCORD_POST_CHANNEL_ID: str | None = "1574736411402436668"
    GA_DISCORD_POST_CHANNEL_ALIASES: str = "RLZ DIT JAV,rlz-dit-jav,px-rlz-ditor-javor"
    GA_PERSONAL_ENABLED: bool = False
    GA_PERSONAL_UNLOCK_MINUTES: int = 60
    GA_PERSONAL_DISCORD_BRIDGE_SECRET: str | None = None
    API_BACKGROUND_JOBS_ENABLED: bool = True
    MEETING_REMINDER_SCHEDULER_ENABLED: bool = True
    MEETING_REMINDER_POLL_SECONDS: int = 30
    SYSTEM_TASK_SCHEDULER_ENABLED: bool = True
    # Disable API-owned report delivery loops when running a local API.
    REPORT_SCHEDULERS_ENABLED: bool = True
    TOMORROW_PRINT_REPORT_SCHEDULER_ENABLED: bool = True
    TODAY_PRINT_REPORT_SCHEDULER_ENABLED: bool = True
    PRIMEFLOW_API_BASE_URL: str = "http://127.0.0.1:8000"
    PRIMEFLOW_EMAIL: str | None = None
    PRIMEFLOW_PASSWORD: str | None = None
    PRIMEFLOW_ACCESS_TOKEN: str | None = None
    SYSTEM_TASK_SCHEDULER_HOUR: int = 6
    SYSTEM_TASK_SCHEDULER_MINUTE: int = 0
    SYSTEM_TASK_SCHEDULER_DAY_OF_WEEK: str = "fri"
    SYSTEM_TASK_GENERATE_AHEAD_DAYS: int = 7
    SYSTEM_TASK_DAILY_RECONCILE_HOUR: int = 6
    SYSTEM_TASK_DAILY_RECONCILE_MINUTE: int = 5
    WEEKLY_PLANNING_AUDIT_ENABLED: bool = True
    WEEKLY_PLANNING_AUDIT_TIMEZONE: str = "Europe/Tirane"
    WEEKLY_PLANNING_AUDIT_RECIPIENTS: str = (
        "info@primexeu.com,ga@primexeu.com"
    )
    # Exact user IDs, usernames, or email addresses that are intentionally
    # excluded from the report. Active accounts are reportable by default.
    WEEKLY_PLANNING_AUDIT_EXCLUDED_ACCOUNTS: str = ""
    STD_FEEDBACK_API_BASE_URL: str = "https://std.primexeu.com/api/integrations/primeflow/v1"
    STD_FEEDBACK_API_TOKEN: str | None = None
    STD_FEEDBACK_SYNC_ENABLED: bool = True
    STD_FEEDBACK_SYNC_INTERVAL_MINUTES: int = 5
    STD_FEEDBACK_EXTERNAL_DOMAINS: str = "staudmoebel.de"
    STD_FEEDBACK_PROJECT_KEYWORDS: str = "STD"
    STD_FEEDBACK_REQUEST_TIMEOUT_SECONDS: int = 30
    STD_FEEDBACK_REQUEST_RETRIES: int = 3

    # Legacy names remain readable during a rolling server deployment.
    STD_PRIMEFLOW_API_BASE_URL: str | None = None
    STD_PRIMEFLOW_API_TOKEN: str | None = None
    REPORT_STORAGE_DIR: str = "uploads/reports"
    REPORT_RETENTION_DAYS: int = 90

     # Add these three lines:
    ADMIN_EMAIL: str | None = None
    ADMIN_USERNAME: str | None = None
    ADMIN_PASSWORD: str | None = None

    JWT_SECRET: str
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    AUTH_EMAIL_CODE_ALL: bool = False
    AUTH_EMAIL_CODE_ACCOUNT: str = ""
    AUTH_MFA_MODE: Literal["off", "pilot", "required"] = "off"
    AUTH_MFA_ENCRYPTION_KEY: SecretStr | None = None
    AUTH_COOKIE_SECURE: bool | None = None
    AUTH_COOKIE_SAMESITE: str | None = None
    AUTH_COOKIE_DOMAIN: str | None = None

    CORS_ORIGINS: str = DEFAULT_CORS_ORIGINS_CSV

    # Microsoft Teams/Graph API Configuration
    MS_CLIENT_ID: str | None = None
    MS_CLIENT_SECRET: str | None = None
    MS_TENANT_ID: str | None = None
    MS_REDIRECT_URI: str | None = None
    MS_ORGANIZER_EMAIL: str = "info@primexeu.com"
    MS_MAIL_CLIENT_ID: str | None = None
    MS_MAIL_CLIENT_SECRET: str | None = None
    MS_MAIL_SIGNING_KEY: str | None = None
    MS_MAIL_TENANT_ID: str | None = None
    MS_MAIL_REDIRECT_URI: str | None = None
    MS_MAIL_IT_CLIENT_ID: str | None = None
    MS_MAIL_IT_CLIENT_SECRET: str | None = None
    MS_MAIL_IT_TENANT_ID: str | None = None
    MAILBOX_AUTO_SYNC_ENABLED: bool = True
    # "PrimeFlow Mail" app: reads and sends from shared mailboxes. Exchange limits it to mailboxes
    # tagged CustomAttribute1 = PrimeFlow; PrimeFlow decides which user opens which mailbox.
    SHARED_MAIL_CLIENT_ID: str | None = None
    SHARED_MAIL_CLIENT_SECRET: SecretStr | None = None
    SHARED_MAIL_TENANT_ID: str | None = None
    # Usernames or emails that always manage who opens which shared mailbox; they can add more managers.
    SHARED_MAIL_OWNERS: str = "admin,laurent.hoxha"
    GMAIL_PX_EU_CLIENT_ID: str | None = None
    GMAIL_PX_EU_CLIENT_SECRET: str | None = None
    GMAIL_PX_EU_REDIRECT_URI: str | None = None
    # Microsoft To Do for the GA assistant; off = Microsoft connect asks for the same permissions as before.
    MS_TODO_ENABLED: bool = False
    # Optional: To Do list (id, or a unique name) for reminders created by the GA assistant.
    # Empty = the list with the most recent reminder activity (where iPhone Reminders sync).
    MS_TODO_CREATE_LIST: str = ""
    MS_CALENDAR_SYNC_ENABLED: bool = True
    MS_CALENDAR_SYNC_INTERVAL_MINUTES: int = 5
    MS_CALENDAR_SYNC_PAST_DAYS: int = 0
    MS_CALENDAR_SYNC_FUTURE_DAYS: int = 14
    MS_CALENDAR_DEFAULT_DEPARTMENT_CODE: str = "DEV"

    FRONTEND_URL: str = "http://localhost:3000"
    FILE_ACCESS_API_BASE_URL: str = "http://192.168.10.8:5080"
    FILE_ACCESS_API_KEY: str | None = "XeiMrYgncS2EkpQZ4tTqs73RfIU8Cub91oAwB5zPxyjOJDVd"
    FILES_SERVER_STORAGE_ROOT: str = r"F:\FILES"
    FILES_SERVER_PATH_ALIASES: str = r"Y:;Z:;F:\FILES;\\192.168.10.8\FILES;\\192.168.10.20\Files"
    DEVELOPMENT_CLIENTS_PATH: str = r"\\192.168.10.20\Files\10_ZHVILLIM\05_CLIENTS"
    PRODUCT_CLIENTS_PATH: str = r"\\192.168.10.20\Klientat\05_CLIENTS"

    GA_NOTES_UPLOAD_DIR: str = "uploads/ga-notes"
    PLAN_NOTES_UPLOAD_DIR: str = "uploads/plan_notes"
    GA_NOTES_MAX_FILES: int = 20
    GA_NOTES_MAX_FILE_MB: int = 25
    MEETING_NOTES_UPLOAD_DIR: str = "uploads/meeting-notes"

    OPENAI_API_KEY: str | None = None
    # Dedicated roles fail closed; they never borrow the general AI credential.
    MIRA_NOTES_OPENAI_API_KEY: str | None = None
    MIRA_HOST_OPENAI_API_KEY: str | None = None
    MIRA_HOST_SONIOX_ENABLED: bool = False
    KUJTESA_OPENAI_API_KEY: str | None = None
    VOICE_ASSISTANT_MODEL: str = "gpt-realtime-2.1"
    VOICE_ASSISTANT_VOICE: str = "marin"
    # Opt-in Discord worker; never starts or sends messages from the API process.
    DISCORD_ASSISTANT_ENABLED: bool = False
    DISCORD_MEETING_NOTES_ENABLED: bool = False
    DISCORD_VOICE_NODE_BINARY: str = "node"
    DISCORD_BRIDGE_SECRET: str | None = None
    DISCORD_BOT_TOKEN: str | None = None
    # Separate, receive-only AI Agent identity. Mira Host keeps its own token.
    DISCORD_AI_AGENT_BOT_TOKEN: str | None = None
    DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID: str | None = None
    DISCORD_TAK_INT_VOICE_CHANNEL_ID: str | None = None
    DISCORD_TAK_INT_OWNER_DISCORD_ID: str | None = None
    DISCORD_TAK_INT_ENABLED: bool = False
    DISCORD_AI_AGENT_VOICE_CHANNEL_ID: str | None = None
    DISCORD_AI_AGENT_BOT_USER_ID: str | None = None
    # Independent silent recorder schedule, weekdays in APP_TIMEZONE. Empty disables it.
    DISCORD_AI_AGENT_AUTO_JOIN_TIMES: str = "08:04,11:59,16:09"
    DISCORD_AI_AGENT_AUTO_OWNER_DISCORD_ID: str | None = "1425896175839608933"
    DISCORD_MEETING_CONTROL_CHANNEL_ID: str | None = None
    DISCORD_GUILD_ID: str | None = None
    DISCORD_CATEGORY_ID: str | None = None
    DISCORD_GA_REPLIES_CHANNEL_ID: str = "1572160944358953042"
    # Gane NEW is a second author for M1/M2 replies.
    DISCORD_GA_ADDITIONAL_REPLY_USER_ID: str | None = Field(default="1542857493657550870", pattern=r"^[0-9]{17,20}$")
    DISCORD_MEETING_VOICE_CHANNEL_ID: str | None = None
    # Voice channel of the 1H slot meetings; slot reminders link to it.
    DISCORD_1H_VOICE_CHANNEL_ID: str | None = "1493866120338477119"
    # Mira joins the 1H channel on weekdays at these local times and saves the
    # notes to PX Notes as this organizer. Empty disables automatic joining.
    DISCORD_1H_AUTO_JOIN_TIMES: str = "07:59,08:10,09:58,10:58,11:48,13:15,14:18,15:58"
    DISCORD_1H_AUTO_OWNER_DISCORD_ID: str | None = "1493239399150915696"
    DISCORD_MESSAGE_CONTENT_ENABLED: bool = False
    DISCORD_AI_MODEL: str = "gpt-5.4-mini"
    MIRA_BZ_MODEL: str = "gpt-6.2-sol"
    MIRA_BZ_AUTOMATIC_ENABLED: bool = False
    MIRA_DV_TRIGGER_ID: str = ""
    MIRA_DV_TRIGGER_TOKEN: SecretStr | None = None
    DISCORD_MEETING_TRANSCRIBE_MODEL: str = "gpt-transcribe"
    # Mira's living memory register of meetings; off keeps notes exactly as before.
    MIRA_MEMORY_ENABLED: bool = False
    MIRA_MEMORY_QUIET_DAYS: int = 30
    MIRA_MEMORY_RECENT_CLOSED_DAYS: int = 14
    MIRA_MEMORY_MAX_ATTEMPTS: int = 5
    MIRA_MEMORY_WAIT_MINUTES: int = 15
    MIRA_MEMORY_CONTEXT_CHARS: int = 40000
    # BZ i shënimeve: match open meeting points to the tasks, comments and PX Notes written after them.
    MIRA_NOTE_LEDGER_AUTO_MATCH: bool = True
    # Mira → Udhëzimet: read the instructions managers saved; off uses only the code text.
    MIRA_PROMPTS_DYNAMIC: bool = True
    # Mira Host (test): a second Discord bot that speaks and leads the 1H meetings.
    # Off by default; even when on it only runs after /mira mbaj-takimet.
    MIRA_HOST_ENABLED: bool = False
    MIRA_HOST_BOT_TOKEN: str | None = None
    # Host-only model, independent of the other voice assistant features.
    MIRA_HOST_MODEL: Literal["gpt-realtime-2.1"] = "gpt-realtime-2.1"
    # Private family bot; enabled separately and only started by manual command.
    KUJTESA_HOST_ENABLED: bool = False
    KUJTESA_HOST_MODEL: str = "gpt-realtime-2.1-mini"
    KUJTESA_HOST_VOICE: str = "marin"
    MIRA_HOST_PRE_BRIEF_MINUTES: int = 5
    MIRA_HOST_GA_CALL_MINUTES: int = 2
    # Mira joins this early (silent), so a failed connection is retried before she must talk.
    MIRA_HOST_CONNECT_MINUTES: int = 6
    MIRA_HOST_VOICE: str = "marin"
    MIRA_HOST_SPEED: float = 1.05
    # minimal/low/medium/high/xhigh; higher answers better but later. Empty = the model's default.
    MIRA_HOST_REASONING_EFFORT: str = "low"
    MIRA_HOST_MISSING_STAFF_GRACE_SECONDS: int = Field(default=20, ge=5, le=120)
    DISCORD_AI_TIMEOUT_SECONDS: int = 45
    DISCORD_AGENT_MODEL: str = "gpt-6-luna"
    SKILLS_AI_MODEL: str = "gpt-5.4-nano"
    SKILLS_AI_TIMEOUT_SECONDS: int = 20
    SPEECH_TRANSCRIBE_MODEL: str = "whisper-1"
    SPEECH_ALBANIAN_TRANSCRIBE_MODEL: str = "gpt-4o-transcribe"
    SPEECH_MAX_FILE_MB: int = 20
    SPEECH_ALLOWED_MIME: str | None = None
    REALIZATION_TIMEZONE: str = "Europe/Tirane"
    REALIZATION_DAILY_ENABLED: bool = True
    REALIZATION_DAILY_HOUR: int = 16
    REALIZATION_DAILY_MINUTE: int = 20
    REALIZATION_BASELINE_HOUR: int = 7
    REALIZATION_BASELINE_MINUTE: int = 0
    REALIZATION_AI_ENABLED: bool = False
    REALIZATION_AI_MODEL: str = "gpt-5.2"
    REALIZATION_AI_TIMEOUT_SECONDS: int = 45
    REALIZATION_DAILY_REPORT_AI_ENABLED: bool = False
    REALIZATION_DAILY_REPORT_AI_MODEL: str = "gpt-5.4-mini"
    REALIZATION_DAILY_REPORT_AI_TIMEOUT_SECONDS: int = 30
    WEEKLY_PLANNING_AUDIT_AI_ENABLED: bool = True
    WEEKLY_PLANNING_AUDIT_AI_MODEL: str = "gpt-5.2"
    WEEKLY_PLANNING_AUDIT_AI_TIMEOUT_SECONDS: int = 90
    PX_JAV_WEEKLY_REPORT_ENABLED: bool = True
    PX_JAV_WEEKLY_REPORT_TIMEZONE: str = "Europe/Tirane"
    PX_JAV_WEEKLY_REPORT_RECIPIENT: str = "334primex.eu@gmail.com"
    EMAIL_HOST: str = "smtp.gmail.com"
    EMAIL_PORT: int = 587
    EMAIL_USER: str | None = None
    EMAIL_PASSWORD: str | None = None
    M1_GMAIL_NOTES_IMPORT_ENABLED: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        env_origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        merged: list[str] = []
        seen: set[str] = set()
        for origin in [*DEFAULT_CORS_ORIGINS, *env_origins]:
            if origin in seen:
                continue
            seen.add(origin)
            merged.append(origin)
        return merged

    @property
    def auth_cookie_secure(self) -> bool:
        if self.AUTH_COOKIE_SECURE is not None:
            return self.AUTH_COOKIE_SECURE
        return self.FRONTEND_URL.startswith("https://") or any(
            origin.startswith("https://") for origin in self.cors_origin_list
        )

    @property
    def auth_cookie_samesite(self) -> str:
        value = (self.AUTH_COOKIE_SAMESITE or "").strip().lower()
        if value not in {"lax", "strict", "none"}:
            return "none" if self.auth_cookie_secure else "lax"
        if value == "none" and not self.auth_cookie_secure:
            return "lax"
        return value

    @property
    def std_feedback_external_domain_list(self) -> list[str]:
        return [
            value.strip().lower().lstrip("@")
            for value in self.STD_FEEDBACK_EXTERNAL_DOMAINS.split(",")
            if value.strip()
        ]

    @property
    def std_feedback_project_keyword_list(self) -> list[str]:
        return [
            value.strip().lower()
            for value in self.STD_FEEDBACK_PROJECT_KEYWORDS.split(",")
            if value.strip()
        ]


settings = Settings()


