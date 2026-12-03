from email.utils import parseaddr


def is_blocked_recipient(value: str) -> bool:
    """Recognize the excluded Gmail mailbox, including Gmail aliases."""
    _, address = parseaddr(value.strip())
    local, _, domain = address.casefold().rpartition("@")
    return (
        domain in {"gmail.com", "googlemail.com"}
        and local.split("+", 1)[0].replace(".", "") == "130primexeu"
    )
