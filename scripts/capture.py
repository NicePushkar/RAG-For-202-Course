"""Save monitoring evidence from the local employee frontend."""

import os
from pathlib import Path
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

load_dotenv()
Path("evidence").mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport=dict(width=1300, height=910))
    page.goto("http://127.0.0.1:8000")
    page.fill("#user", "nwr-u024")
    page.fill("#pass", os.environ["DEMO_PASSWORD"])
    page.click("#login button")
    page.wait_for_selector(".tile")
    assert page.locator(".tile").count() == 8
    page.screenshot(path="evidence/monitoring.png", full_page=True)
    browser.close()
