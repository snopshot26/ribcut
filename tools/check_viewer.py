"""Check the offline viewer with Playwright and its Chromium browser installed.

Run python tools/build.py, then python tools/check_viewer.py.
"""

import hashlib
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def swipe(page, dx, dy):
    """Exercise Chrome's native scroll handling, including pointer cancellation."""
    box = page.locator("canvas").bounding_box()
    session = page.context.new_cdp_session(page)
    for i in range(5):
        point = {"x": box["x"] + box["width"] / 2 + dx * i / 4,
                 "y": box["y"] + box["height"] / 2 + dy * i / 4}
        session.send("Input.dispatchTouchEvent",
                     {"type": "touchMove" if i else "touchStart", "touchPoints": [point]})
    session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    session.detach()


def download(page, selector, expected):
    with page.expect_download() as event:
        page.locator(selector).click()
    file = event.value
    assert file.suggested_filename == expected.name
    assert file.path().read_bytes() == expected.read_bytes(), expected


def check_viewer(browser, width, height):
    mobile = width <= 768
    page = browser.new_page(viewport={"width": width, "height": height},
                            is_mobile=mobile, has_touch=mobile, offline=True)
    errors = []
    page.on("pageerror", errors.append)
    page.goto((ROOT / "docs/index.html").as_uri())
    page.wait_for_function("""() => {
      const c = document.querySelector('canvas');
      return c.getContext('2d').getImageData(c.width/2, c.height/2, 1, 1).data[3] > 0;
    }""")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".controls").evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.locator("button, .downloads a, .plate a").evaluate_all(
        "els => els.every(el => el.offsetHeight >= 44 && el.offsetWidth >= 44)"
    )
    iso = page.get_by_role("button", name="Iso")
    expect(iso).to_have_attribute("aria-pressed", "true")
    if mobile:
        swipe(page, 80, 0)
    else:
        page.locator("canvas").press("ArrowRight")
    expect(iso).to_have_attribute("aria-pressed", "false")
    page.locator("canvas").press("Home")
    expect(iso).to_have_attribute("aria-pressed", "true")
    if mobile:
        swipe(page, 0, -90)
        page.wait_for_function("scrollY > 0")
        expect(iso).to_have_attribute("aria-pressed", "true")
    choice = page.get_by_role("button", name="Trial 03, bore diameter 4.30 mm")
    if mobile:
        choice.tap()
    else:
        choice.click()
    expect(choice).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("status")).to_have_text("Trial 03 / 03.stl")
    page.wait_for_function("document.querySelector('#stl').href.startsWith('blob:')")
    for ext in ("step", "stl"):
        download(page, "#" + ext, ROOT / "examples/trials" / ("03." + ext))
    layout = ROOT / "docs/layout.json"
    model = ROOT / "docs/bracket.3mf"
    for path in (layout, model):
        download(page, f'[download="{path.name}"]', path)
    plate = json.loads(layout.read_bytes())["plate"]
    assert plate["file"] == model.name, plate["file"]
    assert plate["sha256"] == hashlib.sha256(model.read_bytes()).hexdigest()
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for size in ((320, 568), (375, 667), (768, 1024), (1280, 900)):
            check_viewer(browser, *size)
            print(f"Viewer passed at {size[0]} × {size[1]}")
        browser.close()
