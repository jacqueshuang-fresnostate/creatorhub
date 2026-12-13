"""Run after npm run build:ui with Chrome: .venv/bin/python -B tests/workbench_controls.py"""

import asyncio
import os
import re
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote, urlsplit

from fastapi import Request
from patchright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app/web"
ORIGIN = "http://workbench.test"


def workspace_html():
    """Render the real page template with a fake gateway and no runtime or database."""
    app = SimpleNamespace(runtime=SimpleNamespace(WEB_DIR=WEB))
    with patch.dict("sys.modules", {"app": app}), patch.dict(os.environ, {"JHUB_WORKSPACE": "1"}):
        page = run_path(str(ROOT / "app/api/pages.py"))
        request = Request({"type": "http", "headers": [
            (b"x-jhub-identity", quote('演示 <编辑> & "账号"').encode()),
            (b"x-jhub-role", b"owner"),
            (b"x-jhub-view", b"0" * 24),
        ]})
        response = asyncio.run(page["index"](request))
    return re.sub(r"\?v=\d+", "", response.body.decode())


def demo(route, source=None):
    """Serve the built workbench and its demo data in memory. Deny all network access."""
    url = urlsplit(route.request.url)
    if url.hostname != "workbench.test" or url.path.startswith("/api/") or ".." in url.path:
        return route.abort()
    if url.path == "/":
        html = source or (WEB / "index.html").read_text(encoding="utf-8")
        html = html.replace("<html ", '<html data-preview="true" ', 1)
        html = html.replace('<script src="/static/submissions.js"></script>', "")
        html = html.replace('<script src="/static/app.js">', '<script src="/demo-api.js"></script><script src="/static/app.js">')
        return route.fulfill(body=html, content_type="text/html; charset=utf-8")
    path = {
        "/demo-api.js": ROOT / "preview/demo-api.js",
        "/announcements.json": ROOT / "app/announcements.json",
    }.get(url.path, WEB / url.path.removeprefix("/static").lstrip("/"))
    return route.fulfill(path=path) if path.is_file() else route.abort()


def navigate(page, section):
    toggle = page.locator("#nav-toggle")
    if toggle.is_visible():
        toggle.click()
    page.locator(f'.navitem[data-tab="{section}"]').click()


def shell_controls(page, mobile):
    expect(page.locator("html")).to_have_attribute("data-theme", "dark" if mobile else "light")
    if mobile:
        page.locator("#nav-toggle").click()
    sidebar = page.locator("#main-sidebar")
    expect(sidebar.locator('a[href^="https://github.com/"]')).to_have_count(0)
    expect(sidebar.locator('a[href="/member"] bdi')).to_have_text('演示 <编辑> & "账号"')
    expect(sidebar.locator('a[href="/member/team"]')).to_be_in_viewport()
    expect(sidebar.locator('a[href="/member"]')).to_be_in_viewport()
    if mobile:
        page.locator("#nav-close").click()
    else:
        page.locator("#rail-toggle").click()
        expect(sidebar.get_by_role("link", name="团队管理")).to_be_in_viewport()
        page.locator("#rail-toggle").click()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def monitor_controls(page):
    navigate(page, "monitors")
    page.locator("#mon-table button").first.wait_for()
    page.locator("#wb-create").click()
    sheet = page.get_by_role("dialog", name="新建主页作品监控")
    sheet.locator("details.wb-optional:visible > summary").click()
    group = sheet.get_by_role("combobox", name="选择或新建分组")
    stored = page.locator("#t-group")
    group.fill("示例")
    group.press("ArrowDown")
    option = sheet.get_by_role("option", name="示例分组", exact=True)
    expect(group).to_have_attribute("aria-activedescendant", option.get_attribute("id"))
    group.press("Enter")
    expect(stored).to_have_value("示例分组")

    # Send real composition events to Chromium. Confirming the IME must not
    # commit the group or interpret a delimiter as a complete tag.
    ime = page.context.new_cdp_session(page)
    group.fill("")
    ime.send("Input.imeSetComposition", {"text": "fen", "selectionStart": 3, "selectionEnd": 3})
    group.press("Enter")
    expect(stored).to_have_value("示例分组")
    ime.send("Input.insertText", {"text": "新节目"})
    expect(sheet.get_by_role("option")).to_have_accessible_name("新建分组“新节目”")
    group.press("ArrowDown")
    group.press("Enter")
    expect(stored).to_have_value("新节目")
    group.fill("取消修改")
    group.press("Escape")
    expect(group).to_have_value("新节目")
    group.fill("直接录入")
    group.press("Tab")
    expect(stored).to_have_value("直接录入")
    group.fill("")
    group.press("Enter")
    expect(stored).to_have_value("")
    tags = sheet.get_by_role("combobox", name="选择或新建标签")
    tags.focus()
    ime.send("Input.imeSetComposition", {"text": "lv，", "selectionStart": 3, "selectionEnd": 3})
    expect(page.locator("#t-tags")).to_have_value("")
    ime.send("Input.insertText", {"text": "旅行，"})
    expect(page.locator("#t-tags")).to_have_value("旅行")
    ime.detach()

    trigger = sheet.get_by_role("button", name="检查频率 每 5 分钟", exact=True)
    expect(trigger).to_have_attribute("aria-describedby", "t-interval-help")
    trigger.press("ArrowDown")
    expect(sheet.get_by_role("option", selected=True, name="每 5 分钟")).to_be_focused()
    page.keyboard.press("Home")
    page.keyboard.press("Enter")
    expect(sheet.get_by_role("button", name="检查频率 每 1 秒", exact=True)).to_be_focused()
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()


def calendar_and_filters(page):
    navigate(page, "publish")
    page.get_by_role("tab", name="单号精细发布", exact=True).click()
    date = page.locator("#pub-when").locator("..").locator(".dt-trg")
    date.press("Enter")
    today = page.locator('.dt-day[aria-current="date"]')
    expect(today).to_be_focused()
    day = 2 if today.get_attribute("data-d") == "1" else 1
    page.keyboard.press("Home")
    if day == 2:
        page.keyboard.press("ArrowRight")
    chosen = page.locator(f'.dt-day[data-d="{day}"]')
    expect(chosen).to_have_attribute("tabindex", "0")
    page.keyboard.press("Enter")
    expect(chosen).to_have_attribute("aria-pressed", "true")
    expect(today).to_have_attribute("aria-pressed", "false")
    page.locator('.dt-panel [data-act="ok"]').click()
    value = page.locator("#pub-when").input_value().replace("T", " ")
    assert value and value.split()[0].endswith(f"-{day:02}")
    expect(date).to_have_accessible_name(f"发布时间 {value}")
    date.click()
    page.locator('.dt-panel [data-act="clear"]').click()
    expect(date).to_have_accessible_name("发布时间 定时发布（留空则尽快发布）")

    navigate(page, "accounts")
    page.locator(".mx-filter-trigger").first.click()
    page.get_by_role("button", name="矩阵分组筛选，全部矩阵组").press("Enter")
    expect(page.get_by_role("menuitemradio", checked=True)).to_have_text("全部矩阵组")
    expect(page.get_by_role("menuitemradio", checked=True)).to_be_focused()
    page.keyboard.press("End")
    expect(page.get_by_role("menuitemradio", name="未分组账号")).to_be_focused()
    page.keyboard.press("Enter")
    filtered = page.get_by_role("button", name="矩阵分组筛选，未分组账号")
    expect(filtered).to_be_focused()
    filtered.press("Enter")
    expect(page.get_by_role("menuitemradio", checked=True)).to_have_text("未分组账号")
    page.keyboard.press("Escape")


def glass_lifecycle(page):
    def lens(selector):
        return page.wait_for_function("""selector => {
          const value = document.querySelector(selector).style.getPropertyValue('--glass-lens');
          const id = value.match(/#([\\w-]+)/)?.[1];
          return id && document.getElementById(id) && id;
        }""", arg=selector).json_value()

    def released(selector, filter_id):
        page.wait_for_function("""([selector, id]) => {
          const el = document.querySelector(selector);
          return !el.hasAttribute('data-glasswork') && !el.style.getPropertyValue('--glass-lens')
            && !document.getElementById(id);
        }""", arg=[selector, filter_id])

    expect(page.locator("#backtop[data-glasswork], .tip[data-glasswork]")).to_have_count(0)
    for selector in ("body > header", "#main-sidebar", ".jh-metrics"):
        lens(selector)
    page.locator("html").evaluate("el => el.dataset.transparency = 'reduced'")
    expect(page.locator(".gw-filter-defs")).to_have_count(0)
    expect(page.locator(".jh-metrics")).to_have_css("backdrop-filter", "none")
    page.locator("html").evaluate("el => el.dataset.transparency = 'system'")
    lens(".jh-metrics")
    page.locator("#command-trigger").hover()
    tooltip = lens(".tip")
    page.keyboard.press("Escape")
    released(".tip", tooltip)
    page.evaluate("document.body.style.minHeight = '220vh'")
    for _ in range(2):
        page.evaluate("window.scrollTo(0, 600)")
        back = lens("#backtop")
        page.evaluate("window.scrollTo(0, 0)")
        released("#backtop", back)


def run(browser, source, width, height, mobile=False):
    with browser.new_context(
        locale="zh-CN", reduced_motion="reduce", service_workers="block", has_touch=mobile,
        viewport={"width": width, "height": height}, color_scheme="light" if mobile else "dark",
    ) as context:
        context.route("**/*", lambda route: demo(route, source))
        context.add_init_script("localStorage.setItem('dym-global','0');localStorage.setItem('dym-pf','douyin');")
        theme = "dark" if mobile else "light"
        context.add_init_script(f"localStorage.setItem('jhub-portal-theme', '{theme}')")
        page = context.new_page()
        page.set_default_timeout(10000)
        page.goto(ORIGIN)
        page.locator(".mx-overview").wait_for()
        shell_controls(page, mobile)
        expect(page.locator(".wb-announcement")).to_have_count(0)
        page.get_by_role("button", name="必读公告与使用规则").click()
        expect(page.locator(".wb-announcement")).to_be_visible()
        page.get_by_role("button", name="关闭公告", exact=True).click()
        if not mobile:
            glass_lifecycle(page)
            print("glass_lifecycle passed")
        for check in (monitor_controls, calendar_and_filters):
            check(page)
            print(f"{width}x{height} {check.__name__} passed")


if __name__ == "__main__":
    source = workspace_html()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        with browser.new_context(service_workers="block") as local:
            local.route("**/*", lambda route: demo(route))
            page = local.new_page()
            page.goto(ORIGIN)
            expect(page.locator(".wb-announcement")).to_be_visible(timeout=10000)
            expect(page.locator(".workspace-links")).to_have_count(0)
        run(browser, source, 1440, 970)
        run(browser, source, 390, 844, mobile=True)
        browser.close()
