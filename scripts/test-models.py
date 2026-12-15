"""Browser test of the 3D model pages in docs/modele/ (built from foremka/www.py in the
private variants repository).

For every docs/modele/wariant-NN.html: the model loads within 60 s, the console stays clean,
nothing is fetched from another host, a mouse drag turns the model (also one that starts on the
title), the whole model is in view on a desktop, on a 390x844 phone and in a 360x340 frame as in a
Moodle page on a phone, where the title bar and the footer leave most of the frame to the model;
the GLB stays within 2.5 MB and its poster exists. With the GLB or the viewer script missing, or
without WebGL, a page shows its poster and the error message. The gallery
(docs/modele/index.html) must link all 18 pages and their posters.

Usage, on the WSL host (Chromium in the hermes container gets no WebGL context at all):
    QUARTO_CHROMIUM=~/.hermes/tools/playwright/chromium-1234/chrome-linux64/chrome \
    uv run --with playwright python scripts/test-models.py docs
The first WebGL context of a browser takes over a minute in WSL; the test warms it up once.
"""
import functools
import http.server
import os
import re
import sys
import threading
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

PORT = 8098
MAX_GLB = 2_500_000
WEBGL = "!!document.createElement('canvas').getContext('webgl2')"
docs = sys.argv[1] if len(sys.argv) > 1 else 'docs'
modele = os.path.join(docs, 'modele')
checks = failures = 0


def check(ok, what):
    global checks, failures
    checks += 1
    if not ok:
        failures += 1
        print('FAIL', what)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def watch(page):
    """Collects console errors and requests to other hosts."""
    seen = {'errors': [], 'foreign': []}
    page.on('console', lambda m: m.type == 'error' and seen['errors'].append(m.text))
    page.on('pageerror', lambda e: seen['errors'].append(str(e)))

    def request(r):
        u = urlparse(r.url)
        if u.scheme not in ('data', 'blob') and u.hostname != '127.0.0.1':
            seen['foreign'].append(r.url)
    page.on('request', request)
    return seen


def loaded(page, timeout=60000):
    try:
        page.wait_for_function("document.querySelector('model-viewer')?.loaded === true", timeout=timeout)
        return True
    except Exception:
        return False


# extent of the drawn model (opaque pixels) in model-viewer's own render, in pixels of that render
EXTENT = """async () => { const mv = document.querySelector('model-viewer');
  const bmp = await createImageBitmap(await mv.toBlob({idealAspect: false}));
  const c = new OffscreenCanvas(bmp.width, bmp.height), g = c.getContext('2d'); g.drawImage(bmp, 0, 0);
  const d = g.getImageData(0, 0, bmp.width, bmp.height).data; let x0 = bmp.width, y0 = bmp.height, x1 = -1, y1 = -1;
  for (let y = 0; y < bmp.height; y++) for (let x = 0; x < bmp.width; x++) if (d[(y * bmp.width + x) * 4 + 3] > 200) {
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  return [bmp.width, bmp.height, x0, y0, x1, y1]; }"""
SETTLE = """() => new Promise(done => setTimeout(() => { document.querySelector('model-viewer').jumpCameraToGoal();
  requestAnimationFrame(() => requestAnimationFrame(done)); }, 500))"""


def in_view(target, name, where):
    """No model pixel on the edge of the view once the camera has settled."""
    try:
        target.wait_for_function("document.querySelector('model-viewer')?.modelIsVisible === true", timeout=60000)
    except Exception:
        check(False, f'{name}: model drawn {where}')
        return
    # in software WebGL model-viewer lowers its render scale, and toBlob then returns only the top left part
    # of the frame, so the model seemed to touch the right and bottom edges; measure at full scale
    target.evaluate("customElements.get('model-viewer').minimumRenderScale = 1")
    target.evaluate(SETTLE)
    w, h, x0, y0, x1, y1 = target.evaluate(EXTENT)
    check(x1 > x0 and x0 > 1 and y0 > 1 and x1 < w - 2 and y1 < h - 2,
          f'{name}: whole model in view {where} (x {x0}-{x1} of {w}, y {y0}-{y1} of {h})')


def theta(page):
    return page.evaluate("document.querySelector('model-viewer').getCameraOrbit().theta")


def test_page(browser, name):
    slug = name[:-5]
    url = f'http://127.0.0.1:{PORT}/modele/{name}'
    page = browser.new_page(viewport={'width': 1280, 'height': 800})
    seen = watch(page)
    page.goto(url, wait_until='commit')
    ok = loaded(page)
    check(ok, f'{name}: model loaded within 60 s')
    if ok:
        in_view(page, name, 'on a 1280x800 desktop')  # before the drags turn the camera
        before = theta(page)
        page.mouse.move(640, 420)
        page.mouse.down()
        page.mouse.move(940, 420, steps=15)
        page.mouse.up()
        page.wait_for_timeout(600)
        check(abs(theta(page) - before) > 0.2, f'{name}: a 300 px mouse drag turns the model')
        box = page.locator('h1').bounding_box()
        before = theta(page)
        page.mouse.move(box['x'] + 20, box['y'] + box['height'] / 2)
        page.mouse.down()
        page.mouse.move(box['x'] + 320, box['y'] + box['height'] / 2, steps=15)
        page.mouse.up()
        page.wait_for_timeout(600)
        check(abs(theta(page) - before) > 0.2, f'{name}: a drag that starts on the title turns the model too')
        check(page.is_hidden('#blad'), f'{name}: no error message on a working page')
        check(page.evaluate("document.querySelector('model-viewer').getAttribute('touch-action')") == 'none',
              f'{name}: on its own page every touch drag turns the model')
    check(not seen['errors'], f'{name}: console errors {seen["errors"][:3]}')
    check(not seen['foreign'], f'{name}: requests to other hosts {seen["foreign"][:3]}')
    page.close()

    phone = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
    phone.goto(url, wait_until='commit')
    check(loaded(phone), f'{name}: model loaded on a phone view')
    width = phone.evaluate('document.documentElement.scrollWidth')
    check(width <= 390, f'{name}: no sideways scroll on a phone (scrollWidth {width})')
    in_view(phone, name, 'on a 390x844 phone')
    before = theta(phone)
    swipe(phone, 195, 450, dx=-150)
    check(abs(theta(phone) - before) > 0.2, f'{name}: a one-finger drag turns the model on a phone')
    phone.close()
    test_frame(browser, url, name)

    glb = os.path.join(modele, 'glb', slug + '.glb')
    size = os.path.getsize(glb) if os.path.isfile(glb) else None
    check(size is not None and size <= MAX_GLB, f'{name}: GLB present and <= {MAX_GLB} B ({size})')
    check(os.path.isfile(os.path.join(modele, 'plakaty', slug + '.jpg')), f'{name}: poster present')


def test_frame(browser, url, name):
    """The page in a 360x340 frame, as in a Moodle page on a phone."""
    host = browser.new_page(viewport={'width': 390, 'height': 600}, is_mobile=True, has_touch=True)
    seen = watch(host)
    host.set_content(f'<iframe src="{url}" style="width:360px;height:340px;border:0"></iframe>')
    frame = host.query_selector('iframe').content_frame()
    check(loaded(frame), f'{name}: model loaded in a frame')
    free, height = frame.evaluate("""() => [document.querySelector('footer').getBoundingClientRect().top
        - document.querySelector('header').getBoundingClientRect().bottom, innerHeight]""")
    check(free >= 0.55 * height, f'{name}: title bar and footer leave the frame to the model ({free} of {height} px)')
    check(frame.evaluate("document.getElementById('zrodla')?.open") is False, f'{name}: attribution folded in a frame')
    check(frame.evaluate("document.getElementById('wszystkie')?.target") == '_blank',
          f'{name}: the gallery link leaves the frame')
    check(frame.evaluate("document.querySelector('model-viewer').getAttribute('touch-action')") == 'pan-y',
          f'{name}: a vertical swipe in a frame scrolls the course page')
    in_view(frame, name, 'in a 360x340 frame')
    # a collapsed course section hides the frame; "Pełny ekran" or a wider column enlarges it
    resize(host, 0, 0)
    goal = frame.evaluate("document.querySelector('model-viewer').cameraOrbit")
    check('NaN' not in goal and 'Infinity' not in goal, f'{name}: a hidden frame leaves the camera alone ({goal})')
    resize(host, 1000, 700)
    check(frame.evaluate("document.getElementById('zrodla').open") is True
          and frame.evaluate("document.querySelector('footer').getBoundingClientRect().height") > 20,
          f'{name}: attribution shown again in a large frame')
    in_view(frame, name, 'after the frame grew to 1000x700')
    resize(host, 360, 340)
    check(frame.evaluate("document.getElementById('zrodla').open") is False, f'{name}: attribution folded again')
    in_view(frame, name, 'after the frame shrank back to 360x340')
    check(not seen['errors'], f'{name}: console errors in a frame {seen["errors"][:3]}')
    host.close()


def swipe(page, x, y, dx=0, dy=0, steps=12):
    """A one-finger drag as raw touch events (Input.synthesizeScrollGesture scrolls no page in this Chromium)."""
    cdp = page.context.new_cdp_session(page)
    for i in range(steps + 1):
        point = {'x': x + dx * i / steps, 'y': y + dy * i / steps}
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove' if i else 'touchStart', 'touchPoints': [point]})
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    page.wait_for_timeout(800)


def test_course_scroll(browser, name):
    """A frame inside a long course page must not trap the reader: a vertical swipe or the mouse wheel
    over it scrolls the course page, Ctrl + wheel zooms the model."""
    url = f'http://127.0.0.1:{PORT}/modele/{name}'
    course = ('<meta name="viewport" content="width=device-width">'
              f'<div style="height:200px"></div><iframe src="{url}" '
              'style="width:360px;height:340px;border:0;display:block"></iframe><div style="height:3000px"></div>')
    radius = "document.querySelector('model-viewer').getCameraOrbit().radius"
    for touch, (width, height) in ((True, (390, 700)), (False, (1280, 800))):
        host = browser.new_page(viewport={'width': width, 'height': height}, is_mobile=touch, has_touch=touch)
        host.set_content(course)
        frame = host.query_selector('iframe').content_frame()
        check(ok := loaded(frame), f'{name}: model loaded in a frame on a long course page')
        frame.evaluate(SETTLE) if ok else None  # the camera may still glide to the distance fitted on load
        before = frame.evaluate(radius) if ok else None
        if ok and touch:
            swipe(host, 180, 400, dy=-250)
            check(host.evaluate('scrollY') > 100, f'{name}: a vertical swipe over the frame scrolls the course page')
        elif ok:
            host.mouse.move(180, 370)
            host.mouse.wheel(0, 400)
            host.wait_for_timeout(800)
            check(host.evaluate('scrollY') > 100 and frame.evaluate(radius) == before,
                  f'{name}: the mouse wheel over the frame scrolls the course page, not the model')
            host.evaluate('scrollTo(0, 0)')  # the pointer is over the frame again
            host.keyboard.down('Control')
            host.mouse.wheel(0, -400)
            host.keyboard.up('Control')
            host.wait_for_timeout(800)
            check(frame.evaluate(radius) < before, f'{name}: Ctrl + wheel over the frame zooms the model')
        host.close()


def resize(host, width, height):
    host.evaluate(f"document.querySelector('iframe').style.cssText = 'width:{width}px;height:{height}px;border:0'")
    host.wait_for_timeout(800)


def shows_error(browser, name, what, block=None, text='Nie udało się', size=(1280, 720)):
    page = browser.new_page(viewport={'width': size[0], 'height': size[1]})
    if block:
        page.route(block, lambda route: route.abort())
    page.goto(f'http://127.0.0.1:{PORT}/modele/{name}', wait_until='commit')
    try:
        page.wait_for_selector('#blad', state='visible', timeout=30000)
        shown = True
    except Exception:
        shown = False
    check(shown and text in page.inner_text('#blad'), f'{name}: message with "{text}" shown {what}')
    try:  # a broken or missing picture still has a box, so wait for its pixels
        page.wait_for_function("(p => p?.complete && p.naturalWidth > 0)(document.getElementById('plakat'))",
                               timeout=30000)
        poster = page.is_visible('#plakat')
    except Exception:
        poster = False
    check(poster, f'{name}: poster shown {what}')
    if shown:
        width = page.evaluate("document.getElementById('blad').getBoundingClientRect().width")
        check(width >= min(0.8 * size[0], 400), f'{name}: the message is not squeezed {what} ({width:.0f} px)')
    page.close()


def test_gallery(pages):
    index = os.path.join(modele, 'index.html')
    check(os.path.isfile(index), 'gallery docs/modele/index.html exists')
    if not os.path.isfile(index):
        return
    text = open(index, encoding='utf-8').read()
    links = sorted(set(re.findall(r'href="(wariant-\d\d\.html)"', text)))
    check(len(links) == 18, f'gallery links 18 model pages, found {len(links)}')
    check(all(link in pages for link in links), 'every gallery link has its page')
    posters = set(re.findall(r'src="plakaty/(wariant-\d\d\.jpg)"', text))
    check(len(posters) == 18 and all(os.path.isfile(os.path.join(modele, 'plakaty', p)) for p in posters),
          'gallery shows 18 existing posters')


def main():
    pages = sorted(n for n in os.listdir(modele) if re.fullmatch(r'wariant-\d\d\.html', n)) \
        if os.path.isdir(modele) else []
    check(len(pages) == 18, f'18 model pages in {modele}, found {len(pages)}')
    test_gallery(pages)
    if pages:
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=docs))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ['QUARTO_CHROMIUM'],
                                        args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            warm = browser.new_page()
            check(warm.evaluate(WEBGL), 'browser gives a WebGL context')
            warm.close()
            for name in pages:
                test_page(browser, name)
            shows_error(browser, pages[0], 'when the model cannot be fetched', '**/*.glb')
            shows_error(browser, pages[0], 'when the viewer script cannot be fetched', '**/model-viewer.min.js')
            test_course_scroll(browser, pages[0])
            browser.close()
            plain = p.chromium.launch(executable_path=os.environ['QUARTO_CHROMIUM'],
                                      args=['--disable-webgl', '--disable-3d-apis', '--disable-gpu'])
            shows_error(plain, pages[0], 'without WebGL on a phone', text='WebGL', size=(360, 640))
            plain.close()
        srv.shutdown()
    print(f'test-models: {checks - failures}/{checks} ok')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
