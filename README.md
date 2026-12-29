# 3D Model Showcase (`hsh3167/3d-model-showcase`)

GitHub 저장소와 Google Drive에 흩어져 있는 3D CAD, 로봇/AMR 어셈블리, **Mechanomancer** 기구 메커니즘 모델, 그리고 라이브 3D 웹 시뮬레이션을 한곳에 모아 브라우저에서 바로 탐색할 수 있는 **Three.js 3D 쇼케이스**입니다.

- **라이브 쇼케이스 (GitHub Pages):** https://hsh3167.github.io/3d-model-showcase/

---

## 주요 기능

- **인터랙티브 3D 스튜디오 뷰어 (Three.js)**
  - `RoomEnvironment` PBR 스튜디오 조명, OrbitControls 360° 회전/확대/패닝
  - 카메라 프리셋 (`3/4`, `정면`, `측면`, `상면`, `초기화`), 자동회전, 와이어프레임, 바닥 그리드, 다크/라이트 스튜디오 전환
  - Blender `.blend`에서 추출된 애니메이션 클립 재생/정지 및 클립 전환
  - 현재 3D 뷰 PNG 스크린샷 저장 및 전체화면 모드
  - 단축키 지원: `←` / `→` 모델 이동, `W` 와이어프레임, `R` 카메라 리셋
- **로컬 3D 파일 즉시 미리보기**
  - 상단 **로컬 3D 열기** 버튼 또는 뷰포트 드래그 앤 드롭으로 내 PC의 `.glb`, `.gltf`, `.stl`, `.obj` 파일을 서버 업로드 없이 바로 검사
- **GitHub + Google Drive 통합 카탈로그**
  - GitHub의 `.glb` / `.stl` 자산은 기존 GitHub Pages에서 직접 스트리밍해 저장소 중복 용량을 최소화
  - 브라우저가 직접 열지 못하는 Google Drive `.blend`, `.step`, `.stp` 및 GitHub `.step` 어셈블리는 웹용 `.glb`로 자동 변환해 포함
  - 모든 모델에 일관된 Blender Cycles 스튜디오 썸네일(`assets/thumbnails/*.jpg`) 자동 생성
- **라이브 3D 시뮬레이션 허브**
  - `cruze-mechanical-lab`, `amr_project`, `amr_project_lifting_rotating_conveyor`, `ROBOT-AMR-4-AXIS`, `f1_racing_game-3d-`, `CART_RACING` 등 기존 GitHub Pages 3D 웹 앱을 페이지 내 모달 또는 새 탭에서 즉시 체험

---

## 폴더 구조

```text
├── index.html                          # 메인 3D 쇼케이스 페이지
├── styles.css                          # 산업용 스튜디오 다크 테마 디자인 시스템
├── app.js                              # Three.js 뷰어 · 필터 · 시뮬레이션 허브 로직
├── data/
│   └── models.json                     # 자동 생성되는 전체 모델/시뮬레이션 카탈로그
├── models/
│   ├── drive/                          # Google Drive(.blend/.step)에서 변환된 웹용 .glb
│   └── github/                         # GitHub(.step) 어셈블리에서 변환된 웹용 .glb
├── assets/
│   └── thumbnails/                     # Blender Cycles로 렌더링된 16:10 스튜디오 썸네일
├── vendor/three/                       # 오프라인/안정성 보장용 로컬 Three.js r170 ESM
├── scripts/
    ├── sources.json                    # GitHub/Drive 모델 및 시뮬레이션 소스 목록
    ├── sync_models.py                  # 수집 · 변환 · 썸네일 · 카탈로그 생성 CLI
    ├── export_friday_glb.py            # FRIDAY(holiday) 절차적 JS → GLB 추출기
    └── blender_export_and_thumb.py     # Blender 헤드리스 .blend→.glb & 썸네일 렌더러
└── .github/workflows/
    └── sync-github-models.yml          # 매일 04:00 KST / 수동 1클릭 GitHub 자동 동기화
```

---

## 자동 동기화 (GitHub Actions)

이 저장소에는 [`.github/workflows/sync-github-models.yml`](.github/workflows/sync-github-models.yml) 워크플로우가 포함되어 있습니다.

- **정기 실행**: 매일 새벽 **04:00 KST (19:00 UTC)** 자동 실행
- **수동 1클릭 실행**: GitHub 저장소의 **Actions → Sync GitHub 3D Models → Run workflow** 버튼으로 즉시 실행 (`force_rebuild` 또는 특정 모델 ID 지정 가능)
- **스마트 변경 감지**: `data/sync-state.json`에 기록된 각 GitHub 저장소(`holiday`, `ROBOT-AMR-4-AXIS`, `amr_project`, `amr_project_lifting_rotating_conveyor`, `cruze-mechanical-lab`)의 최신 커밋 SHA를 비교해 **실제로 변경된 저장소의 모델만** `.glb` 재변환·썸네일 갱신 후 `master`에 자동 커밋·배포합니다. 변경이 없으면 수 초 만에 종료됩니다.

---

## 새 3D 모델 수동 동기화 및 추가 방법

### 1. 사전 도구 (변환 시에만 필요)
- `gh` (GitHub CLI), `gdrive` (Google Drive CLI)
- `blender` (`.blend` → `.glb` 변환 및 썸네일 렌더링)
- Python 패키지: `pip install trimesh cascadio numpy` (`.step`/`.stp` → `.glb` 변환)

### 2. GitHub / Google Drive에서 새로 추가된 3D 파일 탐색
```bash
python3 scripts/sync_models.py --discover
```

### 3. 새 모델 등록 및 변환 실행
1. `scripts/sources.json`의 `models` 배열에 새 항목을 추가합니다.
2. 아래 명령으로 누락된 모델만 증분 변환·썸네일 생성하고 `data/models.json`을 갱신합니다.
```bash
python3 scripts/sync_models.py
```
- GitHub 변경분만 동기화: `python3 scripts/sync_models.py --github-only --changed-only`
- 특정 모델만 다시 빌드: `python3 scripts/sync_models.py --only hm05-ballista --force`
- 전체 강제 재빌드: `python3 scripts/sync_models.py --force`

### 4. 로컬 미리보기
```bash
python3 -m http.server 8080
```
브라우저에서 `http://localhost:8080`을 열면 바로 확인할 수 있습니다.
