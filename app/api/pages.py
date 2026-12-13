"""前端单页工作台 HTML 入口与服务健康检查接口。"""
from __future__ import annotations

import os
import re
from html import escape
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import runtime as app_runtime

router = APIRouter()


def _workspace_links(request: Request) -> str:
    """Display the gateway's identity in the workspace without changing permissions."""
    name = escape(unquote(request.headers.get("x-jhub-identity", "")).strip())
    owner = request.headers.get("x-jhub-role") == "owner"
    label = "主账号 · 会员中心" if owner else "会员中心"
    accessible = f"{name}，{label}" if name else label
    username = f"<bdi>{name}</bdi>" if name else ""
    team = (
        '<a class="workspace-team" href="/member/team" title="团队管理" aria-label="团队管理">'
        '<svg aria-hidden="true"><use href="#i-network"/></svg><span>团队管理</span></a>'
    ) if owner else ""
    return (
        f'<nav class="workspace-links" aria-label="账户导航">{team}'
        f'<a class="workspace-account" href="/member" aria-label="{accessible}" title="{accessible}">'
        '<svg aria-hidden="true"><use href="#i-user"/></svg>'
        f'<span>{username}<span>{label}</span></span>'
        '<svg aria-hidden="true"><use href="#i-next"/></svg></a></nav>'
    )


# ─────────── 前端 ───────────
@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    html = (app_runtime.WEB_DIR / "index.html").read_text(encoding="utf-8")
    managed = bool(os.environ.get("JHUB_WORKSPACE"))
    if managed:
        view = request.headers.get("x-jhub-view", "")
        if re.fullmatch(r"[a-f0-9]{24}", view):
            html = html.replace("<head>", f'<head><script src="/static/member-session.js" data-view="{view}"></script>', 1)
    if os.environ.get("CREATORHUB_DESKTOP") == "1":
        html = html.replace('data-guide-base="https://3441293738.github.io/creatorhub/guide/"',
                            'data-guide-base="/guide/"')
    # Version all local UI assets, including pre-paint appearance boot and CSS.
    for asset in ("app.js", "submissions.js", "appearance.js", "appearance.css", "j-hub.svg",
                  "engine-settings.js", "workspace-ui.js", "member-session.js", "workbench.js",
                  "workbench.css", "agent.css", "studio.css", "glasswork.css", "glasswork.js"):
        try:
            ver = int((app_runtime.WEB_DIR / asset).stat().st_mtime)
        except OSError:
            continue
        html = html.replace(f"/static/{asset}", f"/static/{asset}?v={ver}")
    if managed:
        html = html.replace("<!-- workspace-account -->", _workspace_links(request), 1)
    # 首页(含内联 CSS)禁缓存:否则 webview 缓存旧 HTML,改了样式也不生效
    return HTMLResponse(html, headers={
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache", "Expires": "0"})


@router.get("/health")
async def health():
    return {"status": "ok"}
