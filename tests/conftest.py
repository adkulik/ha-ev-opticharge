"""Shared fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration under test."""


@pytest.fixture(autouse=True)
def auto_mock_storage(hass_storage):
    """Keep stored data in memory instead of on disk."""
