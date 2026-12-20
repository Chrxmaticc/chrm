"""Local storage for the chrm-local branch.

There is no dashboard or database here. One account runs from this computer:

* the Discord token comes from ``DISCORD_TOKEN`` (normally in ``.env``)
* saved settings, features and stats live in ``local.json`` next to this file

No token is ever written to ``local.json``. The record keeps the same shape the
old engine read from the dashboard (``discord_id``, ``is_active``, ``settings``),
so every cog saves through :mod:`core.api` without changes.
"""
from __future__ import annotations

import base64
import json
import os

FILE_NAME = "local.json"
TOKEN_ENV = "DISCORD_TOKEN"


def path() -> str:
    """Where the saved local record lives. ``CHRM_LOCAL_FILE`` overrides it."""
    return os.environ.get("CHRM_LOCAL_FILE") or FILE_NAME


def token() -> str:
    """The Discord account token from the environment / ``.env``."""
    return (os.environ.get(TOKEN_ENV) or "").strip()


def user_id_from_token(value: str) -> str:
    """Read the Discord account id from the start of a token, or return ``""``."""
    head = str(value or "").partition(".")[0]
    if not head:
        return ""
    padded = head + "=" * (-len(head) % 4)
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            decoded = decoder(padded.encode("ascii")).decode("ascii")
        except Exception:  # noqa: BLE001 - not a token this can decode
            continue
        if decoded.isdigit():
            return decoded
    return ""


def configured_user_id() -> str:
    """``DISCORD_ID`` if set, else the id inside the token, else ``local``."""
    raw = (os.environ.get("DISCORD_ID") or "").strip()
    if raw.isdigit():
        return raw
    return user_id_from_token(token()) or "local"


def _default_record() -> dict:
    return {
        "version": 1,
        "discord_id": configured_user_id(),
        "is_active": True,
        "settings": {},
    }


def read() -> dict:
    """Read ``local.json``. A missing or bad file starts a fresh record."""
    target = path()
    try:
        with open(target, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return _default_record()
    except (OSError, ValueError) as exc:
        print(f"[LOCAL] {target} unreadable ({exc}); starting a fresh one")
        return _default_record()
    if not isinstance(data, dict):
        print(f"[LOCAL] {target} is not a JSON object; starting a fresh one")
        return _default_record()
    if not isinstance(data.get("settings"), dict):
        data["settings"] = {}
    data.setdefault("is_active", True)
    data["discord_id"] = str(data.get("discord_id") or configured_user_id())
    return data


def write(record: dict) -> bool:
    """Write the whole record atomically. Returns False and logs on disk errors."""
    target = path()
    temporary = f"{target}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temporary, target)
        return True
    except OSError as exc:
        print(f"[LOCAL] could not write {target}: {type(exc).__name__}: {exc}")
        try:
            os.remove(temporary)
        except OSError:
            pass
        return False


def ensure() -> dict:
    """Create ``local.json`` on first run, then return the saved record."""
    target = path()
    record = read()
    if not os.path.isfile(target):
        write(record)
    return record


def bind_user(discord_id) -> bool:
    """Store the account id Discord gave us if the token could not be decoded."""
    value = str(discord_id or "").strip()
    if not value:
        return False
    record = read()
    if str(record.get("discord_id")) == value:
        return True
    record["discord_id"] = value
    return write(record)


def user_record() -> dict:
    """The engine's one account in the shape ``ChrmInstance`` reads."""
    record = ensure()
    return {
        "discord_id": str(record.get("discord_id") or "local"),
        "token": token(),
        "is_active": bool(record.get("is_active", True)),
        "settings": record.get("settings") or {},
    }


def users() -> list:
    """One local account; no token means there is nothing to start."""
    if not token():
        return []
    return [user_record()]


def get_user() -> dict:
    """The account record without the token."""
    record = ensure()
    return {
        "discord_id": str(record.get("discord_id") or "local"),
        "is_active": bool(record.get("is_active", True)),
        "settings": record.get("settings") or {},
    }


def patch(payload: dict) -> bool:
    """Apply a dashboard-style shallow update to ``local.json``."""
    if not isinstance(payload, dict):
        return False
    record = read()
    changed = False
    settings = payload.get("settings")
    if isinstance(settings, dict):
        record.setdefault("settings", {}).update(settings)
        changed = True
    if "is_active" in payload:
        record["is_active"] = bool(payload["is_active"])
        changed = True
    if not changed:
        return True
    return write(record)
