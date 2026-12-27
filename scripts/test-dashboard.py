#!/usr/bin/env python3
"""Exercise the inline dashboard against an isolated real server and browser."""
from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from disposable_server import disposable_server
from playwright.sync_api import expect, sync_playwright


def seed_overview(base: str, owner: str) -> None:
    """Give the documentation charts useful, entirely invented data."""
    for name, kind, tags in [
        ("Billing", "account", ["finance", "staging"]),
        ("Orders", "database", ["orders", "staging"]),
        ("Release artifacts", "s3", ["release", "storage"]),
        ("Session cache", "redis", ["orders", "cache"]),
        ("Package registry", "account", ["release", "build"]),
        ("Reports", "database", ["finance", "reports"]),
    ]:
        payload = {
            "name": name, "primary_secret": secrets.token_urlsafe(32),
            "item_type": "login" if kind == "account" else "secret",
            "template_type": kind, "tags": tags,
        }
        if kind == "account":
            payload["totp"] = {"secret": "JBSWY3DPEHPK3PXP"}
        req = Request(base + "/api/records", headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + owner,
        }, data=json.dumps(payload).encode())
        with build_opener(ProxyHandler({})).open(req, timeout=5) as response:
            assert response.status == 200


def exercise(base: str, owner: str, audit: str, screenshots: Path | None) -> None:
    marker = secrets.token_urlsafe(32)
    request = Request(base + "/api/records", headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + owner,
    }, data=json.dumps({
        "name": "Sample <b>record</b>", "primary_secret": marker,
        "fields": [{"key": "password", "label": "Secret", "value": "SyntheticHiddenValue"}],
    }).encode())
    with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
        assert response.status == 200
        record_id = json.load(response)["id"]
    delete_request = Request(base + "/api/records/" + record_id,
                             headers={"Authorization": "Bearer " + owner}, method="DELETE")
    with build_opener(ProxyHandler({})).open(delete_request, timeout=5) as response:
        assert json.load(response) == {"deleted": True}

    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1240, "height": 900}, locale="en-US")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: errors.append("unexpected destination")
                if owner in req.url or not req.url.startswith(base + "/") else None)
        page.clock.install()
        page.goto(base)
        login = page.locator("#accessToken")
        expect(login).to_be_focused()
        if screenshots:
            page.screenshot(path=str(screenshots / "login.png"))
        login.fill(audit)
        login.press("Enter")
        expect(page.locator("#accessError")).to_contain_text("Token rejected")
        expect(login).to_have_value("")
        login.fill(owner)
        login.press("Enter")
        expect(page.locator("#overviewCards")).to_contain_text("Vault records")
        expect(page.locator("#overviewFreshness")).to_contain_text("Updated")
        expect(page.locator("#setupPermissionsButton")).to_be_disabled()
        for tab in ("security", "audit", "ai", "records"):
            page.locator(f'button[data-tab="{tab}"]').click()
            expect(page.locator(f"#{tab}Freshness")).to_contain_text("Updated")
        expect(page.locator("#recordsTable")).to_be_hidden()
        page.locator("#trash summary").click()
        expect(page.locator("#trashTable")).to_contain_text("Sample <b>record</b>")
        page.get_by_role("button", name="Restore Sample <b>record</b>").click()
        expect(page.locator("#trashEmpty")).to_be_visible()
        expect(page.locator("#recordsTable")).to_contain_text("Sample <b>record</b>")
        edit = page.get_by_role("button", name="Edit permissions for Sample <b>record</b>")
        edit.click()
        expect(page.locator("#permTitle")).to_be_focused()
        expect(page.locator("#permAiAccess")).to_have_value("none")
        page.locator("#permAiAccess").select_option("metadata")
        page.locator("label[for=permHideSecret]").click()
        page.locator("#permSave").click()
        expect(page.locator("#recordsTable")).to_contain_text("AI: metadata")
        expect(edit).to_be_focused()
        edit.click()
        expect(page.locator("#permHideSecret")).to_be_checked()
        page.keyboard.press("Escape")
        expect(edit).to_be_focused()

        page.locator('button[data-tab="ai"]').click()
        expect(page.locator("#aiConfigRemove")).to_be_hidden()
        provider_key = secrets.token_urlsafe(24)
        page.locator("#aiConfigBase").fill("http://127.0.0.1:9797/v1")
        page.locator("#aiConfigKey").fill(provider_key)
        page.locator("#aiConfigSave").click()
        expect(page.locator("#aiStatus")).to_contain_text("Configured")
        expect(page.locator("#aiConfigKey")).to_have_value("")
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.locator("#aiConfigRemove").click()
        expect(page.locator("#aiTestSend")).to_be_enabled()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#aiConfigRemove").click()
        expect(page.locator("#aiStatus")).to_contain_text("Not configured")
        expect(page.locator("#aiTestSend")).to_be_disabled()
        expect(page.locator("#aiConfigRemove")).to_be_hidden()
        state = json.dumps(page.context.storage_state()) + page.content()
        assert all(value not in state for value in (owner, audit, marker, provider_key, "SyntheticHiddenValue"))
        assert page.evaluate("sessionStorage.length") == 0
        if screenshots:
            seed_overview(base, owner)
            page.locator('button[data-tab="overview"]').click()
            expect(page.locator("#overviewCards .value").first).to_have_text("7")
            expect(page.locator("#overviewFreshness")).to_contain_text("Updated")
            page.locator("#quickStartDismiss").click()
            page.clock.fast_forward(3000)
            expect(page.locator("#toast")).not_to_have_class("toast show")
            page.mouse.move(0, 0)
            page.screenshot(path=str(screenshots / "overview.png"), animations="disabled")
        page.get_by_role("button", name="Sign out").click()
        expect(login).to_be_visible()
        page.set_viewport_size({"width": 360, "height": 760})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if screenshots:
            page.screenshot(path=str(screenshots / "mobile.png"))
        login.fill(owner)
        login.press("Enter")
        expect(page.locator("#overviewCards")).to_contain_text("Vault records")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.clock.fast_forward(16 * 60 * 1000)
        expect(login).to_be_visible()
        browser.close()
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with disposable_server() as (base, owner, audit):
        exercise(base, owner, audit, args.screenshots)
    print("Dashboard login, access, tabs, restore, permissions, provider removal, redaction, mobile and expiry passed.")


if __name__ == "__main__":
    main()
