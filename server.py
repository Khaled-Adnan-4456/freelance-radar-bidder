"""
خادم الإنتاج والتطوير لتطبيق "الراصد والمُقدِّم الذكي" مع دعم PWA كامل + SEO + 404.

يعتمد على `st.App` الرسمي في Streamlit 1.67+ (Starlette ASGI + Uvicorn) لتقديم:
  - /manifest.json و /sw.js (بنطاق جذري Service-Worker-Allowed: /) و /pwa-install.js
  - /favicon.ico و /apple-touch-icon.png و /icons/*
  - حقن وسوم SEO و Open Graph و PWA مباشرة داخل <head> الأصلي مع lang="ar" dir="rtl"
  - صفحة خطأ 404 عربية مخصصة وصفحة عدم الاتصال /offline.html

التشغيل:
    py -3.13 server.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import streamlit as st
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
ICONS_DIR = STATIC_DIR / "icons"

APP_TITLE = "الراصد والمُقدِّم الذكي | Freelance Radar & Smart Bidder"
APP_DESCRIPTION = (
    "تطبيق ذكي لرصد وتقييم فرص العمل الحر العربية (مستقل، نفذلي، كفيل، خمسات، بحر، أريد) "
    "وتوليد العروض المخصصة والتقديم الآمن على المشاريع المحددة فقط."
)

HEAD_INJECTION_HTML = f"""
    <meta name="description" content="{APP_DESCRIPTION}" />
    <meta name="keywords" content="عمل حر, مستقل, نفذلي, كفيل, خمسات, بحر, أريد, بايثون, ذكاء اصطناعي, Freelance Radar" />
    <meta name="theme-color" content="#0f766e" />
    <meta name="mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
    <meta name="apple-mobile-web-app-title" content="الراصد الذكي" />
    <meta property="og:type" content="website" />
    <meta property="og:locale" content="ar_AR" />
    <meta property="og:site_name" content="الراصد والمُقدِّم الذكي" />
    <meta property="og:title" content="{APP_TITLE}" />
    <meta property="og:description" content="{APP_DESCRIPTION}" />
    <meta property="og:image" content="/icons/og-card.png" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="{APP_TITLE}" />
    <meta name="twitter:description" content="{APP_DESCRIPTION}" />
    <meta name="twitter:image" content="/icons/og-card.png" />
    <link rel="manifest" href="/manifest.json" />
    <link rel="icon" type="image/x-icon" href="/favicon.ico" />
    <link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192.png" />
    <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <script src="/pwa-install.js" defer></script>
"""

_KNOWN_PREFIXES = (
    "/_stcore",
    "/static/",
    "/app/static/",
    "/media/",
    "/component/",
    "/vendor/",
    "/assets/",
    "/icons/",
    "/healthz",
    "/_health",
    "/stream",
)

_KNOWN_EXACT_PATHS = {
    "/",
    "/index.html",
    "/manifest.json",
    "/sw.js",
    "/pwa-install.js",
    "/favicon.ico",
    "/apple-touch-icon.png",
    "/offline.html",
    "/404",
    "/robots.txt",
}


def _read_404_html() -> str:
    path = STATIC_DIR / "404.html"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "<!DOCTYPE html><html lang='ar' dir='rtl'><body><h1>404 — الصفحة غير موجودة</h1><a href='/'>العودة</a></body></html>"


async def serve_manifest(_request: Request) -> Response:
    return FileResponse(
        STATIC_DIR / "manifest.json",
        media_type="application/manifest+json; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_sw(_request: Request) -> Response:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Service-Worker-Allowed": "/",
        },
    )


async def serve_pwa_script(_request: Request) -> Response:
    return FileResponse(
        STATIC_DIR / "pwa-install.js",
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_favicon(_request: Request) -> Response:
    return FileResponse(
        STATIC_DIR / "favicon.ico",
        media_type="image/x-icon",
        headers={"Cache-Control": "public, max-age=86400"},
    )


async def serve_apple_icon(_request: Request) -> Response:
    return FileResponse(
        STATIC_DIR / "apple-touch-icon.png",
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


async def serve_offline(_request: Request) -> Response:
    return FileResponse(
        STATIC_DIR / "offline.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_404(_request: Request) -> Response:
    return HTMLResponse(_read_404_html(), status_code=404)


async def serve_robots(_request: Request) -> Response:
    return PlainTextResponse("User-agent: *\nAllow: /\n", media_type="text/plain; charset=utf-8")


def _inject_pwa_head(html_text: str) -> str:
    """تحديث <html lang/dir> و<title> وحقن وسوم SEO وOpen Graph وPWA داخل <head>."""
    # 1. ضبط لغة واتجاه المستند
    if re.search(r"<html\b[^>]*>", html_text, re.IGNORECASE):
        html_text = re.sub(
            r"<html\b[^>]*>",
            '<html lang="ar" dir="rtl">',
            html_text,
            count=1,
            flags=re.IGNORECASE,
        )

    # 2. تحديث العنوان الافتراضي
    if re.search(r"<title>.*?</title>", html_text, re.IGNORECASE | re.DOTALL):
        html_text = re.sub(
            r"<title>.*?</title>",
            f"<title>{APP_TITLE}</title>",
            html_text,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )

    # 3. استبدال أيقونة Streamlit الافتراضية بأيقونتنا
    html_text = re.sub(
        r'<link[^>]*rel=["\'](?:shortcut\s+)?icon["\'][^>]*>',
        "",
        html_text,
        flags=re.IGNORECASE,
    )

    # 4. حقن وسوم SEO / Open Graph / PWA قبل </head>
    if "</head>" in html_text and "/manifest.json" not in html_text:
        html_text = html_text.replace("</head>", f"{HEAD_INJECTION_HTML}\n</head>", 1)

    return html_text


class PWAHeadAnd404Middleware:
    """
    وسيط ASGI خفيف:
    1) يرجع صفحة 404 عربية مخصصة للمسارات غير الموجودة بدلاً من fallback صامت.
    2) يحقن وسوم PWA وSEO وOpen Graph وسكربت التثبيت مباشرة في <head> للصفحة الرئيسية.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "/")
        method = (scope.get("method") or "GET").upper()

        # إعادة صفحة 404 عربية مخصصة لأي مسار غير معروف
        is_known = path in _KNOWN_EXACT_PATHS or any(path.startswith(p) for p in _KNOWN_PREFIXES)
        if not is_known:
            resp = HTMLResponse(_read_404_html(), status_code=404)
            await resp(scope, receive, send)
            return

        # حقن <head> للصفحة الرئيسية فقط
        if method == "GET" and path in ("/", "/index.html"):
            # إزالة accept-encoding مؤقتاً لطلب HTML الصغير فقط لمنع تضارب GZip أثناء الحقن
            clean_headers = [
                (k, v) for (k, v) in scope.get("headers", []) if k.lower() != b"accept-encoding"
            ]
            modified_scope: dict[str, Any] = dict(scope)
            modified_scope["headers"] = clean_headers

            start_message: Message | None = None
            body_chunks: list[bytes] = []

            async def capture_send(message: Message) -> None:
                nonlocal start_message
                if message["type"] == "http.response.start":
                    start_message = message
                elif message["type"] == "http.response.body":
                    body_chunks.append(message.get("body", b""))
                    if not message.get("more_body", False):
                        raw_body = b"".join(body_chunks)
                        headers = list(start_message.get("headers", [])) if start_message else []
                        content_type = ""
                        for hk, hv in headers:
                            if hk.lower() == b"content-type":
                                content_type = hv.decode("latin1").lower()
                                break

                        if "text/html" in content_type:
                            decoded = raw_body.decode("utf-8", errors="ignore")
                            patched = _inject_pwa_head(decoded).encode("utf-8")
                            new_headers = [
                                (hk, hv)
                                for hk, hv in headers
                                if hk.lower() not in (b"content-length", b"content-encoding")
                            ]
                            new_headers.append((b"content-length", str(len(patched)).encode("ascii")))
                            if start_message:
                                start_message["headers"] = new_headers
                                await send(start_message)
                            await send({"type": "http.response.body", "body": patched, "more_body": False})
                        else:
                            if start_message:
                                await send(start_message)
                            await send({"type": "http.response.body", "body": raw_body, "more_body": False})

            await self.app(modified_scope, receive, capture_send)
            return

        await self.app(scope, receive, send)


routes = [
    Route("/manifest.json", serve_manifest, methods=["GET", "HEAD"]),
    Route("/sw.js", serve_sw, methods=["GET", "HEAD"]),
    Route("/pwa-install.js", serve_pwa_script, methods=["GET", "HEAD"]),
    Route("/favicon.ico", serve_favicon, methods=["GET", "HEAD"]),
    Route("/apple-touch-icon.png", serve_apple_icon, methods=["GET", "HEAD"]),
    Route("/offline.html", serve_offline, methods=["GET", "HEAD"]),
    Route("/404", serve_404, methods=["GET", "HEAD"]),
    Route("/robots.txt", serve_robots, methods=["GET", "HEAD"]),
    Mount("/icons", app=StaticFiles(directory=str(ICONS_DIR)), name="pwa_icons"),
]

app = st.App(
    str(BASE_DIR / "app.py"),
    routes=routes,
    middleware=[Middleware(PWAHeadAnd404Middleware)],
)


if __name__ == "__main__":
    app.run(
        config={
            "server.port": int(os.getenv("PORT", "8501")),
            "server.headless": os.getenv("HEADLESS", "false").lower() in {"1", "true", "yes"},
            "server.enableStaticServing": True,
            "browser.gatherUsageStats": False,
        }
    )
