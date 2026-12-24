"""Checks of the card in a real browser; run by hand, not part of the suite.

    PLAYWRIGHT_BROWSERS_PATH=... python tests/browser/check_card.py [repo root]

Needs Python Playwright with Chromium. Exits with 1 when a check fails.
"""

import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[2])
PORT = 8767


def slider(page):
    return page.evaluate(
        """() => {
            const root = window.cards.a.shadowRoot;
            return {
                value: root.querySelector('#oc-target').value,
                label: root.querySelector('.row.target .value').textContent,
            };
        }"""
    )


def drag(page, *values):
    """Drag the target slider of the first card through the values."""
    box = page.evaluate(
        """() => {
            const r = window.cards.a.shadowRoot
                .querySelector('#oc-target').getBoundingClientRect();
            return {x: r.x, y: r.y, w: r.width, h: r.height};
        }"""
    )

    def at(value):
        return box["x"] + 9 + (box["w"] - 18) * (value - 50) / 50

    y = box["y"] + box["h"] / 2
    page.mouse.move(at(values[0]), y)
    page.mouse.down()
    for value in values[1:]:
        page.mouse.move(at(value), y, steps=4)
    page.mouse.up()
    page.wait_for_timeout(300)


def main():
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(ROOT)
    )
    http.server.SimpleHTTPRequestHandler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    failures = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1760, "height": 620})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{PORT}/tests/browser/harness.html")
        page.wait_for_function("window.ready === true")

        drag(page, 80, 95, 80)
        page.evaluate(
            """() => {
                const hass = window.hassOf({});
                hass.states['x.charge_target'] = {
                    state: '65', attributes: {min: 50, max: 100, step: 5}};
                window.cards.a.hass = hass;
                window.calls.length = 0;
            }"""
        )
        page.wait_for_timeout(200)
        shown = slider(page)
        if shown != {"value": "65", "label": "65 %"}:
            failures.append(
                f"after a drag back to its start the slider should follow the "
                f"entity to 65, got {shown}"
            )

        drag(page, 65, 90)
        calls = page.evaluate("window.calls")
        expected = [
            ["number", "set_value", {"entity_id": "x.charge_target", "value": 90}]
        ]
        if calls != expected:
            failures.append(f"a drag to 90 should set 90 once, got {calls}")
        shown = slider(page)
        if shown != {"value": "90", "label": "90 %"}:
            failures.append(
                f"the slider should stay at the value just set, got {shown}"
            )
        if errors:
            failures.append(f"page errors: {errors}")
        browser.close()
    for failure in failures:
        print("FAIL:", failure)
    print("card checks:", "failed" if failures else "passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
