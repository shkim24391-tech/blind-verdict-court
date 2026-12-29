/* 블라인드 결정장애 재판소 — client play, receipt PNG, category search, local log.
   No dependencies. All data comes from the same-origin API (GenRank.com proxied server-side). */
(function () {
  'use strict';

  var LOG_KEY = 'blindcourt.log.v1';
  var NAME_KEY = 'blindcourt.by.v1';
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
      a.textContent = (item.categoryName || item.category) + ' · 1위 ' + item.champion;
      var meta = document.createElement('span');
      meta.className = 'log-meta';
      meta.textContent = 'GenRank ' + item.rank + '위 · AI 순응도 ' + item.pct + '% · 대진표 #' + item.seed + ' · ' + String(item.picks || '').toUpperCase();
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
        clearBtn.textContent = '한 번 더 누르면 이 브라우저의 기록을 지웁니다';
        clearTimeout(timer);
        timer = setTimeout(function () { armed = false; clearBtn.textContent = '기록 비우기'; }, 4000);
        return;
      }
      try { localStorage.removeItem(LOG_KEY); } catch (e) { /* ignore */ }
      armed = false;
      clearBtn.textContent = '기록 비우기';
      renderLog();
    });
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

    function renderRows(cats, q) {
      if (!cats.length) {
        showMessage('‘' + q + '’에 해당하는 카테고리가 없습니다. ‘커피’, ‘드라마’, ‘강아지’처럼 넓게 검색해 보세요.', 'cat-empty');
        return;
      }
      results.innerHTML = '';
      if (!q) {
        var hint = document.createElement('p');
        hint.className = 'cat-results-hint';
        hint.textContent = '브랜드가 많은 순서입니다. 이름을 입력하면 바로 좁혀집니다.';
        results.appendChild(hint);
      }
      cats.forEach(function (c) {
        var a = document.createElement('a');
        a.className = 'cat-row';
        a.href = '/c/' + encodeURIComponent(c.key);
        var name = document.createElement('span');
        name.className = 'cat-row-name';
        name.textContent = c.name_ko;
        var meta = document.createElement('span');
        meta.className = 'cat-row-meta';
        meta.textContent = '브랜드 ' + c.brands + ' · 질문 ' + c.questions + (c.leaders && c.leaders[0] ? ' · 1위 ' + c.leaders[0].name : '');
        a.appendChild(name);
        a.appendChild(meta);
        results.appendChild(a);
      });
    }

    function run(q) {
      var mySeq = ++seq;
      showMessage(q ? '‘' + q + '’ 찾는 중…' : '카테고리 목록을 불러오는 중…');
      var limit = q ? 24 : 10;
      fetch('/api/categories?q=' + encodeURIComponent(q) + '&limit=' + limit, { headers: { 'Accept': 'application/json' } })
        .then(function (res) {
          return res.json().catch(function () { return null; }).then(function (data) { return { res: res, data: data }; });
        })
        .then(function (r) {
          if (mySeq !== seq) return;
          var data = r.data;
          if (!r.res.ok || !data || !data.ok) {
            throw new Error((data && data.error && data.error.message) || '카테고리를 불러오지 못했습니다.');
          }
          renderRows(data.categories || [], q);
        })
        .catch(function (err) {
          if (mySeq !== seq) return;
          showMessage((err && err.message) || '카테고리를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.', 'cat-err');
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
      return path + '&by=' + encodeURIComponent(name);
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
        if (!verdict) { say('영수증 데이터를 읽지 못했습니다. 페이지를 새로고침해 주세요.', false); return; }
        try {
          saveReceiptPng(verdict);
          say('영수증 PNG를 저장했습니다.');
        } catch (e) {
          say('PNG를 만들지 못했습니다. 화면을 캡처해 주세요.', false);
        }
      } else if (action === 'copy-link') {
        ev.preventDefault();
        var path = (verdict && verdict.share && verdict.share.receipt_path) || btn.dataset.copy || '';
        copyText(location.origin + path).then(function () {
          say('영수증 링크를 복사했습니다.');
        }).catch(function () {
          say('복사하지 못했습니다. 주소창의 주소를 직접 복사해 주세요.', false);
        });
      } else if (action === 'copy-challenge') {
        ev.preventDefault();
        if (!challengeBase) return;
        copyText(location.origin + withBy(challengeBase)).then(function () {
          say('도전장 링크를 복사했습니다. 친구에게 보내 보세요.');
        }).catch(function () {
          say('복사하지 못했습니다. 도전장 페이지 주소를 직접 복사해 주세요.', false);
        });
      } else if (action === 'open-challenge') {
        if (challengeBase) openA.setAttribute('href', withBy(challengeBase));
      }
    });
  }

  function initStaticReceipt() {
    var slot = $('[data-verdict-slot][data-verdict]');
    if (!slot) return;
    var v = safeJson(slot.dataset.verdict);
    initReceiptActions($('.receipt-actions'), v);
  }

  // ----------------------------------------------------------------------- //
  // court (blind gauntlet)
  // ----------------------------------------------------------------------- //
  function initCourt(root) {
    var cfg = {
      category: root.dataset.category || '',
      seed: Number(root.dataset.seed) || 0,
      rounds: Number(root.dataset.rounds) || 5,
      mode: root.dataset.mode || 'category',
      rival: root.dataset.rival ? safeJson(root.dataset.rival) : null
    };
    var body = $('[data-court-body]', root);
    var announcer = $('[data-announcer]', root);
    var hint = $('.court-hint', root);
    var state = { bracket: null, round: 0, picks: [], champion: null, busy: false, finished: false, active: true };

    var origHint = hint ? hint.textContent : '';

    function announce(text) {
      if (!announcer) return;
      announcer.textContent = '';
      window.setTimeout(function () { announcer.textContent = text; }, 30);
    }

    function showLoading(msg, sub) {
      body.innerHTML = '';
      var d = document.createElement('div');
      d.className = 'stage-loading';
      d.setAttribute('role', 'status');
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
      body.appendChild(d);
    }

    function showError(message, retryLabel, retryFn) {
      body.innerHTML = '';
      var box = document.createElement('div');
      box.className = 'court-error';
      box.setAttribute('role', 'alert');
      var t = document.createElement('p');
      t.className = 'court-error-title';
      t.textContent = '재판을 이어 가지 못했습니다';
      var m = document.createElement('p');
      m.textContent = message;
      var links = document.createElement('p');
      links.className = 'court-error-links';
      var retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn btn-ink';
      retry.textContent = retryLabel || '다시 시도';
      retry.addEventListener('click', retryFn);
      var other = document.createElement('a');
      other.className = 'link-arrow';
      other.href = '/#categories';
      other.textContent = '다른 카테고리 고르기 →';
      links.appendChild(retry);
      links.appendChild(other);
      box.appendChild(t);
      box.appendChild(m);
      box.appendChild(links);
      body.appendChild(box);
    }

    function loadBracket() {
      state.active = true;
      state.busy = true;
      showLoading('법정을 준비하는 중', 'GenRank.com 이번 주 순위로 대진표를 짭니다');
      var url = '/api/bracket?category=' + encodeURIComponent(cfg.category) + '&seed=' + cfg.seed + '&rounds=' + cfg.rounds;
      fetch(url, { headers: { 'Accept': 'application/json' } })
        .then(function (res) {
          return res.json().catch(function () { return null; }).then(function (data) { return { res: res, data: data }; });
        })
        .then(function (r) {
          var data = r.data;
          if (!r.res.ok || !data || !data.ok) {
            throw new Error((data && data.error && data.error.message) || '대진표를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.');
          }
          state.bracket = data.bracket;
          state.round = 0;
          state.picks = [];
          state.champion = null;
          state.finished = false;
          state.busy = false;
          renderRound();
        })
        .catch(function (err) {
          state.busy = false;
          showError((err && err.message) || '대진표를 불러오지 못했습니다.', '다시 시도', loadBracket);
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
      body.innerHTML =
        '<div class="stage" data-stage>' +
          '<div class="stage-top">' +
            '<span class="round-label mono">제 ' + (state.round + 1) + ' / ' + rounds + ' 회</span>' +
            '<span class="blind-tag">순위 비공개</span>' +
          '</div>' +
          '<div class="duel">' +
            '<button type="button" class="option" data-side="a"><span class="option-key" aria-hidden="true">가</span><span class="option-name"></span></button>' +
            '<span class="duel-vs" aria-hidden="true">대</span>' +
            '<button type="button" class="option" data-side="b"><span class="option-key" aria-hidden="true">나</span><span class="option-name"></span></button>' +
          '</div>' +
          '<ol class="pips" data-pips aria-hidden="true">' + pips + '</ol>' +
        '</div>';
      var btnA = $('.option[data-side="a"]', body);
      var btnB = $('.option[data-side="b"]', body);
      $('.option-name', btnA).textContent = a.name;
      $('.option-name', btnB).textContent = bb.name;
      btnA.setAttribute('aria-label', '가: ' + a.name + ' 선택');
      btnB.setAttribute('aria-label', '나: ' + bb.name + ' 선택');
      btnA.addEventListener('click', function () { choose('a'); });
      btnB.addEventListener('click', function () { choose('b'); });
      announce('제 ' + (state.round + 1) + ' 회. ' + a.name + ', ' + bb.name + '. 끌리는 쪽을 고르세요.');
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
      state.champion = picked;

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
      stamp.textContent = '기록';
      stamp.setAttribute('aria-hidden', 'true');
      stage.appendChild(stamp);
      announce(picked.name + ' 선택. 기록했습니다.');

      var delay = reduceMotion() ? 50 : 330;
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
      showLoading('판결문을 쓰는 중', 'GenRank.com 실제 순위와 맞춰 보는 중');
      var payload = {
        category: cfg.category,
        seed: cfg.seed,
        rounds: state.bracket.rounds,
        picks: state.picks.join('')
      };
      if (cfg.rival && cfg.rival.pick) {
        payload.rival = { pick: cfg.rival.pick, by: cfg.rival.by || '' };
      }
      fetch('/api/verdict', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(payload)
      })
        .then(function (res) {
          return res.json().catch(function () { return null; }).then(function (data) { return { res: res, data: data }; });
        })
        .then(function (r) {
          var data = r.data;
          if (!r.res.ok || !data || !data.ok) {
            throw new Error((data && data.error && data.error.message) || '판정을 계산하지 못했습니다. 잠시 뒤 다시 시도해 주세요.');
          }
          showReceipt(data);
        })
        .catch(function (err) {
          showError((err && err.message) || '판정을 계산하지 못했습니다.', '다시 판정', function () {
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
      if (hint) hint.textContent = '재판이 끝났습니다. 영수증 주소에는 선택이 그대로 담겨 있어 친구에게 보내면 같은 결과가 재현됩니다.';
      body.innerHTML = '<div class="receipt-slot" data-verdict-slot></div><div data-actions-slot></div>';
      var slot = $('[data-verdict-slot]', body);
      slot.dataset.verdict = JSON.stringify(v);
      slot.innerHTML = data.receipt_html;
      var actSlot = $('[data-actions-slot]', body);
      actSlot.innerHTML = data.actions_html || '';
      initReceiptActions(actSlot, v);

      addLog({
        ts: Date.now(),
        category: v.category.key,
        categoryName: v.category.name_ko,
        seed: v.seed,
        rounds: v.rounds,
        picks: v.picks,
        champion: v.champion.name,
        rank: v.champion.rank,
        pct: v.ai_compliance_pct,
        title: v.verdict.title,
        path: v.share.receipt_path
      });

      try {
        window.history.replaceState(null, '', v.share.receipt_path);
      } catch (e) { /* file:// or sandboxed */ }
      try {
        document.title = v.category.name_ko + ' 재판 결과: 내 1위 ' + v.champion.name + ' (GenRank ' + v.champion.rank + '위) · ' + v.verdict.title;
      } catch (e) { /* ignore */ }

      announce('판결이 끝났습니다. 당신의 1위는 ' + v.champion.name + ', GenRank ' + v.champion.rank + '위. AI 순응도 ' + v.ai_compliance_pct + '퍼센트.');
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
    if (hint) hint.textContent = origHint;
    loadBracket();
  }

  // ----------------------------------------------------------------------- //
  // thermal receipt -> PNG (canvas, no libraries)
  // ----------------------------------------------------------------------- //
  function saveReceiptPng(v) {
    var S = 2;
    var W = 760;
    var stripX = 56;
    var stripW = W - stripX * 2;
    var padX = 40;
    var x0 = stripX + padX;
    var x1 = stripX + stripW - padX;
    var cw = x1 - x0;
    var cx = W / 2;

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
      function box(x, y, w, h, fill, stroke, lw) {
        if (!ctx) return;
        if (fill) { ctx.fillStyle = fill; ctx.fillRect(x, y, w, h); }
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1; ctx.strokeRect(x, y, w, h); }
      }

      // ---- header
      T('블라인드 결정장애 재판소', cx, st.y, serif(27, 800), C.ink, 'center'); st.y += 32;
      T('판결 영수증 · BLIND VERDICT RECEIPT', cx, st.y, mono(11.5, 600), C.muted, 'center'); st.y += 22;
      T('NO. ' + v.receipt_no, cx, st.y, mono(13.5, 700), C.ink, 'center'); st.y += 26;
      dash();

      // ---- meta
      var meta = [
        ['카테고리', v.category.name_ko],
        ['측정 주', (v.category.week_start || '확인 중') + ' 주'],
        ['방법론', v.category.methodology_version ? 'v' + v.category.methodology_version : '확인 중'],
        ['대진표', '#' + v.seed + ' · ' + v.rounds + '전 ' + v.rounds + '선'],
        ['판결 시각', v.issued_at]
      ];
      if (v.by) meta.push(['도전자', v.by]);
      meta.forEach(function (row) {
        T(row[0], x0, st.y, sans(14, 500), C.muted, 'left');
        T(String(row[1]), x1, st.y, mono(13.5, 600), C.ink, 'right');
        st.y += 23;
      });
      st.y += 2;
      dash();

      // ---- hero
      T('당신의 블라인드 1위', cx, st.y, mono(12, 600), C.muted, 'center'); st.y += 14;
      var cpx = fitFont(v.champion.name, serif, 42, 24, cw, 900);
      T(v.champion.name, cx, st.y + cpx, serif(cpx, 900), C.ink, 'center');
      st.y += cpx + 14;
      var rankLine = v.champion.rank + '위' + (v.category.total ? '  /  전체 ' + v.category.total + '개' : '') + '  ·  점수 ' + v.champion.score;
      T(rankLine, cx, st.y + 20, mono(17, 700), C.ink, 'center'); st.y += 34;
      var mov = v.champion.movement || {};
      var movColor = mov.direction === 'up' ? C.forest : (mov.direction === 'down' ? C.stamp : C.muted);
      var movTxt = (mov.arrow || '—') + ' ' + (mov.label || '') + (v.champion.previous_rank ? ' (전주 ' + v.champion.previous_rank + '위)' : '');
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
        var titleFont = serif(33, 900);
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
        ctx.fillText('재 판 완 료', 0, -bh / 2 + 24);
        ctx.font = titleFont;
        ctx.fillText(v.verdict.title, 0, 8);
        ctx.font = mono(12.5, 700);
        ctx.fillText(v.verdict.stamp + ' · AI 순응도 ' + v.ai_compliance_pct + '%', 0, bh / 2 - 13);
        ctx.restore();
      }
      st.y += stampH + 8;

      // ---- comment
      var cfont = serif(16.5, 600);
      var clines = wrapText(v.verdict.comment, cfont, cw);
      clines.forEach(function (ln) { T(ln, x0, st.y + 16, cfont, C.ink, 'left'); st.y += 27; });
      st.y += 10;

      // ---- meter
      var meterLbl = 'AI 순응도 ' + v.ai_compliance_pct + '%  (' + v.concordant + ' / ' + v.rounds + '회 순응)';
      T(meterLbl, cx, st.y + 12, sans(14.5, 800), C.ink, 'center'); st.y += 22;
      var pipW = 34, pipH = 10, gap = 5;
      var totalW = v.rounds * pipW + (v.rounds - 1) * gap;
      var px0 = cx - totalW / 2;
      v.rounds_detail.forEach(function (r, i) {
        var col = r.upset ? C.stamp : C.forest;
        box(px0 + i * (pipW + gap), st.y, pipW, pipH, col, col, 1);
      });
      st.y += pipH + 10;
      T('순응 = GenRank 순위가 더 높은 쪽을 고름 · 반란 = 더 낮은 쪽을 고름', cx, st.y + 10, sans(11.5, 500), C.muted, 'center'); st.y += 22;
      T(v.verdict.footnote, cx, st.y + 10, sans(12.5, 600), C.soft, 'center'); st.y += 20;
      dash();

      // ---- rounds
      T('라운드별 판정', x0, st.y + 10, mono(12, 600), C.muted, 'left'); st.y += 18;
      v.rounds_detail.forEach(function (r) {
        var p = r.picked, o = r.other;
        var baseY = st.y + 17;
        T((r.round < 10 ? '0' : '') + r.round, x0, baseY, mono(12, 500), C.muted, 'left');
        // picked mark
        box(x0 + 24, baseY - 14, 17, 17, C.ink, null);
        T('택', x0 + 32.5, baseY - 1.5, mono(10, 700), C.receipt, 'center');
        var pfont = sans(14.5, 800);
        T(p.name, x0 + 47, baseY, pfont, C.ink, 'left');
        mctx.font = pfont;
        var pw = Math.min(cw - 47, mctx.measureText(p.name).width);
        T(p.rank + '위', x0 + 54 + pw, baseY, mono(12, 600), C.muted, 'left');
        // tag right aligned
        var tag = r.upset ? ('반란 +' + r.gap) : '순응';
        var tcol = r.upset ? C.stamp : C.forest;
        mctx.font = mono(11.5, 700);
        var tw = mctx.measureText(tag).width + 12;
        box(x1 - tw, baseY - 14, tw, 19, null, tcol, 1.2);
        T(tag, x1 - tw / 2, baseY, mono(11.5, 700), tcol, 'center');
        st.y += 24;
        // other line
        var baseY2 = st.y + 15;
        box(x0 + 24, baseY2 - 13, 17, 17, null, C.muted, 1);
        T('대', x0 + 32.5, baseY2 - 1, mono(10, 600), C.muted, 'center');
        var ofont = sans(13.5, 500);
        T(o.name, x0 + 47, baseY2, ofont, C.soft, 'left');
        mctx.font = ofont;
        var ow = Math.min(cw - 47, mctx.measureText(o.name).width);
        T(o.rank + '위', x0 + 54 + ow, baseY2, mono(11.5, 500), C.muted, 'left');
        st.y += 26;
      });

      // ---- duel (challenge)
      if (v.duel && v.duel.ok) {
        dash();
        T('같은 대진표 도전자 대결', x0, st.y + 10, mono(12, 600), C.muted, 'left'); st.y += 20;
        var d = v.duel;
        T('나: ' + d.me.champion.name + ' (' + d.me.champion.rank + '위 · 순응도 ' + d.me.ai_compliance_pct + '%)', x0, st.y + 12, sans(13.5, 700), C.ink, 'left'); st.y += 22;
        T('도전자 ' + d.by + ': ' + d.rival.champion.name + ' (' + d.rival.champion.rank + '위 · 순응도 ' + d.rival.ai_compliance_pct + '%)', x0, st.y + 12, sans(13.5, 700), C.ink, 'left'); st.y += 24;
        var dlines = wrapText(d.headline + ' — ' + d.detail, sans(12.5, 600), cw);
        dlines.forEach(function (ln) { T(ln, x0, st.y + 11, sans(12.5, 600), d.winner === 'rival' ? C.stamp : C.forest, 'left'); st.y += 20; });
      }
      dash();

      // ---- footer
      T('출처: GenRank.com', cx, st.y + 18, serif(18, 800), C.ink, 'center'); st.y += 26;
      T('측정 주: ' + (v.category.week_start || '확인 중') + ' 주 · 방법론 v' + (v.category.methodology_version || '—'), cx, st.y + 11, mono(11.5, 500), C.muted, 'center'); st.y += 18;
      T('www.genrank.com/ko-kr/c/' + v.category.key, cx, st.y + 11, mono(11.5, 500), C.muted, 'center'); st.y += 20;
      var disc = wrapText('GenRank.com 순위는 AI 서비스 6곳의 답변에서 브랜드 언급을 집계한 결과이며, 이 재판소는 GenRank.com과 별개입니다.', sans(11, 500), cw);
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
  function boot() {
    $$('[data-court]').forEach(initCourt);
    initStaticReceipt();
    initSearch();
    initLog();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
