"""Private Discord channels PrimeFlow only writes to: their messages are never read or stored."""
from app.config import settings


def private_channel_ids() -> frozenset[str]:
    channel_id = (settings.GA_DISCORD_POST_CHANNEL_ID or "").strip()
    return frozenset({channel_id} if channel_id else ())


def is_private_channel(channel_id: object, parent_channel_id: object = None) -> bool:
    """True for the private channel itself and for threads inside it."""
    private = private_channel_ids()
    return bool(private) and any(
        value is not None and str(value) in private for value in (channel_id, parent_channel_id)
    )
