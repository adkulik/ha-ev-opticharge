"""Serves the dashboard card and has the frontend load it."""

from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD_FILE = "ev-opticharge-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE}"
DATA_REGISTERED = f"{DOMAIN}_card_registered"


async def async_register_card(hass: HomeAssistant) -> None:
    """Make the card available to dashboards, once per run."""
    if hass.data.get(DATA_REGISTERED):
        return
    hass.data[DATA_REGISTERED] = True
    # Imported here, so that a missing frontend is the caller's to handle.
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    integration = await async_get_integration(hass, DOMAIN)
    path = Path(__file__).parent / "frontend" / CARD_FILE
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=False)]
    )
    # The version makes browsers fetch the file again after an update.
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
