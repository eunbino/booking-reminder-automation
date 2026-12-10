/* 예약 리마인드 콘솔 — 대시보드 로직
   Python 스케줄러가 만든 sample_plan.json만 읽어서 화면을 그립니다.
   (서버·프레임워크·차트 라이브러리 없음) */
(function () {
  'use strict';

  var STEP_MINUTES = 30;
  var MAX_TIMELINE = 40;
  var WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토'];

  var state = {
    plan: null,
    start: null,
    end: null,
    maxIndex: 0,
    index: 0,
    timer: null
  };

  var el = {
    clock: document.getElementById('clockValue'),
    slider: document.getElementById('timeSlider'),
    scaleStart: document.getElementById('scaleStart'),
    scaleEnd: document.getElementById('scaleEnd'),
    play: document.getElementById('playBtn'),
    reset: document.getElementById('resetBtn'),
    place: document.getElementById('placeName'),
    timeline: document.getElementById('timeline'),
    timelineCount: document.getElementById('timelineCount'),
    nextList: document.getElementById('nextList'),
    todayList: document.getElementById('todayList'),
    todayCount: document.getElementById('todayCount'),
    kpiBookings: document.getElementById('kpiBookings'),
    kpiSent: document.getElementById('kpiSent'),
    kpiRisk: document.getElementById('kpiRisk'),
    kpiPending: document.getElementById('kpiPending')
  };

  /* ---------- utils ---------- */
  function parseDateTime(value) {
    return new Date(String(value).replace(' ', 'T'));
  }

  function pad(n) {
    return String(n).padStart(2, '0');
  }

  function formatDateTime(date) {
    return date.getMonth() + 1 + '월 ' + date.getDate() + '일 (' + WEEKDAYS[date.getDay()] + ') ' +
      pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function formatTime(date) {
    return pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function formatDay(date) {
    return date.getMonth() + 1 + '월 ' + date.getDate() + '일 (' + WEEKDAYS[date.getDay()] + ')';
  }

  function dayKey(date) {
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate());
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function riskBand(score) {
    if (score >= 50) return { key: 'high', label: '위험 높음 ' + score };
    if (score >= 25) return { key: 'medium', label: '주의 ' + score };
    return { key: 'low', label: '낮음 ' + score };
  }

  /* ---------- data ---------- */
  function currentTime() {
    return new Date(state.start.getTime() + state.index * STEP_MINUTES * 60000);
  }

  function sentMessages(now) {
    return state.plan.messages
      .filter(function (m) { return parseDateTime(m.due_at) <= now; })
      .sort(function (a, b) { return parseDateTime(b.due_at) - parseDateTime(a.due_at); });
  }

  function upcomingMessages(now) {
    return state.plan.messages
      .filter(function (m) { return parseDateTime(m.due_at) > now; })
      .sort(function (a, b) { return parseDateTime(a.due_at) - parseDateTime(b.due_at); });
  }

  function todaysBookings(now) {
    var key = dayKey(now);
    return state.plan.bookings
      .filter(function (b) { return dayKey(parseDateTime(b.start_at)) === key; })
      .sort(function (a, b) { return parseDateTime(a.start_at) - parseDateTime(b.start_at); });
  }

  /* ---------- render ---------- */
  function render() {
    if (!state.plan) return;
    var now = currentTime();
    var sent = sentMessages(now);
    var upcoming = upcomingMessages(now);

    el.clock.textContent = formatDateTime(now);
    el.slider.value = String(state.index);
    el.slider.style.setProperty('--progress', (state.maxIndex ? (state.index / state.maxIndex) * 100 : 0) + '%');

    el.kpiSent.textContent = String(sent.length);
    renderTimeline(sent);
    renderNext(upcoming);
    renderToday(todaysBookings(now));
  }

  function renderTimeline(messages) {
    el.timelineCount.textContent = messages.length + '건 발송';
    if (!messages.length) {
      el.timeline.innerHTML = '<p class="empty">아직 발송된 메시지가 없습니다. 시간을 조금 뒤로 옮겨 보세요.</p>';
      return;
    }
    var shown = messages.slice(0, MAX_TIMELINE);
    var html = '';
    var lastDay = '';
    shown.forEach(function (message) {
      var due = parseDateTime(message.due_at);
      var key = dayKey(due);
      if (key !== lastDay) {
        html += '<div class="timeline__day">' + escapeHtml(formatDay(due)) + '</div>';
        lastDay = key;
      }
      var band = riskBand(message.risk_score);
      var riskChip = message.risk_score >= 25
        ? '<span class="risk risk--' + band.key + '">' + escapeHtml(band.label) + '</span>'
        : '';
      html +=
        '<article class="message">' +
          '<div class="message__time">' + formatTime(due) + '</div>' +
          '<div class="bubble bubble--' + escapeHtml(message.kind) + '">' +
            '<div class="bubble__meta">' +
              '<span class="kind kind--' + escapeHtml(message.kind) + '">' + escapeHtml(message.kind_label) + '</span>' +
              '<span class="bubble__name">' + escapeHtml(message.customer_name) + '</span>' +
              '<span class="bubble__service">' + escapeHtml(message.service) + ' · ' + escapeHtml(message.to) + '</span>' +
              riskChip +
            '</div>' +
            '<p class="bubble__body">' + escapeHtml(message.body) + '</p>' +
          '</div>' +
        '</article>';
    });
    if (messages.length > shown.length) {
      html += '<p class="empty">이전 ' + (messages.length - shown.length) + '건은 생략했습니다.</p>';
    }
    el.timeline.innerHTML = html;
  }

  function renderNext(messages) {
    if (!messages.length) {
      el.nextList.innerHTML = '<li class="empty">예정된 발송이 없습니다.</li>';
      return;
    }
    el.nextList.innerHTML = messages.slice(0, 4).map(function (message) {
      var due = parseDateTime(message.due_at);
      return '<li>' +
        '<span class="next__time">' + (dayKey(due) === dayKey(currentTime()) ? formatTime(due) : (due.getMonth() + 1) + '/' + due.getDate() + ' ' + formatTime(due)) + '</span>' +
        '<span class="next__body"><strong>' + escapeHtml(message.customer_name) + ' · ' + escapeHtml(message.kind_label) + '</strong>' +
        '<small>' + escapeHtml(message.service) + '</small></span>' +
      '</li>';
    }).join('');
  }

  function renderToday(bookings) {
    el.todayCount.textContent = bookings.length + '건';
    if (!bookings.length) {
      el.todayList.innerHTML = '<li class="empty">오늘 예약이 없습니다.</li>';
      return;
    }
    el.todayList.innerHTML = bookings.map(function (booking) {
      var start = parseDateTime(booking.start_at);
      var band = riskBand(booking.risk_score);
      var statusClass = 'status status--' + escapeHtml(booking.status);
      return '<li>' +
        '<span class="booking__time">' + formatTime(start) + '</span>' +
        '<span class="booking__main"><strong>' + escapeHtml(booking.customer_name) + ' · ' + escapeHtml(booking.service) + '</strong>' +
        '<small>' + escapeHtml(booking.source) + ' · 위험도 ' + band.label + '</small></span>' +
        '<span class="' + statusClass + '">' + escapeHtml(booking.status_label) + '</span>' +
      '</li>';
    }).join('');
  }

  function renderKpis() {
    var plan = state.plan;
    var weekEnd = new Date(state.start.getTime() + 7 * 86400000);
    var weekBookings = plan.bookings.filter(function (b) {
      var start = parseDateTime(b.start_at);
      return b.status !== 'cancelled' && start >= state.start && start < weekEnd;
    });
    var highRisk = plan.bookings.filter(function (b) {
      return b.status !== 'cancelled' && b.status !== 'completed' && b.risk_score >= 50;
    });
    var pending = plan.bookings.filter(function (b) { return b.status === 'pending'; });

    el.kpiBookings.textContent = String(weekBookings.length);
    el.kpiRisk.textContent = String(highRisk.length);
    el.kpiPending.textContent = String(pending.length);
  }

  /* ---------- time control ---------- */
  function setIndex(index, fromUser) {
    state.index = Math.max(0, Math.min(state.maxIndex, index));
    el.slider.value = String(state.index);
    render();
    if (!fromUser) el.slider.style.setProperty('--progress', (state.maxIndex ? (state.index / state.maxIndex) * 100 : 0) + '%');
  }

  function stopPlayback() {
    if (state.timer) {
      window.clearInterval(state.timer);
      state.timer = null;
    }
    el.play.textContent = '▶ 자동 재생';
    el.play.setAttribute('aria-pressed', 'false');
  }

  function startPlayback() {
    if (state.timer) {
      stopPlayback();
      return;
    }
    if (state.index >= state.maxIndex) setIndex(0);
    el.play.textContent = '❚❚ 일시정지';
    el.play.setAttribute('aria-pressed', 'true');
    state.timer = window.setInterval(function () {
      if (state.index >= state.maxIndex) {
        stopPlayback();
        return;
      }
      setIndex(state.index + 1);
    }, 550);
  }

  /* ---------- boot ---------- */
  function initialise(plan) {
    state.plan = plan;
    state.start = parseDateTime(plan.window.start);
    state.end = parseDateTime(plan.window.end);
    state.maxIndex = Math.round((state.end - state.start) / (STEP_MINUTES * 60000));

    var generated = parseDateTime(plan.generated_at);
    var initial = Math.round((generated - state.start) / (STEP_MINUTES * 60000));
    state.index = Math.max(0, Math.min(state.maxIndex, initial));

    el.place.textContent = plan.place_name;
    el.slider.max = String(state.maxIndex);
    el.scaleStart.textContent = formatDay(state.start);
    el.scaleEnd.textContent = formatDay(state.end);
    document.title = plan.place_name + ' · 예약 리마인드 콘솔 (데모)';

    renderKpis();
    render();

    el.slider.addEventListener('input', function () {
      stopPlayback();
      setIndex(Number(el.slider.value), true);
    });
    el.play.addEventListener('click', startPlayback);
    el.reset.addEventListener('click', function () {
      stopPlayback();
      setIndex(0);
    });
  }

  fetch('sample_plan.json', { cache: 'no-store' })
    .then(function (response) {
      if (!response.ok) throw new Error('sample_plan.json HTTP ' + response.status);
      return response.json();
    })
    .then(initialise)
    .catch(function (error) {
      el.timeline.innerHTML =
        '<p class="empty">데이터를 불러오지 못했습니다. <code>python -m booking_reminder export-dashboard</code>를 먼저 실행해 주세요.<br>' +
        escapeHtml(error.message) + '</p>';
    });
})();
