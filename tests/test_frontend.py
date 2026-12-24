"""Tests of serving the dashboard card."""

import json
import logging
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component

from custom_components.ev_opticharge import const
from tests.home import Home

VERSION = json.loads(Path("custom_components/ev_opticharge/manifest.json").read_text())[
    "version"
]
URL = "/ev_opticharge/ev-opticharge-card.js"


@pytest.fixture
async def home(hass, freezer):
    freezer.move_to("2026-01-15 12:00:00+00:00")
    assert await async_setup_component(hass, "frontend", {})
    home = Home(hass, freezer)
    await home.mock_services()
    return home


async def test_the_card_file_is_served(hass, home, hass_client):
    await home.setup()
    client = await hass_client()
    response = await client.get(URL)
    assert response.status == 200
    assert "javascript" in response.headers["Content-Type"]
    assert "ev-opticharge-card" in await response.text()


async def test_the_card_is_loaded_by_the_frontend_with_its_version(hass, home):
    await home.setup()
    assert f"{URL}?v={VERSION}" in hass.data[DATA_EXTRA_MODULE_URL].urls


async def test_a_second_entry_does_not_register_again(hass, home):
    target = "homeassistant.components.frontend.add_extra_js_url"
    with patch(target) as add:
        await home.setup()
        await home.setup({const.CONF_LIMIT_ENTITY: "number.other_charger_limit"})
    assert add.call_count == 1


async def test_setup_goes_on_when_the_card_cannot_be_registered(hass, home, caplog):
    target = "homeassistant.components.frontend.add_extra_js_url"
    with patch(target, side_effect=RuntimeError("no frontend")):
        entry = await home.setup()
    assert entry.state is ConfigEntryState.LOADED
    warnings = [
        record
        for record in caplog.records
        if record.levelno == logging.WARNING and "card" in record.message
    ]
    assert len(warnings) == 1


async def test_charging_control_starts_without_the_frontend(hass, freezer, caplog):
    freezer.move_to("2026-01-15 12:00:00+00:00")
    home = Home(hass, freezer)
    await home.mock_services()
    entry = await home.setup()
    assert entry.state is ConfigEntryState.LOADED
    assert "frontend" not in hass.config.components
    home.currents(20, 3)
    await home.advance(30)
    assert home.limits == [12]
    warnings = [
        record
        for record in caplog.records
        if record.levelno == logging.WARNING and "card" in record.message
    ]
    assert len(warnings) == 1
