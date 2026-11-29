import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("RECALLSHIFT_TEST_URL", "http://127.0.0.1:3000")
passage = "B-tree indexes order keys, allowing a contiguous range scan."
prompt = "Why does a B-tree support range queries?"
answer = "The keys are sorted, so the range is contiguous."
username = "review-" + uuid4().hex
password = "local browser example password"

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel=os.getenv("RECALLSHIFT_CHROME_CHANNEL", "chrome"))
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def layout(*widths):
        for width in widths:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
        expect(page.get_by_role("heading", level=1)).to_be_visible()

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def link(name):
        return page.get_by_role("link", name=name, exact=True)

    page.goto(URL + "/knowledge/new")
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    assert "next=%2Fknowledge%2Fnew" in page.url
    layout(1440, 390, 320)
    button("Create account").click()
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password", exact=True).fill(password)
    button("Create account").click()
    expect(page.get_by_role("heading", name="Keep your recovery code")).to_be_visible()
    button("Continue").click()
    expect(page.get_by_role("heading", name="Plan your practice")).to_be_visible()
    page.get_by_label("Time zone").fill("Asia/Kolkata")
    button("Continue").click()

    expect(page.get_by_role("heading", name="Add a private note")).to_be_visible()
    layout(1440, 390, 320)
    page.get_by_label("Title").fill("B-tree")
    page.get_by_label("Passage", exact=True).fill(passage)
    button("Save note").focus()
    page.keyboard.press("Enter")
    page.get_by_label("Question", exact=True).fill(prompt)
    button("Approve for practice").click()
    expect(page.get_by_role("heading", name="Approved for practice")).to_be_visible()
    link("Open revision plan").click()
    button("Start revision").click()
    expect(page.get_by_role("heading", name=prompt)).to_be_focused()
    layout(1440, 390, 320)
    expect(page.get_by_text(passage, exact=True)).to_have_count(0)
    expect(button("Reveal reference")).to_be_disabled()
    page.get_by_label("Your answer").fill(answer)
    page.reload()
    expect(page.get_by_label("Your answer")).to_have_value(answer)

    button("Pause and save").click()
    link("Resume revision").click()
    expect(page.get_by_role("heading", name="Session paused")).to_be_visible()
    button("Resume session").click()
    expect(page.get_by_label("Your answer")).to_have_value(answer)
    button("Reveal reference").click()
    expect(page.locator("blockquote")).to_have_text(passage)

    def drop_response(route):
        response = route.fetch()
        assert response.ok
        route.abort("connectionreset")

    page.route("**/attempts", drop_response, times=1)
    button("Good").click()
    expect(button("Retry Good")).to_be_visible()
    button("Retry Good").click()
    expect(page.get_by_role("heading", name="Session results")).to_be_visible()
    expect(page.get_by_text("1 completed · Self-rated recall", exact=True)).to_be_visible()
    page.locator("summary").click()
    expect(page.get_by_text(answer, exact=True)).to_be_visible()
    expect(page.get_by_text("Next due", exact=False)).to_be_visible()
    layout(1440, 390, 320)

    page.goto(URL + "/dashboard")
    expect(page.get_by_text("Next review", exact=False)).to_be_visible()
    page.set_viewport_size({"width":1440,"height":900})
    layout(1440, 390, 320)
    page.get_by_role("button", name="Open navigation").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_be_hidden()
    expect(button("Open navigation")).to_be_focused()

    page.keyboard.press("Control+k")
    query = page.get_by_role("searchbox", name="Search terms or question")
    expect(query).to_be_focused()
    layout(1440, 390, 320)
    query.fill("contiguous")
    page.keyboard.press("Enter")
    expect(page.get_by_role("status").filter(has_text="1 shown · Keyword search")).to_be_visible()
    expect(page.get_by_role("link", name="B-tree", exact=False)).to_be_visible()

    page.goto(URL + "/settings")
    button("Sign out").click()
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    assert page.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('recallshift:')).length") == 0
    page.goto(URL + "/search")
    expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
    assert "next=%2Fsearch" in page.url
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password", exact=True).fill(password)
    button("Sign in").click()
    expect(page.get_by_role("searchbox", name="Search terms or question")).to_be_focused()
    assert not errors, errors

    wireframe = browser.new_page()
    wireframe.goto(Path("design/technical_knowledge_wireframes.html").resolve().as_uri())
    expect(wireframe.get_by_role("heading", name="Today’s revision")).to_be_visible()
    browser.close()

print("Browser journey passed at 1440, 390, and 320 px with reduced motion.")
