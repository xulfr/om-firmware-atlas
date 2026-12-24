"""Exercise owner and developer journeys against a built Atlas served over HTTP."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import re
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright


class SiteHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def open_search(page):
    # A URL assertion passes when navigation commits; the deferred atlas.js binds "/" by DOMContentLoaded.
    page.wait_for_load_state("domcontentloaded")
    page.keyboard.press("/")


def owner_journey(page, base, phone):
    page.goto(base)
    finder = page.get_by_label("Find your camera")
    finder.fill("OM-5")
    matches = page.locator(".finder-results a:visible")
    expect(matches).to_have_count(2)
    finder.press("Enter")
    expect(page).to_have_url(base)
    finder.fill("E148")
    finder.press("Enter")
    expect(page).to_have_url(base + "views/cameras/om5-ii/")
    expect(page.locator("#primary-nav").get_by_text("My camera", exact=True)).to_have_attribute(
        "aria-current", "true")
    project = page.locator(".model-panel:has(> #caduceus-om5)")
    guide = project.get_by_role("link", name="Install guide")
    if phone:
        page.locator(".page-jumps").get_by_role("link", name="OMKit").click()
    expect(page.locator(".model-panel:has(> #omkit)").get_by_role("link", name="Install guide")).to_be_in_viewport()
    expect(project.get_by_role("link", name="Full project details")).to_have_attribute(
        "href", re.compile(r"caduceus-om5/#for-om5-ii$"))
    # Click the actual link with pointer hit testing. Do not fetch upstream.
    destination = guide.evaluate("a => a.href")
    page.route(destination, lambda route: route.fulfill(content_type="text/plain", body="Install guide"))
    guide.click()
    expect(page).to_have_url(destination)
    page.go_back()

    expect(project.get_by_role("img")).to_have_attribute("src", re.compile(r"picture-mode-look\.png$"))

    # One view shows at a time; a link into the other view opens it, and Back returns.
    install, research = page.locator("#install"), page.locator("#research")
    page.goto(base + "views/showcases/om5-ii/#omkit")
    expect(page).to_have_url(base + "views/cameras/om5-ii/#omkit")
    expect(research).to_be_hidden()
    page.locator(".view-switch").get_by_role("link", name="Research").click()
    expect(page).to_have_url(base + "views/cameras/om5-ii/#research")
    expect(research).to_be_visible()
    expect(install).to_be_hidden()
    page.go_back()
    expect(install).to_be_visible()
    page.goto(base + "views/research/om5-ii/#platform")
    expect(page).to_have_url(base + "views/cameras/om5-ii/#platform")
    expect(page.get_by_role("heading", name="Firmware and platform")).to_be_in_viewport()

    page.goto(base + "views/cameras/om5-ii/")
    open_search(page)
    search = page.get_by_role("searchbox", name="Search terms")
    expect(search).to_be_focused()
    search.fill("OM-5")
    expect(page.locator(".search-models article:visible")).to_have_count(2)
    search.press("Enter")
    expect(page).to_have_url(base + "views/cameras/om5-ii/")
    search.fill("uninstall")
    expect(page.locator(".search-answers article:visible")).to_have_count(1)
    search.press("Enter")
    expect(page).to_have_url(base + "going-back/")
    page.goto(base + "views/cameras/om5-ii/")
    open_search(page)
    search.fill("OM-5 Mark II")
    expect(page.locator(".search-models article:visible")).to_have_count(1)
    search.press("Enter")
    expect(page).to_have_url(base + "views/cameras/om5-ii/")

    page.goto(base + "views/cameras/om5/")
    expect(page.locator(".model-panel").get_by_text("Going back to stock")).to_be_visible()
    expect(page.locator("#in-development ~ p").get_by_role("link", name="Install guide")).to_have_count(0)
    expect(page.get_by_role("heading", name="In development")).to_be_visible()

    if phone:
        menu = page.locator("[data-menu-toggle]")
        menu.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#primary-nav a").first).to_be_focused()
        page.keyboard.press("Escape")
        expect(menu).to_be_focused()
        expect(menu).to_have_attribute("aria-expanded", "false")


def home_journey(page, base):
    page.goto(base)
    first = page.locator(".cam-caption:visible .cam-title")
    name = first.inner_text()
    page.get_by_role("button", name="OK, next screen").click()
    expect(page.locator(".cam-caption:visible")).to_have_count(1)
    expect(first).not_to_have_text(name)
    page.get_by_role("button", name="Previous screen").click()
    expect(first).to_have_text(name)

    finder = page.get_by_label("Find your camera")
    finder.fill("E-M1 Mark III")
    expect(page.locator(".map-pin.is-match")).to_have_count(1)
    finder.fill("")
    page.get_by_role("button", name="Velvia").click()
    expect(page.locator("[data-look-image]")).to_have_attribute("src", re.compile(r"forest6\.jpg$"))
    page.locator(".map-pin", has_text="PEN-F").click()
    expect(page).to_have_url(base + "views/cameras/pen-f/")

    # A colour scheme picked in the footer stays on the next page.
    page.get_by_role("button", name="Green").click()
    page.goto(base)
    expect(page.locator("html")).to_have_attribute("data-scheme", "green")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "The home page scrolls sideways"


def truepic_journey(page, base):
    page.goto(base + "views/cameras/")
    page.get_by_role("link", name="Browse cameras by TruePic generation").click()
    expect(page).to_have_url(base + "truepic-generations/")
    expect(page.get_by_role("heading", name="Cameras by TruePic generation")).to_be_visible()
    artwork = page.get_by_role("img", name=re.compile(r"^TruePic generations at a glance"))
    expect(artwork).to_be_visible()
    expect(artwork).to_have_js_property("naturalWidth", 1200)
    expect(page.locator("main").get_by_role("heading", level=2, name=re.compile(r"^TruePic "))).to_have_count(6)
    page.get_by_role("link", name="E-PM2", exact=True).click()
    expect(page).to_have_url(base + "views/cameras/epm2/")


def developer_journey(page, base, phone):
    page.goto(base + "views/evidence/om5-ii-v020-alpha1-owner/")
    if phone:
        page.locator("[data-menu-toggle]").click()
    page.locator("#primary-nav").get_by_role("link", name="Research").click()
    expect(page).to_have_url(base + "research/")
    expect(page.get_by_role("heading", name="What's new")).to_be_visible()
    page.goto(base + "knowledge/")
    expect(page).to_have_url(base + "research/#topics")
    page.locator(".explore-grid").get_by_role("link", name="Display and drawing").click()
    expect(page).to_have_url(base + "knowledge/subsystems/display/")
    expect(page.get_by_role("link", name="Drawing to the screen")).to_be_visible()

    page.goto(base + "research/")
    finder = page.get_by_label("Find your camera")
    finder.fill("E148")
    finder.press("Enter")
    expect(page).to_have_url(base + "views/cameras/om5-ii/#research")
    page.locator(".page-jumps:visible").get_by_role("link", name="Firmware and platform").click()
    expect(page).to_have_url(base + "views/cameras/om5-ii/#platform")
    page.goto(base + "views/firmware/om5-ii-1100/")
    expect(page).to_have_url(base + "views/cameras/om5-ii/#firmware-om5-ii-1100")

    open_search(page)
    search = page.get_by_role("searchbox", name="Search terms")
    search.press_sequentially("Ghidra MN103")
    page.wait_for_function("""() => {
        if (document.querySelector('.search-results article:not([hidden]) .search-kind')) return true;
        document.querySelector('#mkdocs-search-query').dispatchEvent(new KeyboardEvent('keyup'));
        return false;
    }""", polling=200)
    result = page.locator('.search-results article:not([hidden])').first
    expect(result.locator('.search-kind')).to_have_text('Project or tool')
    expect(result.get_by_role('link')).to_have_attribute('href', re.compile(r'views/projects/ghidra-mn103/'))

    page.goto(base + "views/evidence/")
    expect(page).to_have_url(base + "views/library/#tests")
    expect(page.get_by_text("Camera test · reported working", exact=False).first).to_be_visible()
    rows = page.locator("#library tbody tr:visible")
    page.locator("[data-filter-by=kind]").select_option("Claim")
    page.locator("[data-filter-by=camera]").select_option("OM-5 Mark II")
    expect(page.get_by_role("heading", name="Sources")).to_be_hidden()
    expect(rows.first).to_contain_text("OM-5 Mark II")
    page.locator("[data-filter-text]").fill("no such record")
    expect(rows).to_have_count(0)
    expect(page.locator("[data-filter-status]")).to_contain_text("Nothing matches")
    page.get_by_role("link", name="Use with AI").click()
    expect(page).to_have_url(base + "research-with-ai/")


def mods_journey(page, base):
    page.goto(base + "views/projects/#open-research-questions")
    expect(page).to_have_url(base + "views/research/questions/")
    page.goto(base + "views/projects/")
    expect(page).to_have_url(base + "views/mods/")
    cards = page.locator(".project-card:visible")
    everything = cards.count()
    page.locator("[data-filter-by=camera]").select_option("PEN E-PM2")
    expect(cards).to_have_count(1)
    assert everything > 10
    page.goto(base + "views/mods/features/")
    page.locator("[data-filter-by=camera]").select_option("OM-3")
    expect(page.get_by_role("heading", name="Focus stacking with more lenses")).to_be_visible()
    expect(page.get_by_role("heading", name="Infrared")).to_be_hidden()
    for path in ("views/mods/", "views/mods/features/", "views/whats-new/", "views/library/", "views/cameras/em5-iii/#research"):
        page.goto(base + path)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{path} scrolls sideways"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", help="Optional path to an existing Chromium binary")
    parser.add_argument("--browser-arg", action="append", default=[])
    args = parser.parse_args()
    site = Path(__file__).resolve().parents[1] / "site"
    if not (site / "index.html").exists():
        parser.error("Build the Atlas before running the browser checks.")
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(SiteHandler, directory=site)) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=args.executable, args=args.browser_arg)
                for width, height in ((1440, 900), (390, 844)):
                    page = browser.new_page(viewport={"width": width, "height": height})
                    owner_journey(page, f"http://127.0.0.1:{server.server_port}/", width == 390)
                    developer_journey(page, f"http://127.0.0.1:{server.server_port}/", width == 390)
                    truepic_journey(page, f"http://127.0.0.1:{server.server_port}/")
                    mods_journey(page, f"http://127.0.0.1:{server.server_port}/")
                    home_journey(page, f"http://127.0.0.1:{server.server_port}/")
                    print(f"Home, owner, mods, developer and TruePic journeys passed at {width} x {height}")
                browser.close()
        finally:
            server.shutdown()
