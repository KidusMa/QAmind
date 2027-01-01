"""Read a page the way a design describes it: every visible text, box and picture, with its place and its style.

Used by the runner only. A screenshot alone would lose the numbers, so both are taken in the same visit.
"""

import time
from pathlib import Path
from typing import Any

from app.agents.visual.units import PageCapture
from app.testing import execute
from app.testing.execute import Blocked, Failed, Target
from app.testing.script import Step, variables_in_text

_PHONE = 600  # up to this width, the page is opened as on a phone
_MAX_HEIGHT = 8000  # of the screenshot, in CSS pixels
_MAX_FONTS = 1000
_SECONDS = 120

# A font that arrives moves words a little on every first visit. That is left out, because it hides real jumps.
_WATCH = """window.__qamindMoves = []; window.__qamindFonts = [];
document.fonts.addEventListener('loadingdone', () => window.__qamindFonts.push(performance.now()));
new PerformanceObserver(list => { for (const e of list.getEntries()) if (!e.hadRecentInput)
  for (const s of e.sources) window.__qamindMoves.push([e.startTime, Math.max(
    Math.abs(s.currentRect.x - s.previousRect.x), Math.abs(s.currentRect.y - s.previousRect.y))])
}).observe({type: 'layout-shift', buffered: true})"""
_MOVED = """() => Math.max(0, ...window.__qamindMoves
  .filter(([at]) => !window.__qamindFonts.some(f => Math.abs(at - f) < 100)).map(([, far]) => far))"""

# The order of the units is the order in the document, which is mostly the order they are painted in.
_READ = r"""() => {
  const units = [], marked = [], canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1;
  const pen = canvas.getContext('2d', {willReadFrequently: true}), known = new Map();
  // Styles can hold any colour format, such as oklch(). Drawing one pixel turns all of them into RGB.
  const colour = value => {
    if (!known.has(value)) {
      pen.clearRect(0, 0, 1, 1); pen.fillStyle = '#000'; pen.fillStyle = value; pen.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = pen.getImageData(0, 0, 1, 1).data;
      known.set(value, a ? ['#' + [r, g, b].map(v => v.toString(16).padStart(2, '0')).join(''), a / 255] : [null, 0]);
    }
    return known.get(value);
  };
  const PICTURES = new Set(['svg', 'img', 'canvas', 'video', 'picture']);
  const FIELDS = new Set(['input', 'select', 'textarea']);
  const NOT_READ = new Set(['checkbox', 'radio', 'range', 'file', 'hidden', 'color']);
  const tag = el => el.localName;
  const firstFont = s => s.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '');
  const painted = s => colour(s.backgroundColor)[1] > 0 || s.backgroundImage !== 'none' || parseFloat(s.borderTopWidth) > 0;
  const inline = el => {
    const s = getComputedStyle(el);
    return tag(el) === 'br' || (s.display === 'inline' && !painted(s) && !PICTURES.has(tag(el)) && !FIELDS.has(tag(el))
      && !el.querySelector('svg,img,canvas,video,input,select,textarea,button'));
  };
  const place = r => ({x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height});
  const write = (el, s, words, box, alpha, ink) => {
    const lines = parseFloat(s.lineHeight), one = lines || box.h;
    const count = lines ? Math.max(1, Math.round(box.h / lines)) : 1, h = count * one;
    marked.push([units.length, el]);
    units.push({kind: 'text', name: tag(el), text: words.slice(0, 500), fill: ink[0], alpha: ink[1] * alpha,
      font: firstFont(s), wanted: firstFont(s), size: parseFloat(s.fontSize), weight: +s.fontWeight, line: lines || null, lines: count,
      tracking: parseFloat(s.letterSpacing) || 0, ...box, y: box.y + (box.h - h) / 2, h});
  };
  const field = (el, s, r, alpha) => {
    const type = tag(el) === 'input' ? el.type : tag(el);
    let words = tag(el) === 'select' ? (el.selectedOptions[0]?.text ?? '') : type === 'password' ? '•'.repeat(el.value.length) : el.value;
    let look = s;
    if (!words && el.placeholder) { words = el.placeholder; look = getComputedStyle(el, '::placeholder') }
    if (!words.trim()) return;
    pen.font = s.font;
    const side = n => parseFloat(s['padding' + n]) + parseFloat(s['border' + n + 'Width']);
    const w = Math.min(pen.measureText(words).width, r.width - side('Left') - side('Right'));
    const room = r.height - side('Top') - side('Bottom'), line = parseFloat(s.lineHeight) || Math.min(room, parseFloat(s.fontSize) * 1.2);
    const x = s.textAlign === 'center' || type === 'submit' || type === 'button' ? r.x + (r.width - w) / 2
      : s.textAlign === 'right' || s.textAlign === 'end' ? r.right - side('Right') - w : r.x + side('Left');
    const y = tag(el) === 'textarea' ? r.y + side('Top') : r.y + side('Top') + (room - line) / 2;
    write(el, s, words, {x: x + scrollX, y: y + scrollY, w, h: line}, alpha * parseFloat(look.opacity || 1), colour(look.color));
  };
  const walk = (el, alpha) => {
    if (units.length >= 4000 || ['script', 'style', 'noscript', 'template', 'iframe'].includes(tag(el))) return;
    const s = getComputedStyle(el), r = el.getBoundingClientRect();
    if (s.display === 'none') return;
    alpha *= parseFloat(s.opacity);
    if (alpha < 0.02) return;
    const hidden = s.visibility !== 'visible' || (s.display !== 'contents' && (r.width <= 1 || r.height <= 1));
    if (!hidden && el !== document.body && s.display !== 'contents') {
      if (PICTURES.has(tag(el))) {
        units.push({kind: 'picture', name: el.getAttribute('aria-label') || el.alt || tag(el), ...place(r)});
        return;
      }
      if (tag(el) === 'input' && (el.type === 'checkbox' || el.type === 'radio')) {
        units.push({kind: 'picture', name: el.type, ...place(r)});  // the browser draws it, so there is no style to read
        return;
      }
      const [fill, a] = colour(s.backgroundColor), border = parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== 'none'
        && parseFloat(s.borderLeftWidth) > 0;
      if (s.backgroundImage !== 'none' && !fill && !el.textContent.trim())
        units.push({kind: 'picture', name: tag(el), ...place(r)});
      else if ((fill || border || s.backgroundImage !== 'none') && !(tag(el) === 'input' && NOT_READ.has(el.type)))
        units.push({kind: 'box', name: tag(el), fill, alpha: a * alpha, picture: s.backgroundImage !== 'none',
          stroke: border ? colour(s.borderTopColor)[0] : null, radius: Math.min(parseFloat(s.borderTopLeftRadius) || 0,
          r.width / 2, r.height / 2), ...place(r)});
    }
    if (FIELDS.has(tag(el))) { if (!hidden && !NOT_READ.has(el.type)) field(el, s, r, alpha); return }
    let run = [];
    const flush = () => {
      if (!hidden && run.some(n => n.nodeType === 3 && n.data.trim())) {
        const range = document.createRange();
        range.setStartBefore(run[0]); range.setEndAfter(run.at(-1));
        const box = range.getBoundingClientRect(), words = run.map(n => n.textContent).join('').replace(/\s+/g, ' ').trim();
        const at = place(box), line = parseFloat(s.lineHeight);
        // Letters don't fill their lines evenly, so take the lines from the element when they are all it holds.
        if (line && !s.display.startsWith('inline') && !s.display.includes('flex') && !s.display.includes('grid')
          && run.length === (el.shadowRoot ?? el).childNodes.length) {
          const top = r.y + scrollY + parseFloat(s.paddingTop) + parseFloat(s.borderTopWidth);
          const room = r.height - (top - r.y - scrollY) - parseFloat(s.paddingBottom) - parseFloat(s.borderBottomWidth);
          if (Math.abs(room - Math.max(1, Math.round(box.height / line)) * line) < 1) { at.y = top; at.h = room }
        }
        if (box.width > 1 && box.height > 1)
          write(el, s, s.textTransform === 'uppercase' ? words.toUpperCase() : words, at, alpha, colour(s.color));
      } else for (const n of run) if (n.nodeType === 1) walk(n, alpha);
      run = [];
    };
    for (const n of (el.shadowRoot ?? el).childNodes) {
      if (n.nodeType === 3 || (n.nodeType === 1 && inline(n))) run.push(n);
      else if (n.nodeType === 1) { flush(); walk(n, alpha) }
    }
    flush();
  };
  walk(document.body, 1);
  for (const [n, el] of marked) el.setAttribute('data-qamind-unit', n);
  const root = document.documentElement;
  const behind = [document.body, root].map(e => colour(getComputedStyle(e).backgroundColor)[0]).find(Boolean) ?? '#ffffff';
  return {units, fill: behind, wide: root.scrollWidth, height: Math.max(root.scrollHeight, innerHeight)};
}"""


def capture(path: str, steps: list[Step], target: Target, width: int, height: int, file: Path) -> PageCapture:
    """Open a page at the size of the design. The screenshot goes to `file`, at twice the size."""
    from playwright.sync_api import Error, sync_playwright

    missing = sorted({v for s in steps for v in variables_in_text(s.line())} - target.variables.keys())
    if missing:
        raise Blocked(f"Set a value for {', '.join(missing)} under “Where tests run”.")
    base = execute.base_url(target.app_url, "the application")
    phone = width <= _PHONE
    with sync_playwright() as playwright:
        browser = execute.launch(playwright)
        try:
            context = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=2,
                is_mobile=phone,
                has_touch=phone,
                reduced_motion="reduce",
                accept_downloads=False,
            )
            context.set_default_timeout(10_000)
            context.set_default_navigation_timeout(30_000)
            context.route("**/*", execute.guard)
            context.add_init_script(_WATCH)
            page = context.new_page()
            page.on("dialog", lambda d: d.accept())
            deadline = time.monotonic() + _SECONDS
            for step in [Step("open", path), *steps]:
                if time.monotonic() > deadline:
                    raise Failed(f"Getting to the page took longer than {_SECONDS} seconds.")
                try:
                    execute.do(step, context.pages[-1], base, target.variables)
                except (Error, Failed) as exc:
                    text = execute.readable(exc.message) if isinstance(exc, Error) else str(exc)
                    raise Failed(f"The step “{step.line()}” didn't work. {text}") from None
            page = context.pages[-1]
            return _read(page, context, target, width, file)
        except Error as exc:
            raise Failed(execute.readable(exc.message)) from None
        finally:
            browser.close()


def _read(page, context, target: Target, width: int, file: Path) -> PageCapture:
    from playwright.sync_api import Error

    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Error:
        pass  # some pages never stop loading
    page.evaluate("document.fonts.ready.then(() => null)")
    page.wait_for_timeout(700)  # late content, and what it moves
    moved = page.evaluate(_MOVED)
    # Pictures that load when they come into view. Going back to the top is what a person sees first.
    page.evaluate(
        "async () => { const all = Math.min(document.documentElement.scrollHeight, 8000);"
        " for (let y = 0; y < all; y += innerHeight) { scrollTo(0, y); await new Promise(r => setTimeout(r, 60)) }"
        " scrollTo(0, 0); await new Promise(r => setTimeout(r, 200)) }"
    )
    found: dict[str, Any] = page.evaluate(_READ)
    _fonts(page, context, found["units"])
    shown = min(found["height"], _MAX_HEIGHT)
    page.screenshot(
        path=file, animations="disabled", caret="hide", full_page=True,
        clip={"x": 0, "y": 0, "width": width, "height": shown},
    )  # fmt: skip
    units = [u for u in found["units"] if u["y"] < shown]
    return PageCapture(
        **target.hide(
            found | {"width": width, "units": units, "height": shown, "moved": moved, "url": page.url}
        )
    )


def _fonts(page, context, units: list[dict[str, Any]]) -> None:
    """A style only names fonts it would like. The browser knows which one it drew with."""
    from playwright.sync_api import Error

    session = context.new_cdp_session(page)
    try:
        session.send("DOM.enable")
        session.send("CSS.enable")
        root = session.send("DOM.getDocument")["root"]["nodeId"]
        nodes = session.send("DOM.querySelectorAll", {"nodeId": root, "selector": "[data-qamind-unit]"})
        for node in nodes["nodeIds"][:_MAX_FONTS]:
            flat = session.send("DOM.getAttributes", {"nodeId": node})["attributes"]
            number = int(dict(zip(flat[::2], flat[1::2], strict=True))["data-qamind-unit"])
            used = session.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
            if used:
                units[number]["font"] = max(used, key=lambda f: f["glyphCount"])["familyName"]
    except Error:
        pass  # the names in the style are still there
    finally:
        session.detach()
