"use strict";
/**
 * Antigravity Korean Patch - Runtime Web UI Injector
 * Self-contained for Electron sandboxed preload (no Node fs/path/relative require).
 */
(function initAntigravityKoreanPatch() {
  const dict = __KO_DICT__;
  const exactMap = dict.exact || {};
  const compiledPatterns = (dict.patterns || [])
    .map((p) => {
      try {
        return { re: new RegExp(p.regex), replace: p.replace };
      } catch {
        return null;
      }
    })
    .filter(Boolean);

  const SKIP_TAGS = new Set([
    "SCRIPT",
    "STYLE",
    "NOSCRIPT",
    "SVG",
    "TEXTAREA",
    "PRE",
    "CODE",
    "KBD",
    "SAMP",
    "VAR",
  ]);

  const SKIP_SELECTOR = [
    "pre",
    "code",
    "textarea",
    "[contenteditable='true']",
    ".monaco-editor",
    ".xterm",
    ".katex",
    "[data-ko-skip='1']",
  ].join(",");

  const ATTR_SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "SVG", "PRE", "CODE"]);
  const ATTR_SKIP_SELECTOR = "pre,code,.monaco-editor,.xterm,.katex,[data-ko-skip='1']";
  const TRANSLATABLE_ATTRS = ["placeholder", "data-placeholder", "title", "aria-label"];
  const loggedUntranslated = new Set();
  const observedRoots = new WeakSet();

  function isDebugEnabled() {
    try {
      return window.localStorage && window.localStorage.getItem("agy_ko_debug") === "1";
    } catch {
      return false;
    }
  }

  function translateTimeUnits(text) {
    return text
      .replace(/(\d+)\s*days?\b/g, "$1일")
      .replace(/(\d+)\s*hours?\b/g, "$1시간")
      .replace(/(\d+)\s*minutes?\b/g, "$1분")
      .replace(/(\d+)\s*mins?\b/g, "$1분")
      .replace(/(\d+)\s*seconds?\b/g, "$1초")
      .replace(/(\d+)\s*secs?\b/g, "$1초")
      .replace(/(\d+[일시간분초]),\s*(?=\d+[일시간분초])/g, "$1 ");
  }

  function translateString(raw) {
    if (!raw || typeof raw !== "string") return null;
    const trimmed = raw.trim();
    if (!trimmed || trimmed.length > 300) return null;

    if (Object.prototype.hasOwnProperty.call(exactMap, trimmed)) {
      const translated = exactMap[trimmed];
      return raw.replace(trimmed, translated);
    }

    for (let i = 0; i < compiledPatterns.length; i++) {
      const { re, replace } = compiledPatterns[i];
      if (re.test(trimmed)) {
        const translated = translateTimeUnits(trimmed.replace(re, replace));
        return raw.replace(trimmed, translated);
      }
    }
    return null;
  }

  function shouldSkipElement(el) {
    if (!el || el.nodeType !== 1) return true;
    if (SKIP_TAGS.has(el.tagName)) return true;
    if (typeof el.closest === "function" && el.closest(SKIP_SELECTOR)) return true;
    return false;
  }

  function shouldSkipAttrs(el) {
    if (!el || el.nodeType !== 1) return true;
    if (ATTR_SKIP_TAGS.has(el.tagName)) return true;
    if (typeof el.closest === "function" && el.closest(ATTR_SKIP_SELECTOR)) return true;
    return false;
  }

  function maybeLogUntranslated(text, source) {
    if (!isDebugEnabled()) return;
    const t = (text || "").trim();
    if (!t || t.length < 2 || t.length > 80) return;
    if (!/[A-Za-z]{2,}/.test(t) || /[\uAC00-\uD7A3]/.test(t)) return;
    if (loggedUntranslated.has(t)) return;
    loggedUntranslated.add(t);
    console.debug(`[ko-patch][untranslated:${source}]`, JSON.stringify(t));
  }

  function translateTextNode(node) {
    if (!node || node.nodeType !== 3) return;
    const parent = node.parentElement;
    if (shouldSkipElement(parent)) return;

    const val = node.nodeValue;
    const next = translateString(val);
    if (next && next !== val) {
      node.nodeValue = next;
    } else if (
      parent &&
      parent.matches &&
      parent.matches("button, [role='button'], [role='menuitem'], [role='tab'], label, h1, h2, h3, h4")
    ) {
      maybeLogUntranslated(val, parent.tagName.toLowerCase());
    }
  }

  function translateElementAttrs(el) {
    if (shouldSkipAttrs(el)) return;
    for (let i = 0; i < TRANSLATABLE_ATTRS.length; i++) {
      const attr = TRANSLATABLE_ATTRS[i];
      if (!el.hasAttribute(attr)) continue;
      const val = el.getAttribute(attr);
      const next = translateString(val);
      if (next && next !== val) {
        el.setAttribute(attr, next);
      } else {
        maybeLogUntranslated(val, `attr:${attr}`);
      }
    }
    if (el.tagName === "INPUT") {
      const type = (el.getAttribute("type") || "").toLowerCase();
      if ((type === "button" || type === "submit" || type === "reset") && el.value) {
        const nextVal = translateString(el.value);
        if (nextVal && nextVal !== el.value) {
          el.value = nextVal;
        }
      }
    }
  }

  function observeRoot(root) {
    if (!root || observedRoots.has(root)) return;
    observedRoots.add(root);
    const observer = new MutationObserver((mutations) => {
      for (let i = 0; i < mutations.length; i++) {
        const m = mutations[i];
        if (m.type === "characterData") {
          translateTextNode(m.target);
        } else if (m.type === "attributes") {
          translateElementAttrs(m.target);
        } else if (m.type === "childList") {
          for (let j = 0; j < m.addedNodes.length; j++) {
            walkAndTranslate(m.addedNodes[j]);
          }
        }
      }
    });
    observer.observe(root, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: TRANSLATABLE_ATTRS,
    });
  }

  function walkAndTranslate(root) {
    if (!root) return;
    if (root.nodeType === 3) {
      translateTextNode(root);
      return;
    }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (shouldSkipAttrs(root)) return;
      translateElementAttrs(root);
      if (root.shadowRoot) {
        walkAndTranslate(root.shadowRoot);
        observeRoot(root.shadowRoot);
      }
    }

    const walker = document.createTreeWalker(
      root,
      1 | 4, // NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT
      null
    );
    let curr = walker.nextNode();
    while (curr) {
      if (curr.nodeType === 3) {
        translateTextNode(curr);
      } else if (curr.nodeType === 1) {
        translateElementAttrs(curr);
        if (curr.shadowRoot) {
          walkAndTranslate(curr.shadowRoot);
          observeRoot(curr.shadowRoot);
        }
      }
      curr = walker.nextNode();
    }
  }

  function startObserver() {
    if (!document.documentElement) return;
    document.documentElement.lang = "ko";
    if (document.title) {
      const nextTitle = translateString(document.title);
      if (nextTitle && nextTitle !== document.title) {
        document.title = nextTitle;
      }
    }
    walkAndTranslate(document.body || document.documentElement);
    observeRoot(document.documentElement);
    console.info("[ko-patch] active, exact entries:", Object.keys(exactMap).length);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startObserver, { once: true });
  } else {
    startObserver();
  }
})();
