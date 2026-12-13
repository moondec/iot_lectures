"""Posters and stills of the 3D model pages (modele/wariant-NN.html).

Poster: 1280x720 JPEG (quality 85) of the opening view, without the page overlay; the
gallery and the viewer show it until the model has loaded. With --stills, also three
1920x1080 PNG views for slides: -calosc (opening view), -plytka (close-up of the
breadboard corner, framed on variant 2) and -gora (from above).

Usage, on the WSL host (Chromium in the hermes container gets no WebGL context):
    QUARTO_CHROMIUM=~/.hermes/tools/playwright/chromium-1234/chrome-linux64/chrome \\
    uv run --with playwright python scripts/model-shots.py ROOT OUT_DIR [--stills] [NN ...]
ROOT is the folder that holds modele/ and assets/ (the repository or docs/).
"""
import functools
import http.server
import os
import re
import sys
import threading

from playwright.sync_api import sync_playwright

PORT = 8096
WEBGL = "!!document.createElement('canvas').getContext('webgl2')"
# the loading bar and the poster (the previous shot) can still be on screen when the model is first drawn
HIDE_OVERLAY = ('header, footer, #blad, #plakat { display: none !important; } '
                'model-viewer::part(default-progress-bar) { display: none !important; }')
CLOSE_UP = ('0.105m 0.01m -0.005m', '25deg 50deg 0.30m')


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def settle(page):
    """Waits until the model is drawn and the camera has stopped moving."""
    page.wait_for_function("document.querySelector('model-viewer')?.modelIsVisible === true", timeout=180000)
    page.evaluate("""() => new Promise(done => {
        const mv = document.querySelector('model-viewer');
        mv.jumpCameraToGoal();
        requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 400)));
    })""")


def aim(page, target, orbit):
    page.evaluate("([t, o]) => { const mv = document.querySelector('model-viewer'); mv.cameraTarget = t; mv.cameraOrbit = o; }",
                  [target, orbit])
    settle(page)


def shoot(browser, url, out, slug, stills):
    size = {'width': 1920, 'height': 1080} if stills else {'width': 1280, 'height': 720}
    page = browser.new_page(viewport=size)
    page.goto(url, wait_until='commit')
    page.wait_for_load_state('domcontentloaded', timeout=180000)
    page.add_style_tag(content=HIDE_OVERLAY)
    settle(page)
    if not stills:
        page.screenshot(path=os.path.join(out, slug + '.jpg'), type='jpeg', quality=85)
    else:
        start_target = page.evaluate("document.querySelector('model-viewer').getAttribute('camera-target')")
        start_orbit = page.evaluate("document.querySelector('model-viewer').getAttribute('camera-orbit')")
        page.screenshot(path=os.path.join(out, slug + '-calosc.png'))
        aim(page, *CLOSE_UP)
        page.screenshot(path=os.path.join(out, slug + '-plytka.png'))
        aim(page, start_target, '0deg 0deg ' + start_orbit.split()[-1])
        page.screenshot(path=os.path.join(out, slug + '-gora.png'))
    page.close()


def main():
    args = [a for a in sys.argv[1:] if a != '--stills']
    stills = '--stills' in sys.argv
    root, out, only = args[0], args[1], {f'{int(a):02d}' for a in args[2:]}
    os.makedirs(out, exist_ok=True)
    pages = sorted(n for n in os.listdir(os.path.join(root, 'modele')) if re.fullmatch(r'wariant-\d\d\.html', n))
    pages = [n for n in pages if not only or n[8:10] in only]
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ['QUARTO_CHROMIUM'],
                                    args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        warm = browser.new_page()
        if not warm.evaluate(WEBGL):
            raise SystemExit('no WebGL context: run on the WSL host, not in the container')
        warm.close()
        for name in pages:
            shoot(browser, f'http://127.0.0.1:{PORT}/modele/{name}', out, name[:-5], stills)
            print('shot', name)
        browser.close()
    srv.shutdown()


if __name__ == '__main__':
    main()
