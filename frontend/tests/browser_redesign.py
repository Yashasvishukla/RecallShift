"""UI-only regression against a running Next production build; no backend required.

Run: RECALLSHIFT_TEST_URL=http://127.0.0.1:3000 python frontend/tests/browser_redesign.py
"""
import os
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("RECALLSHIFT_TEST_URL", "http://127.0.0.1:3000")
SOURCE = "12345678-1234-1234-1234-123456789012"
OWNER = "87654321-1234-1234-1234-123456789012"
TITLE = "Caching and consistency across distributed services"
ME = {
    "id": OWNER, "username": "revision-test", "budget": 15, "timezone": "UTC",
    "ai_processing": False, "brief_provider": None, "formatter_provider": "openrouter",
    "formatter_name": "OpenRouter", "formatter_model": "", "review_time": "09:00",
}
ITEM = {"id": SOURCE, "title": TITLE, "kind": "text"}
REVIEW = {"count": 0, "due_at": None, "reviewed_at": None, "version": 1}
QUOTE = "Caches reduce repeated reads at the cost of potentially stale values."
DIGEST = {
    **ITEM, "brief": {"takeaway": QUOTE, "evidence": [{"quote": QUOTE, "ordinal": 0}], "sections": []},
    "revision": None, "can_format": False, "format_message": None, "review": REVIEW,
    "questions": [{"cue": "", "question": "What tradeoff does caching introduce?", "answer": QUOTE}],
}

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel=os.getenv("RECALLSHIFT_CHROME_CHANNEL", "chrome"))
    context = browser.new_context(reduced_motion="reduce")
    reviewed = False
    review_requests = []
    errors = []
    unexpected = []

    def api(route):
        global reviewed
        request = route.request
        path = urlsplit(request.url).path.removeprefix("/api")
        if path == "/me":
            result = ME
        elif path == "/reading/insights/unread":
            result = {"unread": 2}
        elif path == "/reading/queue":
            result = {"items": [] if reviewed else [ITEM], "due_count": 0 if reviewed else 1,
                      "source_count": 3, "next_due": None}
        elif path == f"/sources/{SOURCE}/digest":
            result = DIGEST
        elif path == "/reading/comparison/pair":
            result = {"pair": None, "indexing": False}
        elif path == f"/sources/{SOURCE}/reading-review" and request.method == "POST":
            review_requests.append(request.post_data_json)
            reviewed = True
            result = {**REVIEW, "count": 1, "version": 2}
        elif path == "/sources":
            result = [ITEM]
        else:
            unexpected.append(path)
            return route.fulfill(status=404, json={"detail": "Unexpected mock request"})
        route.fulfill(json=result)

    context.route("**/api/**", api)
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))

    def layout():
        for width in (1440, 1024, 920, 768, 390, 320):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (page.url, width)
            expect(page.get_by_role("navigation", name="Workspace")).to_be_visible()
        page.set_viewport_size({"width": 1440, "height": 900})

    page.goto(URL + "/dashboard")
    expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Today", exact=True)).to_have_attribute("aria-current", "page")
    expect(page.locator(".today-stats dd")).to_have_text(["1", "3", "Not scheduled"])
    expect(page.locator(".today-hero")).to_contain_text(TITLE)
    expect(page.get_by_role("link", name="Comparison inbox, 2 unread")).to_be_visible()
    layout()
    page.get_by_role("link", name="Continue revision").click()
    expect(page.get_by_role("region", name="Active Recall")).to_be_visible()
    page.get_by_role("button", name="Show answer").click()
    expect(page.get_by_role("region", name="Active Recall")).to_contain_text(QUOTE)
    page.get_by_role("button", name="Read notes").click()
    page.get_by_role("button", name="Mark reviewed").click()
    expect(page.locator(".today-stats dd").first).to_have_text("0")
    expect(page.get_by_role("heading", name="You’re caught up")).to_be_visible()
    assert review_requests == [{"version": 1, "revisit_tomorrow": False}]
    layout()

    page.get_by_role("link", name="Revision", exact=True).click()
    expect(page.get_by_role("heading", name="Revision", exact=True)).to_be_visible()
    expect(page.locator(".today-overview")).to_have_count(0)
    page.get_by_role("link", name="Search library").click()
    expect(page.get_by_role("heading", name="Library", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Library", exact=True)).to_have_attribute("aria-current", "page")
    expect(page.get_by_role("link", name=TITLE, exact=False)).to_be_visible()
    page.get_by_role("link", name="Search library").click()
    expect(page.locator("#library-query")).to_be_focused()
    layout()
    assert not errors, errors
    assert not unexpected, unexpected
    browser.close()
