# Antigravity 데스크톱 한글패치 (비공식)

**Google Antigravity 데스크톱 앱(Electron)** 전용 오픈소스 한글패치입니다. (VS Code 기반 IDE용 확장팩이 아닌, 독립 실행형 Antigravity 앱에 맞춰 제작되었습니다.)

## 주요 특징
- **무설치 단일 `.exe` 지원**: 다른 PC에 Python이나 Node.js가 없어도 [Releases](../../releases)에서 `Antigravity-KO-Patch.exe`만 받아 더블클릭하면 바로 적용·복구할 수 있습니다.
- **안전한 비침습적 패치**: `language_server.exe` 바이너리는 건드리지 않고, `resources/app.asar`의 Electron 메뉴/트레이 치환 및 `preload.js` 기반 DOM 실시간 번역(`MutationObserver`)만 적용합니다.
- **코드·입력 보호**: 코드 블록(`pre`, `code`), 에디터(`.monaco-editor`), 터미널(`.xterm`), 사용자가 입력한 채팅 텍스트는 건드리지 않고 UI 크롬과 `placeholder`/`title`/`aria-label`만 번역합니다.
- **자동 백업 및 원상 복구**: 최초 적용 시 원본을 `app.asar.bak`으로 자동 백업하며 언제든 원복할 수 있습니다.
- **총 1,395개 고정 UI 문구 + 동적 정규식 패턴**(주간/5시간 한도 초기화 안내, 에이전트/파일 개수 등) 지원 (`Antigravity 2.37.0` 기준 검증 완료).

---

## 다른 PC에서 사용하는 방법 (권장: `.exe`)
1. [Releases](../../releases/latest)에서 `Antigravity-KO-Patch.exe`를 다운로드합니다.
2. **Antigravity를 완전히 종료**합니다. (시스템 트레이 아이콘 우클릭 → `Quit`)
3. `Antigravity-KO-Patch.exe`를 더블클릭하고 **`1. 한글패치 적용`**을 선택합니다.
4. Antigravity를 다시 실행합니다.
   - 원상 복구가 필요할 때는 `Antigravity-KO-Patch.exe`를 다시 열어 **`2. 원본으로 복구`**를 선택하세요.
   - Antigravity 앱이 업데이트되어 영어로 돌아간 경우, 패처를 다시 실행해 `1. 한글패치 적용`을 누르면 됩니다.

---

## 소스 코드로 직접 실행하는 방법 (Python 3.10+)
```powershell
# 상태 확인
python patch.py status

# 한글패치 적용 (Antigravity 완전 종료 후)
python patch.py apply

# 원본 복구
python patch.py restore

# 전체 무결성·구문·DOM 시뮬레이션 검증
python tools/verify_patch.py
```

## 번역 사전 확장
- `dictionary/ko-dict.json`의 `exact` 또는 `patterns`에 문구를 추가한 뒤 다시 적용하면 됩니다.
- 앱 내 DevTools 콘솔에서 `localStorage.setItem('agy_ko_debug', '1')` 설정 후 새로고침하면 미번역 UI 문구가 `[ko-patch][untranslated:...]` 형태로 출력됩니다.
