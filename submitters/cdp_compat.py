"""
محرك تشغيل متصفح خفيف ومباشر عبر بروتوكول Chrome DevTools Protocol (CDP) الرسمي.

يعمل كبديل تلقائي فوري بدون أي تحميل إضافي (0 MB) عندما لا تكون مكتبة `playwright`
مثبّتة بعد (مثلاً عند بطء الإنترنت)، مستخدماً متصفح Google Chrome أو Microsoft Edge
المثبّت مسبقاً على Windows مع نفس مجلد الجلسة الدائم `browser_profile/`.

يوفّر نفس الواجهة البرمجية الأساسية المتوافقة مع وحدات التقديم والراصد:
  - context.pages / context.new_page() / context.close()
  - page.goto() / page.url / page.title() / page.content() / page.wait_for_timeout()
  - page.locator(sel).first -> count(), is_visible(), wait_for(), scroll_into_view_if_needed(),
    click(), fill(), press(), press_sequentially(), inner_text()
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

import requests
from websockets.sync.client import connect as ws_connect

# تعبير JS ذكي يطابق محددات CSS القياسية بالإضافة إلى صيغ Playwright (:has-text و :text)
_FIND_ELEMENT_JS = r"""
(function(selector) {
  function norm(s) { return (s || '').replace(/\s+/g, ' ').trim(); }

  // 1) صيغة :text('...')
  var textOnly = selector.match(/^:text\((['"])(.*)\1\)$/);
  if (textOnly) {
    var needle = textOnly[2];
    var all = document.querySelectorAll('body *');
    for (var i = 0; i < all.length; i++) {
      var el = all[i];
      if (el.children.length === 0 && norm(el.textContent).indexOf(needle) !== -1) {
        return el;
      }
    }
    if (document.body && norm(document.body.innerText).indexOf(needle) !== -1) {
      return document.body;
    }
    return null;
  }

  // 2) صيغة baseSelector:has-text('...')
  var hasText = selector.match(/^(.*):has-text\((['"])(.*)\2\)$/);
  if (hasText) {
    var base = hasText[1].trim() || '*';
    var sub = hasText[3];
    var nodes = [];
    try { nodes = document.querySelectorAll(base); } catch (e) { return null; }
    for (var j = 0; j < nodes.length; j++) {
      if (norm(nodes[j].innerText || nodes[j].textContent).indexOf(sub) !== -1) {
        return nodes[j];
      }
    }
    return null;
  }

  // 3) محدد CSS قياسي
  try {
    return document.querySelector(selector);
  } catch (e) {
    return null;
  }
})
"""


def find_installed_browser_executable() -> str | None:
    """البحث عن Google Chrome أو Microsoft Edge المثبّت مسبقاً على النظام."""
    candidates: list[str] = []
    for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        base = os.environ.get(env_key)
        if not base:
            continue
        candidates.extend(
            [
                str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"),
                str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
                str(Path(base) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"),
            ]
        )

    for path in candidates:
        if Path(path).is_file():
            return path

    for exe_name in ("chrome", "google-chrome", "msedge", "chromium", "chromium-browser"):
        found = shutil.which(exe_name)
        if found:
            return found

    return None


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _CDPSession:
    """اتصال WebSocket متزامن لتبويب واحد عبر Chrome DevTools Protocol."""

    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._ws = ws_connect(ws_url, max_size=20 * 1024 * 1024, open_timeout=15)
        self._msg_id = 0
        self.send("Page.enable")
        self.send("Runtime.enable")

    def send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._msg_id += 1
        req_id = self._msg_id
        payload = {"id": req_id, "method": method, "params": params or {}}
        self._ws.send(json.dumps(payload))
        deadline = time.time() + 30.0
        while time.time() < deadline:
            raw = self._ws.recv(timeout=10)
            msg = json.loads(raw)
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} error: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(f"انتهت مهلة انتظار أمر المتصفح: {method}")

    def eval_js(self, expression: str, return_by_value: bool = True) -> Any:
        res = self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": return_by_value,
                "awaitPromise": True,
            },
        )
        if "exceptionDetails" in res:
            return None
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


class CDPLocator:
    """مُحدِّد عناصر متوافق مع واجهة Playwright Locator."""

    def __init__(self, page: "CDPPage", selector: str) -> None:
        self._page = page
        self._selector = selector

    @property
    def first(self) -> "CDPLocator":
        return self

    def _run_on_el(self, body_js: str, extra_args_js: str = "") -> Any:
        sel_json = json.dumps(self._selector, ensure_ascii=False)
        script = f"""
        (function() {{
          var __find = {_FIND_ELEMENT_JS};
          var el = __find({sel_json});
          if (!el) return {{ found: false, value: null }};
          {body_js}
        }})()
        """
        return self._page._session.eval_js(script)

    def count(self) -> int:
        res = self._run_on_el("return { found: true, value: 1 };")
        return 1 if isinstance(res, dict) and res.get("found") else 0

    def is_visible(self) -> bool:
        res = self._run_on_el(
            """
            var style = window.getComputedStyle(el);
            var rect = el.getBoundingClientRect();
            var vis = style && style.display !== 'none' && style.visibility !== 'hidden'
                      && parseFloat(style.opacity || '1') > 0 && (rect.width > 0 || rect.height > 0);
            return { found: true, value: !!vis };
            """
        )
        return bool(isinstance(res, dict) and res.get("found") and res.get("value"))

    def wait_for(self, state: str = "visible", timeout: int = 3000) -> None:
        deadline = time.time() + (timeout / 1000.0)
        while time.time() < deadline:
            if state == "visible":
                if self.is_visible():
                    return
            elif self.count() > 0:
                return
            time.sleep(0.15)
        raise TimeoutError(f"Element not {state}: {self._selector}")

    def scroll_into_view_if_needed(self) -> None:
        self._run_on_el(
            "el.scrollIntoView({ behavior: 'smooth', block: 'center' }); return { found: true, value: true };"
        )
        time.sleep(0.2)

    def click(self) -> None:
        res = self._run_on_el(
            """
            el.scrollIntoView({ block: 'center' });
            el.focus();
            el.click();
            return { found: true, value: true };
            """
        )
        if not (isinstance(res, dict) and res.get("found")):
            raise RuntimeError(f"لم يتم العثور على العنصر للنقر: {self._selector}")

    def fill(self, value: str) -> None:
        val_json = json.dumps(str(value), ensure_ascii=False)
        self._run_on_el(
            f"""
            el.focus();
            var proto = el.tagName === 'TEXTAREA'
              ? window.HTMLTextAreaElement.prototype
              : window.HTMLInputElement.prototype;
            var desc = Object.getOwnPropertyDescriptor(proto, 'value');
            if (desc && desc.set) desc.set.call(el, {val_json});
            else el.value = {val_json};
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
            return {{ found: true, value: true }};
            """
        )

    def press(self, key: str) -> None:
        self._run_on_el("el.focus(); return { found: true, value: true };")
        if key == "Enter":
            self._page._session.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter", "text": "\r"})
            self._page._session.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter"})
        elif key == "Backspace":
            self._page._session.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Backspace", "code": "Backspace"})
            self._page._session.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Backspace", "code": "Backspace"})
        elif key == "Control+A":
            self._run_on_el("if (el.select) el.select(); return { found: true, value: true };")

    def press_sequentially(self, text: str, delay: int = 35) -> None:
        """كتابة نص تدريجياً بحرف-حرف بمحاكاة بشرية كاملة تدعم العربية والإنجليزية."""
        self._run_on_el("el.focus(); return { found: true, value: true };")
        step_sec = max(0.01, delay / 1000.0)
        for ch in str(text):
            self._page._session.send("Input.insertText", {"text": ch})
            time.sleep(step_sec)
        self._run_on_el(
            "el.dispatchEvent(new Event('input', { bubbles: true }));"
            "el.dispatchEvent(new Event('change', { bubbles: true }));"
            "return { found: true, value: true };"
        )

    def inner_text(self, timeout: int = 3000) -> str:
        res = self._run_on_el("return { found: true, value: el.innerText || el.textContent || '' };")
        if isinstance(res, dict) and res.get("found"):
            return str(res.get("value") or "")
        return ""


class CDPPage:
    """تبويب متصفح متوافق مع واجهة Playwright Page."""

    def __init__(self, target_id: str, ws_url: str, port: int) -> None:
        self.target_id = target_id
        self._port = port
        self._session = _CDPSession(ws_url)

    @property
    def url(self) -> str:
        val = self._session.eval_js("window.location.href")
        return str(val or "")

    def title(self) -> str:
        val = self._session.eval_js("document.title")
        return str(val or "")

    def content(self) -> str:
        val = self._session.eval_js("document.documentElement.outerHTML")
        return str(val or "")

    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 45000) -> None:
        self._session.send("Page.navigate", {"url": url})
        deadline = time.time() + (timeout / 1000.0)
        time.sleep(0.5)
        while time.time() < deadline:
            state = self._session.eval_js("document.readyState")
            if wait_until == "load" and state == "complete":
                return
            if state in ("interactive", "complete"):
                return
            time.sleep(0.2)

    def wait_for_timeout(self, ms: int) -> None:
        time.sleep(max(0.0, ms / 1000.0))

    def wait_for_selector(self, selector: str, timeout: int = 10000) -> None:
        self.locator(selector).wait_for(state="visible", timeout=timeout)

    def locator(self, selector: str) -> CDPLocator:
        return CDPLocator(self, selector)

    def close(self) -> None:
        self._session.close()


class CDPBrowserContext:
    """سياق متصفح دائم (browser_profile/) عبر Chrome/Edge المثبّت محلياً."""

    def __init__(self, user_data_dir: str | Path, locale: str = "ar-SA") -> None:
        exe = find_installed_browser_executable()
        if not exe:
            raise RuntimeError(
                "لم يتم العثور على متصفح Google Chrome أو Microsoft Edge على الجهاز، ومكتبة Playwright غير مثبتة."
            )

        self.user_data_dir = Path(user_data_dir)
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        self.port = _pick_free_port()
        self._pages: list[CDPPage] = []

        cmd = [
            exe,
            f"--user-data-dir={self.user_data_dir}",
            f"--remote-debugging-port={self.port}",
            "--remote-allow-origins=*",
            f"--lang={locale}",
            "--start-maximized",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "about:blank",
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # انتظار جاهزية منفذ DevTools المحلي
        deadline = time.time() + 20.0
        ready = False
        while time.time() < deadline:
            if self._proc.poll() is not None:
                raise RuntimeError(
                    "أُغلق المتصفح قبل بدء الجلسة. إذا كانت هناك نافذة أخرى مفتوحة تستخدم نفس مجلد browser_profile/ فأغلقها أولاً."
                )
            try:
                resp = requests.get(f"http://127.0.0.1:{self.port}/json/list", timeout=2)
                if resp.status_code == 200:
                    targets = [t for t in resp.json() if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
                    if targets:
                        self._pages.append(
                            CDPPage(targets[0]["id"], targets[0]["webSocketDebuggerUrl"], self.port)
                        )
                        ready = True
                        break
            except Exception:
                pass
            time.sleep(0.35)

        if not ready:
            self.close()
            raise RuntimeError("تعذر الاتصال بمتصفح Chrome/Edge عبر منفذ التشغيل المحلي.")

    @property
    def pages(self) -> list[CDPPage]:
        return list(self._pages)

    def new_page(self) -> CDPPage:
        # إنشاء تبويب جديد عبر endpoint DevTools الرسمي (PUT /json/new?about:blank)
        resp = requests.put(f"http://127.0.0.1:{self.port}/json/new?about:blank", timeout=10)
        if resp.status_code != 200:
            resp = requests.get(f"http://127.0.0.1:{self.port}/json/new?about:blank", timeout=10)
        resp.raise_for_status()
        info = resp.json()
        page = CDPPage(info["id"], info["webSocketDebuggerUrl"], self.port)
        self._pages.append(page)
        return page

    def close(self) -> None:
        # إغلاق رشيق عبر Browser.close أولاً لحفظ الكوكيز والجلسة داخل browser_profile/ بأمان
        if self._pages:
            try:
                self._pages[0]._session.send("Browser.close")
            except Exception:
                pass
        for p in self._pages:
            p.close()
        self._pages.clear()
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.wait(timeout=4)
            except Exception:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=4)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
