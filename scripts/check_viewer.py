"""Browser smoke test with camera motion, mesh collision and reset."""

from pathlib import Path
from playwright.sync_api import sync_playwright
import json, sys

out = Path(sys.argv[1])
with sync_playwright() as p:
    b = p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page = b.new_page(viewport={"width": 1040, "height": 850})
    page.set_default_timeout(60000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto((out / "viewer.html").resolve().as_uri())
    print(errors, flush=True)

    def check():
        page.wait_for_function("!pending")
        assert page.evaluate("()=>{gl.finish();return gl.getError()}") == 0
        return page.evaluate("eye")

    c = check()
    assert page.evaluate("pose.options.length") == len(
        json.loads((out / "cameras.json").read_text())
    )
    canvas = page.locator("canvas")
    canvas.screenshot(path=str(out / "splat.png"))
    page.click("#mesh")
    assert check() == c
    canvas.screenshot(path=str(out / "tsdf.png"))
    page.mouse.move(500, 420)
    page.mouse.down()
    page.mouse.move(570, 440)
    page.mouse.up()
    page.mouse.wheel(0, -250)
    page.wait_for_timeout(300)
    assert check() == c and page.evaluate("zoom>1 && x!==0")
    assert page.evaluate("""()=>{const a=vertex(faces[0]),b=vertex(faces[1]),c=vertex(faces[2]);
    const center=a.map((v,i)=>(v+b[i]+c[i])/3);
    return hit(center)&&blockedPath(add(center,X,-2*radius),add(center,X,2*radius))}""")
    page.uncheck("#guard")
    page.keyboard.down("w")
    page.wait_for_timeout(400)
    page.keyboard.up("w")
    assert check() != c
    page.keyboard.press("r")
    assert check() == c
    page.click("#next")
    assert check() != c
    page.click("#gs")
    check()
    assert not errors, errors
    print("WebGL and controls OK")
    b.close()
