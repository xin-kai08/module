from pathlib import Path
import json, sys
from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()
with sync_playwright() as p:
    browser = p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1040, "height": 850})
    page.set_default_timeout(60000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto((root / "viewer.html").as_uri())
    page.wait_for_function("!pending")
    assert page.locator("#mesh").is_disabled()
    assert page.locator("#guard").is_disabled()
    assert not page.locator("#guard").is_checked()
    assert page.evaluate("()=>{gl.finish();return gl.getError()}") == 0
    before = page.evaluate("eye")
    page.click("#next")
    page.wait_for_function("!pending")
    assert page.evaluate("eye") != before
    page.locator("canvas").screenshot(path=str(root / "gs-only.png"))
    assert not errors, errors
    (root / "viewer-check.json").write_text(
        json.dumps(
            dict(
                webgl=True,
                mesh_disabled=True,
                guard_disabled=True,
                camera_navigation=True,
                errors=errors,
            ),
            indent=2,
        )
    )
    browser.close()
    print("GS-only viewer controls OK")
