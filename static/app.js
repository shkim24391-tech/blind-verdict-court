/* Blind Verdict Court v2 — client play (image duel cards), receipt PNG, category search, local log.
   No dependencies. All data comes from the same-origin API (GenRank.com proxied server-side).
   Language comes from <html lang="en|ko"> (SSR) — every string below exists in both. */
(function () {
  'use strict';

  var LANG = (document.documentElement.lang || 'en').toLowerCase().indexOf('ko') === 0 ? 'ko' : 'en';

  var I18N = {
    en: {
      round: function (n, total) { return 'Round ' + n + ' / ' + total; },
      blindTag: 'Rankings hidden',
      vs: 'VS',
      keyA: 'A', keyB: 'B',
      optionAria: function (k, name) { return k + ': choose ' + name; },
      announceRound: function (n, a, b) { return 'Round ' + n + '. ' + a + ', ' + b + '. Pick the one that pulls you in.'; },
      announcePicked: function (name) { return name + ' chosen. Recorded.'; },
      stamp: 'PICKED',
      loadingTitle: 'Preparing the court',
      loadingSub: "Building a bracket from this week's GenRank.com rankings",
      judgingTitle: 'Writing the verdict',
      judgingSub: 'Grading your picks against the real GenRank.com ranks',
      errorTitle: 'Could not continue the trial',
      retry: 'Try again',
      retryVerdict: 'Judge again',
      otherCat: 'Pick another category →',
      loadFail: 'Could not load the bracket. Please try again shortly.',
      verdictFail: 'Could not compute the verdict. Please try again shortly.',
      hintFinished: 'Trial over. The picks live in the receipt address, so anyone you send it to replays the same result.',
      docTitle: function (cat, name, rank, title) { return cat + ' verdict: your #1 ' + name + ' (GenRank #' + rank + ') · ' + title; },
      announceEnd: function (name, rank, pct) { return 'Verdict ready. Your #1 is ' + name + ', GenRank #' + rank + '. AI compliance ' + pct + ' percent.'; },
      logLine: function (cat, champ) { return cat + ' · #1 ' + champ; },
      logMeta: function (rank, pct, seed, picks) { return 'GenRank #' + rank + ' · AI compliance ' + pct + '% · bracket #' + seed + ' · ' + picks; },
      clearArm: 'Press again to erase the history in this browser',
      clear: 'Clear history',
      searchHintInit: 'Busiest categories first. Type a name to narrow it down.',
      searchEmpty: function (q) { return 'No category matches “' + q + '”. Try broader words like coffee, film, dogs.'; },
      searchSearching: function (q) { return q ? 'Searching for “' + q + '”…' : 'Loading categories…'; },
      searchFail: 'Could not load categories. Please try again shortly.',
      searchMsg: function (q) { return '“' + q + '” not found.'; },
      catMeta: function (brands, questions, leader) { return 'brands ' + brands + ' · questions ' + questions + (leader ? ' · #1 ' + leader : ''); },
      copiedLink: 'Receipt link copied.',
      copiedChallenge: 'Challenge link copied. Send it to a friend.',
      copiedFail: 'Could not copy. Please copy the address from the address bar.',
      challengeFail: 'Could not copy. Please copy the challenge page address.',
      pngOk: 'Receipt PNG saved.',
      pngFail: 'Could not build the PNG. Take a screenshot instead.',
      verdictMissing: 'Receipt data could not be read. Please refresh the page.',
      copyErr: 'Could not copy. Please copy the address from the address bar.',
      slowMsg: 'This is taking longer than usual. Keep waiting or try again.',
      timeoutMsg: 'The response took too long, so the request was stopped. Please try again.',
      copiedChecklist: 'Checklist copied — paste it into your notes or chat.',
      checklistFail: 'Could not copy the checklist. Please try again.',
      sharedChallenge: 'Challenge shared.',
      searchEmptyTitle: 'No matching category',
      searchShowAll: 'Show all categories',
      shareTitle: 'Blind Verdict Court — same bracket challenge',
      shareText: 'Can you beat my blind pick on this exact bracket?',
      streakToday: 'done today',
      streakPending: 'not played today yet',
      reload: 'Reload',
      stakeGroup: 'Confidence stake',
      stakeNormal: 'Normal', stakeSure: 'Sure', stakeAllin: 'All-in',
      soundAria: 'Sound on/off',
      announceStake: function (n) { return 'Confidence stake ' + n + 'x.'; },
      blindNote: 'Blind challenge — picks open after your last choice.'
    },
    ko: {
      round: function (n, total) { return '제 ' + n + ' / ' + total + ' 회'; },
      blindTag: '순위 비공개',
      vs: '대',
      keyA: '가', keyB: '나',
      optionAria: function (k, name) { return k + ': ' + name + ' 선택'; },
      announceRound: function (n, a, b) { return '제 ' + n + ' 회. ' + a + ', ' + b + '. 끌리는 쪽을 고르세요.'; },
      announcePicked: function (name) { return name + ' 선택. 기록했습니다.'; },
      stamp: '기록',
      loadingTitle: '법정을 준비하는 중',
      loadingSub: 'GenRank.com 이번 주 순위로 대진표를 짭니다',
      judgingTitle: '판결문을 쓰는 중',
      judgingSub: 'GenRank.com 실제 순위와 맞춰 보는 중',
      errorTitle: '재판을 이어 가지 못했습니다',
      retry: '다시 시도',
      retryVerdict: '다시 판정',
      otherCat: '다른 카테고리 고르기 →',
      loadFail: '대진표를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.',
      verdictFail: '판정을 계산하지 못했습니다. 잠시 뒤 다시 시도해 주세요.',
      hintFinished: '재판이 끝났습니다. 영수증 주소에는 선택이 그대로 담겨 있어 친구에게 보내면 같은 결과가 재현됩니다.',
      docTitle: function (cat, name, rank, title) { return cat + ' 재판 결과: 내 1위 ' + name + ' (GenRank ' + rank + '위) · ' + title; },
      announceEnd: function (name, rank, pct) { return '판결이 끝났습니다. 당신의 1위는 ' + name + ', GenRank ' + rank + '위. AI 순응도 ' + pct + '퍼센트.'; },
      logLine: function (cat, champ) { return cat + ' · 1위 ' + champ; },
      logMeta: function (rank, pct, seed, picks) { return 'GenRank ' + rank + '위 · AI 순응도 ' + pct + '% · 대진표 #' + seed + ' · ' + picks; },
      clearArm: '한 번 더 누르면 이 브라우저의 기록을 지웁니다',
      clear: '기록 비우기',
      searchHintInit: '브랜드가 많은 순서입니다. 이름을 입력하면 바로 좁혀집니다.',
      searchEmpty: function (q) { return '‘' + q + '’에 해당하는 카테고리가 없습니다. ‘커피’, ‘드라마’, ‘강아지’처럼 넓게 검색해 보세요.'; },
      searchSearching: function (q) { return q ? '‘' + q + '’ 찾는 중…' : '카테고리 목록을 불러오는 중…'; },
      searchFail: '카테고리를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.',
      searchMsg: function (q) { return '‘' + q + '’를 찾지 못했습니다.'; },
      catMeta: function (brands, questions, leader) { return '브랜드 ' + brands + ' · 질문 ' + questions + (leader ? ' · 1위 ' + leader : ''); },
      copiedLink: '영수증 링크를 복사했습니다.',
      copiedChallenge: '도전장 링크를 복사했습니다. 친구에게 보내 보세요.',
      copiedFail: '복사하지 못했습니다. 주소창의 주소를 직접 복사해 주세요.',
      challengeFail: '복사하지 못했습니다. 도전장 페이지 주소를 직접 복사해 주세요.',
      pngOk: '영수증 PNG를 저장했습니다.',
      pngFail: 'PNG를 만들지 못했습니다. 화면을 캡처해 주세요.',
      verdictMissing: '영수증 데이터를 읽지 못했습니다. 페이지를 새로고침해 주세요.',
      copyErr: '복사하지 못했습니다. 주소창의 주소를 직접 복사해 주세요.',
      slowMsg: '응답이 평소보다 느립니다. 조금 더 기다리거나 다시 시도해 주세요.',
      timeoutMsg: '응답이 너무 오래 걸려 요청을 멈췄습니다. 다시 시도해 주세요.',
      copiedChecklist: '체크리스트를 복사했습니다. 메모나 채팅에 붙여 넣으세요.',
      checklistFail: '체크리스트를 복사하지 못했습니다. 다시 시도해 주세요.',
      sharedChallenge: '도전장을 공유했습니다.',
      searchEmptyTitle: '찾는 카테고리가 없습니다',
      searchShowAll: '전체 카테고리 보기',
      shareTitle: '블라인드 결정장애 재판소 — 같은 대진표 도전장',
      shareText: '이 대진표에서 내 블라인드 선택을 이길 수 있나요?',
      streakToday: '오늘 재판 완료',
      streakPending: '오늘 아직 재판 전',
      reload: '다시 불러오기',
      stakeGroup: '판결 베팅',
      stakeNormal: '보통', stakeSure: '확신', stakeAllin: '올인',
      soundAria: '소리 켜기/끄기',
      announceStake: function (n) { return '베팅 ×' + n + '.'; },
      blindNote: '블라인드 도전장 — 선택은 마지막 선택 뒤에 열립니다.'
    }
  };
  var T = I18N[LANG] || I18N.en;

  var LOG_KEY = 'blindcourt.log.v1';
  var NAME_KEY = 'blindcourt.by.v1';
  var STREAK_KEY = 'blindcourt.streak.v1';
  // Slow-response / timeout budgets for the duel fetches. E2E can override
  // them through window.__COURT_TIMING = {slow: ms, timeout: ms}.
  var COURT_TIMING = (typeof window !== 'undefined' && window.__COURT_TIMING) || {};
  var SLOW_MS = Number(COURT_TIMING.slow) > 0 ? Number(COURT_TIMING.slow) : 4000;
  var TIMEOUT_MS = Number(COURT_TIMING.timeout) > 0 ? Number(COURT_TIMING.timeout) : 20000;
  var PALETTE = {
    paper: '#F6F2EA',
    receipt: '#FFFEFA',
    ink: '#171614',
    soft: '#3A3732',
    muted: '#5E5A52',
    rule: '#CFC7B8',
    stamp: '#C83E2B',
    forest: '#1E3A2F'
  };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function reduceMotion() {
    try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return false; }
  }
  function safeJson(raw) { try { return JSON.parse(raw); } catch (e) { return null; } }

  // ----------------------------------------------------------------------- //
  // v2.4 — Web Audio gavel & rubber-stamp synthesizer (ZERO audio files) +
  // Vibration API haptics. Off-safe: the AudioContext is only created from a
  // real user gesture (pointerdown / keydown), so no autoplay warnings.
  // ----------------------------------------------------------------------- //
  var SOUND_KEY = 'blindcourt.sound.v1';
  var audioStats = { gavel: 0, stamp: 0, vibrate: 0 };
  var sfx = (function () {
    var ctx = null;
    var unlocked = false;
    function enabled() {
      try { return localStorage.getItem(SOUND_KEY) !== 'off'; } catch (e) { return true; }
    }
    function ensure() {
      if (ctx) return ctx;
      try {
        var AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        ctx = new AC();
        unlocked = true;
        try { if (ctx.state === 'suspended' && ctx.resume) ctx.resume(); } catch (e2) { /* ignore */ }
      } catch (e) { ctx = null; }
      return ctx;
    }
    function unlock() { if (enabled()) ensure(); }
    function noiseBurst(c, t, dur, gainVal, freq) {
      var len = Math.max(1, Math.floor(c.sampleRate * dur));
      var buf = c.createBuffer(1, len, c.sampleRate);
      var data = buf.getChannelData(0);
      for (var i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / len);
      var src = c.createBufferSource();
      src.buffer = buf;
      var bp = c.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.value = freq || 1400;
      bp.Q.value = 0.9;
      var g = c.createGain();
      g.gain.setValueAtTime(gainVal, t);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      src.connect(bp); bp.connect(g); g.connect(c.destination);
      src.start(t); src.stop(t + dur + 0.02);
    }
    function knock(c, t, f0, f1, dur, gainVal) {
      var o = c.createOscillator();
      var g = c.createGain();
      o.type = 'sine';
      o.frequency.setValueAtTime(f0, t);
      o.frequency.exponentialRampToValueAtTime(f1, t + dur);
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(gainVal, t + 0.008);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      o.connect(g); g.connect(c.destination);
      o.start(t); o.stop(t + dur + 0.02);
    }
    function stamp() {
      audioStats.stamp += 1;
      if (!enabled()) return;
      try {
        var c = ensure(); if (!c) return;
        var t = c.currentTime + 0.01;
        knock(c, t, 170, 62, 0.11, 0.16);
        noiseBurst(c, t, 0.06, 0.09, 1900);
      } catch (e) { /* safe */ }
    }
    function gavel() {
      audioStats.gavel += 1;
      if (!enabled()) return;
      try {
        var c = ensure(); if (!c) return;
        var t = c.currentTime + 0.01;
        knock(c, t, 190, 70, 0.14, 0.22);
        noiseBurst(c, t, 0.05, 0.12, 1200);
        var t2 = t + 0.19;
        knock(c, t2, 165, 58, 0.2, 0.26);
        noiseBurst(c, t2, 0.07, 0.14, 1000);
      } catch (e) { /* safe */ }
    }
    function vibrate(pattern) {
      audioStats.vibrate += 1;
      if (!enabled()) return;
      try { if (navigator.vibrate) navigator.vibrate(pattern || 12); } catch (e) { /* safe */ }
    }
    return {
      enabled: enabled,
      setEnabled: function (on) {
        try { localStorage.setItem(SOUND_KEY, on ? 'on' : 'off'); } catch (e) { /* private */ }
        syncSoundToggle();
        if (on) stamp();
      },
      unlock: unlock,
      stamp: stamp,
      gavel: gavel,
      vibrate: vibrate,
      isUnlocked: function () { return unlocked; }
    };
  })();

  function syncSoundToggle() {
    $$('[data-sound-toggle]').forEach(function (btn) {
      var on = sfx.enabled();
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.textContent = on ? (btn.dataset.on || 'Sound on') : (btn.dataset.off || 'Sound off');
      btn.classList.toggle('is-off', !on);
    });
  }

  // v2.4 blind challenge token (?fp=base64url('<picks>:<stakes>')) — decoded ONLY
  // when the friend finishes all rounds (never shown during play).
  function decodeChallengeToken(tok) {
    if (!tok) return null;
    try {
      var t = String(tok).trim();
      if (/^[abAB]{4,6}(:[123]{4,6})?$/.test(t)) {
        var parts = t.toLowerCase().split(':');
        return { pick: parts[0], stakes: parts[1] || new Array(parts[0].length + 1).join('1') };
      }
      var b64 = t.replace(/-/g, '+').replace(/_/g, '/');
      while (b64.length % 4) b64 += '=';
      var raw = window.atob(b64);
      var seg = raw.split(':');
      var p = (seg[0] || '').trim().toLowerCase();
      if (!/^[ab]{4,6}$/.test(p)) return null;
      var okSt = seg[1] && new RegExp('^[123]{' + p.length + '}$').test(seg[1]);
      return { pick: p, stakes: okSt ? seg[1] : new Array(p.length + 1).join('1') };
    } catch (e) { return null; }
  }

  // ----------------------------------------------------------------------- //
  // image cards: every card image falls back to its editorial SVG poster
  // ----------------------------------------------------------------------- //
  function bindArt(scope) {
    $$('img[data-art]', scope || document).forEach(function (img) {
      if (img.dataset.artBound === '1') return;
      img.dataset.artBound = '1';
      img.addEventListener('error', function () {
        var art = img.getAttribute('data-art') || '';
        if (art && img.getAttribute('src') !== art) {
          img.setAttribute('src', art);
          img.classList.add('is-contain');
          img.classList.remove('is-portrait-safe');
          var artBox = img.closest ? img.closest('.option-art') : null;
          if (artBox) artBox.classList.add('has-mat');
          var host = (img.closest ? img.closest('.option') : null) || (artBox ? artBox.parentNode : null);
          var credit = host ? $('.option-credit', host) : null;
          if (credit) credit.remove();
        }
      });
    });
  }

  function buildOption(side, ent) {
    var img = ent.img || {};
    var src = img.src || img.art || '';
    var art = img.art || src;
    var fit = img.fit || 'cover';
    var credit = img.credit || '';
    var key = side === 'a' ? T.keyA : T.keyB;

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'option';
    btn.dataset.side = side;

    var artBox = document.createElement('span');
    var isContain = fit === 'contain';
    artBox.className = isContain ? 'option-art has-mat' : 'option-art';

    var im = document.createElement('img');
    im.className = isContain ? 'option-img is-contain' : 'option-img is-portrait-safe';
    im.src = src;
    im.setAttribute('data-art', art);
    im.alt = ent.name || '';
    im.width = 800;
    im.height = 600;
    im.loading = 'eager';
    im.decoding = 'async';
    artBox.appendChild(im);

    var k = document.createElement('span');
    k.className = 'option-key';
    k.setAttribute('aria-hidden', 'true');
    k.textContent = key;
    artBox.appendChild(k);
    var st = document.createElement('span');
    st.className = 'option-stamp';
    st.setAttribute('aria-hidden', 'true');
    st.textContent = LANG === 'ko' ? '선택' : 'PICK';
    artBox.appendChild(st);

    var bodyEl = document.createElement('span');
    bodyEl.className = 'option-body';
    var nm = document.createElement('span');
    nm.className = 'option-name';
    nm.textContent = ent.name || '';
    bodyEl.appendChild(nm);
    if (credit) {
      var cr = document.createElement('span');
      cr.className = 'option-credit';
      cr.textContent = credit;
      bodyEl.appendChild(cr);
    }

    btn.appendChild(artBox);
    btn.appendChild(bodyEl);
    btn.setAttribute('aria-label', T.optionAria(key, ent.name || ''));
    bindArt(btn);
    return btn;
  }

  // ----------------------------------------------------------------------- //
  // localStorage: name + verdict log (browser only, never sent to a server)
  // ----------------------------------------------------------------------- //
  function getLog() {
    try {
      var raw = localStorage.getItem(LOG_KEY);
      var arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr : [];
    } catch (e) { return []; }
  }
  function saveLog(arr) {
    try { localStorage.setItem(LOG_KEY, JSON.stringify(arr.slice(0, 30))); } catch (e) { /* private mode */ }
  }
  function addLog(entry) {
    var arr = getLog().filter(function (x) { return !(x && x.path === entry.path); });
    arr.unshift(entry);
    saveLog(arr);
    renderLog();
  }
  function getName() { try { return localStorage.getItem(NAME_KEY) || ''; } catch (e) { return ''; } }
  function setName(v) { try { localStorage.setItem(NAME_KEY, String(v || '').slice(0, 20)); } catch (e) { /* ignore */ } }

  function fmtDate(ts) {
    try {
      var d = new Date(ts);
      function p(n) { return (n < 10 ? '0' : '') + n; }
      return d.getFullYear() + '.' + p(d.getMonth() + 1) + '.' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
    } catch (e) { return ''; }
  }

  function renderLog() {
    var wrap = $('[data-my-log]');
    if (!wrap) return;
    var list = $('[data-log-list]', wrap);
    var empty = $('[data-log-empty]', wrap);
    var clearBtn = $('[data-log-clear]');
    var arr = getLog();
    list.innerHTML = '';
    if (empty) empty.hidden = arr.length > 0;
    if (clearBtn) clearBtn.hidden = arr.length === 0;
    arr.forEach(function (item) {
      if (!item || !item.path) return;
      var li = document.createElement('li');
      li.className = 'log-row';
      var date = document.createElement('span');
      date.className = 'log-date';
      date.textContent = fmtDate(item.ts);
      var main = document.createElement('div');
      main.className = 'log-main';
      var a = document.createElement('a');
      a.href = item.path;
      a.textContent = T.logLine(item.categoryName || item.category, item.champion);
      var meta = document.createElement('span');
      meta.className = 'log-meta';
      meta.textContent = T.logMeta(item.rank, item.pct, item.seed, String(item.picks || '').toUpperCase());
      main.appendChild(a);
      main.appendChild(meta);
      var badge = document.createElement('span');
      badge.className = 'log-badge';
      badge.textContent = item.title || '';
      li.appendChild(date);
      li.appendChild(main);
      li.appendChild(badge);
      list.appendChild(li);
    });
  }

  function initLog() {
    renderLog();
    var clearBtn = $('[data-log-clear]');
    if (!clearBtn) return;
    var armed = false;
    var timer = null;
    clearBtn.addEventListener('click', function () {
      if (!armed) {
        armed = true;
        clearBtn.textContent = T.clearArm;
        clearTimeout(timer);
        timer = setTimeout(function () { armed = false; clearBtn.textContent = T.clear; }, 4000);
        return;
      }
      try { localStorage.removeItem(LOG_KEY); } catch (e) { /* ignore */ }
      armed = false;
      clearBtn.textContent = T.clear;
      renderLog();
    });
  }

  // ----------------------------------------------------------------------- //
  // v2.3 daily streak (localStorage only, never sent to a server)
  //   { days: ['YYYY-MM-DD', ...], last_date, streak, pct_sum, pct_count }
  // Mirrors insights.streak_from_dates on the server side.
  // ----------------------------------------------------------------------- //
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function dateStr(d) {
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function parseDateStr(s) {
    var p = String(s || '').split('-');
    return new Date(Number(p[0]) || 1970, (Number(p[1]) || 1) - 1, Number(p[2]) || 1);
  }
  function computeStreak(days, todayStr) {
    var set = {};
    (days || []).forEach(function (d) {
      if (typeof d === 'string' && d.length >= 10) set[d.slice(0, 10)] = true;
    });
    if (!todayStr) return 0;
    var cur = parseDateStr(todayStr);
    // a streak stays alive if today has no verdict yet: count back from yesterday
    if (!set[todayStr]) cur.setDate(cur.getDate() - 1);
    var n = 0;
    while (set[dateStr(cur)]) {
      n += 1;
      cur.setDate(cur.getDate() - 1);
    }
    return n;
  }
  function getStreakState() {
    var raw = null;
    try { raw = localStorage.getItem(STREAK_KEY); } catch (e) { raw = null; }
    var st = safeJson(raw);
    if (!st || typeof st !== 'object') st = {};
    if (!Array.isArray(st.days)) st.days = [];
    if (typeof st.pct_sum !== 'number') st.pct_sum = 0;
    if (typeof st.pct_count !== 'number') st.pct_count = 0;
    return st;
  }
  function saveStreakState(st) {
    try { localStorage.setItem(STREAK_KEY, JSON.stringify(st)); } catch (e) { /* private mode */ }
  }
  function recordVerdictDay(pct, todayStr) {
    var st = getStreakState();
    var today = todayStr || dateStr(new Date());
    if (st.days.indexOf(today) < 0) st.days.push(today);
    st.days = st.days.slice(-90);
    st.last_date = today;
    st.streak = computeStreak(st.days, today);
    if (typeof pct === 'number' && !isNaN(pct)) {
      st.pct_sum += pct;
      st.pct_count += 1;
    }
    saveStreakState(st);
    renderStreak();
    return st;
  }
  function renderStreak() {
    var bar = $('[data-streak]');
    if (!bar) return;
    var today = bar.dataset.today || dateStr(new Date());
    var suffix = bar.dataset.daysSuffix || (LANG === 'ko' ? '일' : 'd');
    var st = getStreakState();
    var streak = computeStreak(st.days, today);
    var daysEl = $('[data-streak-days]', bar);
    if (daysEl) daysEl.textContent = streak + suffix;
    var countEl = $('[data-streak-count]', bar);
    if (countEl) countEl.textContent = String(st.pct_count || 0);
    var avgEl = $('[data-streak-avg]', bar);
    if (avgEl) avgEl.textContent = st.pct_count > 0 ? (Math.round((st.pct_sum / st.pct_count) * 10) / 10) + '%' : '—';
    var stateEl = $('[data-streak-state]', bar);
    if (stateEl) stateEl.textContent = st.days.indexOf(today) >= 0 ? T.streakToday : T.streakPending;
    bar.dataset.streakValue = String(streak);
  }
  function initStreak() {
    renderStreak();
  }

  // ----------------------------------------------------------------------- //
  // category search
  // ----------------------------------------------------------------------- //
  function initSearch() {
    var form = $('[data-cat-search]');
    if (!form) return;
    var input = $('[data-cat-input]', form);
    var results = $('[data-cat-results]', form);
    if (!input || !results) return;
    var timer = null;
    var seq = 0;

    function showMessage(msg, cls) {
      results.innerHTML = '';
      var p = document.createElement('p');
      p.className = cls || 'cat-results-hint';
      p.textContent = msg;
      results.appendChild(p);
    }

    function showEmpty(q) {
      results.innerHTML = '';
      var box = document.createElement('div');
      box.className = 'empty-state';
      box.setAttribute('role', 'status');
      box.setAttribute('data-empty-state', '');
      var t = document.createElement('p');
      t.className = 'empty-state-title';
      t.textContent = T.searchEmptyTitle;
      var m = document.createElement('p');
      m.className = 'empty-state-msg';
      m.textContent = T.searchEmpty(q);
      var acts = document.createElement('p');
      acts.className = 'empty-state-actions';
      var allBtn = document.createElement('button');
      allBtn.type = 'button';
      allBtn.className = 'btn btn-ink';
      allBtn.textContent = T.searchShowAll;
      allBtn.addEventListener('click', function () { input.value = ''; run(''); });
      var retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn';
      retry.textContent = T.retry;
      retry.addEventListener('click', function () { run(q); });
      acts.appendChild(allBtn);
      acts.appendChild(retry);
      box.appendChild(t);
      box.appendChild(m);
      box.appendChild(acts);
      results.appendChild(box);
    }

    function renderRows(cats, q) {
      if (!cats.length) {
        showEmpty(q);
        return;
      }
      results.innerHTML = '';
      if (!q) {
        var hint = document.createElement('p');
        hint.className = 'cat-results-hint';
        hint.textContent = T.searchHintInit;
        results.appendChild(hint);
      }
      cats.forEach(function (c) {
        var a = document.createElement('a');
        a.className = 'cat-row';
        a.href = '/c/' + encodeURIComponent(c.key);
        var name = document.createElement('span');
        name.className = 'cat-row-name';
        name.textContent = (LANG === 'en' ? (c.name_en || c.name_ko) : c.name_ko) || c.key;
        var meta = document.createElement('span');
        meta.className = 'cat-row-meta';
        meta.textContent = T.catMeta(c.brands, c.questions, c.leaders && c.leaders[0] ? c.leaders[0].name : '');
        a.appendChild(name);
        a.appendChild(meta);
        results.appendChild(a);
      });
    }

    function run(q) {
      var mySeq = ++seq;
      showMessage(T.searchSearching(q));
      var limit = q ? 24 : 10;
      fetch('/api/categories?lang=' + encodeURIComponent(LANG) + '&q=' + encodeURIComponent(q) + '&limit=' + limit, { headers: { 'Accept': 'application/json' } })
        .then(function (res) {
          return res.json().catch(function () { return null; }).then(function (data) { return { res: res, data: data }; });
        })
        .then(function (r) {
          if (mySeq !== seq) return;
          var data = r.data;
          if (!r.res.ok || !data || !data.ok) {
            throw new Error((data && data.error && data.error.message) || T.searchFail);
          }
          renderRows(data.categories || [], q);
        })
        .catch(function (err) {
          if (mySeq !== seq) return;
          showMessage((err && err.message) || T.searchFail, 'cat-err');
          var retry = document.createElement('button');
          retry.type = 'button';
          retry.className = 'btn btn-sm';
          retry.textContent = T.retry;
          retry.addEventListener('click', function () { run(q); });
          results.appendChild(retry);
        });
    }

    input.addEventListener('input', function () {
      clearTimeout(timer);
      var q = input.value.trim();
      timer = setTimeout(function () { run(q); }, q ? 180 : 10);
    });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var q = input.value.trim();
      if (q) run(q);
    });
    run('');
  }

  // ----------------------------------------------------------------------- //
  // receipt actions (PNG save, copy link, challenge link)
  // ----------------------------------------------------------------------- //
  function initReceiptActions(scope, verdict) {
    var box = scope && scope.classList && scope.classList.contains('receipt-actions') ? scope : (scope ? $('.receipt-actions', scope) : null);
    if (!box) box = $('.receipt-actions');
    if (!box || box.dataset.bound === '1') return;
    box.dataset.bound = '1';
    var statusEl = $('[data-copy-status]', box);
    var nameInput = $('[data-challenger-name]', box);
    var openA = $('[data-action="open-challenge"]', box);
    var challengeBase = box.dataset.challengeBase || '';
    var statusTimer = null;

    function say(msg, ok) {
      if (!statusEl) return;
      statusEl.textContent = msg;
      statusEl.classList.toggle('is-err', ok === false);
      clearTimeout(statusTimer);
      statusTimer = setTimeout(function () { statusEl.textContent = ''; }, 3600);
    }

    function withBy(path) {
      var name = ((nameInput && nameInput.value) || '').trim().slice(0, 20);
      if (!name) return path;
      if (path.indexOf('fn=') >= 0) return path;
      return path + '&fn=' + encodeURIComponent(name);
    }

    if (nameInput) {
      nameInput.value = getName();
      nameInput.addEventListener('input', function () {
        setName(nameInput.value.trim().slice(0, 20));
        if (openA && challengeBase) openA.setAttribute('href', withBy(challengeBase));
      });
      if (openA && challengeBase) openA.setAttribute('href', withBy(challengeBase));
    }

    function copyText(text) {
      if (navigator.clipboard && window.isSecureContext) {
        return navigator.clipboard.writeText(text);
      }
      return new Promise(function (resolve, reject) {
        try {
          var ta = document.createElement('textarea');
          ta.value = text;
          ta.setAttribute('readonly', '');
          ta.style.position = 'fixed';
          ta.style.top = '-1000px';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          var ok = document.execCommand('copy');
          ta.remove();
          if (ok) resolve(); else reject(new Error('copy failed'));
        } catch (e) { reject(e); }
      });
    }

    box.addEventListener('click', function (ev) {
      var btn = ev.target.closest ? ev.target.closest('[data-action]') : null;
      if (!btn) return;
      var action = btn.dataset.action;
      if (action === 'save-png') {
        ev.preventDefault();
        if (!verdict) { say(T.verdictMissing, false); return; }
        try {
          saveReceiptPng(verdict);
          say(T.pngOk);
        } catch (e) {
          say(T.pngFail, false);
        }
      } else if (action === 'copy-link') {
        ev.preventDefault();
        var path = (verdict && verdict.share && verdict.share.receipt_path) || btn.dataset.copy || '';
        copyText(location.origin + path).then(function () {
          say(T.copiedLink);
        }).catch(function () {
          say(T.copiedFail, false);
        });
      } else if (action === 'copy-checklist') {
        ev.preventDefault();
        var checklist = btn.dataset.copyText || '';
        if (!checklist) { say(T.checklistFail, false); return; }
        copyText(checklist).then(function () {
          say(T.copiedChecklist);
        }).catch(function () {
          say(T.checklistFail, false);
        });
      } else if (action === 'share-challenge') {
        ev.preventDefault();
        if (!challengeBase) return;
        var shareUrl = location.origin + withBy(challengeBase);
        var doCopy = function () {
          copyText(shareUrl).then(function () {
            say(T.copiedChallenge);
          }).catch(function () {
            say(T.challengeFail, false);
          });
        };
        if (navigator.share && window.isSecureContext) {
          navigator.share({ title: T.shareTitle, text: T.shareText, url: shareUrl }).then(function () {
            say(T.sharedChallenge);
          }).catch(function (err) {
            if (err && err.name === 'AbortError') return;
            doCopy();
          });
        } else {
          doCopy();
        }
      } else if (action === 'copy-challenge') {
        ev.preventDefault();
        if (!challengeBase) return;
        copyText(location.origin + withBy(challengeBase)).then(function () {
          say(T.copiedChallenge);
        }).catch(function () {
          say(T.challengeFail, false);
        });
      } else if (action === 'open-challenge') {
        if (challengeBase) openA.setAttribute('href', withBy(challengeBase));
      }
    });
  }

  function initStaticReceipts() {
    var units = $$('[data-receipt-unit]');
    if (units.length) {
      units.forEach(function (unit) {
        var slot = $('[data-verdict-slot][data-verdict]', unit);
        if (!slot) return;
        var v = safeJson(slot.dataset.verdict);
        initReceiptActions($('.receipt-actions', unit), v);
      });
      return;
    }
    // legacy layout: receipt slot + actions as siblings
    var slot = $('[data-verdict-slot][data-verdict]');
    if (!slot) return;
    var v = safeJson(slot.dataset.verdict);
    initReceiptActions($('.receipt-actions'), v);
  }

  // ----------------------------------------------------------------------- //
  // AI Jury deliberation panel (receipt only): sequential gavel + juror reveal
  // ----------------------------------------------------------------------- //
  function initJury(scope) {
    $$('[data-jury]', scope || document).forEach(function (sec) {
      if (sec.dataset.juryBound === '1') return;
      sec.dataset.juryBound = '1';
      var btn = $('[data-jury-run]', sec);
      var live = $('[data-jury-live]', sec);
      var jurors = $$('.juror', sec);
      var runLabel = sec.dataset.runLabel || 'Run Jury Deliberation';
      var replayLabel = sec.dataset.replayLabel || 'Replay deliberation';
      var msgs = { init: sec.dataset.liveInit || '', running: sec.dataset.liveRunning || '', done: sec.dataset.liveDone || '' };
      var timer = null;
      var step = 260;

      function setLive(msg) { if (live && msg) live.textContent = msg; }
      function setBtn(label, expanded, disabled) {
        if (!btn) return;
        btn.textContent = label;
        btn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        btn.disabled = !!disabled;
      }
      function seal() {
        clearTimeout(timer);
        sec.dataset.juryState = 'sealed';
        setBtn(runLabel, false, false);
        setLive(msgs.init);
      }
      function reveal(instant) {
        clearTimeout(timer);
        sec.dataset.juryState = 'running';
        setBtn(replayLabel, true, true);
        setLive(msgs.running);
        timer = setTimeout(function () {
          sec.dataset.juryState = 'open';
          setBtn(replayLabel, true, false);
          setLive(msgs.done);
        }, instant ? 30 : step * (jurors.length + 1));
      }

      if (reduceMotion()) {
        sec.dataset.juryState = 'open';
        setBtn(replayLabel, true, false);
        setLive(msgs.done);
      } else {
        seal();
      }
      if (btn) {
        btn.addEventListener('click', function () {
          if (sec.dataset.juryState === 'running') return;
          if (sec.dataset.juryState === 'open') {
            seal();
            window.setTimeout(function () { reveal(reduceMotion()); }, 90);
          } else {
            reveal(reduceMotion());
          }
        });
      }
    });
  }

  // ----------------------------------------------------------------------- //
  // court (blind gauntlet with image cards)
  // ----------------------------------------------------------------------- //
  function initCourt(root) {
    var cfg = {
      category: root.dataset.category || '',
      seed: Number(root.dataset.seed) || 0,
      rounds: Number(root.dataset.rounds) || 5,
      mode: root.dataset.mode || 'category',
      rival: root.dataset.rival ? safeJson(root.dataset.rival) : null,
      blind: root.dataset.blindChallenge === '1',
      blindName: root.dataset.blindName || ''
    };
    var body = $('[data-court-body]', root);
    var announcer = $('[data-announcer]', root);
    var hint = $('.court-hint', root);
    var state = { bracket: null, round: 0, picks: [], stakes: [], stake: 1, champion: null, busy: false, finished: false, active: true };
    bindArt(root);

    // v2.4 stake bar — 1× 보통 / 2× 확신 / 3× 올인 (right under the duel cards)
    function setStake(level) {
      if (!(level >= 1 && level <= 3)) return;
      state.stake = level;
      $$('.stake-btn', root).forEach(function (b) {
        var on = Number(b.dataset.stake) === level;
        b.classList.toggle('is-on', on);
        b.setAttribute('aria-checked', on ? 'true' : 'false');
      });
      sfx.stamp();
      sfx.vibrate(8);
      announce(T.announceStake(level));
    }

    function buildStakeBar() {
      var wrap = document.createElement('div');
      wrap.className = 'stake-bar';
      wrap.setAttribute('data-stake-bar', '');
      wrap.setAttribute('role', 'radiogroup');
      wrap.setAttribute('aria-label', T.stakeGroup);
      var lab = document.createElement('span');
      lab.className = 'stake-label mono';
      lab.textContent = T.stakeGroup;
      wrap.appendChild(lab);
      [['1', '1×', T.stakeNormal], ['2', '2×', T.stakeSure], ['3', '3×', T.stakeAllin]].forEach(function (o) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'stake-btn' + (String(state.stake) === o[0] ? ' is-on' : '');
        b.setAttribute('data-stake', o[0]);
        b.setAttribute('role', 'radio');
        b.setAttribute('aria-checked', String(state.stake) === o[0] ? 'true' : 'false');
        b.setAttribute('aria-label', '×' + o[0] + ' ' + o[2]);
        var strong = document.createElement('strong');
        strong.className = 'mono';
        strong.textContent = o[1];
        var sub = document.createElement('span');
        sub.className = 'stake-sub';
        sub.textContent = o[2];
        b.appendChild(strong);
        b.appendChild(sub);
        wrap.appendChild(b);
      });
      return wrap;
    }

    root.addEventListener('click', function (ev) {
      var sb = ev.target.closest ? ev.target.closest('[data-stake]') : null;
      if (!sb || !root.contains(sb)) return;
      if (state.busy || state.finished) return;
      ev.preventDefault();
      setStake(Number(sb.dataset.stake));
    });

    function announce(text) {
      if (!announcer) return;
      announcer.textContent = '';
      window.setTimeout(function () { announcer.textContent = text; }, 30);
    }

    function showLoading(msg, sub, retryFn) {
      body.innerHTML = '';
      var d = document.createElement('div');
      d.className = 'stage-loading';
      d.setAttribute('role', 'status');
      d.setAttribute('aria-live', 'polite');
      d.textContent = msg;
      var dots = document.createElement('span');
      dots.className = 'dots';
      dots.setAttribute('aria-hidden', 'true');
      d.appendChild(dots);
      if (sub) {
        var small = document.createElement('small');
        small.textContent = sub;
        d.appendChild(small);
      }
      // v2.3 slow-response state: hidden until SLOW_MS passes, then shows the
      // slowing notice plus an immediate retry button (data-slow-retry).
      var slow = document.createElement('div');
      slow.className = 'stage-slow';
      slow.setAttribute('data-slow', '');
      slow.hidden = true;
      var st = document.createElement('p');
      st.className = 'stage-slow-msg';
      st.textContent = T.slowMsg;
      slow.appendChild(st);
      if (retryFn) {
        var rb = document.createElement('button');
        rb.type = 'button';
        rb.className = 'btn btn-sm';
        rb.setAttribute('data-slow-retry', '');
        rb.textContent = T.retry;
        rb.addEventListener('click', retryFn);
        slow.appendChild(rb);
      }
      d.appendChild(slow);
      body.appendChild(d);
    }

    function markSlow() {
      var el = $('[data-slow]', body);
      if (el) el.hidden = false;
    }

    // fetch + JSON with two timers: SLOW_MS -> reveal the slow notice,
    // TIMEOUT_MS -> abort and reject with 'TIMEOUT' (caught -> timeout message + retry).
    function fetchJsonTimed(url, opts) {
      opts = opts || {};
      var ctrl = null;
      try { ctrl = new AbortController(); } catch (e) { ctrl = null; }
      var o = {};
      for (var k in opts) if (Object.prototype.hasOwnProperty.call(opts, k)) o[k] = opts[k];
      if (ctrl) o.signal = ctrl.signal;
      var settled = false;
      var slowTimer = null;
      var killTimer = null;
      var cleanup = function () { clearTimeout(slowTimer); clearTimeout(killTimer); };
      var slowP = new Promise(function (resolve) {
        slowTimer = setTimeout(function () { if (!settled) resolve('slow'); }, SLOW_MS);
      });
      var timeoutP = new Promise(function (_, reject) {
        killTimer = setTimeout(function () {
          if (settled) return;
          if (ctrl) { try { ctrl.abort(); } catch (e) { /* ignore */ } }
          reject(new Error('TIMEOUT'));
        }, TIMEOUT_MS);
      });
      var fetchP = fetch(url, o).then(function (res) {
        return res.json().catch(function () { return null; }).then(function (data) { return { res: res, data: data }; });
      });
      fetchP.then(function () { settled = true; cleanup(); }, function () { settled = true; cleanup(); });
      slowP.then(function (tag) { if (tag === 'slow' && !settled) markSlow(); });
      return Promise.race([fetchP, timeoutP]);
    }

    function showError(message, retryLabel, retryFn) {
      body.innerHTML = '';
      var box = document.createElement('div');
      box.className = 'court-error';
      box.setAttribute('role', 'alert');
      var t = document.createElement('p');
      t.className = 'court-error-title';
      t.textContent = T.errorTitle;
      var m = document.createElement('p');
      m.textContent = message;
      var links = document.createElement('p');
      links.className = 'court-error-links';
      var retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn btn-ink';
      retry.textContent = retryLabel || T.retry;
      retry.addEventListener('click', retryFn);
      var other = document.createElement('a');
      other.className = 'link-arrow';
      other.href = '/#categories';
      other.textContent = T.otherCat;
      links.appendChild(retry);
      links.appendChild(other);
      box.appendChild(t);
      box.appendChild(m);
      box.appendChild(links);
      body.appendChild(box);
    }

    var reqSeq = 0;

    function loadBracket() {
      var mySeq = ++reqSeq;
      state.active = true;
      state.busy = true;
      showLoading(T.loadingTitle, T.loadingSub, loadBracket);
      var url = '/api/bracket?category=' + encodeURIComponent(cfg.category) + '&seed=' + cfg.seed + '&rounds=' + cfg.rounds + '&lang=' + encodeURIComponent(LANG);
      fetchJsonTimed(url, { headers: { 'Accept': 'application/json' } })
        .then(function (r) {
          if (mySeq !== reqSeq) return;
          var data = r.data;
          if (!r.res.ok || !data || !data.ok) {
            throw new Error((data && data.error && data.error.message) || T.loadFail);
          }
          state.bracket = data.bracket;
          state.round = 0;
          state.picks = [];
          state.stakes = [];
          state.stake = 1;
          state.champion = null;
          state.finished = false;
          state.busy = false;
          renderRound();
        })
        .catch(function (err) {
          if (mySeq !== reqSeq) return;
          state.busy = false;
          var msg = (err && err.message === 'TIMEOUT') ? T.timeoutMsg : ((err && err.message) || T.loadFail);
          showError(msg, T.retry, loadBracket);
        });
    }

    function renderRound() {
      var b = state.bracket;
      var m = b.matchups[state.round];
      var a = state.round === 0 ? m.a : state.champion;
      var bb = state.round === 0 ? m.b : m.challenger;
      var rounds = b.rounds;
      var pips = '';
      for (var i = 0; i < rounds; i++) {
        pips += '<li class="pip' + (i < state.round ? ' is-done' : (i === state.round ? ' is-now' : '')) + '"></li>';
      }
      body.innerHTML = '';
      var stage = document.createElement('div');
      stage.className = 'stage';
      stage.setAttribute('data-stage', '');

      var top = document.createElement('div');
      top.className = 'stage-top';
      var rl = document.createElement('span');
      rl.className = 'round-label mono';
      rl.textContent = T.round(state.round + 1, rounds);
      var bt = document.createElement('span');
      bt.className = 'blind-tag';
      bt.textContent = T.blindTag;
      top.appendChild(rl);
      top.appendChild(bt);

      var duel = document.createElement('div');
      duel.className = 'duel';
      var btnA = buildOption('a', a);
      var btnB = buildOption('b', bb);
      var vs = document.createElement('span');
      vs.className = 'duel-vs';
      vs.setAttribute('aria-hidden', 'true');
      vs.textContent = T.vs;
      duel.appendChild(btnA);
      duel.appendChild(vs);
      duel.appendChild(btnB);

      var ol = document.createElement('ol');
      ol.className = 'pips';
      ol.setAttribute('data-pips', '');
      ol.setAttribute('aria-hidden', 'true');
      ol.innerHTML = pips;

      stage.appendChild(top);
      stage.appendChild(duel);
      stage.appendChild(buildStakeBar());
      stage.appendChild(ol);
      body.appendChild(stage);

      btnA.addEventListener('click', function () { choose('a'); });
      btnB.addEventListener('click', function () { choose('b'); });
      if (state.round === 0 && sfx.isUnlocked()) sfx.gavel();
      announce(T.announceRound(state.round + 1, a.name, bb.name));
    }

    function choose(side) {
      if (state.busy || state.finished || !state.bracket) return;
      state.busy = true;
      var b = state.bracket;
      var m = b.matchups[state.round];
      var a = state.round === 0 ? m.a : state.champion;
      var bb = state.round === 0 ? m.b : m.challenger;
      var picked = side === 'a' ? a : bb;
      state.picks.push(side);
      state.stakes.push(String(state.stake));
      state.champion = picked;
      sfx.stamp();
      sfx.vibrate(12);

      var stage = $('.stage', body);
      var btnA = $('.option[data-side="a"]', body);
      var btnB = $('.option[data-side="b"]', body);
      var chosen = side === 'a' ? btnA : btnB;
      var other = side === 'a' ? btnB : btnA;
      chosen.classList.add('is-chosen');
      other.classList.add('is-other');
      chosen.setAttribute('aria-pressed', 'true');
      btnA.disabled = true;
      btnB.disabled = true;
      var stamp = document.createElement('span');
      stamp.className = 'stage-stamp';
      stamp.textContent = T.stamp;
      stamp.setAttribute('aria-hidden', 'true');
      stage.appendChild(stamp);
      announce(T.announcePicked(picked.name));

      var delay = reduceMotion() ? 50 : 360;
      window.setTimeout(function () {
        if (state.round + 1 >= b.rounds) {
          finish();
        } else {
          state.round += 1;
          state.busy = false;
          renderRound();
        }
      }, delay);
    }

    function finish() {
      state.finished = true;
      state.busy = true;
      var mySeq = ++reqSeq;
      showLoading(T.judgingTitle, T.judgingSub, function () { finish(); });
      var payload = {
        category: cfg.category,
        seed: cfg.seed,
        rounds: state.bracket.rounds,
        picks: state.picks.join(''),
        stakes: state.stakes.join(''),
        lang: LANG
      };
      if (cfg.rival && cfg.rival.pick) {
        payload.rival = { pick: cfg.rival.pick, by: cfg.rival.by || '' };
      } else if (cfg.blind) {
        // Blind challenge: the challenger's token is only read here, after all rounds.
        try {
          var qs = new URLSearchParams(location.search);
          var dec = decodeChallengeToken(qs.get('fp') || '');
          var fn = (qs.get('fn') || cfg.blindName || '').trim().slice(0, 20);
          if (dec && dec.pick.length === state.bracket.rounds) {
            payload.rival = { pick: dec.pick, by: fn, stakes: dec.stakes };
          }
        } catch (e) { /* ignore */ }
      }
      fetchJsonTimed('/api/verdict', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(payload)
      })
        .then(function (r) {
          if (mySeq !== reqSeq) return;
          var data = r.data;
          if (!r.res.ok || !data || !data.ok) {
            throw new Error((data && data.error && data.error.message) || T.verdictFail);
          }
          showReceipt(data);
        })
        .catch(function (err) {
          if (mySeq !== reqSeq) return;
          var msg = (err && err.message === 'TIMEOUT') ? T.timeoutMsg : ((err && err.message) || T.verdictFail);
          showError(msg, T.retryVerdict, function () {
            state.finished = false;
            state.busy = false;
            finish();
          });
        });
    }

    function showReceipt(data) {
      var v = data.verdict;
      state.active = false;
      root.classList.add('is-finished');
      if (hint) hint.textContent = T.hintFinished;
      body.innerHTML = '<div class="receipt-slot" data-verdict-slot></div><div data-actions-slot></div><div data-jury-slot></div>';
      var slot = $('[data-verdict-slot]', body);
      slot.dataset.verdict = JSON.stringify(v);
      slot.innerHTML = data.receipt_html;
      var actSlot = $('[data-actions-slot]', body);
      actSlot.innerHTML = data.actions_html || '';
      initReceiptActions(actSlot, v);
      var jurySlot = $('[data-jury-slot]', body);
      if (jurySlot && data.jury_html) {
        jurySlot.innerHTML = data.jury_html;
        initJury(jurySlot);
      }

      addLog({
        ts: Date.now(),
        category: v.category.key,
        categoryName: v.category.name || v.category.name_ko,
        seed: v.seed,
        rounds: v.rounds,
        picks: v.picks,
        champion: v.champion.name,
        rank: v.champion.rank,
        pct: v.ai_compliance_pct,
        title: v.verdict.title,
        path: v.share.receipt_path
      });

      // v2.3 daily streak: record today's verdict date + AI compliance %
      recordVerdictDay(v.ai_compliance_pct);

      try {
        window.history.replaceState(null, '', v.share.receipt_path);
      } catch (e) { /* file:// or sandboxed */ }
      sfx.gavel();
      sfx.vibrate([30, 40, 70]);
      try {
        document.title = T.docTitle(v.category.name || v.category.name_ko, v.champion.name, v.champion.rank, v.verdict.title);
      } catch (e) { /* ignore */ }

      announce(T.announceEnd(v.champion.name, v.champion.rank, v.ai_compliance_pct));
      if (reduceMotion()) {
        try { slot.scrollIntoView({ block: 'start' }); } catch (e) { /* ignore */ }
      } else {
        window.setTimeout(function () {
          try { slot.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { /* ignore */ }
        }, 80);
      }
    }

    function onKey(ev) {
      if (!state.active || state.busy || state.finished || !state.bracket) return;
      var ae = document.activeElement;
      if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.isContentEditable)) return;
      if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
      var k = ev.key;
      if (k === '1' || k === 'ArrowLeft' || k === 'a' || k === 'A') { ev.preventDefault(); choose('a'); }
      else if (k === '2' || k === 'ArrowRight' || k === 'b' || k === 'B') { ev.preventDefault(); choose('b'); }
    }

    document.addEventListener('keydown', onKey);
    loadBracket();
  }

  // ----------------------------------------------------------------------- //
  // thermal receipt -> PNG (canvas, no libraries; all copy from verdict.labels)
  // ----------------------------------------------------------------------- //
  function saveReceiptPng(v) {
    var L = v.labels || {};
    function lbl(key, fallback) { return (L && L[key] != null ? String(L[key]) : fallback); }
    function fill(key, vals, fallback) {
      var s = lbl(key, fallback || '');
      Object.keys(vals || {}).forEach(function (k) {
        s = s.split('{' + k + '}').join(String(vals[k]));
      });
      return s;
    }
    var S = 2;
    var W = 760;
    var stripX = 56;
    var stripW = W - stripX * 2;
    var padX = 40;
    var x0 = stripX + padX;
    var x1 = stripX + stripW - padX;
    var cw = x1 - x0;
    var cx = W / 2;
    var isKo = (v.lang || LANG) === 'ko';

    function serif(px, w) { return (w || 800) + ' ' + px + 'px "Noto Serif KR","Noto Serif CJK KR","Nanum Myeongjo","AppleMyungjo","Batang",serif'; }
    function sans(px, w) { return (w || 500) + ' ' + px + 'px "Pretendard","Noto Sans KR","Noto Sans CJK KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif'; }
    function mono(px, w) { return (w || 600) + ' ' + px + 'px "Noto Sans Mono CJK KR","JetBrains Mono","SF Mono",Menlo,Consolas,monospace'; }

    var mctx = document.createElement('canvas').getContext('2d');

    function wrapText(text, font, maxW) {
      mctx.font = font;
      var out = [];
      String(text == null ? '' : text).split('\n').forEach(function (para) {
        var words = para.split(/\s+/).filter(Boolean);
        var line = '';
        words.forEach(function (w) {
          var cand = line ? line + ' ' + w : w;
          if (mctx.measureText(cand).width <= maxW) { line = cand; return; }
          if (line) { out.push(line); line = ''; }
          if (mctx.measureText(w).width <= maxW) { line = w; return; }
          var chunk = '';
          for (var i = 0; i < w.length; i++) {
            var ch = w.charAt(i);
            if (mctx.measureText(chunk + ch).width > maxW && chunk) { out.push(chunk); chunk = ch; } else { chunk += ch; }
          }
          line = chunk;
        });
        if (line) out.push(line);
      });
      return out.length ? out : [''];
    }

    function fitFont(text, fontFn, startPx, minPx, maxW, weight) {
      var px = startPx;
      while (px > minPx) {
        mctx.font = fontFn(px, weight);
        if (mctx.measureText(text).width <= maxW) break;
        px -= 2;
      }
      return px;
    }

    var st = { y: 0 };

    function paint(ctx, dry) {
      var C = PALETTE;
      st.y = 44;

      function T(str, x, y, font, color, align) {
        if (!ctx) return;
        ctx.font = font;
        ctx.fillStyle = color;
        ctx.textAlign = align || 'left';
        ctx.textBaseline = 'alphabetic';
        ctx.fillText(str, x, y);
      }
      function dash() {
        if (ctx) {
          ctx.save();
          ctx.strokeStyle = '#A39C8D';
          ctx.lineWidth = 1.6;
          ctx.setLineDash([7, 6]);
          ctx.beginPath();
          ctx.moveTo(x0, st.y);
          ctx.lineTo(x1, st.y);
          ctx.stroke();
          ctx.restore();
        }
        st.y += 22;
      }
      function box(x, y, w, h, fillCol, stroke, lw) {
        if (!ctx) return;
        if (fillCol) { ctx.fillStyle = fillCol; ctx.fillRect(x, y, w, h); }
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1; ctx.strokeRect(x, y, w, h); }
      }

      // ---- header
      T(lbl('site', 'Blind Verdict Court'), cx, st.y, serif(27, 800), C.ink, 'center'); st.y += 32;
      T(lbl('doc', 'VERDICT RECEIPT'), cx, st.y, mono(11.5, 600), C.muted, 'center'); st.y += 22;
      T('NO. ' + v.receipt_no, cx, st.y, mono(13.5, 700), C.ink, 'center'); st.y += 26;
      dash();

      // ---- meta
      var checking = lbl('checking', isKo ? '확인 중' : 'checking');
      var weekVal = v.category.week_start || checking;
      var meta = [
        [lbl('category', 'CATEGORY'), v.category.name || v.category.name_ko],
        [lbl('week', 'EDITION'), fill('week_value', { v: weekVal }, weekVal)],
        [lbl('methodology', 'METHODOLOGY'), v.category.methodology_version ? 'v' + v.category.methodology_version : checking],
        [lbl('bracket', 'BRACKET'), fill('bracket_value', { seed: v.seed, rounds: v.rounds }, '#' + v.seed + ' · ' + v.rounds)],
        [lbl('issued', 'ISSUED'), v.issued_at]
      ];
      if (v.by) meta.push([lbl('challenger', 'CHALLENGER'), v.by]);
      meta.forEach(function (row) {
        T(row[0], x0, st.y, sans(14, 500), C.muted, 'left');
        T(String(row[1]), x1, st.y, mono(13.5, 600), C.ink, 'right');
        st.y += 23;
      });
      st.y += 2;
      dash();

      // ---- hero
      T(lbl('champion_label', 'YOUR BLIND #1'), cx, st.y, mono(12, 600), C.muted, 'center'); st.y += 14;
      var cpx = fitFont(v.champion.name, serif, 42, 24, cw, 900);
      T(v.champion.name, cx, st.y + cpx, serif(cpx, 900), C.ink, 'center');
      st.y += cpx + 14;
      var rankWord = fill('rank', { rank: v.champion.rank }, '#' + v.champion.rank);
      var totalWord = v.category.total ? fill('of_total', { total: v.category.total }, 'of ' + v.category.total) : '';
      var scoreWord = fill('score', { score: v.champion.score }, 'score ' + v.champion.score);
      var rankLine = rankWord + (totalWord ? '  /  ' + totalWord : '') + '  ·  ' + scoreWord;
      T(rankLine, cx, st.y + 20, mono(17, 700), C.ink, 'center'); st.y += 34;
      var mov = v.champion.movement || {};
      var movColor = mov.direction === 'up' ? C.forest : (mov.direction === 'down' ? C.stamp : C.muted);
      var prevTxt = v.champion.previous_rank ? ' (' + fill('previous_rank', { rank: v.champion.previous_rank }, '#' + v.champion.previous_rank) + ')' : '';
      var movTxt = (mov.arrow || '—') + ' ' + (mov.label || '') + prevTxt;
      mctx.font = mono(13.5, 700);
      var movW = mctx.measureText(movTxt).width + 22;
      box(cx - movW / 2, st.y, movW, 27, null, movColor, 1.4);
      T(movTxt, cx, st.y + 19, mono(13.5, 700), movColor, 'center');
      st.y += 40;
      dash();

      // ---- stamp
      var stampH = 128;
      if (ctx) {
        var stampColor = (v.verdict.tier === 'algo_twin' || v.verdict.tier === 'algo_honor') ? C.forest : C.stamp;
        ctx.save();
        ctx.translate(cx, st.y + stampH / 2);
        ctx.rotate(-4 * Math.PI / 180);
        var titleFont = serif(isKo ? 33 : 30, 900);
        mctx.font = titleFont;
        var bw = Math.max(mctx.measureText(v.verdict.title).width + 64, 280);
        var bh = 96;
        ctx.strokeStyle = stampColor;
        ctx.lineWidth = 3.2;
        ctx.strokeRect(-bw / 2, -bh / 2, bw, bh);
        ctx.lineWidth = 1.4;
        ctx.strokeRect(-bw / 2 + 5.5, -bh / 2 + 5.5, bw - 11, bh - 11);
        ctx.fillStyle = stampColor;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'alphabetic';
        ctx.font = mono(10.5, 700);
        ctx.fillText(lbl('stamp_done', isKo ? '재 판 완 료' : 'F I N A L'), 0, -bh / 2 + 24);
        ctx.font = titleFont;
        ctx.fillText(v.verdict.title, 0, 8);
        ctx.font = mono(12.5, 700);
        ctx.fillText(v.verdict.stamp + ' · ' + lbl('compliance', 'AI COMPLIANCE') + ' ' + v.ai_compliance_pct + '%', 0, bh / 2 - 13);
        ctx.restore();
      }
      st.y += stampH + 8;

      // ---- comment
      var cfont = serif(16.5, 600);
      var clines = wrapText(v.verdict.comment, cfont, cw);
      clines.forEach(function (ln) { T(ln, x0, st.y + 16, cfont, C.ink, 'left'); st.y += 27; });
      st.y += 10;

      // ---- meter
      var meterLbl = lbl('compliance', 'AI COMPLIANCE') + ' ' + fill('compliance_value', { pct: v.ai_compliance_pct, concordant: v.concordant, rounds: v.rounds }, v.ai_compliance_pct + '%');
      T(meterLbl, cx, st.y + 12, sans(14.5, 800), C.ink, 'center'); st.y += 22;
      var pipW = 34, pipH = 10, gap = 5;
      var totalW = v.rounds * pipW + (v.rounds - 1) * gap;
      var px0 = cx - totalW / 2;
      v.rounds_detail.forEach(function (r, i) {
        var col = r.upset ? C.stamp : C.forest;
        box(px0 + i * (pipW + gap), st.y, pipW, pipH, col, col, 1);
      });
      st.y += pipH + 10;
      var formulaLines = wrapText(lbl('formula', ''), sans(11.5, 500), cw);
      formulaLines.forEach(function (ln) { T(ln, cx, st.y + 10, sans(11.5, 500), C.muted, 'center'); st.y += 16; });
      st.y += 4;
      var footLines = wrapText(v.verdict.footnote, sans(12.5, 600), cw);
      footLines.forEach(function (ln) { T(ln, cx, st.y + 10, sans(12.5, 600), C.soft, 'center'); st.y += 18; });
      st.y += 6;
      dash();

      // ---- rounds
      T(lbl('rounds', 'ROUND BY ROUND'), x0, st.y + 10, mono(12, 600), C.muted, 'left'); st.y += 18;
      var markW = isKo ? 18 : 30;
      var pickMark = lbl('picked_mark', isKo ? '택' : 'PICK');
      var otherMark = lbl('other_mark', isKo ? '대' : 'VS');
      v.rounds_detail.forEach(function (r) {
        var p = r.picked, o = r.other;
        var baseY = st.y + 17;
        T((r.round < 10 ? '0' : '') + r.round, x0, baseY, mono(12, 500), C.muted, 'left');
        // picked mark
        box(x0 + 24, baseY - 15, markW, 18, C.ink, null);
        T(pickMark, x0 + 24 + markW / 2, baseY - 1.5, mono(isKo ? 10 : 8.5, 700), C.receipt, 'center');
        var nameX = x0 + 24 + markW + 8;
        var pfont = sans(14.5, 800);
        T(p.name, nameX, baseY, pfont, C.ink, 'left');
        mctx.font = pfont;
        var pw = Math.min(cw - (nameX - x0), mctx.measureText(p.name).width);
        T(fill('rank', { rank: p.rank }, '#' + p.rank), nameX + pw + 7, baseY, mono(12, 600), C.muted, 'left');
        // tag right aligned
        var stk = Number(r.stake || 1);
        var tag = (r.upset ? (lbl('upset', 'UPSET') + ' +' + r.gap) : lbl('concord', 'ALIGNED')) + (stk > 1 ? ' ×' + stk : '');
        var tcol = r.upset ? C.stamp : C.forest;
        mctx.font = mono(11.5, 700);
        var tw = mctx.measureText(tag).width + 12;
        box(x1 - tw, baseY - 15, tw, 19, null, tcol, 1.2);
        T(tag, x1 - tw / 2, baseY, mono(11.5, 700), tcol, 'center');
        st.y += 24;
        // other line
        var baseY2 = st.y + 15;
        box(x0 + 24, baseY2 - 14, markW, 18, null, C.muted, 1);
        T(otherMark, x0 + 24 + markW / 2, baseY2 - 1, mono(isKo ? 10 : 8.5, 600), C.muted, 'center');
        var ofont = sans(13.5, 500);
        T(o.name, nameX, baseY2, ofont, C.soft, 'left');
        mctx.font = ofont;
        var ow = Math.min(cw - (nameX - x0), mctx.measureText(o.name).width);
        T(fill('rank', { rank: o.rank }, '#' + o.rank), nameX + ow + 7, baseY2, mono(11.5, 500), C.muted, 'left');
        st.y += 26;
      });

      // ---- duel (challenge)
      if (v.duel && v.duel.ok) {
        dash();
        T(lbl('duel', 'HEAD-TO-HEAD'), x0, st.y + 10, mono(12, 600), C.muted, 'left'); st.y += 20;
        var d = v.duel;
        var comp = lbl('compliance', 'AI COMPLIANCE');
        var rw = function (n) { return fill('rank', { rank: n }, '#' + n); };
        T(lbl('me', 'ME') + ': ' + d.me.champion.name + ' (' + rw(d.me.champion.rank) + ' · ' + comp + ' ' + d.me.ai_compliance_pct + '%)', x0, st.y + 12, sans(13.5, 700), C.ink, 'left'); st.y += 22;
        T(lbl('rival', 'CHALLENGER') + ' ' + d.by + ': ' + d.rival.champion.name + ' (' + rw(d.rival.champion.rank) + ' · ' + comp + ' ' + d.rival.ai_compliance_pct + '%)', x0, st.y + 12, sans(13.5, 700), C.ink, 'left'); st.y += 24;
        var dlines = wrapText(d.headline + ' — ' + d.detail, sans(12.5, 600), cw);
        dlines.forEach(function (ln) { T(ln, x0, st.y + 11, sans(12.5, 600), d.winner === 'rival' ? C.stamp : C.forest, 'left'); st.y += 20; });
      }
      dash();

      // ---- footer
      T(lbl('source', 'Source: GenRank.com'), cx, st.y + 18, serif(18, 800), C.ink, 'center'); st.y += 26;
      var weekLine = fill('week_line', { week: v.category.week_start || checking, method: v.category.methodology_version || '—' }, '');
      T(weekLine, cx, st.y + 11, mono(11.5, 500), C.muted, 'center'); st.y += 18;
      T(fill('genrank_c', { key: v.category.key }, 'www.genrank.com'), cx, st.y + 11, mono(11.5, 500), C.muted, 'center'); st.y += 20;
      var disc = wrapText(lbl('disclaimer', ''), sans(11, 500), cw);
      disc.forEach(function (ln) { T(ln, cx, st.y + 10, sans(11, 500), C.muted, 'center'); st.y += 17; });
      st.y += 8;

      // ---- barcode
      if (ctx) {
        var h = 2166136261;
        var s = v.receipt_no + '|' + v.category.key;
        for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = (h * 16777619) >>> 0; }
        var bars = 52, bw2 = 240, bx = cx - bw2 / 2, slot = bw2 / bars, by = st.y, bh2 = 30;
        ctx.fillStyle = C.ink;
        for (var b = 0; b < bars; b++) {
          h ^= h << 13; h >>>= 0; h ^= h >>> 17; h ^= h << 5; h >>>= 0;
          if (b % 2 === 0) {
            var wbar = slot * (0.45 + (h % 4) * 0.13);
            ctx.fillRect(bx + b * slot, by, wbar, bh2);
          }
        }
        st.y += bh2 + 10;
      } else {
        st.y += 40;
      }
      T('[' + String(v.picks).toUpperCase() + '] · #' + v.seed + ' · ' + v.category.key, cx, st.y + 10, mono(10.5, 500), '#8F897D', 'center');
      st.y += 18;
    }

    // pass 1: measure only
    paint(null, true);
    var logicalH = Math.ceil(st.y + 18 + 16);

    var canvas = document.createElement('canvas');
    canvas.width = W * S;
    canvas.height = logicalH * S;
    var ctx = canvas.getContext('2d');
    ctx.scale(S, S);

    // warm paper backdrop
    ctx.fillStyle = PALETTE.paper;
    ctx.fillRect(0, 0, W, logicalH);

    // receipt strip with torn zigzag bottom
    var tear = 13;
    var stripBottom = logicalH - tear - 16;
    var teeth = 36;
    var step = stripW / teeth;
    ctx.beginPath();
    ctx.moveTo(stripX, 0);
    ctx.lineTo(stripX + stripW, 0);
    ctx.lineTo(stripX + stripW, stripBottom);
    for (var t = teeth; t >= 1; t--) {
      ctx.lineTo(stripX + (t - 0.5) * step, stripBottom + tear);
      ctx.lineTo(stripX + (t - 1) * step, stripBottom);
    }
    ctx.closePath();
    ctx.fillStyle = PALETTE.receipt;
    ctx.fill();
    ctx.strokeStyle = PALETTE.rule;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(stripX, 0.5);
    ctx.lineTo(stripX, stripBottom);
    ctx.moveTo(stripX + stripW, 0.5);
    ctx.lineTo(stripX + stripW, stripBottom);
    ctx.stroke();

    // pass 2: draw
    paint(ctx, false);

    // download
    var filename = 'blind-verdict-' + v.category.key + '-' + v.seed + '-' + v.picks + '.png';
    function trigger(blobOrUrl, isBlob) {
      var a = document.createElement('a');
      a.download = filename;
      if (isBlob) {
        a.href = URL.createObjectURL(blobOrUrl);
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 4000);
      } else {
        a.href = blobOrUrl;
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
    }
    if (canvas.toBlob) {
      canvas.toBlob(function (blob) {
        if (blob) trigger(blob, true);
        else trigger(canvas.toDataURL('image/png'), false);
      }, 'image/png');
    } else {
      trigger(canvas.toDataURL('image/png'), false);
    }
  }

  // ----------------------------------------------------------------------- //
  function initGlobalUi() {
    // Empty-state / error cards: any [data-reload] reloads the page
    document.addEventListener('click', function (ev) {
      var btn = ev.target.closest ? ev.target.closest('[data-reload]') : null;
      if (!btn) return;
      ev.preventDefault();
      window.location.reload();
    });
    // v2.4 sound toggle (persisted in localStorage['blindcourt.sound.v1'])
    syncSoundToggle();
    document.addEventListener('click', function (ev) {
      var t = ev.target.closest ? ev.target.closest('[data-sound-toggle]') : null;
      if (!t) return;
      ev.preventDefault();
      sfx.setEnabled(!sfx.enabled());
    });
    ['pointerdown', 'touchstart', 'keydown'].forEach(function (evt) {
      document.addEventListener(evt, function () { sfx.unlock(); }, { once: true, passive: true });
    });
  }

  function boot() {
    bindArt(document);
    initGlobalUi();
    $$('[data-court]').forEach(initCourt);
    initStaticReceipts();
    initJury(document);
    initSearch();
    initLog();
    initStreak();
  }

  // Test hooks (E2E / unit verification of the streak rule in a real browser)
  window.__blindcourtTest = {
    computeStreak: computeStreak,
    recordVerdictDay: recordVerdictDay,
    renderStreak: renderStreak,
    getStreakState: getStreakState,
    dateStr: dateStr,
    STREAK_KEY: STREAK_KEY,
    SOUND_KEY: SOUND_KEY,
    audioStats: audioStats,
    sfx: sfx,
    decodeChallengeToken: decodeChallengeToken
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
