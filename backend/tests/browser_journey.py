import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("RECALLSHIFT_TEST_URL", "http://127.0.0.1:3000")
ARTICLE = os.getenv("RECALLSHIFT_TEST_ARTICLE_URL", "https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API")
OUTPUT = os.getenv("RECALLSHIFT_SCREENSHOTS")

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel=os.getenv("RECALLSHIFT_CHROME_CHANNEL", "chrome"))
    page = browser.new_page(viewport={"width": 1440, "height": 950}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def layout():
        for width in (1440, 390, 320, 1440):
            page.set_viewport_size({"width": width, "height": 950})
            fits = page.evaluate("""() => ({
                width: innerWidth,
                scrollWidth: document.documentElement.scrollWidth,
                overflow: Array.from(document.querySelectorAll("body *")).filter((node) =>
                    node.getBoundingClientRect().right > innerWidth + 1).slice(0, 8).map((node) => node.className)
            })""")
            assert fits["scrollWidth"] <= width, (page.url, fits)
        expect(page.get_by_role("heading", level=1)).to_be_visible()

    def screenshot(name):
        if OUTPUT:
            page.screenshot(path=Path(OUTPUT) / (name + ".png"), full_page=True)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def link(name):
        return page.get_by_role("link", name=name, exact=True)

    def expect_revision(brief_text):
        expect(page.locator(".reading-document")).to_have_count(0)
        button("Read notes").click()
        expect(page.get_by_role("heading", name="In brief")).to_be_visible()
        expect(page.locator(".reading-document")).to_have_text(brief_text, use_inner_text=True)
        expect(page.get_by_role("textbox")).to_have_count(0)
        expect(button("Show source answer")).to_have_count(0)
        expect(button("Mark reviewed")).to_be_enabled()

    page.goto(URL + "/knowledge/new")
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    layout()
    button("Create account").click()
    page.get_by_label("Username").fill("reading-" + uuid4().hex)
    page.get_by_label("Password", exact=True).fill("local browser example password")
    button("Create account").click()
    expect(page.get_by_role("heading", name="Keep your recovery code")).to_be_visible()
    button("Continue").click()
    expect(page.get_by_role("heading", name="Set up your workspace")).to_be_visible()
    page.get_by_label("Time zone").fill("Asia/Kolkata")
    button("Continue").click()

    expect(page.get_by_role("heading", name="Add a source")).to_be_visible()
    layout()
    screenshot("capture")
    page.get_by_label("Article URL").fill(ARTICLE)
    expect(page.get_by_label("Title", exact=True)).to_have_count(0)
    button("Create digest").click()
    expect(button("Show answer")).to_be_visible(timeout=65_000)
    expect(page.locator(".reading-document")).to_have_count(0)
    button("Read notes").click()
    expect(page.get_by_role("heading", name="In brief")).to_be_visible(timeout=65_000)
    link("Open digest").click()
    expect(page.locator(".scheduled-source")).to_be_visible()
    article_path = page.url
    article_title = page.get_by_role("heading", level=1).inner_text()
    article_calendar = page.locator(".scheduled-source").get_attribute("href")
    expect(page.locator(".reading-section").first).to_be_visible()
    article_brief = page.locator(".reading-document").inner_text()
    expect(page.get_by_role("link", name=re.compile(r"^Passage \d+$"))).to_have_count(0)
    screenshot("digest")
    layout()
    link("Start Active Recall").click()
    expect_revision(article_brief)

    def import_design(title, passage):
        link("Add source").click()
        button("Paste text").click()
        page.get_by_label("Title", exact=True).fill(title)
        page.get_by_label("Source text", exact=True).fill(passage)
        button("Create digest").click()
        button("Read notes").click()
        expect(page.get_by_role("heading", name="In brief")).to_be_visible()

    import_design("Chat presence", "Redis stores online sessions in a hash. Each key expires after 60 seconds.")
    import_design("Seat reservations", "Redis stores seat holds in a sorted set. Each key expires after 5 minutes.")
    link("Explore connections").click()
    expect(page.get_by_role("heading", name="Knowledge graph")).to_be_visible()
    expect(page.get_by_role("region", name="Source comparison").get_by_role("heading", level=2)).to_be_visible(timeout=180_000)
    expect(page.get_by_role("region", name="Source comparison").get_by_role("link", name="Chat presence", exact=True).first).to_be_visible()
    expect(page.get_by_role("region", name="Related sources")).to_have_count(0)
    expect(page.locator(".graph-case")).to_have_count(2)
    expect(page.locator(".graph-setting summary").filter(has_text="Time to live")).to_be_visible()
    context = page.locator(".graph-source-context").first
    context.locator("summary").click()
    expect(context.locator("blockquote")).to_be_visible()
    context.locator("summary").click()
    layout()
    screenshot("comparison-desktop")
    page.set_viewport_size({"width": 390, "height": 850})
    screenshot("comparison-mobile")
    page.set_viewport_size({"width": 1440, "height": 950})
    button("Map").click()
    expect(page.locator(".graph-map")).to_be_visible()
    layout()
    screenshot("graph-desktop")
    page.set_viewport_size({"width": 390, "height": 850})
    screenshot("graph-mobile")
    page.set_viewport_size({"width": 1440, "height": 950})
    button("Compare").click()
    expect(page.locator(".graph-map")).to_have_count(0)
    link("Explore connections from Chat presence").click()
    expect(page.locator(".graph-case").last.get_by_role("link", name="Seat reservations")).to_be_visible()

    if os.getenv("RECALLSHIFT_TEST_LIVE_FORMATTER") == "1":
        page.goto(URL + "/settings")
        page.get_by_label(re.compile("Format revision notes with")).check()
        button("Save preferences").click()
        expect(page.get_by_text("Preferences saved.")).to_be_visible()
        with page.expect_response(lambda response: response.url.endswith("/digest/format"), timeout=60_000) as generation:
            page.goto(article_path)
        assert generation.value.ok, generation.value.text()
        formatted = generation.value.json()
        expect(page.locator(".reading-takeaway .source-quote")).to_have_text(formatted["takeaway"])
        formatted_brief = page.locator(".reading-document").inner_text()
        link("Start Active Recall").click()
        expect_revision(formatted_brief)
        screenshot("provider-revision")
        page.goto(URL + "/settings")
        page.get_by_label(re.compile("Format revision notes with")).uncheck()
        button("Save preferences").click()
        expect(page.get_by_text("Preferences saved.")).to_be_visible()

    page.goto(URL + article_calendar)
    expect(page.get_by_role("heading", name="Calendar", exact=True)).to_be_visible()
    calendar_event = page.get_by_role("button", name=re.compile(re.escape(article_title) + " at "))
    expect(calendar_event).to_be_visible()
    layout()
    screenshot("calendar")

    # Move the event within its day by about one hour, then verify it after reload.
    calendar_event.scroll_into_view_if_needed()
    before = calendar_event.get_attribute("aria-label")
    box = calendar_event.bounding_box()
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y - 60, steps=10)
    page.mouse.move(x, y - 60)
    page.mouse.up()
    expect(page.get_by_role("status").filter(has_text="moved to")).to_be_visible()
    after = calendar_event.get_attribute("aria-label")
    assert after != before
    page.reload()
    expect(calendar_event).to_have_attribute("aria-label", after)

    page.set_viewport_size({"width": 390, "height": 850})
    calendar_event.click()
    expect(page.get_by_role("dialog", name="Move review")).to_be_visible()
    page.get_by_label("Date", exact=True).fill(datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat())
    page.get_by_label("Time", exact=True).fill("00:00")
    button("Save time").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.set_viewport_size({"width": 1440, "height": 950})
    link("Revision").click()
    expect(page.get_by_text("1 source to review", exact=True)).to_be_visible()
    expect_revision(article_brief)
    layout()
    screenshot("revision")

    def drop_response(route):
        assert route.fetch().ok
        route.abort("connectionreset")

    page.route("**/reading-review", drop_response, times=1)
    button("Mark reviewed").click()
    expect(page.get_by_role("alert")).to_be_visible()
    button("Mark reviewed").click()
    expect(page.get_by_role("heading", name="You’re caught up")).to_be_visible()
    expect(page.get_by_text(re.compile("^Next review "))).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="You’re caught up")).to_be_visible()

    page.get_by_role("link", name="Settings", exact=True).click()
    button("Sign out").click()
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    assert not errors, errors
    browser.close()

print("Browser journey passed at 1440, 390, and 320 px with reduced motion.")
