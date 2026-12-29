# 🧾 블라인드 결정장애 재판소 (Blind Verdict Court) — v2.2 (실사진 3단 검색 + 이미지 위주 카드)

> **GenRank.com 개발 트랙 공모전 2027 출품작** — 둘 중 끌리는 쪽만 고르면, GenRank.com의 실제 AI 종합 순위표와 내 취향이 얼마나 맞는지 **감열지 판결 영수증**으로 판정해 주는 블라인드 1:1 재판소.

- **라이브 데모 (Fly.io Sprite)**: <https://blind-verdict-capkp.sprites.app>

- **한 줄 소개**: 카테고리를 고르고 순위를 모른 채 4~6번 “가 vs 나”를 고르면, 내 1위 브랜드의 실제 GenRank.com 순위·점수·전주 대비 변화와 **AI 순응도 %**, 라운드별 반란 내역이 영수증으로 나옵니다.
- **핵심 데이터**: GenRank.com API v2 한국어 인덱스(`language=ko`, 측정 주 `2026-12-27` 주, 방법론 `v7.3`)의 실제 순위 응답. 화면의 모든 순위·점수·변동은 API 응답에서만 나오며 코드에 박아 둔 값이 없습니다.
- **출처**: 화면 곳곳과 영수증에 **`출처: GenRank.com`** + 측정 주 + 방법론 버전을 표기하고, 데이터가 나온 곳마다 `https://www.genrank.com/ko-kr/c/{key}`, `https://www.genrank.com/ko-kr/e/{slug}`, `https://www.genrank.com/ko-kr/q/{slug}` 링크를 답니다.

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
| `/` | 오늘의 법정(날짜별 대표 카테고리 즉시 플레이), 대표/추가 법정 칩, 전체 카테고리 검색, 이번 주 실제 TOP 20 미리보기, 내 판결 기록(localStorage), 재판 규칙 |
| `/c/{category_key}` | 카테고리 SSR 페이지: 즉시 재판 시작 + 실제 TOP 20(각 행에 `/e/{slug}`와 GenRank 링크) + 하위 카테고리 + 출처 |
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
| `POST /api/verdict` | `{category, seed, rounds, picks:"ababa", lang, rival?:{pick, by}}` → 채점 JSON + `receipt_html` + `actions_html` |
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
- 샘플 데이터(`data/categories.json`, `data/rankings/*.json`)는 `.gitignore` 대상이라, 저장소를 새로 받은 환경에서는 해당 테스트가 자동으로 건너뛰어집니다.
- **실서버 E2E**(실제 API 키 + Chromium/Playwright, 1280×800 · 390×844):
  ```bash
  GENRANK_API_KEY=grk_... python3 scripts/e2e_check.py
  ```
  홈에서 5라운드 완주 → 영수증 렌더 → PNG 다운로드 → 링크/도전장 복사 → 도전장 페이지에서 재대결(대결 결과 표시) → `/r/` SSR → 카테고리·브랜드·질문·오류 페이지·모바일 뷰포트 가로 넘침·콘솔 오류를 점검하고, 스크린샷과 `screenshots/e2e-report.json`을 남깁니다. (Chromium이 없는 환경에서는 브라우저 점검만 건너뛰고 HTTP 점검은 그대로 수행합니다.)

---

## 7. 프로젝트 구조

```
genrank-blind-court/
├── server.py            # ThreadingHTTPServer: 라우팅, SSR, JSON API, robots/sitemap/og/static
├── templates.py         # 모든 HTML 페이지 + 영수증 컴포넌트 (CSP 안전, 인라인 스타일/스크립트 없음)
├── court.py             # 시드 대진표 생성, 픽 재생, 채점, 판정 문구, 공유 링크
├── genrank_client.py    # GenRank API v2 클라이언트 (언어별 캐시·ETag·주간 갱신·한도·fixture·clone_with_language)
├── i18n.py              # 언어 선택(쿼리>쿠키>Accept-Language>en), 사이트 상수, 영수증 라벨(EN/KO)
├── media.py             # 실사진 3단 해석기(모국어 위키 → 교차언어 위키 → Commons) + 편집 SVG 포스터 생성기
├── og.py                # /og.png (Pillow) · /og.svg 동적 OG 카드
├── static/style.css     # 신문+감열지 디자인 시스템
├── static/app.js        # 재판 플레이, Canvas 영수증 PNG, 검색, localStorage 기록
├── scripts/e2e_check.py # (v1) 실서버 + Playwright E2E 점검
├── scripts/e2e_v2.py    # (v2) EN/KO + 이미지 카드 실서버 E2E → screenshots-v2/
├── scripts/e2e_v21.py   # (v2.1) 제로 크롭 프레이밍 + AI 배심원단 실서버 E2E → screenshots-v21/
├── scripts/prewarm_media_v22.py # (v2.2) 실사진 3단 해석 일괄 예열 + 전/후 히트율 → screenshots-v22/before_after.json
├── scripts/e2e_v22.py   # (v2.2) 실사진 3단 검색 + 이미지 위주 카드 실서버 E2E → screenshots-v22/
├── tests/               # test_court.py · test_server.py · test_v2.py · test_v21.py · test_v22.py · fixtures/(샘플 2개 + en/ 영어 픽스처)
├── data/                # (git-ignored) 로컬 샘플 categories.json, rankings/*.json, cache/
├── .env.example
└── .gitignore           # .env, *.pyc, __pycache__/, data/cache/, data/categories.json, data/rankings/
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

**Blind Verdict Court** (live demo: <https://blind-verdict-capkp.sprites.app>) is a zero-dependency Python (stdlib) SSR web app for the GenRank.com 2027 developer contest. Users pick between two brands ("가 vs 나") in a seeded, blind 4–6 round gauntlet built from the real GenRank.com API v2 Korean category rankings (top-3 / mid 4–10 / dark-horse 11–20 mix). Ranks and scores stay hidden until the end, when the server grades every pick against real `rank` / `score` / `previous_rank` rows and stamps a thermal-paper **verdict receipt**: blind #1 pick, real rank + rank delta, **AI compliance %**, round-by-round upsets, source links to `genrank.com/ko-kr/c/{key}` and `/e/{slug}`, measurement week and methodology version. Receipts export to PNG via Canvas, are reproducible by URL (`/r/{key}?seed=..&pick=..`), and friends can replay the exact bracket (`/vs/{key}?seed=..&pick=..&by=..`) with a head-to-head result. The GenRank.com API key is read only from `os.environ["GENRANK_API_KEY"]` on the server, never logged or sent to the browser. Responses are cached on disk with ETag revalidation and refreshed as soon as a new weekly run is `completed` (`/runs`). Run: `GENRANK_API_KEY=grk_... PORT=8000 PUBLIC_BASE_URL=... python3 server.py`. Tests: `python3 -m unittest discover -s tests -v`.
