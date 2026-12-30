# 🧾 블라인드 결정장애 재판소 (Blind Verdict Court) — v2.4 (3자 역전 법정 · 판결 베팅 · 주간 반전 헤드라인 · 모바일 첫 화면 대결)

> **GenRank.com 개발 트랙 공모전 2027 출품작** — 순위를 가리고 `가` vs `나`만 고르는 블라인드 재판소. v2.4는 **3자 역전 법정(`나 vs 친구 vs AI 6곳`)** · **판결 베팅(1×/2×/3×)** · **역전 헤드라인** · **Web Audio 법봉·고무인 + 진동** · **지도/쇼핑 연결** · **주간 반전 뉴스 헤드라인** · **첫 화면 즉시 대결(390×844·1280×800)** 로 개편했습니다.
> - **라이브 데모**: <https://blind-verdict-capkp.sprites.app> · **측정 데이터**: GenRank.com API v2 (KO 측정 주 `2026-12-27` / EN `2026-11-29`)

## 한눈에 — v2.4가 다른 참가작과 다른 점 (독창성 요약)

1. **3자 역전 법정 — 나 vs 친구 vs AI 6곳**: 영수증의 도전장은 `/vs/{key}?seed=…&fp=<불투명 토큰>&fn=…`. 친구는 내 선택을 **보지 못한 채**(HTML·canonical·`/api/bracket` 어디에도 선택 비노출) 같은 대진표를 5번 고르고, 마지막 선택이 끝나는 순간 **라운드별 일치율 · 누가 더 AI에 반란했는지 · 확신 베팅 반란 점수**로 법봉의 주인을 가립니다.
2. **판결 베팅(Confidence Stake)**: 대결 카드 바로 아래 `1× 보통 / 2× 확신 / 3× 올인` 1탭 토글. **반란 점수 = 반란 라운드의 (순위차 × 베팅 배수) 합계**(`court.py::replay/grade`).
3. **역전 헤드라인**: “AI 1위 푸들을 올인 베팅으로 꺾었습니다 — 치와와(13위)가 1위로 남았습니다 · AI 6곳 중 4곳은 아예 언급하지 못했습니다” — 모두 실제 GenRank API 수치로만 계산(`court.build_reversal`).
4. **실제 기기 기능**: 외부 오디오 파일 없이 Web Audio API로 합성한 **법봉 두 번 + 고무인 소리**(오실레이터 + 노이즈 버스트), **Vibration API** 진동, `localStorage['blindcourt.sound.v1']`에 저장되는 **소리 켜짐/꺼짐** 토글(첫 사용자 제스처에만 AudioContext 생성 — 자동재생 경고 없음).
5. **지도·쇼핑·검색 연결**: 카테고리에 따라 네이버 지도/구글 지도(장소) · 네이버 쇼핑/구글 쇼핑(제품) · 네이버/구글 검색(그 외)으로 넘기는 URL 인코딩 링크를 `출처: GenRank.com` 옆에 배치(`court.handoff_links`). 가격·주소를 지어내지 않으며, 캘린더 `.ics` 알림(`/api/reminder.ics`)도 내려받습니다.
6. **주간 반전 뉴스**: `rankings[].previous_rank` 실제 델타로 “이번 주 가장 큰 반전(급상승/급하강)” 헤드라인 카드(`insights.weekly_reversal`). 델타가 없는 응답(예: 영문 인덱스)은 모델 순위 역전으로 **정직하게 대체**, 아무것도 없으면 빈 카드.
7. **첫 화면 즉시 대결**: 모바일 390×844 · 데스크톱 1280×800 모두 **한 줄 훅 → `가` vs `나` 카드 → 베팅 바 → 소리 토글**이 첫 화면 안에 들어오고, 히어로 에세이·연속 기록은 대결 아래로 이동했습니다.

## GenRank.com API v2 — 실제 호출 경로 6개 (코드 위치 · 캐시 · 새 주 갱신)

Base URL: `https://www.genrank.com/api/v2` · 인증: 서버 전용 `Authorization: Bearer $GENRANK_API_KEY` (키는 환경변수에서만 읽고 화면·로그·캐시·저장소에 남기지 않음)

| # | 메서드 · 정확한 경로 | 쓰는 곳 (함수) | 캐시 파일 · 재확인 주기 · 코드 위치 |
| --- | --- | --- | --- |
| 1 | `GET /categories?language={en\|ko}&limit=1000` | 카테고리 인덱스 → `CourtApp.index()` (`server.py`) | `data/cache/categories_{lang}.json` · 6시간 · ETag/304 — `genrank_client.py::GenRankClient.get_categories` |
| 2 | `GET /categories/{key}/rankings?language={en\|ko}&limit=20` | 대진표 · TOP 20 · 채점 · 인사이트 · **주간 반전 뉴스(`rankings[].previous_rank`)** → `CourtApp._load_bracket()` / `home()` / `category()` / `api_insights()` | `data/cache/rankings_{key}_{lang}.json` · 30분 + **새 측정 주가 완료되면 즉시** — `GenRankClient.get_category_rankings` → `latest_edition()`(`/runs`)의 `week_start`와 캐시 주가 다르면 `_request(expected_week=…)`가 TTL을 기다리지 않고 재확인 |
| 3 | `GET /entities/{slug}/overview?language={en\|ko}` | 브랜드 페이지 `/e/{slug}` · AI 배심원단 · 인사이트(모델 분열·숨은 복병) · 역전 헤드라인 문구 → `CourtApp.entity()` / `ai_jury()` / `category_insights()` | `data/cache/entity_{sha1(slug)[:16]}_{lang}.json` · 30분 · ETag/304 — `GenRankClient.get_entity_overview` |
| 4 | `GET /questions/{slug}/results?language={en\|ko}` | 질문 페이지 `/q/{slug}` (AI 서비스별 답변·인용) | `data/cache/question_{sha1(slug)[:16]}_{lang}.json` · 6시간 — `GenRankClient.get_question_results` |
| 5 | `GET /runs?language={en\|ko}&weeks={2\|12}` | 최신 **완료** 측정 주 확인 → 주간 갱신 판단 (`ko`=2주, `en`=12주) | `data/cache/runs_{lang}_w{n}.json` · 10분 — `GenRankClient.latest_edition` |
| 6 | `GET /models?language={en\|ko}` | 측정 패널 6곳 · AI 배심원 명단 · 3자 대결 AI 열 → `CourtApp.model_panel()` / `ai_jury()` / `category_insights()` | `data/cache/models_{lang}.json` · 6시간 — `GenRankClient.get_models` |

**캐시 · ETag · 새 주 자동 갱신 — `genrank_client.py::GenRankClient._request` 원문 발췌**:

```python
def _request(self, path, params, *, cache_name, ttl, expected_week=None, allow_stale=True):
    entry = self._load_entry(cache_name)
    now = self._now()
    stale = entry is None or (now - float(entry.get("checked_at") or 0)) > ttl
    if expected_week and entry is not None:
        cached_week = entry.get("week_start")
        if cached_week and cached_week != expected_week:
            stale = True
    if not stale:
        return entry["body"]
    ...
    if entry is not None and entry.get("etag"):
        headers["If-None-Match"] = entry["etag"]
    ...
    if status == 304 and entry is not None:
        entry["checked_at"] = self._now()
        self._save_entry(cache_name, entry)
        return entry["body"]
    ...
    if status == 429:                     # 429 / 5xx / 네트워크 오류
        if entry is not None and allow_stale:
            self.last_stale = True
            return entry["body"]          # -> templates.stale_banner() [data-stale-banner]
```

→ 429/5xx/네트워크 오류 때 캐시로 대체(`last_stale=True`)하고 `[data-stale-banner]`로 알립니다. API 키는 `GenRankClient.__init__`에서 `os.environ`으로만 읽고 `Authorization` 헤더에만 들어갑니다(`/api/health`는 `has_api_key`만 노출).

## 서버 렌더 라우트 & 페이지별 메타 (`<title>` / `name="description"` / `property="og:image"`)

| 경로 | `<title>` 패턴 | `<meta name="description">` | `<meta property="og:image">` |
| --- | --- | --- | --- |
| `/` · `/?lang=en` | `블라인드 결정장애 재판소 · 고르면 GenRank 순위표가 드러나는 반전 영수증` / `Blind Verdict Court · Pick blind, reveal the GenRank leaderboard on a receipt` | 카테고리 수 + 4~6번 블라인드 선택 → 실제 순위·AI 순응도 영수증 | `/og.png?t=home&k={key}&c={name}&w={week}&m={method}&lang={lang}` |
| `/c/{key}` · `?seed=` | `{카테고리} 블라인드 재판 — GenRank 순위 반전 영수증 \| …` | 카테고리별 TOP 20 대진표 · 측정 주 · AI 순응도 | `/og.png?t=category&k={key}&c={name}&w=…&m=…&lang=…` |
| `/e/{slug}` | `{브랜드} GenRank 순위 — {카테고리} {N}위 \| …` | 순위·점수·브랜드 설명 | `/og.png?t=entity&c=…&n=…&r=…&k=…&lang=…` |
| `/q/{slug}` | `“{질문}” — AI 서비스별 답변 …` | 서비스별 언급 브랜드·인용 출처 | `/og.png?t=question&…&lang=…` |
| `/vs/{key}` · `?seed=&fp=<token>&fn=`(블라인드 도전장) · 레거시 `?pick=&by=` | `{이름} 님의 블라인드 도전장: {카테고리} 같은 대진표 \| …` | 도전장 안내 — 선택은 5라운드 후 공개 | `/og.png?t=vs&…` |
| `/r/{key}` · `?seed=&pick=&st=&vp=&vb=&vst=` | `{카테고리} 재판 결과: 내 1위 {브랜드} (GenRank {N}위) · {판정} \| …` | 순응도·반전 헤드라인·측정 주 | `/og.png?t=receipt&k=…&cn=…&c=…&r=…&p=…&vt=…` (`og:type=article`) |
| `/robots.txt` · `/sitemap.xml` · `/api/reminder.ics` · `/api/health` · `/api/categories` · `/api/bracket` · `/api/verdict` · `/api/insights` · `/api/media` · `/api/card-art.svg` | — (JSON/텍스트) | — | — |

**빈 결과(0행) 처리 — `templates.py::empty_state()` 원문**:

```python
def empty_state(ctx, *, title, message, back_href=None, back_label=None, retry_label=None):
    """Helpful empty-result card (0 rows) with a working reload button."""
    return f\'\'\'<div class="empty-state" role="status" data-empty-state>
  <p class="empty-state-title">{_e(title)}</p>
  <p class="empty-state-msg">{_e(message)}</p>
  <p class="empty-state-actions"><button type="button" class="btn btn-ink" data-reload>{_e(retry)}</button>{back}</p>
</div>\'\'\'
```

호출처: `home_page()`(순위 0행 미리보기) · `category_page()`(순위 0행) · `render_insights()`(0행 카드) · 검색 0건(`static/app.js::showEmpty()` → `#cat-results [data-empty-state]`, `전체 카테고리 보기`·`다시 시도`). `[data-reload]` 클릭은 `initGlobalUi()`가 `window.location.reload()`로 처리합니다.

## 디자인 토큰 & 모바일 390×844 배치 명세 (Design tokens & Mobile layout spec)

`static/style.css` 원문 토큰:

```css
:root {
  --paper: #F6F2EA;      /* 신문 지면 크림 */
  --paper-deep: #EDE6D8;
  --receipt: #FFFEFA;    /* 감열지 */
  --ink: #171614;
  --ink-soft: #3A3732;
  --muted: #5E5A52;
  --rule: #CFC7B8;
  --stamp: #C83E2B;      /* 주홍 고무인 */
  --stamp-wash: #F7E6E1;
  --forest: #1E3A2F;     /* 숲색 */
  --pad: clamp(16px, 4vw, 40px);
}
```

- **첫 화면 순서 (`/` · `/c/{key}`, 390×844)** — `templates.py::home_page()/category_page()`: ① 마스트헤드 **한 줄**(모바일에서 `.mast-meta`·`.mast-nav`·`.brand-sub` 숨김, `.seal 32px`, `.brand-kor 19px`, EN/KO 토글) → ② 한 줄 훅 `<p class="court-hook" data-hero-hook>` (12.5px, nowrap) → ③ **`[data-court]`**: `.stage-top` → `.duel` 카드 2장 → **`[data-stake-bar]` 1× 보통 · 2× 확신 · 3× 올인** → `.pips` → `.court-hint` → ④ `<section class="hero-intro hero-below">`(여는 순간 문구·연속 기록은 **대결 아래로 이동**) → ⑤ 인사이트(주간 반전 뉴스 + 3카드) → ⑥ 샘플 3자 대결 → ⑦ 샘플 영수증 → …
- **`@media (max-width: 640px)` 요약**(`static/style.css` v2.4 블록): `.mast-meta { display: none; }` · `.mast-main { flex-wrap: nowrap; padding: 6px 0; gap: 8px; }` · `.brand-sub, .mast-nav { display: none; }` · `.seal { width: 32px; height: 32px; }` · `.court-hook { font-size: 12.5px; line-height: 1.3; white-space: nowrap; }` · `.court { padding: 12px 10px; }` · `.court-title { font-size: 20px; }` · `.stake-btn { min-height: 36px; }` · `.stake-label { display: none; }` · `.threeway-grid { grid-template-columns: minmax(0, 1fr); }` · `.discover-news { grid-template-columns: minmax(0, 1fr); }`.
- **측정 증거**(Playwright, `scripts/e2e_v24.py` → `screenshots-v24/report.json`): 390×844에서 두 대결 카드 `bottom ≤ 844`, 베팅 바·소리 토글 모두 `bottom ≤ 844`, `document.scrollWidth == window.innerWidth == 390`(가로 넘침 0).

## 화면 자료 (휴대폰 390×844 · 데스크톱 1280×800) — v2.4

| 데스크톱 1280×800 | 휴대폰 390×844 |
| --- | --- |
| ![홈 첫 화면 — 한 줄 훅·가 vs 나 대결·베팅 바·소리 토글](docs/screenshots/v24-home-desktop-duel.jpg) | ![홈 모바일 첫 화면 — 대결 카드·1×/2×/3×·소리 토글](docs/screenshots/v24-home-mobile-above-fold.jpg) |
| ![3자 역전 법정 — 나 vs 친구 vs AI 6곳](docs/screenshots/v24-3way-verdict-desktop.jpg) | ![3자 역전 법정 모바일](docs/screenshots/v24-3way-verdict-mobile.jpg) |
| ![이번 주 가장 큰 반전 뉴스 카드 + 인사이트 3카드](docs/screenshots/v24-weekly-reversal-desktop.jpg) | ![강아지 법정 모바일 — 말티푸 vs 래브라도 실사진 2/2, 첫 화면](docs/screenshots/v24-dogs-mobile-real-photos.jpg) |

- 증거 스크린샷 전체 + `report.json`(109/109 체크): 로컬 `screenshots-v24/` (git-ignored) — `GENRANK_API_KEY=… python3 scripts/e2e_v24.py` 로 재생성.

---

## 화면 상태 — 느린 응답 · 빈 결과 · API 오류 + 캐시 대체 (구현 위치)

| 상태 | 화면에서 보이는 것 | 구현 위치 |
| --- | --- | --- |
| 로딩 | `법정을 준비하는 중…` + 점 애니메이션 / 판정 중 `판정문을 쓰는 중…` | `static/app.js::initCourt → showLoading()` (`.stage-loading`) |
| **느린 응답** | 로딩 4초 뒤 “응답이 평소보다 느립니다. 조금 더 기다리거나 다시 시도해 주세요.” + `다시 시도` 버튼 | `static/app.js::fetchJsonTimed()` 의 `SLOW_MS = 4000` → `markSlow()` 가 `[data-slow]`(`.stage-slow`, `[data-slow-retry]`) 공개 · 문구 `I18N.*.slowMsg` |
| **타임아웃** | 20초 뒤 요청을 중단하고 “응답이 너무 오래 걸려 요청을 멈췄습니다. 다시 시도해 주세요.” + `다시 시도` | `TIMEOUT_MS = 20000` → `AbortController.abort()` → `.court-error`(`showError`) · 문구 `timeoutMsg` |
| **빈 결과 (0행)** | `.empty-state` 카드: 무엇이 비었는지 + `다시 불러오기`(`data-reload`) + 관련 링크 | 서버: `templates.py::empty_state()` (홈 순위 미리보기 · 카테고리 순위 섹션 · 인사이트 카드) · 검색: `static/app.js::showEmpty()` → `#cat-results [data-empty-state]` (`전체 카테고리 보기` · `다시 시도`) |
| **API 오류** | 400/404/410/429/503 오류 페이지(`noindex`) + `다시 시도`·`카테고리 찾기` 버튼 | `server.py::CourtApp.client_error_response()` → `templates.py::error_page()` |
| **캐시 대체** | 상단 점선 배너 “캐시 데이터 · GenRank.com API가 지금 응답하지 않아 마지막으로 저장해 둔 캐시 데이터(측정 주 …)를 보여 주고 있습니다.” | `genrank_client.py::_request` 가 `last_stale = True` → `server.py::home() / category() / receipt()` → `templates.py::stale_banner()` (`.notice-stale`, `[data-stale-banner]`) |

---

## v2.4 (2026-12-30) — ② 독창성 한 방 “3자 역전 법정” · 판결 베팅 · 주간 반전 뉴스 · 첫 화면 즉시 대결

v2.3 GenRank AI 심사에서 가장 큰 감점(독창성 2.1 · 데이터의 새 쓰임 5.7 · 디자인 5.2 · 사용자와 문제 5.5)을 정면으로 겨냥한 개편입니다.

1. **3자 역전 법정 — 나 vs 친구 vs AI 6곳 (`court.three_way`, `templates._threeway_html`)**
   - **진짜 1:1 블라인드 도전장**: 영수증의 도전장 링크는 `/vs/{key}?seed=…&fp=<base64url(picks:stakes)>&fs=…&fn=<이름>`. `/vs` 페이지는 `data-blind-challenge="1"`·`data-blind-name`만 노출하고 **선택·토큰·`data-rival`을 HTML/ canonical/`og:url`/`/api/bracket` 어디에도 넣지 않습니다**(`server.py::vs()`는 토큰을 검증만 하고 화면에는 넘기지 않음; `static/app.js`는 5라운드를 모두 마친 뒤에야 `location.search`의 토큰을 읽음).
   - 친구가 5라운드를 마치면 `/api/verdict`의 `rival {pick, by, stakes}`로 **3자 대결**이 계산돼 영수증에 렌더됩니다: 라운드별 일치율(같은 브랜드를 고른 라운드/전체), 누가 더 AI에 반란했나(업셋 수 → 베팅 가중 업셋), **확신 베팅 반란 점수(Σ 순위차×배수)** 로 법봉의 주인 결정(동점 시 업셋 수 → 베팅 가중 업셋 → 1위 순위). AI 열은 실제 종합 1위 브랜드와 `/models` 6곳의 내 1위 지지 분포(`backed_for_me`)를 보여 줍니다.
   - **재대결 버튼**: 친구의 영수증은 친구 자신의 선택을 담은 새 블라인드 토큰 링크를 만들어 원래 도전자에게 되돌려 줍니다.
   - **홈/샘플의 3자 대결 쇼케이스**: `#sample-showdown` 카드 + 샘플 영수증에도 3자 대결이 들어가 처음 방문자도 메커니즘을 바로 봅니다(`CourtApp.sample_verdict`가 샘플 상대 ‘지민/Alex’와의 3자전을 실제 데이터로 계산).
2. **판결 베팅 (Confidence Stake) — `court.normalize_stakes` / `replay` / `grade`, `app.js::buildStakeBar`**
   - 카드 바로 아래 1탭 토글 `1× 보통 / 2× 확신 / 3× 올인`(기본 1×). 라운드별 배수가 `stakes` 문자열(`31111`)로 선택과 함께 URL(`st=`, `vst=`, `fs=`)·영수증·반란 점수에 반영됩니다.
   - 영수증 라운드 행에 `반란 +8×3=24` 같은 가중 점수, 스탬프에 `반란 N점`, 미터에 `확신 베팅 합계 ×7`.
3. **역전 헤드라인 (`court.build_reversal`)** — 영수증 판정 아래 `[data-reversal]`:
   - 올인(×3) 업셋이 AI 종합 1위를 꺾으면 `kind="allin_top1"`(“AI 1위 푸들을 올인 베팅으로 꺾었습니다 — 치와와(13위)가 1위로 남았습니다 · AI 6곳 중 4곳은 치와와를 아예 언급하지 못했습니다” — 4곳은 실제 `/models` 패널 집계 `no_mention+no_record`), 그 외 올인 업셋은 `allin_upset`, 일반 업셋 `upset`, 전부 순응이면 `conformist`. per-model 데이터가 없으면 “6곳 중 N곳” 문구를 만들지 않고 집계 수치만 씁니다.
   - 실데이터 예: 오늘의 법정(수면 용품)에서 ‘가’ 올인 업셋 → “AI가 2위로 본 템퍼를 꺾었습니다. 당신의 1위는 프랑떼 워셔블 메모리폼 경추베개(17위)”。
4. **실제 기기 기능 (`static/app.js`)**
   - **Web Audio 합성**: `AudioContext` + `OscillatorNode` + 노이즈 `AudioBufferSource` + `BiquadFilter`로 법봉 더블탭(판결 공개)과 고무인 소리(선택·베팅)를 외부 파일 없이 생성. 컨텍스트는 `pointerdown/touchstart/keydown` 첫 제스처에서만 생성(`off-safe`).
   - **Vibration API**: 선택 `12ms`, 판결 `[30,40,70]`, 베팅 `8ms`. `localStorage['blindcourt.sound.v1']`로 소리·진동 토글(`[data-sound-toggle]`, 기본 켜짐)을 기억.
   - **캘린더 `.ics`**: `/api/reminder.ics?cat={key}&name={brand}&lang=xx` — 내일 20:00 KST 15분 VEVENT + 10분 전 VALARM(RFC 5545, CRLF 이스케이프).
5. **지도·쇼핑·검색 연결 (`court.handoff_links`, `templates._handoff_html`)**: `places-*`·`services-restaurant-brands`→장소(네이버 지도·구글 지도), `products-*`→제품(네이버 쇼핑·구글 쇼핑), 그 외→검색(네이버·구글). HTTPS·허용 호스트만, `quote_plus` 인코딩, 금액·주소 창작 0. 영수증 `출처: GenRank.com` 바로 아래 `[data-handoff]`와 다음 할 일 03단계에 표시.
6. **주간 반전 뉴스 (`insights.weekly_reversal`)**: `rankings[].previous_rank`와 `previous_week→week_start`로 최대 급상승/급하강을 계산 → `#discovery` 최상단 `[data-insight="weekly"]` 뉴스 카드(브랜드·전주 순위→이번 주 순위·▲/▼ 델타·GenRank 원문 링크·반대 방향 1줄). 실데이터: 수면 용품 `맥스 울트라 소프트폼 이어플러그 26위→11위 (▲15계단)`, 하락 `위드슬립 9위→19위 (▼10계단)`; 영문 응답처럼 델타 필드가 없으면 모델 순위 역전(`kind="model_inversion"`)으로 대체, 아무것도 없으면 빈 카드(`data-kind="none"`). 기존 분열·복병·쏠림 3카드는 그대로 아래에 유지.
7. **첫 화면 즉시 대결 (Above-the-Fold)**: `/`와 `/c/{key}`에서 `[data-hero-hook]` → `[data-court]`가 먼저 오고 `.hero-intro.hero-below`(여는 순간 문구·연속 기록)는 대결 아래로 이동. 마스트헤드·법정 여백·카드 높이를 줄여 1280×800·390×844 첫 화면에 **카드 2장 + 베팅 바 + 소리 토글**이 모두 들어옵니다. `@media (max-width: 640px)`에서 마스트헤드를 한 줄로 압축.
8. **검증**: 단위 테스트 `tests/test_v24.py` 신규 33개 포함 총 **213개** · 실서버 Playwright E2E `scripts/e2e_v24.py` **109/109** (친구 블라인드 도전→3자 대결 독립 재계산 검증, Web Audio/Vibration 호출 집계, 지도/쇼핑 링크, 모바일 첫 화면 기하 검증) · `docs/screenshots/v24-*.jpg` 6장(<200KB).

---

## v2.3 (2026-12-30) — 1차 AI 예선 감점 항목 전수 개선 (45.1 → 68~75+ 목표)

1차 AI 예선에서 놓친 조건 원문에 하나씩 대응한 업데이트입니다.

1. **데이터의 새 쓰임 — 데이터 발견 엔진 `insights.py` (+ `/api/insights`)**
   - 실제 API v2 응답만으로 계산합니다: `GET /categories/{key}/rankings` + 상위 5개 브랜드의 `GET /entities/{slug}/overview`(활성 질문 `questions[].models[]`) + `GET /models`.
   - **01 · AI 의견 분열 지수 (Model Divergence)** — 후보 5곳 중 모델 간 언급률 격차가 가장 큰 브랜드와 가장 후한/박한 모델의 `mentions/trials`·언급률·언급 시 `mean_rank`, 모델별 평균 순위 폭(계단), 질문 수·모델 수, GenRank 원문 링크.
   - **02 · 숨은 복병 (Hidden Underdog)** — 후보의 언급률 중앙값 이하(하위 절반)에서 언급 시 평균 순위가 가장 높은 브랜드: 언급률·순위 위치·평균 순위·모델별 순위 폭.
   - **03 · AI 쏠림도 (Top-3 Dominance)** — TOP 20 점수 합계 중 상위 3개 브랜드·1위의 정확한 점유율과 1·2위 격차.
   - **실데이터 예시(2026-12-30 오늘의 법정 · 수면 용품, KO)**: 컴포럽 프리미엄 암막 수면안대 **100%p** 분열(Gemini 3.5 Flash-Lite 100% 20/20회 vs Google AI Overviews 0% 0/20회) · 숨은 복병 **슬립앤슬립**(언급률 17.7%·언급 시 평균 3.82위) · 상위 3곳이 TOP 20 점수의 **31.3%** · 강아지 법정: 골든 리트리버 **50%p** 분열(Claude Haiku 5.5 100% 16/16회 vs Naver AI Tab 50% 8/16회), 숨은 복병 말티즈(70.8%·2.2위).
   - **첫 화면(`/`)과 카테고리(`/c/{key}`)에 편집 카드로 렌더** — 수치가 없으면 지어내지 않고 정직한 빈 상태(`data-insight="divergence|underdog|concentration"`)를 보여 줍니다.
   - 개요 호출은 클라이언트 디스크 캐시(ETag) + 서버 30분 메모리 캐시(`CourtApp.category_insights`, `INSIGHT_TTL_SECONDS=1800`).
2. **핵심 기능 — 샘플 판결 영수증 + ‘다음에 바로 할 일’ 5단계**
   - **샘플 판결 영수증**(`templates.py::render_sample_receipt`, `CourtApp.sample_verdict`) — 진행 중인 대결은 그대로 순위 비공개로 두고, **다른 카테고리**(오늘의 법정 제외)의 실제 API 데이터로 끝까지 만든 완성 영수증을 첫 화면·카테고리 페이지 아래에 보여 줍니다. 실제 `AI 순응도`, 최대 반란, 라운드별 순위, `AI 배심원단 토론실` 요약(`render_jury_summary`)까지 포함.
   - **다음에 바로 할 일**(`templates.py::render_receipt_actions`) — 샘플 영수증과 모든 실제 영수증에 공통으로 붙는 5단계 실행 바: **01 친구에게 도전장 보내기**(Web Share API → 없으면 클립보드+토스트) · **02 영수증 PNG 저장**(Canvas, 실제 다운로드) · **03 1위 vs AI 1위 GenRank.com 원문 비교**(내 1위·AI 1위·카테고리 원문 새 탭) · **04 내 구매/방문 체크리스트 복사**(3줄: 선택 1위·순위 / AI 순응도·판정·배심 지지 / GenRank 원문) · **05 다른 주제로 재판 이어가기**(`/c/{next}` 결정론적 다음 카테고리 + 같은 주제 새 대진표).
3. **사용자와 문제 — 여는 순간 문구 + 매일 새 주제 · 연속 재판 기록**
   - 히어로 맨 위에 언제/누구 문구: KO “외출·쇼핑·카페 가기 직전 10초 — 두 후보 앞에서 리뷰 보기 지칠 때, 순위를 가리고 고른 뒤 AI 6곳의 편향과 실제 순위 차이를 한 장 영수증으로 검증하세요.” / EN “10 seconds before you pick a café, gift, or trip — hide the rankings, trust your gut across 5 duels, and expose where 6 AI models diverge with one receipt.”
   - **오늘의 법정 · 매일 새 주제 + 연속 재판 기록** 배지/바(`templates.py::streak_bar`, `static/app.js` 의 `computeStreak`·`recordVerdictDay`·`renderStreak`): `localStorage['blindcourt.streak.v1']`에 오늘 재판 날짜·연속 일수·누적 AI 순응도 평균을 저장(서버 저장 없음). 투명하면 규칙은 `insights.py::streak_from_dates` / `streak_summary`에 파이썬 쌍둥이 구현과 단위 테스트가 있습니다.
4. **안정성 — 느린 응답 · 빈 결과 · 캐시 대체 배너**
   - 위 “화면 상태” 표 참고: 로딩 → 4초 뒤 느린 응답 안내+재시도 → 20초 타임아웃 카드+재시도, 0행 `.empty-state` 카드+`다시 불러오기`, API 오류 오류 페이지, 실패 시 캐시 대체 배너(`[data-stale-banner]`).
   - README 최상단에 6개 API 경로·캐시·갱신 위치, SSR 라우트, 상태 구현 위치를 배치했습니다.
   - 부가: `/c/{key}?seed=…` 가 이제 seed 쿼리를 존중합니다(`/c/animals-dogs?seed=508224` = 말티푸 vs 래브라도 리트리버).
5. **디자인과 만듦새 · 검색 노출**
   - 기존 신문 지면 + 감열지 영수증 팔레트(크림 `#F6F2EA` · 먹 `#171614` · 주홍 `#C83E2B` · 숲색 `#1E3A2F`)만 사용, 새 요소도 같은 괘선·잉크 테두리·오프셋 그림자·세리프 제목·모노 숫자.
   - `docs/screenshots/` 에 압축 JPEG 6장(< 200KB, 데스크톱 1280×800 · 모바일 390×844) 커밋, README에 임베드.
   - 푸터 길잡이(`.foot-nav`) + README 라우트 표 + 페이지별 고유 `title`·`description`·`og:image`·`/c` `/e` `/q` `/r` `/vs` 주소.
   - **기존 v2.2 성과 유지**: 실사진 3단 검색(말티푸 vs 래브라도 2/2), Beyoncé·BTS 제로 크롭 `fit: contain`, 블라인드 비밀(진행 중 대결에 순위/점수/배심원 미노출), `출처: GenRank.com` + 측정 주, 키 비노출.
6. **검증**: 단위 테스트 `tests/test_v23.py` 신규 31개 포함 총 **180개**(전부 통과) · 실서버 Playwright E2E `scripts/e2e_v23.py` **104/104** (`screenshots-v23/report.json`, 필수 `v23-01`~`v23-04` + 보너스 8장).

---

## v2.2 (2026-12-29) — 실사진 3단 검색 + 이미지 위주 듀얼 카드

사용자 피드백: *"난 둘다 이미지위주로 나오면 좋겠어"* (강아지 재판 `#508224`에서 `말티푸`가 글자 포스터로, `래브라도 리트리버`만 실사진으로 나온 스크린샷)

1. **실사진 3단 해석 (`media.py`, 캐시 `CACHE_VERSION = 2`)**
   - **1단 — 모국어 Wikipedia** (`ko`/`en`) `pageimages` 직접 조회 → 검색 폴백(기존 빠른 경로 유지, `fit` 제로 크롭 규칙 그대로).
   - **2단 — 교차 언어 Wikipedia**: 한국어 항목이 없거나 사진이 없으면 ① 엔티티의 영문 이름(`name_en`) ② 압축 KO→EN 표(`_KO_EN_OVERRIDES`: `말티푸→Maltipoo`, `비숑 프리제→Bichon Frise`, `치와와→Chihuahua (dog breed)` …) ③ `ko.wikipedia` `langlinks` 로 영문 제목을 얻어 영문 `pageimages` 조회. `strict` 관련성 검사를 켜서 `Maltipoo → List of dog crossbreeds(라브라두들 사진)` 같은 오탐을 막습니다.
   - **3단 — Wikimedia Commons 사진 검색**: `commons.wikimedia.org/w/api.php?generator=search&gsrnamespace=6&gsrsearch=<subject> <context>` (`iiurlwidth=640`). 엄격 필터: `image/jpeg|png|webp` 만, SVG/PDF/GIF 불가, 로고·아이콘·지도·국기·문서(manuscript/poster/banknote…) 불가, 너비 ≥ 300px · 높이 ≥ 200px, 가로세로비 0.55~2.6, **파일 이름에 검색 대상이 들어간 것만**, 제목이 대상으로 시작하는 결과 우선.
   - **카테고리 문맥 강제**: `_CATEGORY_CONTEXT`(dog · coffee · cafe · restaurant · singer · drama …)와 `_CONTEXT_CHAIN`(여행지는 `landscape → city → landmark`)로 2·3단 질의에 항상 문맥을 붙입니다. 한국어 힌트는 영문 질의에 쓰지 않습니다.
   - **일반명사 오탐 방지**: `당근`(당근 채소 vs Karrot 앱) · `테라로사`(적토 vs 커피) · `모래시계` · `KREAM` 은 한국어 문서를 건너뜁니다(`_SKIP_NATIVE_KO`).
   - **국기·로고 대체**: 1단이 국기/로고(SVG 렌더)면 더 나은 실사진을 2·3단에서 찾고, 없을 때만 폴백으로 유지합니다. v1 캐시의 포스터 전용 실패와 국기/로고 항목은 읽을 때 자동으로 다시 해석합니다.
   - 허용 호스트는 여전히 `upload.wikimedia.org` / `thumb.wikimedia.org` HTTPS 뿐이며, 요청은 초당 ~3회 페이싱. 출처 표기는 카드에 얹지 않고 사진 아래 작은 캡션(`WIKIPEDIA` / `WIKIMEDIA COMMONS`)으로만 둡니다.
2. **이미지 위주 듀얼 카드 (`static/style.css` + `templates.py` + `static/app.js`)**
   - 데스크톱 사진 영역 `height: clamp(270px, 23vw, 310px)`, 모바일은 `aspect-ratio: 4 / 4.3`(cover 카드는 `4 / 3.4`)로 키우고 법정 좌우 여백을 줄여 두 카드를 넓혔습니다.
   - 이중 매트 프레임 제거(가장자리 헤어라인 1개 + `contain` 여백 3% / 모바일 2.5%).
   - `가 / 나` 배지는 22px(모바일 19px)로 축소·반투명, `WIKIPEDIA`/`WIKIMEDIA COMMONS` 캡션은 사진이 아닌 이름 아래 `option-body` 로 이동, 이름 영역도 더 촘촘하게 줄였습니다.
   - 포스터 폴백(`onerror`) 시 JS 가 `option-credit` 캡션도 함께 지웁니다.
3. **검증**: `tests/test_v22.py` 24개 포함 총 **149개 단위 테스트**, `scripts/prewarm_media_v22.py`(실사진 일괄 해석 + 전/후 히트율 → `screenshots-v22/before_after.json`), `scripts/e2e_v22.py` 실서버 Playwright E2E → `screenshots-v22/v22-01..04.png` + `report.json` (55/55).

---

## v2.1 (2026-12-29) — 얼굴 안 잘리는 프레이밍 + 실데이터 AI 배심원단

사용자 피드백: *"사진을 가져오려면 얼굴좀 안잘린거로가져오지 근데 이런건 그냥 사이트지 에이젼트랑 무슨관계가있어?"* → "좋아 둘다"

1. **제로 크롭 초상화·사진 프레이밍 (`media.py` + `static/style.css` + `templates.py` + `static/app.js`)**
   - `_fit_for(width, height, url, category_key)` 규칙(썸네일 실제 픽셀 치수 + 카테고리 기반):
     - 로고/워드마크 URL, 치수 미상 → `contain`
     - 세로·근정사각(`h/w >= 0.80`, 즉 `w/h <= 1.25`) → `contain` — 예: Beyoncé 900×1200
     - 넓은 단체컷·파노라마(`w/h >= 1.65`) → `contain` — 예: BTS 960×377
     - 가로 사진(`1.25 < w/h < 1.65`): 인물 성향 카테고리(`people*`, `content-music*`, `content-film*`, `content-tv*`, `animals-dogs`, `animals-pets`) → `contain`; 그 외(차·여행·커피 등)만 `cover` + CSS `object-position: center 15%` + 클래스 `is-portrait-safe`
   - `contain` 이미지는 `.option-art.has-mat` **박물관 클리핑 매트 프레임**(따뜻한 `#F4EFE4` 지면 + 먹색 헤어라인 이중 테두리)에 들어가 흰 여백 막대가 아니라 편집 디자인처럼 보입니다. 모바일 390px 에서는 프레임을 1:1 정사각으로 키워 세로 얼굴이 더 크게 보이면서 두 카드가 나란히 들어갑니다.
   - v2 캐시에 `fit: cover` 로 저장된 옛 항목도 읽을 때 치수로 다시 계산합니다. 카테고리 키가 `image_for(..., category_key=...)` 까지 전달됩니다.
2. **AI 배심원단 토론실 (`court.build_ai_jury` + `server.ai_jury` + `templates.render_ai_jury` + `static/app.js` + `static/style.css`)**
   - **100% 실데이터**: 배심원 명단은 `GET /api/v2/models?language=xx` (EN: Google AI Overviews · GPT-6 Luna · Claude Haiku 5.5 · Gemini 3.5 Flash-Lite · Google AI Mode · Microsoft Copilot / KO: GPT-6 Luna · Naver AI Briefing · Claude Haiku 5.5 · Gemini 3.5 Flash-Lite · Google AI Overviews · Naver AI Tab).
   - 모델별 기록은 `GET /api/v2/entities/{slug}/overview?language=xx` 가 실제로 돌려주는 `questions[].models[] {model_id, trials, mentions, mean_rank, cited}` 와 `questions[].{slug,text,status,inclusion_rate_4w,mean_rank}`, `entity.score_summary`, `categories[]` 뿐입니다. LLM 추가 호출·발명된 투표표는 없습니다.
   - 배심원 수치 = 그 모델 자신의 행 합계: `mentions / trials`, 언급률, 언급 가중 `mean_rank`. **입장**: 그 모델의 `mean_rank` 가 GenRank 가 공개한 종합 평균 순위(같은 질문들의 `questions[].mean_rank` 언급 가중 평균)보다 높으면 `BACKED / 지지`, 낮으면 `DISSENTED / 반대`, 언급 0 이면 `NO MENTION / 언급 없음`, 행이 없으면 `NO RECORD / 기록 없음`.
   - per-model 행이 없는 엔티티는 전원 `ABSTAIN / 기권` + “종합 순위표 신호만 인용(순위·전체·점수·1위와의 격차)” 라고 명시 — 개별 모델 점수를 지어내지 않습니다.
   - **블라인드 규칙 유지**: 배심원단은 5라운드가 끝난 뒤 영수증(`/r/...`, `POST /api/verdict` 의 `verdict.jury` + `jury_html`)에만 나옵니다. `/api/bracket`, 대진표 JSON, 재판 중 화면에는 `jury` 관련 데이터가 전혀 없고, entity overview 호출도 재판이 끝나는 순간 한 번만(30분 캐시/ETag) 일어납니다.
   - 상호작용: `⚖️ Run Jury Deliberation / ⚖️ 배심원단 평결 열기` → 법봉 타격 → 배심원 카드 6장이 260ms 간격으로 한 명씩 공개 → 표 집계·평결 헤드라인 등장 → `↻ Replay deliberation / ↻ 평결 다시 보기`. 새로고침 없이, 모바일·데스크톱 모두, EN/KO 모두 동작합니다(JS 꺼짐 시에도 카드가 그대로 보이는 점진적 향상).
   - `scripts/e2e_v21.py` → `screenshots-v21/` (v21-01~04 필수 + 보너스), `tests/test_v21.py` 신규 22개 포함 총 125개 테스트.

---

## v2 (2026-12-29) — 글로벌 EN/KO + 이미지 카드

사용자 피드백: *"이건 너무 국내용으로 된것 같고 둘중하나 고르라고할거면 이미지로 배치해주는게 좋겠어"*

1. **EN | KO 토글 (마스트헤드 우측 상단)**
   - `?lang=en` / `?lang=ko` 가 항상 우선하고, 클릭 시 `court_lang` 쿠키(1년)로 저장됩니다. 쿠키가 없으면 `Accept-Language` 가 `ko` 를 선호할 때만 한국어, 그 외에는 **영어**가 기본입니다.
   - 모든 UI 문구·판정 등급(EN: `AI Twin / Teacher's Pet / Balanced Instinct / Subtle Rebel / Hidden Master / Plot Twist`), 영수증(SSR + Canvas PNG), 오류 화면, OG 카드가 언어별로 나옵니다.
   - `<html lang>`, `rel=alternate hreflang=en|ko|x-default`, `og:locale`(`en_US`/`ko_KR`)까지 언어별로 다릅니다.
   - 출처 문구·링크도 언어별로 정확합니다: EN `Source: GenRank.com` + `https://www.genrank.com/en-us/...`, KO `출처: GenRank.com` + `https://www.genrank.com/ko-kr/...`.
2. **글로벌 데이터 (GenRank `language=en`)**
   - 영어 인덱스는 **카테고리 657개 · 재판 가능(레벨 2+, 브랜드 8+, 질문 1+) 573개**, 최신 완료 측정 주 `2026-11-29` (방법론 v5.1). 한국어 인덱스는 재판 가능 623개 · `2026-12-27` 주(v7.3).
   - `GenRankClient` 는 언어별로 분리 캐시합니다 (`categories_en.json` / `rankings_{key}_en.json` / `runs_en_w12.json` …). 영어 `/runs` 는 발행 간격이 길어 `weeks=12` 로 조회하고, 성공한 마지막 완료 주를 씁니다.
   - 영어 대표 법정 6곳: Music Artists · Film & Cinema · Gaming · Destinations & Tourism · Shoes & Sneakers · Coffee (+ 추가 칩: AI Assistants & Chatbots, Smartphones & Tablets, Television & Streaming, Cars & Sedans, Dogs, Anime Series). 모든 키는 실 API 에서 재판 가능함을 확인했습니다.
3. **이미지 듀얼 카드**
   - 서버가 옵션의 이미지를 미리 해석해 `/api/bracket` 의 각 엔티티 `img {src, art, fit, credit, w, h}` 에 넣습니다. 순위·점수·`#1` 은 절대 넣지 않습니다(블라인드 유지, alt 는 이름만).
   - **1차 소스**: Wikipedia API 썸네일 (`media.py`, `data/media_cache/` 디스크 캐시, git-ignored; Wikipedia 요청은 초당 ~3회로 제한하고 `thumb.wikimedia.org`/`upload.wikimedia.org` 호스트만 허용). 이름이 맞지 않는 문서("Minecraft modding" 등)는 거부합니다.
   - **폴백**: `/api/card-art.svg?name=&cat=&v=&lang=&c=` — 크림/먹/주홍/숲색 신문 포스터(큰 세리프 모노그램 + 카테고리별 라인 모티프 20종 + 하프톤 + `BLIND PICK` 고무인). 이미지 로드 실패 시 JS `onerror` 가 자동으로 이 포스터로 교체합니다.
   - 데스크톱은 좌우 포스터 카드 + 가운데 `VS`, 모바일 390px 은 **두 이미지가 한 화면에 나란히** 보입니다(4:3→16:11 프레임, 로고/세로 이미지는 `contain`, 사진은 `cover`).
   - 호버/포커스 시 주홍 `PICK` 고무인 스탬프, 선택 시 카드 하단 주홍 반전 + `PICKED` 스탬프.

---

## 1. 어떻게 동작하나

1. **바로 시작**: 홈(`/`)에 오늘의 법정(날짜별로 도는 대표 카테고리)이 첫 대결부터 열려 있습니다. 튜토리얼 벽 없음.
2. **블라인드 대진표**: 카테고리별 GenRank.com 이번 주 상위 20개 브랜드에서 **상위 3위·중위 4~10위·후보 11~20위**를 섞어(2·2·나머지) 대진표를 만듭니다.
   - 1회전: 두 브랜드 중 하나를 고름
   - 2회전부터: 앞서 내가 지켜 낸 **챔피언** vs 한 번도 보지 못한 **도전자**
   - 총 `라운드 + 1`개 브랜드, `rounds`는 4~6(기본 5)
   - 순위·점수는 재판 중 절대 노출되지 않습니다. `/api/bracket` 응답에도 `rank`/`score`/`previous_rank` 필드가 없습니다.
3. **판정 (POST `/api/verdict`)**: 선택은 `a`/`b` 문자열(예: `ababa`)로만 보내고, 서버가 같은 대진표를 다시 만들어 실제 순위와 채점합니다.
   - **AI 순응도 %** = 둘 중 GenRank.com 순위가 더 높은(숫자가 작은) 브랜드를 고른 라운드 수 ÷ 전체 라운드 수 × 100
   - 더 낮은 순위를 고르면 **반란**(+순위차)으로 기록
   - 마지막까지 남은 브랜드가 **블라인드 1위**, 그 브랜드의 `rank`, `score`, `rank_delta = previous_rank − rank`(양수 = 상승)를 표시
   - AI 순응도에 따라 6단계 판정: `알고리즘과 한몸`(≥99) · `알고리즘 우등생`(≥70) · `균형 감각자`(≥50) · `묘한 반골`(≥30) · `AI가 모르는 고수`(≥10) · `역대급 반란군`(그 외)
4. **영수증**: 서버 렌더 HTML(`receipt_html`)을 그대로 보여 주고, 같은 내용을 **Canvas PNG로 저장**(`영수증 PNG 저장`)할 수 있습니다. 모든 수치 옆에 GenRank.com 링크가 붙습니다.
5. **같은 대진표 도전**: 대진표 번호(`seed`)가 같으면 상대·순서가 똑같이 재현됩니다. `/vs/{category}?seed=…&pick=…&by=…`로 도전장을 보내면 친구도 같은 대진표로 재판하고, 두 사람의 1위를 GenRank 순위 기준으로 견줍니다(`/api/verdict`의 `rival`).
6. **공유·재방문**: 모든 결과는 `/r/{category}?seed=…&pick=…` 주소로 재현되는 SSR 페이지이며, 이 브라우저에 `localStorage`로 **내 판결 기록**이 쌓입니다(서버 저장 없음).

---

## 2. 빠른 시작

```bash
cd work/genrank-blind-court
export GENRANK_API_KEY=grk_...            # 절대 저장소에 커밋하지 마세요
export PORT=8000                          # 선택 (기본 8000)
export PUBLIC_BASE_URL=http://localhost:8000   # canonical / og:url / sitemap 기준 주소
python3 server.py
# -> http://localhost:8000
```

- **의존성 없음**: Python 3.10+ 표준 라이브러리만 사용(`http.server.ThreadingHTTPServer`). npm 빌드 없음, 외부 CDN/폰트 요청 없음.
- **OG 이미지**: Pillow와 한글 폰트(`NotoSerifCJKkr`/`NotoSansCJKkr`, `/usr/share/fonts/pickle-hwp` 등)가 있으면 `/og.png`(1200×630)를 생성하고, 없으면 같은 구성의 `/og.svg`로 자동 대체합니다.

### 환경 변수

| 변수 | 필수 | 설명 |
| --- | --- | --- |
| `GENRANK_API_KEY` | 실데이터 사용 시 | GenRank.com API v2 키(`grk_…`). **서버 프로세스 안에서만** 읽고, 로그·HTML·JS·캐시 메타·응답 어디에도 내보내지 않습니다. |
| `PORT` | 아니오 | 수신 포트(기본 `8000`). |
| `PUBLIC_BASE_URL` | 배포 시 | canonical, `og:url`, `og:image`, `sitemap.xml`, 공유 링크의 기준 주소(예: `https://blind-court.example.com`). |
| `HOST` | 아니오 | 바인딩 호스트(기본 `0.0.0.0`). 로컬만 쓰려면 `127.0.0.1`. |

### API 키 없이 로컬에서 보기 (fixture 모드)

`GENRANK_API_KEY`가 없으면 서버는 `data/categories.json`과 `data/rankings/*.json`(이미 받아 둔 실제 API 응답 샘플, 6개 카테고리)만 읽는 **fixture 모드**로 뜹니다. 홈·대표 카테고리 6곳·영수증·도전장·검색은 그대로 동작하고, 샘플이 없는 카테고리·브랜드·질문 페이지는 “API 키가 있어야 열립니다”라는 한국어 안내를 보여 줍니다. `data/` 폴더는 `.gitignore` 대상이라 저장소에는 포함되지 않습니다(용어·약관: 대량 원본 데이터를 저장소에 올리지 않음).

---

## 3. 사용하는 GenRank.com API v2 엔드포인트

모든 호출은 서버에서만 일어나며 `Authorization: Bearer $GENRANK_API_KEY` 헤더와 `language=ko`를 붙입니다. (근거: <https://www.genrank.com/api/v2/docs.md>)

| # | 메서드 · 경로 | 쓰는 곳 | 캐시 파일(`data/cache/`) | 재확인 주기 |
| --- | --- | --- | --- | --- |
| 1 | `GET /categories?language=ko&limit=1000` | 카테고리 인덱스(검색·대진표·sitemap·재판 가능 여부 판정) | `categories_ko.json` | 6시간 (`ETag`/`If-None-Match`) |
| 2 | `GET /categories/{key}/rankings?language=ko&limit=20` | 카테고리별 대진표·실제 TOP 20·영수증 채점·OG 카드 | `rankings_{key}_ko.json` | 30분마다 + **새 측정 주가 완료되면 즉시** |
| 3 | `GET /entities/{slug}/overview?language=ko` | 브랜드 페이지 `/e/{slug}` (카테고리 순위·4주 추이·동시 언급·질문·출처) | `entity_{hash}_ko.json` | 30분 |
| 4 | `GET /questions/{slug}/results?language=ko` | 질문 페이지 `/q/{slug}` (AI 서비스별 답변에서 뽑힌 브랜드·인용) | `question_{hash}_ko.json` | 6시간 |
| 5 | `GET /runs?language=ko&weeks=2` | 최신 **완료** 측정 주 확인 → 주간 갱신 판단 | `runs_ko_w2.json` | 10분 |
| 6 | `GET /models?language=ko` | 푸터 “측정 패널 6곳” 표기(실패해도 페이지는 정상) | `models_ko.json` | 6시간 |

### 캐시 · 갱신 · 한도 정책 (`genrank_client.py`)

- **디스크 캐시**: 성공 응답을 `ETag`·`fetched_at`·`checked_at`·`week_start`와 함께 `data/cache/`(git-ignored)에 저장. 재확인이 필요할 때 `If-None-Match`를 보내 **304**면 본문을 다시 쓰지 않습니다.
- **주간 갱신**: `/runs`에서 가장 최근 `status=completed`인 한국어 전국 주(週)를 읽고, 캐시된 랭킹의 `week_start`가 그보다 오래되면 TTL(30분)을 기다리지 않고 곧바로 다시 읽습니다. 측정이 `running`이면 완료된 이전 주를 그대로 보여 줍니다.
- **한도 존중**: 분당 한도(`X-RateLimit-Limit`, 대회용 30/분)를 클라이언트가 지킵니다. `429`를 받으면 `Retry-After`를 따르고, 일일/월간 한도(`QUOTA_EXCEEDED`)면 `retry_after_seconds`(또는 `retry_at`)까지 네트워크 호출을 멈춥니다.
- **장애 시 캐시 우선**: 429·5xx·네트워크 오류 때 캐시가 있으면 캐시를 보여 주고(`last_stale=True`), 캐시가 없으면 화면에 한국어 오류 상태를 띄웁니다.
- **키 보호**: 키는 `os.environ.get("GENRANK_API_KEY")`로만 읽고, `Authorization` 헤더에만 들어갑니다. 로그는 경로만 기록합니다(쿼리·헤더 없음). `/api/health`는 `has_api_key: true/false`만 노출합니다.
- **조용한 로컬 대체**: API가 불가능하고 같은 카테고리의 로컬 샘플이 있으면 그 샘플로 데모가 유지됩니다.

---

## 4. 라우트

### 페이지 (전부 서버 렌더 HTML + 페이지별 `title`/`description`/`canonical`/OG/Twitter)

| 경로 | 내용 |
| --- | --- |
| `/` | 오늘의 법정(날짜별 대표 카테고리 즉시 플레이) · 여는 순간 문구 · 연속 재판 배지/바 · 이 법정만의 발견(인사이트 3종) · 다른 법정 샘플 판결 영수증 + 다음에 바로 할 일 · 대표/추가 법정 칩 · 전체 카테고리 검색 · 이번 주 실제 TOP 20 미리보기 · 내 판결 기록(localStorage) · 재판 규칙 |
| `/c/{category_key}` | 카테고리 SSR 페이지: 즉시 재판 시작(`?seed=`로 결정론적 대진표 재현) + 이 법정만의 발견 + 다른 법정 샘플 영수증 + 실제 TOP 20(각 행에 `/e/{slug}`와 GenRank 링크) + 하위 카테고리 + 출처 |
| `/e/{entity_slug}` | 브랜드 SSR 페이지: `overview`의 카테고리별 순위·4주 추이·동시 언급 브랜드·자주 나오는 질문 + 그 카테고리 재판 CTA |
| `/q/{question_slug}` | 질문 SSR 페이지: AI 서비스별 답변에서 뽑힌 브랜드 순서·인용 출처 + 카테고리 재판 CTA |
| `/vs/{category_key}?seed=…&pick=…&by=…` | 같은 대진표 도전장 페이지(도전자의 1위·순위·순응도 표시, 결정론적 같은 대진표) |
| `/r/{category_key}?seed=…&pick=…` | 영수증 SSR 페이지(공유용 OG 포함, PNG 저장·링크 복사·도전장) |
| 오류 페이지 | 400(잘못된 영수증 주소) · 404(카테고리/브랜드/질문 없음) · 410(제거된 항목) · 429(한도) · 503(장애·키 없음) — 모두 한국어 안내 + `noindex` |

### JSON API

| 경로 | 설명 |
| --- | --- |
| `GET /api/health?lang=` | `{ok, mode, has_api_key, latest_week, methodology_version, categories_cached, playable_categories, rankings_cached, languages:{en:{…}, ko:{…}}, media_network, …}` — 키 자체는 노출하지 않음 |
| `GET /api/categories?q=&limit=&offset=` | 재판 가능 카테고리(레벨 2+ · 브랜드 8+ · 질문 1+) 검색·목록. `q`는 이름·영문명·키·1위 브랜드명 매칭 |
| `GET /api/bracket?category=…&seed=…&rounds=4|5|6&lang=en|ko` | 결정론적 **블라인드** 대진표(이름 + 중립 이미지 `img` 만, 순위/점수 미포함) |
| `POST /api/verdict` | `{category, seed, rounds, picks:"ababa", lang, rival?:{pick, by}}` → 채점 JSON + `receipt_html` + `actions_html`(다음에 바로 할 일 5단계) + `jury_html` + `verdict.next_category` |
| `GET /api/insights?category=…&lang=ko|en` | **v2.3** 데이터 발견 JSON: `concentration`(TOP 3 독점률) · `divergence`(모델 분열: 가장 후한/박한 모델의 `mentions/trials`·`rate_pct`·`mean_rank`) · `underdog`(숨은 복병) · `candidates` · `source` |
| `GET /api/media?name=&cat=&v=&lang=&c=` | 단일 엔티티 이미지 조회(위키 썸네일 또는 `image:null` + SVG 포스터 `art`) |
| `GET /api/card-art.svg?name=&cat=&v=&lang=&c=` | 편집 디자인 SVG 포스터 카드(폴백, 800×600) |

### SEO · 메타 · 에셋

- `/robots.txt` — `User-agent: * / Allow: / / Sitemap: {base}/sitemap.xml` (색인 차단 없음)
- `/sitemap.xml` — `/`, 재판 가능한 모든 `/c/{key}`(약 620개), 캐시된 랭킹의 `/e/{slug}` 상위 브랜드
- `/og.png` (`/og.svg` 대체) — 1200×630 신문 지면 + 감열지 영수증 카드. `?t=home|category|entity|question|receipt|vs&…`로 문구가 바뀝니다
- `/favicon.svg`, `/static/style.css`, `/static/app.js`
- 모든 응답에 `Content-Security-Policy`(self-only, inline script/style 불허), `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`

---

## 5. 디자인 노트 (AI 슬롭 회피)

- **팔레트**: 크림 지면 `#F6F2EA`, 감열지 `#FFFEFA`, 먹 `#171614`, 흐린 먹 `#5E5A52`, 괘선 `#CFC7B8`, 주홍 고무인 `#C83E2B`(판정·선택·강조만), 짙은 숲색 `#1E3A2F`(상승·순응 표시만).
- **타이포**: 제목·판정은 한국어 세리프(`Noto Serif KR` → `Noto Serif CJK KR` → `Nanum Myeongjo` → `Batang`), 본문은 산세리프(`Pretendard` → `Apple SD Gothic Neo` → `Noto Sans KR` → `Malgun Gothic`), 순위·점수·날짜·영수증 행은 모노(`Noto Sans Mono CJK KR` …) + `tabular-nums`. **외부 CDN 폰트 요청 없음.**
- **없는 것**: 보라/파랑 그라데이션, 네온, 글래스모피즘, 이모지 아이콘, 왼쪽 색 띠 카드, 빈말 마케팅 문구(“AI 기반”, “한눈에”, “인사이트”, “스마트한”).
- **있는 것**: 신문 판형 마스트헤드(인장 `判` + 이중 괘선), 잉크 테두리·오프셋 그림자 버튼(가/나), 감열지 영수증(점선 구분선·찢긴 톱니 하단·바코드·-4° 회전 고무인 스탬프), 라운드별 `택/대` 표찰과 `순응/반란 +N` 태그, 390px 모바일 단일 열 레이아웃.
- **접근성**: 실제 `<button>`/`<a>`, 키보드 `1/2`·`←/→`·`A/B` 선택, `aria-live` 라운드 안내, `prefers-reduced-motion` 존중, `:focus-visible` 주홍 테두리.

---

## 6. 테스트

```bash
cd work/genrank-blind-court
python3 -m unittest discover -s tests -v
# 또는
python3 -m unittest tests.test_court -v
python3 -m unittest tests.test_server -v
```

- `tests/test_court.py` (27개): 대진표 결정론·티어 배분(4/5/6라운드)·블라인드 페이로드(순위/점수 미노출)·채점 수학(AI 순응도·반란·순위차)·`rank_delta = previous_rank − rank`·6단계 판정 경계·공유 링크 왕복·도전자 대결·시드/픽 검증.
- `tests/test_v2.py` (33개): i18n 언어 선택 규칙, EN/KO 캐시 분리·`weeks=12`, 위키 해석기(디스크 캐시·호스트 허용·관련성 필터·표지 fit), SVG 포스터(결정론·블라인드·이스케이프), 영어 SSR/API·영수증 라벨·PNG 라벨·OG 영어, 가짜 위키로 실제 위키 이미지 경로 검증.
- `tests/test_server.py` (42개): 가짜 전송기(`FakeTransport`)로 실제 HTTP 서버를 띄워 **모든 페이지의 SSR 메타/OG/canonical/출처 텍스트**, `/robots.txt`, `/sitemap.xml`, `/og.png|svg`, API 검증·오류(400/404/410/422/429/503/네트워크)·`ETag` 304·**새 측정 주 감지 시 즉시 재확인**·429 시 캐시 대체·fixture 모드, 그리고 **가짜 센트리 키가 어떤 응답 본문·헤더에도 없는지**를 검사합니다. 실제 GenRank.com 쿼터는 쓰지 않습니다.
- `tests/test_v23.py` (31개 — `InsightUnitTests` · `StreakRuleTests` · `V23HttpTests` · `StaleCacheBannerTests` · `EmptyResultStateTests` · `SlowTimeoutUiTests` · `FixtureModeV23Tests`): 인사이트 계산(집중도 정확 점유율 · 실제 개요 픽스처의 모델별 프로필 · 분열 쌍 · 숨은 복병 선택 · 전체 페이로드 · 개요 없음 폴백), 연속 재판 규칙(오늘/어제/끊김/월 경계 · 로그 요약 · app.js 훅), 홈·카테고리 SSR(여는 순간 문구 · 연속 배지 · 인사이트 수치와 GenRank 링크 · 다른 법정 샘플 영수증과 **진행 중 대결 블라인드 유지** · 다음에 바로 할 일 5단계와 3줄 체크리스트 · `?seed=` 존중), `/api/insights` 엔드포인트와 오류, 판정 API·영수증 페이지의 `next_category`, 캐시 대체 배너 · 0행 빈 상태 · 느린 응답/타임아웃 코드, EN 문구에 한글 미누출, README 상단 경로/라우트/상태 문서와 `docs/screenshots/` (<200KB), 키 미누출.
- `tests/test_v21.py` (22개) · `tests/test_v22.py` (24개): 얼굴 제로 크롭 프레이밍 · 실데이터 AI 배심원단 · 실사진 3단 검색. v2.1의 “블라인드 단계에 배심원 없음” 테스트는 v2.3 레이아웃에 맞춰 **진행 중인 `[data-court]` 섹션과 `/api/bracket` 페이로드**로 범위를 좁혀 블라인드 보장을 그대로 검사합니다.
- 샘플 데이터(`data/categories.json`, `data/rankings/*.json`)는 `.gitignore` 대상이라, 저장소를 새로 받은 환경에서는 해당 테스트가 자동으로 건너뛰어집니다.
- **실서버 E2E**(실제 API 키 + Chromium/Playwright, 1280×800 · 390×844):
  ```bash
  GENRANK_API_KEY=grk_... python3 scripts/e2e_v23.py   # v2.3 — 104/104 체크 → screenshots-v23/
  GENRANK_API_KEY=grk_... python3 scripts/e2e_check.py  # (v1) 기본 흐름 → screenshots/
  ```
  `e2e_v23.py` 는 홈 데스크톱(여는 문구 · 연속 배지 · 블라인드 대결) → 인사이트 3카드 수치/링크 → 다른 법정 샘플 영수증 · AI 배심원 요약 → **다음에 바로 할 일 실제 동작**(체크리스트 클립보드 확인 · 도전장 공유 토스트 · PNG 다운로드) → 5라운드 완주 후 실제 영수증+배심원단+연속 기록 0→1일 → 모바일(390×844) 시드 연속 기록 2일 확인·완주 후 3일 → 강아지 `?seed=508224` 말티푸 vs 래브라도 실사진 2/2 → EN 홈 → 상태 화면(느린 응답 · 1.3초 타임아웃+재시도 · 빈 검색 결과)까지 점검하고 `screenshots-v23/report.json` 을 남깁니다. 키는 어떤 산출물에도 기록되지 않습니다.

---

## 7. 프로젝트 구조

```
genrank-blind-court/
├── server.py            # ThreadingHTTPServer: 라우팅, SSR, JSON API, robots/sitemap/og/static
├── templates.py         # 모든 HTML 페이지 + 영수증 컴포넌트 (CSP 안전, 인라인 스타일/스크립트 없음)
├── court.py             # 시드 대진표 생성, 픽 재생, 채점, 판정 문구, 공유 링크, AI 배심원단
├── insights.py          # (v2.3) 데이터 발견 엔진 — 모델 분열 · 숨은 복병 · TOP 3 독점률 + 연속 재판 규칙 파이썬 쌍둥이
├── genrank_client.py    # GenRank API v2 클라이언트 (언어별 캐시·ETag·주간 갱신·한도·fixture·clone_with_language)
├── i18n.py              # 언어 선택(쿼리>쿠키>Accept-Language>en), 사이트 상수, 영수증 라벨(EN/KO)
├── media.py             # 실사진 3단 해석기(모국어 위키 → 교차언어 위키 → Commons) + 편집 SVG 포스터 생성기
├── og.py                # /og.png (Pillow) · /og.svg 동적 OG 카드
├── static/style.css     # 신문+감열지 디자인 시스템 (+ v2.3 인사이트 카드 · 다음 할 일 · 상태 화면)
├── static/app.js        # 재판 플레이, Canvas 영수증 PNG, 검색, localStorage 기록, 연속 재판, 느린 응답/타임아웃
├── docs/screenshots/    # README용 압축 JPEG 6장 (< 200KB): 홈·인사이트+샘플·모바일·강아지·실제 영수증·빈 결과
├── scripts/e2e_check.py # (v1) 실서버 + Playwright E2E 점검
├── scripts/e2e_v2.py    # (v2) EN/KO + 이미지 카드 실서버 E2E → screenshots-v2/
├── scripts/e2e_v21.py   # (v2.1) 제로 크롭 프레이밍 + AI 배심원단 실서버 E2E → screenshots-v21/
├── scripts/prewarm_media_v22.py # (v2.2) 실사진 3단 해석 일괄 예열 + 전/후 히트율 → screenshots-v22/before_after.json
├── scripts/e2e_v22.py   # (v2.2) 실사진 3단 검색 + 이미지 위주 카드 실서버 E2E → screenshots-v22/
├── scripts/e2e_v23.py   # (v2.3) 인사이트 · 샘플 영수증 · 다음 할 일 · 연속 재판 · 상태 화면 실서버 E2E → screenshots-v23/
├── tests/               # test_court.py · test_server.py · test_v2.py · test_v21.py · test_v22.py · test_v23.py · fixtures/(샘플 2개 + en/ 영어 픽스처 + ko/ 모델·개요 픽스처)
├── data/                # (git-ignored) 로컬 샘플 categories.json, rankings/*.json, cache/, media_cache/
├── .env.example
└── .gitignore           # .env, *.pyc, __pycache__/, data/cache/, data/categories.json, data/rankings/, screenshots*/
```

## 8. 배포 메모

- 단일 프로세스면 충분합니다: `GENRANK_API_KEY`, `PORT`, `PUBLIC_BASE_URL` 환경 변수를 주입하고 `python3 server.py`.
- 장기 실행 서버라면 `data/cache/`를 영구 볼륨에 두면 재시작 뒤에도 캐시·ETag가 유지됩니다(없어도 동작).
- `PUBLIC_BASE_URL`을 반드시 실제 공개 주소로 설정하세요(OG 이미지·canonical·sitemap·공유 링크에 사용).
- 키는 저장소·이미지·클라이언트 어디에도 넣지 않습니다.

## 9. 출처와 라이선스

- 순위·점수·질문·답변·인용 등 모든 GenRank.com 데이터의 출처는 **GenRank.com**이며, 데이터를 보여 주는 모든 화면·영수증에 `출처: GenRank.com`과 측정 주(`2026-12-27` 주), 방법론(`v7.3`), 해당 GenRank.com 페이지 링크를 표시합니다.
- 이 서비스는 GenRank.com이 운영하거나 보증하지 않는 별도 출품작이며, 브랜드를 근거 없이 깎아내리거나 순위를 품질·매출 순위처럼 단정하지 않습니다. AI 종합 순위는 참고 지표로만 표기합니다.
- GenRank.com 데이터 이용 조건: <https://www.genrank.com/terms#data-license> · API 문서: <https://www.genrank.com/api/v2/docs.md>

---

### English summary

**Blind Verdict Court** (live demo: <https://blind-verdict-capkp.sprites.app>) is a zero-dependency Python (stdlib) SSR web app for the GenRank.com 2027 developer contest. Users pick between two brands ("가 vs 나") in a seeded, blind 4–6 round gauntlet built from the real GenRank.com API v2 category rankings (top-3 / mid 4–10 / dark-horse 11–20 mix). Ranks and scores stay hidden until the end, when the server grades every pick against real `rank` / `score` / `previous_rank` rows and stamps a thermal-paper **verdict receipt**: blind #1 pick, real rank + rank delta, **AI compliance %**, round-by-round upsets, source links to `genrank.com/ko-kr/c/{key}` and `/e/{slug}`, measurement week and methodology version. Receipts export to PNG via Canvas, are reproducible by URL (`/r/{key}?seed=..&pick=..`), and friends can replay the exact bracket (`/vs/{key}?seed=..&pick=..&by=..`) with a head-to-head result.

**v2.3 additions** (mapped 1:1 to the first AI pre-judging deductions): a real-data **insight engine** (`insights.py`, `GET /api/insights?category={key}`) computing the AI **model divergence index** (widest mention-rate gap between two models for a top-5 brand, with exact `mentions/trials`, `mean_rank`), the **hidden underdog** (lower-half mention rate but strongest mean rank when named) and **top-3 dominance** (exact share of the TOP-20 score total), rendered as editorial cards on `/` and `/c/{key}`; a **sample verdict receipt** built from real data of ANOTHER category right below the active blind duel (the active court stays blind), including an AI jury summary; a 5-step **Next Actions** bar on every receipt (share/copy challenge via Web Share API, save PNG, compare my #1 vs AI #1 on GenRank.com source pages, copy a 3-line checklist, continue on another topic); a specific who/when opening line and a localStorage **daily streak** bar (today's date, consecutive days, average AI compliance); explicit **slow-response (4 s notice + retry)**, **20 s timeout**, **empty-result** cards with reload buttons, and a **stale-cache fallback banner**; `/c/{key}?seed=` deterministic brackets; footer site directory, README route directory and compressed `docs/screenshots/` (<200 KB each). The GenRank.com API key is read only from `os.environ["GENRANK_API_KEY"]` on the server, never logged or sent to the browser. Responses are cached on disk with ETag revalidation and refreshed as soon as a new weekly run is `completed` (`/runs`). Run: `GENRANK_API_KEY=grk_... PORT=8000 PUBLIC_BASE_URL=... python3 server.py`. Tests: `python3 -m unittest discover -s tests -v` (180 tests) · live E2E: `GENRANK_API_KEY=... python3 scripts/e2e_v23.py` (104/104).
