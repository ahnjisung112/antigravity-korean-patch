#!/usr/bin/env python3
"""
Antigravity Korean Patcher
Safely extracts, patches, and repacks Antigravity's Electron app.asar
without modifying language_server.exe.
Supports both CLI arguments and interactive double-click execution (.exe).
"""

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

BLOCK_SIZE = 4 * 1024 * 1024  # 4 MiB ASAR integrity block size
DEFAULT_ANTIGRAVITY_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity"
# PyInstaller extracts bundled data to sys._MEIPASS; otherwise use script directory
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
WORK_DIR = Path(__file__).resolve().parent


def read_asar_header(asar_path: Path):
    with open(asar_path, "rb") as f:
        _, hdr_size = struct.unpack("<II", f.read(8))
        _, json_len = struct.unpack("<II", f.read(8))
        meta = json.loads(f.read(json_len).decode("utf-8"))
        data_start = 8 + hdr_size
    return meta, data_start


def extract_asar(asar_path: Path, out_dir: Path):
    meta, data_start = read_asar_header(asar_path)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(asar_path, "rb") as f:
        def _walk(node, rel: Path):
            if "files" in node:
                (out_dir / rel).mkdir(parents=True, exist_ok=True)
                for name, child in node["files"].items():
                    _walk(child, rel / name)
            else:
                if node.get("unpacked"):
                    return
                dest = out_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                f.seek(data_start + int(node["offset"]))
                dest.write_bytes(f.read(int(node["size"])))

        _walk(meta, Path("."))
    return meta


def compute_integrity(data: bytes) -> dict:
    full_hash = hashlib.sha256(data).hexdigest()
    blocks = []
    if len(data) == 0:
        blocks.append(full_hash)
    else:
        for i in range(0, len(data), BLOCK_SIZE):
            blocks.append(hashlib.sha256(data[i : i + BLOCK_SIZE]).hexdigest())
    return {
        "algorithm": "SHA256",
        "hash": full_hash,
        "blockSize": BLOCK_SIZE,
        "blocks": blocks,
    }


def pack_asar(src_dir: Path, orig_meta: dict, out_asar_path: Path):
    payload_chunks = []
    current_offset = 0

    def _build_node(cur_dir: Path, orig_node: dict | None) -> dict:
        nonlocal current_offset
        files_map = {}

        if orig_node and "files" in orig_node:
            for name, child in orig_node["files"].items():
                if child.get("unpacked") and not (cur_dir / name).exists():
                    files_map[name] = child

        entries = sorted(cur_dir.iterdir(), key=lambda p: p.name)
        for entry in entries:
            orig_child = None
            if orig_node and "files" in orig_node:
                orig_child = orig_node["files"].get(entry.name)

            if entry.is_dir():
                files_map[entry.name] = _build_node(entry, orig_child)
            else:
                if orig_child and orig_child.get("unpacked"):
                    files_map[entry.name] = orig_child
                    continue
                data = entry.read_bytes()
                size = len(data)
                node_info = {
                    "size": size,
                    "offset": str(current_offset),
                    "integrity": compute_integrity(data),
                }
                if orig_child and orig_child.get("executable"):
                    node_info["executable"] = True
                files_map[entry.name] = node_info
                payload_chunks.append(data)
                current_offset += size

        result = {"files": files_map}
        if orig_node and orig_node.get("unpacked"):
            result["unpacked"] = True
        return result

    new_meta = _build_node(src_dir, orig_meta)
    json_bytes = json.dumps(new_meta, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_len = len(json_bytes)
    pad_len = (4 - (json_len % 4)) % 4
    padding = b"\x00" * pad_len
    u2 = 4 + json_len + pad_len
    u1 = 4 + u2
    header = struct.pack("<IIII", 4, u1, u2, json_len) + json_bytes + padding

    out_asar_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_asar_path, "wb") as out:
        out.write(header)
        for chunk in payload_chunks:
            out.write(chunk)


def replace_once_or_warn(file_path: Path, replacements: list[tuple[str, str]]):
    if not file_path.exists():
        print(f"[warn] Missing file: {file_path}")
        return
    text = file_path.read_text(encoding="utf-8")
    for old, new in replacements:
        if old in text:
            text = text.replace(old, new)
        elif new not in text:
            print(f"[warn] Pattern not found in {file_path.name}: {old!r}")
    file_path.write_text(text, encoding="utf-8")


def apply_electron_patches(extracted_dir: Path):
    dist_dir = extracted_dir / "dist"

    replace_once_or_warn(
        dist_dir / "menu.js",
        [
            ("label: 'New Window',", "label: '새 창',"),
            ("label: 'Docs',", "label: '문서',"),
            ("item.label || 'Actual Size'", "item.label || '실제 크기'"),
            ("item.label || 'Zoom In'", "item.label || '확대'"),
            ("label: 'Zoom In',", "label: '확대',"),
            ("item.label || 'Zoom Out'", "item.label || '축소'"),
            ("return { label: 'Connect to WSL', submenu };", "return { label: 'WSL에 연결', submenu };"),
            ("return { label: 'Reopen Locally',", "return { label: '로컬에서 다시 열기',"),
        ],
    )

    replace_once_or_warn(
        dist_dir / "tray.js",
        [
            (
                "countItem.label =\n                (count > 0 ? `${count}` : 'No') +\n                    ' agent' +\n                    (count === 1 ? '' : 's') +\n                    ' running';",
                "countItem.label = count > 0 ? `${count}개 에이전트 실행 중` : '실행 중인 에이전트 없음';",
            ),
        ],
    )

    replace_once_or_warn(
        dist_dir / "main.js",
        [
            ("label: 'No agents running',", "label: '실행 중인 에이전트 없음',"),
            ("label: `Open ${electron_1.app.getName()}`,", "label: `${electron_1.app.getName()} 열기`,"),
            ("label: 'Quit',", "label: '종료',"),
        ],
    )

    replace_once_or_warn(
        dist_dir / "loadingOverlay.js",
        [
            ("minimize: 'Minimize',", "minimize: '최소화',"),
            ("maximize: 'Maximize',", "maximize: '최대화',"),
            ("close: 'Close',", "close: '닫기',"),
        ],
    )

    replace_once_or_warn(
        dist_dir / "provisionSplash.js",
        [
            ("<div>Setting up WSL: ${escapeHtml(distro)}</div>", "<div>WSL 설정 중: ${escapeHtml(distro)}</div>"),
        ],
    )

    ko_patch_dir = dist_dir / "ko-patch"
    ko_patch_dir.mkdir(parents=True, exist_ok=True)
    (ko_patch_dir / "marker.json").write_text(
        json.dumps({"patched": True, "version": "0.1.0"}, indent=2), encoding="utf-8"
    )

    dict_json = (RESOURCE_DIR / "dictionary" / "ko-dict.json").read_text(encoding="utf-8")
    injector_src = (RESOURCE_DIR / "src" / "ko-injector.js").read_text(encoding="utf-8")
    inlined_injector = injector_src.replace("__KO_DICT__", dict_json)

    preload_path = dist_dir / "preload.js"
    preload_text = preload_path.read_text(encoding="utf-8")
    marker = "// --- Antigravity Korean Patch ---"
    if marker in preload_text:
        preload_text = preload_text.split(marker)[0].rstrip() + "\n"
    preload_path.write_text(
        preload_text + f"\n{marker}\n{inlined_injector}\n",
        encoding="utf-8",
    )


def get_asar_paths(app_dir: Path):
    res_dir = app_dir / "resources"
    return res_dir / "app.asar", res_dir / "app.asar.bak"


def is_antigravity_running() -> bool:
    if os.name != "nt":
        return False
    try:
        res = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Antigravity.exe", "/NH"],
            capture_output=True,
            text=True,
        )
        return "Antigravity.exe" in res.stdout
    except Exception:
        return False


def cmd_status(app_dir: Path):
    asar_path, bak_path = get_asar_paths(app_dir)
    if not asar_path.exists():
        print(f"Antigravity를 찾을 수 없습니다: {asar_path}")
        return 1
    meta, _ = read_asar_header(asar_path)
    is_patched = "ko-patch" in meta.get("files", {}).get("dist", {}).get("files", {})
    ver_file = app_dir / "version"
    ver = ver_file.read_text(encoding="utf-8").strip() if ver_file.exists() else "알 수 없음"
    print(f"설치 경로   : {app_dir}")
    print(f"앱 빌드     : {ver}")
    print(f"app.asar    : {'한글패치 적용됨' if is_patched else '원본'} ({asar_path.stat().st_size:,} bytes)")
    print(f"app.asar.bak: {'있음' if bak_path.exists() else '없음'}")
    print(f"실행 상태   : {'실행 중 (종료 필요)' if is_antigravity_running() else '종료됨'}")
    return 0


def cmd_build(app_dir: Path, out_path: Path):
    asar_path, bak_path = get_asar_paths(app_dir)
    source_asar = bak_path if bak_path.exists() else asar_path
    if not source_asar.exists():
        print(f"오류: {source_asar} 파일을 찾을 수 없습니다.")
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        print(f"추출 중: {source_asar} ...")
        orig_meta = extract_asar(source_asar, tmp_dir)
        print("한글패치 적용 중 ...")
        apply_electron_patches(tmp_dir)
        print(f"패킹 중: {out_path} ...")
        pack_asar(tmp_dir, orig_meta, out_path)
    print(f"빌드 완료: {out_path} ({out_path.stat().st_size:,} bytes)")
    return 0


def cmd_apply(app_dir: Path):
    asar_path, bak_path = get_asar_paths(app_dir)
    if not asar_path.exists():
        print(f"오류: {asar_path} 파일을 찾을 수 없습니다.")
        return 1

    if not bak_path.exists():
        meta, _ = read_asar_header(asar_path)
        if "ko-patch" in meta.get("files", {}).get("dist", {}).get("files", {}):
            print("오류: app.asar가 이미 패치되어 있으나 원본 백업(app.asar.bak)이 없습니다.")
            return 1
        print(f"원본 백업 생성: {bak_path}")
        shutil.copy2(asar_path, bak_path)

    with tempfile.TemporaryDirectory() as tmp:
        built_asar = Path(tmp) / "app.asar"
        rc = cmd_build(app_dir, built_asar)
        if rc != 0:
            return rc
        try:
            shutil.copy2(built_asar, asar_path)
        except PermissionError as e:
            print(f"\n[오류] {asar_path} 파일을 덮어쓸 수 없습니다: {e}")
            print("Antigravity가 실행 중일 수 있습니다. 시스템 트레이 아이콘까지 완전히 종료한 뒤 다시 실행해 주세요.")
            return 1

    print("\n한글패치가 성공적으로 적용되었습니다! Antigravity를 다시 실행해 주세요.")
    return 0


def cmd_restore(app_dir: Path):
    asar_path, bak_path = get_asar_paths(app_dir)
    if not bak_path.exists():
        print(f"오류: 원본 백업 파일이 없습니다: {bak_path}")
        return 1
    try:
        shutil.copy2(bak_path, asar_path)
    except PermissionError as e:
        print(f"\n[오류] {asar_path} 파일을 복구할 수 없습니다: {e}")
        print("Antigravity를 완전히 종료(트레이 아이콘 포함)한 뒤 다시 실행해 주세요.")
        return 1
    print("원본 app.asar로 복구되었습니다. Antigravity를 다시 실행해 주세요.")
    return 0


def run_interactive(app_dir: Path):
    print("========================================")
    print("   Antigravity 데스크톱 한글패치 v0.1.0")
    print("========================================\n")
    cmd_status(app_dir)
    while True:
        print("\n[작업 선택]")
        print("  1. 한글패치 적용")
        print("  2. 원본으로 복구")
        print("  3. 상태 다시 확인")
        print("  0. 종료")
        choice = input("\n번호를 입력하세요 (0-3): ").strip()
        print()
        if choice == "1":
            if is_antigravity_running():
                print("[안내] Antigravity가 실행 중입니다. 트레이 아이콘(우클릭 → Quit)까지 완전히 종료한 뒤 적용하는 것을 권장합니다.")
                yn = input("그래도 계속 진행할까요? (y/N): ").strip().lower()
                if yn != "y":
                    continue
            cmd_apply(app_dir)
        elif choice == "2":
            cmd_restore(app_dir)
        elif choice == "3":
            cmd_status(app_dir)
        elif choice == "0":
            break
        else:
            print("0~3 사이의 번호를 입력해 주세요.")
    return 0


def main():
    if len(sys.argv) == 1:
        return run_interactive(DEFAULT_ANTIGRAVITY_DIR)

    parser = argparse.ArgumentParser(description="Antigravity Korean Patcher")
    parser.add_argument("action", choices=["status", "build", "apply", "restore"])
    parser.add_argument("--app-dir", type=Path, default=DEFAULT_ANTIGRAVITY_DIR)
    parser.add_argument("--out", type=Path, default=WORK_DIR / "build" / "app.asar")
    args = parser.parse_args()

    if args.action == "status":
        return cmd_status(args.app_dir)
    if args.action == "build":
        return cmd_build(args.app_dir, args.out)
    if args.action == "apply":
        return cmd_apply(args.app_dir)
    if args.action == "restore":
        return cmd_restore(args.app_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
