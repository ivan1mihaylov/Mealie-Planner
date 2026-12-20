"""Diagnostics for Mealie Planner: Settings → Devices & services → ⋮ → Download diagnostics.

What an issue report needs - the settings without the Mealie token or the AI
key, how many recipes and offers there are, how each shop's sources answered
the last time they were read, and whether Mealie answers about the foods at
home - without the recipes, the offers or the plans themselves.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_AI_KEY, CONF_MEALIE_TOKEN

TO_REDACT = {CONF_MEALIE_TOKEN, CONF_AI_KEY}
REDACTED = "**REDACTED**"


def _redact(settings: dict[str, Any]) -> dict[str, Any]:
    return {
        key: REDACTED if key in TO_REDACT and value else value
        for key, value in settings.items()
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return what is worth attaching to an issue."""
    service = entry.runtime_data
    today = service.today()
    current = service.book.current(today)

    return {
        "entry": {
            "data": _redact(dict(entry.data)),
            "options": dict(entry.options),
        },
        "mode": service.mode,
        "ai": service.ai is not None,
        "recipes": len(service.recipes.recipes),
        "offers": {
            "current": dict(Counter(offer.get("chain") for offer in current)),
            "stored": len(service.book.offers),
            "ai_tokens": dict(service.book.usage),
        },
        "sources": service.book.status(),
        "last_refresh": service.last_refresh,
        "on_hand": {
            "foods": len(service.on_hand),
            "read": service.on_hand_read.isoformat() if service.on_hand_read else None,
            "error": service.on_hand_error,
        },
        "rules": len(service.settings.get("rules") or []),
        "weeks_with_drafts": len(service.drafts),
        "homebasket_lists": service.lists_info()["available"],
    }
