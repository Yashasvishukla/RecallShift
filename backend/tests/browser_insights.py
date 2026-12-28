"""Exercise URL capture, active recall and hourly delivery using a disposable database."""
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from backend import import_worker
from backend.tests.test_comparison_summary import STANDARD, EXCEPTION
from backend.tests.test_hourly_insights import FEED, ORDER, account, make_due, run
from backend.tests.test_knowledge_comparison import save
from backend.tests.test_source_grounding import process


def check(url, patch):
    patch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    patch.setenv("WORKER_DATABASE_URL", os.environ["TEST_WORKER_DATABASE_URL"])
    patch.setenv("COOKIE_SECURE", "false")
    patch.delenv("QWEN_EMBEDDINGS_URL", raising=False)
    article = ORDER + " Workers retry only if the request is idempotent."
    patch.setattr(import_worker, "fetch_page", lambda link: (
        article, link, b"<article><h1>Order processing</h1></article>"))
    client, owner = account()
    save(client, "Subscription feed", FEED)
    make_due(owner)
    assert run(owner) == 1

    def api(route):
        request = route.request
        target = urlsplit(request.url)
        path = target.path.removeprefix("/api")
        assert "My private answer" not in (request.post_data or "")
        response = client.request(request.method, path, params=target.query, content=request.post_data,
                                  headers={"content-type": "application/json"})
        if path == "/sources" and response.status_code == 202:
            process(2)
        route.fulfill(status=response.status_code, content_type="application/json", body=response.content)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("RECALLSHIFT_CHROME_CHANNEL", "chrome"))
        context = browser.new_context(reduced_motion="reduce")
        context.route("**/api/**", api)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def layouts(name):
            for width in (1440, 920, 780, 420, 390, 320):
                page.set_viewport_size({"width": width, "height": 930})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
                if (output := os.getenv("RECALLSHIFT_SCREENSHOTS")) and width in (1440, 390):
                    page.screenshot(path=Path(output) / f"{name}-{width}.png", full_page=True)

        page.goto(url + "/knowledge/new")
        page.get_by_label("Article URL").fill("https://example.org/orders")
        page.get_by_role("button", name="Create digest").click()
        expect(page.locator(".reading-takeaway")).to_contain_text(ORDER)
        expect(page.locator(".reading-recall")).to_have_count(0)
        page.get_by_role("link", name="Start Active Recall").click()
        practice = page.get_by_role("region", name="Active Recall")
        expect(practice).to_contain_text("During peak traffic")
        expect(page.get_by_role("link", name="Revision", exact=True).first).to_have_attribute("aria-current", "page")
        expect(page.locator("main")).not_to_contain_text("Kafka")
        layouts("active-recall")
        practice.get_by_role("textbox").fill("My private answer")
        practice.get_by_role("button", name="Show answer").press("Enter")
        expect(practice).to_contain_text("My private answer")
        expect(practice).to_contain_text(ORDER)
        expect(practice).not_to_contain_text(FEED)
        practice.get_by_role("checkbox").check()
        practice.get_by_role("button", name="Next question").click()
        expect(practice).not_to_contain_text("idempotent")
        expect(practice.get_by_role("textbox")).to_have_value("")
        practice.get_by_role("button", name="Show answer").click()
        practice.get_by_role("button", name="Retry selected (1)").click()
        expect(practice).to_contain_text("During peak traffic")
        expect(practice).not_to_contain_text("Kafka")
        practice.get_by_role("button", name="Read notes").click()
        expect(page.locator(".reading-document")).to_contain_text(ORDER)
        expect(page.locator(".reading-takeaway")).not_to_contain_text(FEED)
        pair = page.get_by_role("region", name="Two readings on Kafka")
        expect(pair.locator(".pair-side")).to_have_count(2)
        expect(pair.locator(".pair-value")).to_have_text(["buffer", "fan-out"])
        expect(pair).to_contain_text("During peak traffic")
        expect(pair).to_contain_text("because inventory workers drain them slowly.")
        expect(pair).to_contain_text("so that subscribers can consume events independently.")
        layouts("paired-notes")
        page.get_by_role("link", name="Open digest").click()
        page.get_by_role("link", name="Start Active Recall").click()
        expect(practice).to_be_visible()
        expect(page.get_by_role("link", name="Revision", exact=True).first).to_have_attribute("aria-current", "page")
        make_due(owner)
        assert run(owner) == 1
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        page.get_by_role("link", name="Comparison inbox, 1 unread").click()
        expect(page.locator(".pair-side")).to_have_count(2)
        expect(page.locator(".pair-value")).to_have_text(["buffer", "fan-out"])
        expect(page.locator(".insight")).to_contain_text("because inventory workers drain them slowly.")
        expect(page.locator(".insight")).to_contain_text("so that subscribers can consume events independently.")
        layouts("inbox")
        page.get_by_role("button", name="Test yourself").click()
        expect(page.locator(".insight")).not_to_contain_text("inventory workers")
        page.get_by_role("button", name="Check answers").click()
        with context.expect_page() as popup:
            page.get_by_role("link", name="Passage 1 · Order processing").click()
        expect(popup.value.locator("#passage-0")).to_have_text(article)
        expect(popup.value.locator("#passage-0 mark")).to_have_text(ORDER)
        page.get_by_role("button", name="Mark as read").click()
        expect(page.get_by_role("link", name="Comparison inbox, 0 unread")).to_be_visible()
        page.reload()
        expect(page.locator(".insight-read")).to_have_text("Read")
        for i in range(14):
            save(client, f"Tenant {i}", STANDARD)
        outlier = save(client, "Archive", "General observations. " * 95 + "\n\n" + EXCEPTION)
        page.get_by_role("link", name="Compare designs").click()
        expect(page.get_by_role("heading", name="Compare designs", exact=True)).to_be_visible()
        expect(page.get_by_label("First design", exact=True)).to_be_visible()
        expect(page.get_by_label("Second design", exact=True)).to_be_visible()
        expect(page.get_by_role("checkbox")).to_have_count(0)
        layouts("automatic-pair")
        page.get_by_role("button", name="Group comparison").press("Enter")
        page.get_by_role("button", name="Compare selected readings").click()
        summary = page.get_by_role("region", name="Comparison summary")
        expect(summary).to_contain_text("Across 15 readings")
        partitions = summary.locator("details").filter(has_text="Partitions per topic")
        expect(partitions.locator("summary")).to_contain_text("14 of 15")
        expect(partitions.locator("summary")).to_contain_text("Archive")
        expect(partitions.locator("blockquote").first).not_to_be_visible()
        layouts("group-summary")
        partitions.locator("summary").press("Enter")
        expect(partitions.locator("blockquote")).to_have_count(15)
        link = partitions.get_by_role("link", name="Archive", exact=False)
        with context.expect_page() as popup:
            link.click()
        popup.value.wait_for_url(url + "/sources/" + outlier + "#passage-*")
        assert popup.value.url.startswith(url + "/sources/" + outlier + "#passage-")
        expect(popup.value.locator("#" + popup.value.url.split("#")[1])).to_contain_text("48 partitions")
        page.get_by_role("button", name="Change readings").click()
        page.get_by_role("button", name="Clear selection").click()
        expect(summary).to_have_count(0)
        lines = [f"Shard {i} handles messages from region {i}." for i in range(42)]
        expanded = save(client, "Regional routing", "\n".join("- " + line for line in lines))
        page.goto(url + "/sources/" + expanded)
        expect(page.locator(".reading-takeaway")).to_be_visible()
        expect(page.locator(".paired-use")).to_have_count(0)
        for toggle in page.locator(".reading-more summary").all():
            toggle.press("Enter")
        page.get_by_text("Further details in source order", exact=False).press("Enter")
        more = page.get_by_role("button", name="Show ", exact=False).filter(has_text="remaining")
        for remaining in (20, 12, 4):
            expect(more).to_contain_text(f"{remaining} remaining")
            more.press("Enter")
        expect(page.locator(".reading-document .source-quote")).to_have_count(len(lines))
        layouts("revision-detail")
        rendered = page.locator(".reading-document .source-quote").all_inner_texts()
        assert sorted(rendered) == sorted(lines), set(rendered) ^ set(lines)
        folder = Path(__file__).parents[2] / "docs" / "examples"
        save(client, "Subscription feed", (folder / "feed.txt").read_text())
        demo = save(client, "Order processing", (folder / "checkout.txt").read_text())
        page.goto(url + "/sources/" + demo)
        expect(pair.locator(".pair-value")).to_have_text(["buffer", "fan-out"])
        expect(pair.locator(".pair-detail")).to_have_count(2)
        layouts("design-review")
        pair.locator(".pair-detail summary").last.press("Enter")
        expect(pair.locator(".pair-detail").last).to_contain_text("author_id")
        pair.get_by_role("button", name="Test yourself").press("Enter")
        expect(pair).not_to_contain_text("author_id")
        expect(pair).not_to_contain_text("tenant")
        assert not errors, errors
        browser.close()
        print("Verified Active Recall, retry, comparison inbox, source evidence and read state.")


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as patch:
        check(os.getenv("RECALLSHIFT_TEST_URL", "http://127.0.0.1:3000"), patch)
