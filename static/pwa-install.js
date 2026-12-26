/**
 * وحدة تثبيت التطبيق وإنشاء اختصار سطح المكتب (PWA Install Controller).
 * تعمل مباشرة في النافذة الرئيسية (Top-Level Window) لضمان التقاط حدث beforeinstallprompt
 * على Windows / Mac / Android وإظهار دليل iPhone Safari وإخفاء الزر تلقائياً بعد التثبيت.
 */
(function () {
  "use strict";

  const DISMISS_KEY = "freelance_radar_pwa_banner_dismissed_v1";
  let deferredPrompt = null;

  // 1. تسجيل Service Worker في جذر الموقع
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker
        .register("/sw.js", { scope: "/" })
        .catch((err) => console.warn("[PWA] Service Worker registration warning:", err));
    });
  }

  // 2. فحص ما إذا كان التطبيق مثبّتاً ويعمل بالفعل بوضع Standalone
  function isAppInstalled() {
    const standaloneMedia =
      window.matchMedia &&
      (window.matchMedia("(display-mode: standalone)").matches ||
        window.matchMedia("(display-mode: window-controls-overlay)").matches);
    const iosStandalone = window.navigator.standalone === true;
    const androidReferrer = document.referrer && document.referrer.startsWith("android-app://");
    return Boolean(standaloneMedia || iosStandalone || androidReferrer);
  }

  function isIOS() {
    const ua = window.navigator.userAgent || "";
    const iDevice = /iPad|iPhone|iPod/.test(ua);
    const iPadOS = navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
    return iDevice || iPadOS;
  }

  // 3. حقن التنسيق البصري لشريط التثبيت والنافذة الإرشادية (عربي RTL)
  function injectStyles() {
    if (document.getElementById("pwa-install-styles")) return;
    const style = document.createElement("style");
    style.id = "pwa-install-styles";
    style.textContent = `
      #pwa-install-bar {
        position: fixed;
        bottom: 18px;
        left: 18px;
        z-index: 999999;
        display: flex;
        align-items: center;
        gap: 10px;
        direction: rtl;
        font-family: 'Cairo', 'Segoe UI', Tahoma, sans-serif;
        background: linear-gradient(135deg, #0f172a 0%, #115e59 100%);
        color: #f8fafc;
        padding: 10px 14px;
        border-radius: 14px;
        border: 1px solid rgba(94, 234, 212, 0.35);
        box-shadow: 0 12px 30px rgba(15, 23, 42, 0.28);
        max-width: calc(100vw - 36px);
        transition: opacity 0.25s ease, transform 0.25s ease;
      }
      #pwa-install-bar.pwa-hidden {
        display: none !important;
      }
      #pwa-install-bar .pwa-icon {
        width: 34px;
        height: 34px;
        border-radius: 8px;
        flex-shrink: 0;
      }
      #pwa-install-bar .pwa-meta {
        display: flex;
        flex-direction: column;
        line-height: 1.3;
      }
      #pwa-install-bar .pwa-title {
        font-size: 13px;
        font-weight: 800;
        color: #ffffff;
      }
      #pwa-install-bar .pwa-sub {
        font-size: 11px;
        color: #ccfbf1;
      }
      #pwa-install-btn {
        background: #14b8a6;
        color: #042f2e;
        border: none;
        border-radius: 10px;
        padding: 7px 14px;
        font-family: inherit;
        font-size: 12.5px;
        font-weight: 800;
        cursor: pointer;
        white-space: nowrap;
        transition: background 0.2s ease, transform 0.15s ease;
      }
      #pwa-install-btn:hover {
        background: #2dd4bf;
        transform: translateY(-1px);
      }
      #pwa-dismiss-btn {
        background: rgba(255, 255, 255, 0.12);
        color: #e2e8f0;
        border: none;
        border-radius: 8px;
        width: 28px;
        height: 28px;
        font-size: 16px;
        line-height: 1;
        cursor: pointer;
        flex-shrink: 0;
      }
      #pwa-dismiss-btn:hover {
        background: rgba(255, 255, 255, 0.22);
      }
      #pwa-guide-modal {
        position: fixed;
        inset: 0;
        z-index: 1000000;
        background: rgba(15, 23, 42, 0.65);
        backdrop-filter: blur(4px);
        display: none;
        align-items: center;
        justify-content: center;
        padding: 16px;
        direction: rtl;
        font-family: 'Cairo', 'Segoe UI', Tahoma, sans-serif;
      }
      #pwa-guide-modal.open {
        display: flex;
      }
      .pwa-modal-card {
        background: #ffffff;
        color: #0f172a;
        border-radius: 18px;
        max-width: 430px;
        width: 100%;
        padding: 22px 24px;
        box-shadow: 0 20px 50px rgba(15, 23, 42, 0.35);
        text-align: right;
      }
      .pwa-modal-card h3 {
        margin: 0 0 10px 0;
        font-size: 18px;
        color: #0f766e;
      }
      .pwa-modal-card ol {
        margin: 0 0 16px 0;
        padding-right: 20px;
        line-height: 1.9;
        font-size: 14px;
      }
      .pwa-modal-close {
        width: 100%;
        background: #0f766e;
        color: #ffffff;
        border: none;
        border-radius: 10px;
        padding: 10px;
        font-family: inherit;
        font-size: 14px;
        font-weight: 700;
        cursor: pointer;
      }
      @media (max-width: 640px) {
        #pwa-install-bar {
          left: 10px;
          right: 10px;
          bottom: 10px;
          max-width: none;
          justify-content: space-between;
        }
        #pwa-install-bar .pwa-sub {
          display: none;
        }
      }
    `;
    document.head.appendChild(style);
  }

  function ensureUI() {
    if (isAppInstalled()) return null;
    injectStyles();

    let bar = document.getElementById("pwa-install-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "pwa-install-bar";
      bar.setAttribute("role", "region");
      bar.setAttribute("aria-label", "تثبيت التطبيق وإضافة اختصار لسطح المكتب");
      bar.innerHTML = `
        <img class="pwa-icon" src="/icons/icon-192.png" alt="شعار الراصد الذكي" />
        <div class="pwa-meta">
          <span class="pwa-title">الراصد والمُقدِّم الذكي</span>
          <span class="pwa-sub">افتح التطبيق مباشرة من سطح المكتب</span>
        </div>
        <button id="pwa-install-btn" type="button">📲 إضافة اختصار لسطح المكتب</button>
        <button id="pwa-dismiss-btn" type="button" title="إخفاء" aria-label="إخفاء الشريط">×</button>
      `;
      document.body.appendChild(bar);

      bar.querySelector("#pwa-dismiss-btn").addEventListener("click", () => {
        bar.classList.add("pwa-hidden");
        try {
          sessionStorage.setItem(DISMISS_KEY, "1");
        } catch (_) {}
      });

      bar.querySelector("#pwa-install-btn").addEventListener("click", handleInstallClick);
    }

    if (!document.getElementById("pwa-guide-modal")) {
      const modal = document.createElement("div");
      modal.id = "pwa-guide-modal";
      modal.innerHTML = `
        <div class="pwa-modal-card" role="dialog" aria-modal="true">
          <h3 id="pwa-modal-title">📲 إضافة اختصار للشاشة الرئيسية</h3>
          <div id="pwa-modal-body"></div>
          <button class="pwa-modal-close" type="button">حسناً، فهمت</button>
        </div>
      `;
      document.body.appendChild(modal);
      modal.querySelector(".pwa-modal-close").addEventListener("click", () => {
        modal.classList.remove("open");
      });
      modal.addEventListener("click", (e) => {
        if (e.target === modal) modal.classList.remove("open");
      });
    }

    return bar;
  }

  function openGuideModal(mode) {
    ensureUI();
    const modal = document.getElementById("pwa-guide-modal");
    const titleEl = document.getElementById("pwa-modal-title");
    const bodyEl = document.getElementById("pwa-modal-body");
    if (!modal || !titleEl || !bodyEl) return;

    if (mode === "ios") {
      titleEl.textContent = "📱 تثبيت التطبيق على آيفون / آيباد (Safari)";
      bodyEl.innerHTML = `
        <ol>
          <li>اضغط على أيقونة <b>المشاركة (Share ⬆️)</b> في الشريط السفلي لمتصفح Safari.</li>
          <li>مرّر للأسفل واختر <b>«إضافة إلى الشاشة الرئيسية» (Add to Home Screen)</b>.</li>
          <li>اضغط <b>«إضافة» (Add)</b> في أعلى الشاشة ليظهر اختصار «الراصد الذكي» كتطبيق مستقل.</li>
        </ol>
      `;
    } else {
      titleEl.textContent = "💻 إضافة اختصار لسطح المكتب (Chrome / Edge)";
      bodyEl.innerHTML = `
        <ol>
          <li>في شريط العنوان أعلى المتصفح، اضغط على أيقونة <b>التثبيت (Install App ⊕)</b> إن ظهرت.</li>
          <li>أو افتح قائمة المتصفح (<b>⋮</b> أو <b>⋯</b>) ← اختر <b>«التطبيقات / Apps»</b> أو <b>«حفظ ومشاركة»</b> ← <b>«تثبيت هذا الموقع كتطبيق / Install»</b>.</li>
          <li>سيُنشأ اختصار مباشر على سطح المكتب ويعمل التطبيق في نافذة مستقلة.</li>
        </ol>
      `;
    }
    modal.classList.add("open");
  }

  async function handleInstallClick() {
    if (deferredPrompt) {
      try {
        deferredPrompt.prompt();
        const choice = await deferredPrompt.userChoice;
        if (choice && choice.outcome === "accepted") {
          hideBar();
        }
      } catch (err) {
        console.warn("[PWA] Install prompt error:", err);
      } finally {
        deferredPrompt = null;
      }
      return;
    }

    if (isIOS()) {
      openGuideModal("ios");
    } else {
      openGuideModal("desktop");
    }
  }

  function hideBar() {
    const bar = document.getElementById("pwa-install-bar");
    if (bar) bar.classList.add("pwa-hidden");
  }

  function showBar(force) {
    if (isAppInstalled()) {
      hideBar();
      return;
    }
    let dismissed = false;
    try {
      dismissed = sessionStorage.getItem(DISMISS_KEY) === "1";
    } catch (_) {}
    if (dismissed && !force) return;

    const bar = ensureUI();
    if (bar) {
      bar.classList.remove("pwa-hidden");
      const btn = bar.querySelector("#pwa-install-btn");
      if (btn) {
        btn.textContent = deferredPrompt
          ? "📲 تثبيت التطبيق الآن"
          : isIOS()
          ? "📱 إضافة للشاشة الرئيسية"
          : "📲 إضافة اختصار لسطح المكتب";
      }
    }
  }

  // التقاط حدث التثبيت الرسمي في Chrome / Edge / Android
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredPrompt = event;
    showBar(false);
  });

  // إخفاء الزر تلقائياً فور نجاح التثبيت
  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    hideBar();
  });

  // إظهار الزر بعد تحميل DOM (مع دعم iOS أو زر إعادة الفتح)
  window.addEventListener("DOMContentLoaded", () => {
    if (!isAppInstalled()) {
      showBar(false);
    }
  });

  // واجهة عامة تتيح تشغيل نافذة التثبيت من أي زر إضافي داخل الصفحة
  window.__triggerRadarPWAInstall = function () {
    showBar(true);
    handleInstallClick();
  };
})();
