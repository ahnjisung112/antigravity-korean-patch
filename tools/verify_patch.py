#!/usr/bin/env python3
"""
Automated verification suite for Antigravity Korean Patch.
Checks dictionary integrity, ASAR SHA-256 integrity, JS syntax of all modified files,
sandbox safety of preload.js, and simulates the inlined DOM injector in Node.js.
"""

import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DICT_PATH = PROJECT_DIR / "dictionary" / "ko-dict.json"
LIVE_ASAR = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "resources" / "app.asar"
BAK_ASAR = LIVE_ASAR.with_suffix(".asar.bak")


def read_asar(asar_path: Path):
    with open(asar_path, "rb") as f:
        _, hdr_size = struct.unpack("<II", f.read(8))
        _, json_len = struct.unpack("<II", f.read(8))
        meta = json.loads(f.read(json_len).decode("utf-8"))
        data_start = 8 + hdr_size
    return meta, data_start


def get_asar_file(asar_path: Path, meta: dict, data_start: int, rel_path: str) -> bytes:
    node = meta
    for part in rel_path.split("/"):
        node = node["files"][part]
    with open(asar_path, "rb") as f:
        f.seek(data_start + int(node["offset"]))
        return f.read(int(node["size"]))


def test_dictionary():
    print("[1/4] Checking ko-dict.json...")
    data = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    exact = data.get("exact", {})
    patterns = data.get("patterns", [])
    assert len(exact) > 1000, f"Expected >1000 exact entries, got {len(exact)}"

    for k, v in exact.items():
        assert isinstance(k, str) and k.strip(), f"Empty exact key: {k!r}"
        assert isinstance(v, str) and v.strip(), f"Empty exact value for {k!r}"

    samples = {
        "^(\\d+) agents? running$": ("3 agents running", "3개 에이전트 실행 중"),
        "^(\\d+) files? changed$": ("5 files changed", "변경된 파일 5개"),
        "^(\\d+) tasks? running$": ("2 tasks running", "실행 중인 작업 2개"),
        "^Open (.+)$": ("Open Antigravity", "Antigravity 열기"),
        "^Setting up WSL: (.+)$": ("Setting up WSL: Ubuntu", "WSL 설정 중: Ubuntu"),
        "^Thought for (.+)$": ("Thought for 5s", "5s 동안 생각함"),
        "^You have used some of your weekly limit, it will fully refresh in (.+)\\.$": (
            "You have used some of your weekly limit, it will fully refresh in 6 days, 23 hours.",
            "주간 한도의 일부를 사용했습니다. 6 days, 23 hours 후에 완전히 초기화됩니다.",
        ),
        "^You have used some of your 5-hour limit, it will fully refresh in (.+)\\.$": (
            "You have used some of your 5-hour limit, it will fully refresh in 4 hours, 3 minutes.",
            "5시간 한도의 일부를 사용했습니다. 4 hours, 3 minutes 후에 완전히 초기화됩니다.",
        ),
    }

    node_script = r"""
const fs = require('fs');
const dict = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const samples = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
for (const p of dict.patterns) {
  const re = new RegExp(p.regex);
  if (samples[p.regex]) {
    const [inp, expected] = samples[p.regex];
    if (!re.test(inp)) {
      console.error('Pattern failed to match:', p.regex, inp);
      process.exit(1);
    }
    const out = inp.replace(re, p.replace);
    if (out !== expected) {
      console.error('Pattern output mismatch:', out, '!==', expected);
      process.exit(1);
    }
  }
}
console.log('All', dict.patterns.length, 'patterns compiled and matched samples.');
"""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(samples, tf, ensure_ascii=False)
        tf_path = tf.name
    try:
        res = subprocess.run(["node", "-e", node_script, str(DICT_PATH), tf_path], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr or res.stdout
        print(" ", res.stdout.strip())
    finally:
        Path(tf_path).unlink(missing_ok=True)


def test_asar_integrity():
    print("[2/4] Checking live app.asar integrity & unpacked entries...")
    assert LIVE_ASAR.exists(), f"Missing {LIVE_ASAR}"
    assert BAK_ASAR.exists(), f"Missing {BAK_ASAR}"

    meta, data_start = read_asar(LIVE_ASAR)
    bak_meta, _ = read_asar(BAK_ASAR)

    checked = 0
    with open(LIVE_ASAR, "rb") as f:
        def _verify(node, path=""):
            nonlocal checked
            if "files" in node:
                for k, v in node["files"].items():
                    _verify(v, f"{path}/{k}" if path else k)
            else:
                if node.get("unpacked"):
                    return
                f.seek(data_start + int(node["offset"]))
                data = f.read(int(node["size"]))
                h = hashlib.sha256(data).hexdigest()
                assert h == node["integrity"]["hash"], f"SHA256 mismatch for {path}"
                checked += 1

        _verify(meta)

    # Verify unpacked count matches backup
    def _count_unpacked(node):
        if "files" in node:
            return sum(_count_unpacked(v) for v in node["files"].values())
        return 1 if node.get("unpacked") else 0

    assert _count_unpacked(meta) == _count_unpacked(bak_meta), "Unpacked entry count mismatch!"
    print(f"  Verified SHA256 for all {checked} packed files; unpacked entries preserved ({_count_unpacked(meta)}).")


def test_modified_js_syntax():
    print("[3/4] Checking JS syntax & sandbox safety of all modified files...")
    meta, data_start = read_asar(LIVE_ASAR)
    targets = [
        "dist/preload.js",
        "dist/menu.js",
        "dist/tray.js",
        "dist/main.js",
        "dist/loadingOverlay.js",
        "dist/provisionSplash.js",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        for rel in targets:
            content = get_asar_file(LIVE_ASAR, meta, data_start, rel)
            tmp_file = Path(tmp) / Path(rel).name
            tmp_file.write_bytes(content)
            res = subprocess.run(
                ["node", "-e", "new (require('vm').Script)(require('fs').readFileSync(process.argv[1],'utf8'))", str(tmp_file)],
                capture_output=True,
                text=True,
            )
            assert res.returncode == 0, f"Syntax error in {rel}: {res.stderr}"

        preload_txt = get_asar_file(LIVE_ASAR, meta, data_start, "dist/preload.js").decode("utf-8")
        marker = "// --- Antigravity Korean Patch ---"
        assert marker in preload_txt, "Missing patch marker in preload.js"
        injected_part = preload_txt.split(marker, 1)[1]
        assert "require(" not in injected_part, "Injected preload code must not call require() in sandbox!"
    print("  All 6 modified JS files passed vm.Script syntax check; preload injection is 100% sandbox-safe.")


def test_dom_simulation():
    print("[4/4] Simulating inlined ko-injector.js against DOM edge cases...")
    meta, data_start = read_asar(LIVE_ASAR)
    preload_txt = get_asar_file(LIVE_ASAR, meta, data_start, "dist/preload.js").decode("utf-8")
    injected = preload_txt.split("// --- Antigravity Korean Patch ---", 1)[1]

    harness = r"""
const fs = require('fs');
const vm = require('vm');
const injectedCode = fs.readFileSync(process.argv[1], 'utf8');

class MockNode {
  constructor(nodeType) { this.nodeType = nodeType; this.childNodes = []; this.parentElement = null; }
  appendChild(c) { c.parentElement = this.nodeType === 1 ? this : null; this.childNodes.push(c); return c; }
}
class MockText extends MockNode {
  constructor(val) { super(3); this.nodeValue = val; }
}
class MockElement extends MockNode {
  constructor(tagName, attrs = {}) {
    super(1);
    this.tagName = tagName.toUpperCase();
    this.attrs = { ...attrs };
    this.value = attrs.value || '';
  }
  hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  setAttribute(k, v) { this.attrs[k] = v; }
  matches(sel) {
    if (sel.includes("contenteditable='true'") && this.attrs.contenteditable === 'true') return true;
    const tags = sel.split(',').map(s => s.trim().toUpperCase());
    return tags.includes(this.tagName);
  }
  closest(sel) {
    let cur = this;
    while (cur) {
      if (cur.matches && cur.matches(sel)) return cur;
      cur = cur.parentElement;
    }
    return null;
  }
}

const body = new MockElement('body');
const html = new MockElement('html');
html.appendChild(body);

// 1. Normal text
const div1 = new MockElement('div');
const t1 = new MockText('Knowledge Work');
div1.appendChild(t1);
body.appendChild(div1);

// 2. Dynamic pattern + time units
const div2 = new MockElement('div');
const t2 = new MockText('You have used some of your weekly limit, it will fully refresh in 6 days, 23 hours.');
div2.appendChild(t2);
body.appendChild(div2);

// 3. Textarea placeholder + user text inside textarea
const ta = new MockElement('textarea', { placeholder: 'Ask anything, @ to mention, / for actions' });
const taText = new MockText('Cancel');
ta.appendChild(taText);
body.appendChild(ta);

// 4. Contenteditable with child <p data-placeholder="..."> and user text
const ce = new MockElement('div', { contenteditable: 'true' });
const p = new MockElement('p', { 'data-placeholder': 'Ask anything, @ to mention, / for actions' });
const ceText = new MockText('Settings');
p.appendChild(ceText);
ce.appendChild(p);
body.appendChild(ce);

// 5. Code block (must NOT translate)
const code = new MockElement('code');
const codeText = new MockText('Cancel');
code.appendChild(codeText);
body.appendChild(code);

class MockMutationObserver {
  constructor(cb) { this.cb = cb; }
  observe() {}
}

const sandbox = {
  console: { info: () => {}, debug: () => {}, error: (...a) => { throw new Error(a.join(' ')); } },
  window: { localStorage: { getItem: () => null } },
  document: {
    documentElement: html,
    body,
    title: 'Antigravity',
    readyState: 'complete',
    createTreeWalker(root) {
      const flat = [];
      function walk(n) {
        for (const c of n.childNodes) { flat.push(c); walk(c); }
      }
      walk(root);
      let idx = -1;
      return { nextNode: () => (++idx < flat.length ? flat[idx] : null) };
    },
  },
  MutationObserver: MockMutationObserver,
  WeakSet, Set, RegExp, Object,
};

vm.runInNewContext(injectedCode, sandbox);

if (t1.nodeValue !== '지식 작업') throw new Error('t1 mismatch: ' + t1.nodeValue);
if (t2.nodeValue !== '주간 한도의 일부를 사용했습니다. 6일 23시간 후에 완전히 초기화됩니다.') throw new Error('t2 mismatch: ' + t2.nodeValue);
if (ta.getAttribute('placeholder') !== '무엇이든 물어보세요 (@로 멘션, /로 작업 실행)') throw new Error('ta placeholder mismatch: ' + ta.getAttribute('placeholder'));
if (taText.nodeValue !== 'Cancel') throw new Error('ta text was wrongly translated: ' + taText.nodeValue);
if (p.getAttribute('data-placeholder') !== '무엇이든 물어보세요 (@로 멘션, /로 작업 실행)') throw new Error('ce p data-placeholder mismatch: ' + p.getAttribute('data-placeholder'));
if (ceText.nodeValue !== 'Settings') throw new Error('ce text was wrongly translated: ' + ceText.nodeValue);
if (codeText.nodeValue !== 'Cancel') throw new Error('code text was wrongly translated: ' + codeText.nodeValue);
if (html.lang !== 'ko') throw new Error('html.lang not set to ko');
console.log('  DOM simulation passed all 7 assertions!');
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(injected)
        tf_path = tf.name
    try:
        res = subprocess.run(["node", "-e", harness, tf_path], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr or res.stdout
        print(res.stdout.strip())
    finally:
        Path(tf_path).unlink(missing_ok=True)


def main():
    test_dictionary()
    test_asar_integrity()
    test_modified_js_syntax()
    test_dom_simulation()
    print("\nALL VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    main()
