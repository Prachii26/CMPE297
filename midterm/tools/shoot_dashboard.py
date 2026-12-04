"""Drive the demo in a real browser and screenshot the dashboard.

Needs Playwright with Chromium. It is not a project dependency; any venv that
has it works (this repo's was assignment3/_reference/.shotenv):

    <playwright-python> tools\\shoot_dashboard.py --out docs\\screenshots

The harness must already be running (`run.py`). The script types the demo
script into the dashboard's chat box, exactly as a viewer would, and saves a
screenshot at each primitive's moment.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8900"


def state() -> dict:
    with urllib.request.urlopen(BASE + "/api/state") as r:
        return json.load(r)


def wait(pred, timeout=30.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred(state()):
            return True
        time.sleep(0.3)
    raise TimeoutError("condition not met")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/screenshots")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE + "/", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)

        def say(text: str, settle: float = 2.5):
            page.fill("#text", text)
            page.press("#text", "Enter")
            page.wait_for_timeout(int(settle * 1000))

        def shot(name: str):
            page.wait_for_timeout(500)
            page.screenshot(path=str(out / f"{name}.png"))
            print("saved", name)

        n0 = len(state()["inbox"])
        say("hi", 0.6)
        shot("01_inbox")                                         # event just entered and claimed
        say("my name is Prachi", 1.5)
        say("remember that the midterm demo is on Friday", 1.5)
        say("note about cmpe297: the inbox has a single active worker", 2.0)
        shot("03_memory")
        say("remind me in 20 seconds to stretch", 1.0)
        say("check the build every 30 seconds", 2.0)
        shot("02_timers")
        say("what's the weather?", 2.5)
        say("email my notes to advisor@example.edu", 2.5)
        wait(lambda s: any(a["status"] == "pending" for a in s["approvals"]))
        shot("04_permissions_approval")
        page.click(".card .btn-approve")
        wait(lambda s: not any(a["status"] == "pending" for a in s["approvals"]))
        page.wait_for_timeout(2500)
        say("email my notes to advisor@example.edu in 30 seconds", 2.5)
        wait(lambda s: any(a["status"] == "pending" for a in s["approvals"]))
        shot("04_permissions_nested_approval")                  # the card lists both calls
        page.click(".card .btn-deny")
        wait(lambda s: not any(a["status"] == "pending" for a in s["approvals"]))
        page.wait_for_timeout(2000)
        say("delete everything", 2.5)
        shot("04_permissions_refusal")
        wait(lambda s: any(t["fire_count"] >= 1 for t in s["timers"]), 40)
        page.wait_for_timeout(2500)
        shot("05_outbox")
        say("what do you remember?", 3.0)
        shot("00_overview")
        print("page errors:", errors or "none")
        print("events this run:", len(state()["inbox"]) - n0)
        browser.close()


if __name__ == "__main__":
    main()
