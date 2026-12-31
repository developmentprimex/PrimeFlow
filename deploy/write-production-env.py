"""Merge Actions settings into the installed production configuration."""
import json
import os
from pathlib import Path

from dotenv import dotenv_values


ACTION_SETTINGS = """
PRIMEFLOW_MCP_EMAIL PRIMEFLOW_MCP_PASSWORD PRIMEFLOW_READONLY_DATABASE_URL
EMAIL_USER EMAIL_PASSWORD OPENAI_API_KEY REPORT_STORAGE_DIR MS_CLIENT_ID
MS_TENANT_ID MS_CLIENT_SECRET MS_MAIL_CLIENT_ID MS_MAIL_TENANT_ID
MS_MAIL_CLIENT_SECRET MS_MAIL_SIGNING_KEY MS_MAIL_IT_CLIENT_ID
MS_MAIL_IT_TENANT_ID MS_MAIL_IT_CLIENT_SECRET GMAIL_PX_EU_CLIENT_ID
GMAIL_PX_EU_CLIENT_SECRET
SHARED_MAIL_CLIENT_ID SHARED_MAIL_TENANT_ID SHARED_MAIL_CLIENT_SECRET SHARED_MAIL_OWNERS
FRAGMENTO_PRIMEFLOW_M1_API_KEY FINEX_API_KEY
GA_PERSONAL_DISCORD_BRIDGE_SECRET MCP_ASSISTANT_ENABLED
MCP_ASSISTANT_ALLOWED_EMAILS MCP_ASSISTANT_INTERNAL_SECRET
MCP_KNOWLEDGE_ALLOWED_EMAILS MS_TODO_ENABLED GA_DISCORD_MENTIONS_BOT_TOKEN
M3_CONTROL_ALLOWED_EMAILS M3_CONTROL_GERMANY_STATE
""".split()

CLAUDE_OAUTH_CALLBACK = "https://claude.ai/api/mcp/auth_callback"
CHATGPT_OAUTH_CALLBACK = "https://chatgpt.com/connector_platform_oauth_redirect"


def production_values(existing, actions, root):
    values = {key: value for key, value in existing.items() if value is not None}
    values.pop("HOMEFACE_MAIL_APP_PASSWORD", None)
    for key in ACTION_SETTINGS:
        if actions.get(key):
            values[key] = actions[key]
    configured_callbacks = values.get("OAUTH_ALLOWED_REDIRECT_URIS", CLAUDE_OAUTH_CALLBACK)
    callbacks = [uri.strip() for uri in configured_callbacks.split(",") if uri.strip()]
    if CHATGPT_OAUTH_CALLBACK not in callbacks:
        callbacks.append(CHATGPT_OAUTH_CALLBACK)
    values["OAUTH_ALLOWED_REDIRECT_URIS"] = ",".join(callbacks)
    for source, target in (("PRIMEFLOW_MCP_EMAIL", "PRIMEFLOW_EMAIL"),
                           ("PRIMEFLOW_MCP_PASSWORD", "PRIMEFLOW_PASSWORD")):
        if actions.get(source):
            values[target] = actions[source]
    values.update({
        "APP_BUILD_SHA": actions["GITHUB_SHA"],
        "MEETING_RECORDINGS_ROOT": str(root / "data/MeetingRecordings"),
        "RECORDING_TIMING_PYTHON": str(root / "runtime/Python313/python.exe"),
        "MEETING_RECORDINGS_FFMPEG": str(root / "runtime/ffmpeg/ffmpeg.exe"),
        "MEETING_RECORDINGS_FFPROBE": str(root / "runtime/ffmpeg/ffprobe.exe"),
        "KNOWLEDGE_PROPOSALS_INTERNAL_SECRET_FILE": str(root / "knowledge/secrets/review-secret.txt"),
        "MCP_KNOWLEDGE_INTROSPECTION_SECRET_FILE": str(root / "knowledge/secrets/introspection-secret.txt"),
        "PRIMEFLOW_API_BASE_URL": "http://127.0.0.1:" + actions.get("PRIMEFLOW_API_GATEWAY_PORT", "18080"),
    })
    # Switch installed shares explicitly after verifying the local copies.
    storage = values.get("FILES_SERVER_STORAGE_ROOT") or r"B:\01_PRIMEX\Files"
    values["FILES_SERVER_STORAGE_ROOT"] = storage
    values.setdefault("DEVELOPMENT_CLIENTS_PATH", storage.rstrip("\\/") + r"\10_ZHVILLIM\05_CLIENTS")
    values.setdefault("PRODUCT_CLIENTS_PATH", r"B:\01_PRIMEX\Klientat\05_CLIENTS")
    structure = values.get("KNOWLEDGE_STRUCTURE_ROOT", "")
    if structure.replace("\\", "/").upper().startswith("F:/FILES/"):
        values["KNOWLEDGE_STRUCTURE_ROOT"] = storage.rstrip("\\/") + "\\" + structure[9:]
    # Preserve the existing database credentials, signing keys, integrations and
    # feature switches. Missing Actions secrets must never erase working values.
    for key in ("DATABASE_URL", "JWT_SECRET"):
        if not values.get(key):
            raise ValueError(f"Installed production setting is missing: {key}")
    return values


def main():
    root = Path(os.environ["PRIMEFLOW_ROOT"])
    installed = root / "ops/backend-production.env"
    target = root / "app/backend/.env"
    existing = {**dotenv_values(installed, interpolate=False),
                **dotenv_values(target, interpolate=False)}
    values = production_values(existing, os.environ, root)
    target.write_text("".join(f"{key}={json.dumps(value)}\n" for key, value in values.items()), encoding="utf-8")
    (root / "app/frontend/.env.local").write_text(
        "NEXT_PUBLIC_API_BASE_URL=https://api-flow.primexeu.com\n", encoding="utf-8")
    print("Production configuration merged; secret values omitted.")


if __name__ == "__main__":
    main()
