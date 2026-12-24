from pathlib import Path
import json
from urllib.parse import urljoin, urlparse, unquote
from playwright.sync_api import sync_playwright

root = Path.cwd()
folder = root / "outputs/quality/showcase"
pagefile = folder / "index.html"
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    page = b.new_page(viewport={"width": 1100, "height": 850}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(pagefile.resolve().as_uri())
    page.wait_for_load_state("load")
    assert page.title() == "四組重建實驗"
    images = page.locator("img").evaluate_all(
        "(imgs)=>imgs.map(x=>({src:x.src,ok:x.complete&&x.naturalWidth>0}))"
    )
    assert len(images) >= 6 and all(i["ok"] for i in images), images
    links = page.locator("a").evaluate_all("(a)=>a.map(x=>x.href)")
    assert all(Path(unquote(urlparse(link).path)).is_file() for link in links), links
    assert not errors, errors
    page.screenshot(
        path=str(folder / "page.jpg"), full_page=True, type="jpeg", quality=75
    )
    (root / "outputs/quality/showcase-check.json").write_text(
        json.dumps(
            dict(
                title=page.title(),
                image_count=len(images),
                links_exist=True,
                page_errors=errors,
                transport="file:// local; no persistent server",
                screenshot="showcase/page.jpg",
            ),
            indent=2,
        )
        + "\n"
    )
    b.close()
print("Local showcase images, links and browser rendering OK")
