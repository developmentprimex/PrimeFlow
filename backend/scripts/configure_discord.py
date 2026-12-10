"""Transfer Actions environment to dotenv without shell-expanding secrets."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re

KEYS = (
    "DISCORD_ASSISTANT_ENABLED", "DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID",
    "DISCORD_BRIDGE_SECRET", "DISCORD_CATEGORY_ID", "DISCORD_MESSAGE_CONTENT_ENABLED",
    "DISCORD_AI_MODEL", "DISCORD_AI_TIMEOUT_SECONDS", "DISCORD_AGENT_MODEL",
    "DISCORD_MEETING_VOICE_CHANNEL_ID", "DISCORD_MEETING_NOTES_ENABLED", "DISCORD_VOICE_NODE_BINARY",
    "MIRA_MEMORY_ENABLED", "MIRA_HOST_ENABLED", "MIRA_HOST_BOT_TOKEN", "MIRA_HOST_MODEL",
    "DISCORD_AI_AGENT_VOICE_CHANNEL_ID", "DISCORD_AI_AGENT_BOT_USER_ID",
    "DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID",
    "DISCORD_TAK_INT_ENABLED", "DISCORD_TAK_INT_VOICE_CHANNEL_ID", "DISCORD_TAK_INT_OWNER_DISCORD_ID",
    "DISCORD_MEETING_CONTROL_CHANNEL_ID",
    "MIRA_NOTES_OPENAI_API_KEY", "MIRA_HOST_OPENAI_API_KEY", "KUJTESA_OPENAI_API_KEY",
    "KUJTESA_HOST_ENABLED", "KUJTESA_HOST_MODEL", "KUJTESA_HOST_VOICE",
    "GA_PERSONAL_ENABLED", "GA_PERSONAL_DISCORD_BRIDGE_SECRET",
)
REQUIRED = ("DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID", "DISCORD_BRIDGE_SECRET")


def boolean(value: str, name: str) -> bool:
    if value.lower() not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false.")
    return value.lower() == "true"


def build_config(env: dict | os._Environ) -> dict[str, str]:
    values = {key: env.get(key, "").strip() for key in KEYS}
    if any("\n" in value or "\r" in value or "\x00" in value for value in values.values()):
        raise ValueError("Discord settings must be single-line values.")
    if any("${" in value for value in values.values()):
        raise ValueError("Discord settings cannot contain dotenv interpolation expressions.")
    requested = values["DISCORD_ASSISTANT_ENABLED"]
    enabled = boolean(requested, "DISCORD_ASSISTANT_ENABLED") if requested else any(values[key] for key in REQUIRED)
    if enabled:
        missing = [key for key in REQUIRED if not values[key]]
        if missing:
            raise ValueError("Missing GitHub Actions secrets: " + ", ".join(missing))
        if not env.get("OPENAI_API_KEY", "").strip():
            raise ValueError("OPENAI_API_KEY is required for the Discord assistant.")
        if not re.fullmatch(r"\d{17,20}", values["DISCORD_GUILD_ID"]):
            raise ValueError("DISCORD_GUILD_ID must be the numeric Discord Server ID.")
        if len(values["DISCORD_BRIDGE_SECRET"]) < 32:
            raise ValueError("DISCORD_BRIDGE_SECRET must contain at least 32 characters.")
    if values["DISCORD_CATEGORY_ID"] and not re.fullmatch(r"\d{17,20}", values["DISCORD_CATEGORY_ID"]):
        raise ValueError("DISCORD_CATEGORY_ID must be a numeric Discord category ID.")
    if values["DISCORD_MEETING_VOICE_CHANNEL_ID"] and not re.fullmatch(r"\d{17,20}", values["DISCORD_MEETING_VOICE_CHANNEL_ID"]):
        raise ValueError("DISCORD_MEETING_VOICE_CHANNEL_ID must be a numeric Discord voice channel ID.")
    for key in ('DISCORD_AI_AGENT_VOICE_CHANNEL_ID', 'DISCORD_AI_AGENT_BOT_USER_ID', 'DISCORD_MEETING_CONTROL_CHANNEL_ID',
                'DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID', 'DISCORD_TAK_INT_VOICE_CHANNEL_ID',
                'DISCORD_TAK_INT_OWNER_DISCORD_ID'):
        if values[key] and not re.fullmatch(r'\d{17,20}', values[key]):
            raise ValueError(key + ' must be a numeric Discord ID.')
    voice_enabled = boolean(values["DISCORD_MEETING_NOTES_ENABLED"] or "false", "DISCORD_MEETING_NOTES_ENABLED")
    if voice_enabled and not enabled:
        raise ValueError("Meeting notes require the Discord assistant to be enabled.")
    if voice_enabled and not values["MIRA_NOTES_OPENAI_API_KEY"]:
        raise ValueError("DISCORD_MEETING_NOTES_ENABLED requires MIRA_NOTES_OPENAI_API_KEY.")
    values["DISCORD_MEETING_NOTES_ENABLED"] = str(voice_enabled).lower()
    tak_int_enabled = boolean(values["DISCORD_TAK_INT_ENABLED"] or "false", "DISCORD_TAK_INT_ENABLED")
    if tak_int_enabled and not all((voice_enabled, values["DISCORD_TAK_INT_VOICE_CHANNEL_ID"],
                                   values["DISCORD_TAK_INT_OWNER_DISCORD_ID"], values["DISCORD_MEETING_CONTROL_CHANNEL_ID"])):
        raise ValueError("TAK INT requires voice recording, its Discord channel and owner, and mira-kontrolli.")
    values["DISCORD_TAK_INT_ENABLED"] = str(tak_int_enabled).lower()
    values["DISCORD_VOICE_NODE_BINARY"] = values["DISCORD_VOICE_NODE_BINARY"] or "node"
    values["MIRA_MEMORY_ENABLED"] = str(boolean(values["MIRA_MEMORY_ENABLED"] or "false", "MIRA_MEMORY_ENABLED")).lower()
    host_enabled = boolean(values["MIRA_HOST_ENABLED"] or "false", "MIRA_HOST_ENABLED")
    if host_enabled and not (enabled and values["MIRA_HOST_BOT_TOKEN"]):
        raise ValueError("MIRA_HOST_ENABLED requires the Discord assistant and the MIRA_HOST_BOT_TOKEN secret.")
    if host_enabled and not values["MIRA_HOST_OPENAI_API_KEY"]:
        raise ValueError("MIRA_HOST_ENABLED requires MIRA_HOST_OPENAI_API_KEY.")
    values["MIRA_HOST_ENABLED"] = str(host_enabled).lower()
    # Keep deployments consistent with the approved work meeting model.
    values["MIRA_HOST_MODEL"] = "gpt-realtime-2.1"
    values["GA_PERSONAL_ENABLED"] = str(boolean(values["GA_PERSONAL_ENABLED"] or "false", "GA_PERSONAL_ENABLED")).lower()
    values["KUJTESA_HOST_ENABLED"] = str(boolean(values["KUJTESA_HOST_ENABLED"] or "false", "KUJTESA_HOST_ENABLED")).lower()
    if values["KUJTESA_HOST_ENABLED"] == "true" and not values["KUJTESA_OPENAI_API_KEY"]:
        raise ValueError("KUJTESA_HOST_ENABLED requires KUJTESA_OPENAI_API_KEY.")
    if values["KUJTESA_HOST_ENABLED"] == "true":
        if values["GA_PERSONAL_ENABLED"] != "true":
            raise ValueError("KUJTESA_HOST_ENABLED requires GA_PERSONAL_ENABLED=true.")
        if len(values["GA_PERSONAL_DISCORD_BRIDGE_SECRET"]) < 32:
            raise ValueError("KUJTESA_HOST_ENABLED requires GA_PERSONAL_DISCORD_BRIDGE_SECRET with at least 32 characters.")
    values["KUJTESA_HOST_MODEL"] = values["KUJTESA_HOST_MODEL"] or "gpt-realtime-2.1-mini"
    values["KUJTESA_HOST_VOICE"] = values["KUJTESA_HOST_VOICE"] or "marin"
    values["DISCORD_ASSISTANT_ENABLED"] = str(enabled).lower()
    values["DISCORD_MESSAGE_CONTENT_ENABLED"] = str(boolean(values["DISCORD_MESSAGE_CONTENT_ENABLED"] or "true", "DISCORD_MESSAGE_CONTENT_ENABLED")).lower()
    values["DISCORD_AI_MODEL"] = values["DISCORD_AI_MODEL"] or "gpt-5.4-mini"
    values["DISCORD_AGENT_MODEL"] = values["DISCORD_AGENT_MODEL"] or "gpt-6-luna"
    timeout = values["DISCORD_AI_TIMEOUT_SECONDS"] or "45"
    if not timeout.isdigit() or not 1 <= int(timeout) <= 90:
        raise ValueError("DISCORD_AI_TIMEOUT_SECONDS must be between 1 and 90.")
    values["DISCORD_AI_TIMEOUT_SECONDS"] = timeout
    return values


def write_config(path: Path, values: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    # Replace our keys only. Quoted dotenv values preserve shell metacharacters,
    # dollar signs and backslashes; secrets are never interpolated into commands.
    lines = [line for line in lines if line.partition("=")[0].strip() not in KEYS]
    lines.extend(f"{key}={json.dumps(value, ensure_ascii=True)}" for key, value in values.items())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--env-file", type=Path, default=Path(__file__).resolve().parents[1] / ".env")
    args = parser.parse_args()
    if args.status:
        from dotenv import dotenv_values
        values = dotenv_values(args.env_file, interpolate=False)
        print(json.dumps({"enabled": values.get("DISCORD_ASSISTANT_ENABLED") == "true",
                          "guild_id": values.get("DISCORD_GUILD_ID")}))
        return 0
    try:
        source = dict(os.environ)
        if os.environ.get("PRIMEFLOW_ROOT") and args.env_file.is_file():
            from dotenv import dotenv_values
            existing = dotenv_values(args.env_file, interpolate=False)
            for key in (*KEYS, "OPENAI_API_KEY"):
                if not source.get(key) and existing.get(key):
                    source[key] = existing[key]
        # Public routing IDs survive runner checkouts alongside the independent
        # bot's private settings; its token is never copied into this config.
        private_path = Path(source.get('DISCORD_AI_AGENT_ENV_FILE', r'C:\PrimeFlowOps\MiraAIAgent\.env'))
        if private_path.exists():
            from dotenv import dotenv_values
            private = dotenv_values(private_path, interpolate=False)
            for key in ('DISCORD_AI_AGENT_VOICE_CHANNEL_ID', 'DISCORD_AI_AGENT_BOT_USER_ID', 'DISCORD_MEETING_CONTROL_CHANNEL_ID'):
                if not source.get(key) and private.get(key):
                    source[key] = private[key]
        planner_path = Path(source.get('DISCORD_PX_JAV_SHORT_ENV_FILE', r'C:\PrimeFlowOps\MiraPxJavShort\.env'))
        if planner_path.is_file():
            from dotenv import dotenv_values

            key = 'DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID'
            value = dotenv_values(planner_path, interpolate=False).get(key)
            if not source.get(key) and value:
                source[key] = value
        tak_int_path = Path(source.get('DISCORD_TAK_INT_ENV_FILE', r'C:\PrimeFlowOps\MiraTakimeInterne\.env'))
        if tak_int_path.is_file():
            from dotenv import dotenv_values

            private = dotenv_values(tak_int_path, interpolate=False)
            for key in ('DISCORD_TAK_INT_ENABLED', 'DISCORD_TAK_INT_VOICE_CHANNEL_ID', 'DISCORD_TAK_INT_OWNER_DISCORD_ID'):
                if not source.get(key) and private.get(key):
                    source[key] = private[key]
        values = build_config(source)
        write_config(args.env_file, values)
    except ValueError as exc:
        print(f"Discord configuration error: {exc}")
        return 1
    print("Discord configuration: " + ("enabled" if values["DISCORD_ASSISTANT_ENABLED"] == "true" else "disabled"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
