"""Run with a local frontend and a disposable TEST_DATABASE_URL. No live AI or external articles."""
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from backend import reading
from backend.provider_settings import DEFAULT_OPENROUTER_MODEL
from backend.tests.test_knowledge_comparison import (
    CHAT, FEED, QUEUE, candidate, comparison, enable_formatter, learner, review, save,
)


def provider(_prompt, data, schema, *_args, **_kwargs):
    if schema is comparison.Decisions:
        passage = data["passages"][-1]
        first, _, reason = passage["text"].strip().partition(". ")
        mechanism = {"ordinal": passage["ordinal"], "text": first + ("." if reason else "")}
        choice = candidate(mechanism["text"], role="Deliver updates",
                           rationale={"ordinal": passage["ordinal"], "text": reason} if reason else None)
        return "mock", schema.model_validate({"decisions": [choice]})
    if schema is comparison.Comparison:
        pair = [d["id"] for d in data["decisions"] if "Kafka" not in d["mechanism"]]
        return "mock", schema.model_validate({"rows": [
            {"question": "How do clients receive live updates?", "decision_ids": pair},
        ]})
    if schema is comparison.EvidenceReview:
        sources = [cell["source"] for cell in data["rows"][0]["cells"]]
        return "mock", schema.model_validate({"reviews": [review(0, sources)]})
    assert schema is reading.ReadingNotes
    return "mock", schema.model_validate({"takeaway": 0, "sections": []})


def run(url, patch):
    patch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    patch.setenv("COOKIE_SECURE", "false")
    patch.setenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
    patch.setattr(reading, "verify_connection", lambda config: None)
    patch.delenv("QWEN_EMBEDDINGS_URL", raising=False)
    patch.setattr(comparison, "structured_response", provider)
    patch.setattr(reading, "structured_response", provider)
    client, _, _ = learner()
    chat = save(client, "Chat tutorial", CHAT)
    save(client, "Subscription feed", FEED)
    save(client, "Ingestion pipeline", QUEUE)
    enable_formatter(client, patch)

    def api(route):
        request = route.request
        target = urlsplit(request.url)
        path = target.path.removeprefix("/api")
        response = client.request(request.method, path, params=target.query, content=request.post_data,
                                  headers={"content-type": "application/json"})
        route.fulfill(status=response.status_code, content_type="application/json", body=response.content)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("RECALLSHIFT_CHROME_CHANNEL", "chrome"))
        context = browser.new_context(reduced_motion="reduce")
        context.route("**/api/**", api)
        page = context.new_page()
        def screenshot(name):
            if directory := os.getenv("RECALLSHIFT_SCREENSHOTS"):
                page.screenshot(path=Path(directory) / (name + ".png"), full_page=True)

        page.goto(url + "/settings")
        expect(page.get_by_text(DEFAULT_OPENROUTER_MODEL, exact=True)).to_be_visible()
        expect(page.get_by_label("Format revision notes with OpenRouter")).to_be_checked()
        page.get_by_role("button", name="Check OpenRouter connection").click()
        expect(page.get_by_text("OpenRouter accepted the key", exact=False)).to_be_visible()
        page.goto(url + "/revision/compare")
        expect(page.get_by_role("heading", name="No clear contrast yet")).to_be_visible()
        expect(page.get_by_role("checkbox")).to_have_count(0)
        page.get_by_role("button", name="Choose readings manually").press("Enter")
        page.get_by_role("button", name="Compare selected readings").click()
        summary = page.get_by_role("region", name="Comparison summary")
        expect(summary).to_contain_text("Delivery method")
        expect(summary).to_contain_text("1 with no clear detail")
        summary.get_by_role("button", name="Compare with OpenRouter").click()
        table = page.get_by_role("table")
        expect(table.locator("tbody tr")).to_have_count(1)
        expected = {"Chat tutorial": CHAT, "Subscription feed": FEED, "Ingestion pipeline": None}
        for index, header in enumerate(table.locator("thead th").all_inner_texts()[1:]):
            cell = table.locator("td").nth(index)
            text = expected[header.strip()]
            if text:
                expect(cell.locator(".design-mechanism")).to_have_text(text.split(". ")[0] + ".")
                expect(cell).to_contain_text(text.split(". ")[1])
            else:
                expect(cell.locator(".design-gap")).to_have_text("No supported detail")
        for width in (1440, 390, 320):
            page.set_viewport_size({"width": width, "height": 890})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            screenshot(f"comparison-{width}")
            if width < 768:
                expect(table.locator(".design-mobile-title")).to_have_count(3)
                assert page.locator(".design-table-scroll").evaluate("e => e.scrollWidth <= e.clientWidth")
        page.get_by_role("button", name="Test yourself").press("Enter")
        expect(summary).to_have_count(0)
        expect(table.locator(".design-mechanism")).to_have_count(0)
        page.get_by_role("button", name="Check answers").press("Enter")
        expect(table.locator(".design-mechanism")).to_have_count(2)
        cell = table.locator("td").filter(has_text="WebSocket")
        cell.locator("summary").click()
        with context.expect_page() as popup:
            cell.locator("details").get_by_role("link").first.click()
        original = popup.value
        expect(original.locator("#passage-0")).to_be_visible(timeout=15000)
        expect(original.locator("#passage-0")).to_have_text(CHAT)
        assert original.url == url + "/sources/" + chat + "#passage-0"
        page.get_by_role("button", name="Show all answers").click()
        expect(summary).to_be_visible()
        page.get_by_role("button", name="Change readings").click()
        page.get_by_role("checkbox").first.uncheck()
        expect(table).to_have_count(0)
        page.goto(url + "/revision/read/" + chat)
        expect(page.locator(".reading-document")).to_have_count(0)
        expect(page.locator(".reading-recall")).not_to_contain_text("participants exchange messages")
        page.get_by_role("button", name="Show answer").press("Enter")
        expect(page.locator(".reading-recall")).to_contain_text("participants exchange messages")
        screenshot("revision")
        page.get_by_role("button", name="Read notes").press("Enter")
        link = page.locator(".reading-takeaway a")
        expect(link).to_have_attribute("href", "/sources/" + chat + "#passage-0")
        expect(page.locator(".reading-takeaway .source-quote")).to_have_text(CHAT)
        multi = save(client, "Retries", "Workers retry only if the request is idempotent. Records expire after five days.")
        page.goto(url + "/revision/read/" + multi)
        page.get_by_role("button", name="Show answer").press("Enter")
        expect(page.locator(".reading-document")).to_have_count(0)
        page.get_by_role("button", name="Next question").press("Enter")
        expect(page.locator(".reading-recall")).not_to_contain_text("five days")
        page.get_by_role("button", name="Read notes").press("Enter")
        expect(page.locator(".reading-document")).to_contain_text("five days")
        page.get_by_role("button", name="Mark reviewed").press("Enter")
        expect(page.locator(".reading-review-footer")).to_contain_text("Next review")
        first = save(client, "Cached profiles", "Redis stores profiles in a hash. Each key expires after 1 minute.")
        second = save(client, "Cached orders", "Redis stores orders in a list. Each key expires after 60 seconds.")
        page.goto(url + "/graph?source=" + first)
        expect(page.locator(".graph-case .graph-choice")).to_have_text(["hash", "list"])
        shared = page.get_by_role("region", name="Shared choices")
        expect(shared).to_contain_text("Time to live")
        expect(shared.locator("summary")).to_contain_text("1 minute")
        expect(shared.locator(".graph-setting-evidence")).not_to_be_visible()
        shared.locator("summary").press("Enter")
        expect(shared.locator(".graph-setting-evidence")).to_be_visible()
        with context.expect_page() as graph_popup:
            page.get_by_role("link", name="Passage 1 · Cached orders", exact=True).first.click()
        expect(graph_popup.value.locator("#passage-0 mark")).to_have_text("Redis stores orders in a list.")
        assert "/sources/" + second + "?highlight=" in graph_popup.value.url
        screenshot("graph-reference")
        page.get_by_role("button", name="Map").press("Enter")
        expect(page.locator(".graph-map button")).to_contain_text("Storage structure")
        for width in (1440, 390, 320):
            page.set_viewport_size({"width": width, "height": 890})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            screenshot(f"graph-{width}")
        isolation = save(client, "Isolation", "Snapshot isolation is a technique for reading consistent versions.")
        save(client, "Write skew", "Snapshot isolation requires additional protection against write skew.")
        page.goto(url + "/graph")
        expect(page.get_by_role("region", name="Source comparison")).to_be_visible()
        expect(page.get_by_role("heading", name="No supported design contrast")).to_have_count(0)
        page.goto(url + "/graph?source=" + isolation)
        page.get_by_role("button", name="Find shared topics").press("Enter")
        expect(page.locator(".graph-topics mark")).to_have_count(2)
        expect(page.locator(".graph-topics")).to_contain_text("write skew")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        examples = Path(__file__).parents[2] / "docs" / "examples"
        checkout = (examples / "checkout.txt").read_text()
        lead, rest = checkout.split("\n\n", 1)
        constraint = "This approach requires enough worker capacity to drain the backlog."
        save(client, "Checkout pipeline", lead + " " + constraint + "\n\n" + rest)
        save(client, "Subscription feed pipeline", (examples / "feed.txt").read_text())
        save(client, "Most recent reading", "An unrelated reading on regional geology.")
        page.goto(url + "/graph")
        graph = page.get_by_role("region", name="Source comparison")
        expect(graph.get_by_role("heading", name="Kafka", exact=True)).to_be_visible()
        expect(graph.locator(".graph-choice")).to_have_text(["fan-out", "buffer"])
        expect(graph.locator(".graph-limit")).to_contain_text(constraint)
        expect(graph.locator(".graph-case")).to_have_count(2)
        setting = graph.locator(".graph-setting").filter(has_text="Partition key")
        setting.locator("summary").press("Enter")
        expect(setting.locator(".graph-setting-evidence")).to_contain_text("This keeps events for an order on the same partition.")
        for width in (1440, 390, 320):
            page.set_viewport_size({"width": width, "height": 940})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.evaluate("() => { document.activeElement?.blur(); window.scrollTo(0, 0); }")
            screenshot(f"graph-decisions-{width}")
        picker = page.get_by_label("Find a technology or reading")
        picker.select_option("topic=Redis")
        expect(graph.get_by_role("heading", name="Redis", exact=True)).to_be_visible()
        page.reload()
        expect(graph.get_by_role("heading", name="Redis", exact=True)).to_be_visible()
        picker.select_option("source=" + isolation)
        expect(page.get_by_role("heading", name="No supported design contrast")).to_be_visible()
        picker.select_option("")
        expect(graph.get_by_role("heading", name="Kafka", exact=True)).to_be_visible()
        browser.close()
        print("Verified comparison columns, gaps, links, selection reset and revision at desktop and mobile widths.")


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as patch:
        run(os.getenv("RECALLSHIFT_TEST_URL", "http://127.0.0.1:3000"), patch)
