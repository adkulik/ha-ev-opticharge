"""Shared fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_home_assistant(request):
    """Let Home Assistant load the integration and keep stored data in memory.

    The recorder has to be set up before Home Assistant itself, so a test that
    wants one says so with the with_recorder mark.
    """
    if request.node.get_closest_marker("with_recorder"):
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")
    request.getfixturevalue("hass_storage")
