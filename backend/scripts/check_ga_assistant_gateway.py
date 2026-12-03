"""Read-only deploy probes for the local API gateway used by the GA assistant."""

import sys

import httpx

from app.config import settings
from app.services.ga_discord_mentions import bridge_secret


def main() -> None:
    with httpx.Client(base_url="http://127.0.0.1:18080", timeout=10, trust_env=False) as client:
        if settings.MCP_ASSISTANT_ENABLED:
            response = client.post(
                "/api/oauth/internal/session",
                json={"token": "deployment-readiness-probe"},
                headers={"X-MCP-Internal-Secret": settings.MCP_ASSISTANT_INTERNAL_SECRET or ""},
            )
            response.raise_for_status()
            if response.json().get("active") is not False:
                raise ValueError("Unexpected OAuth session response.")

        if settings.GA_DISCORD_MENTIONS_BOT_TOKEN and settings.DISCORD_GUILD_ID:
            response = client.get("/api/ga-discord-bot/context", headers={"X-GA-Mentions-Secret": bridge_secret()})
            response.raise_for_status()
            if response.json().get("guild_id") != settings.DISCORD_GUILD_ID:
                raise ValueError("Unexpected Discord mentions context.")
            print("discord_mentions_enabled")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as exc:
        sys.exit(f"GA assistant gateway: {exc.request.url.path} returned HTTP {exc.response.status_code}.")
    except (httpx.RequestError, ValueError) as exc:
        sys.exit(f"GA assistant gateway readiness failed ({type(exc).__name__}).")
