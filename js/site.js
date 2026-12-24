// 과외나루 — 페이지 스크립트. 스크립트가 없어도 내용은 모두 보이고 링크·전화·문자는 동작합니다.
// 여기서 하는 일: 모바일 메뉴, 상담 신청서 전송(AJAX), 하단 고정 버튼이 입력창을 가리지 않게 숨기기, 클릭 측정(GA4가 설정된 경우에만).

// 측정: 연락처·상담 내용 같은 개인정보는 보내지 않습니다. 이벤트 이름만 보냅니다.
// 방문 보고(텔레그램): 페이지 주소, 유입 경로, 무작위 방문자 번호만 보냅니다. 주소가 비어 있으면 아무것도 보내지 않습니다.
const VISIT_REPORT = 'https://visit-report.ookkoo12.workers.dev/e';
function visitReport(name) {
  if (!VISIT_REPORT || navigator.webdriver || !/(^|\.)edumegong\.co\.kr$/.test(location.hostname)) return;
  try {
    let v = localStorage.getItem('vr_id');
    if (!v) { v = Math.random().toString(36).slice(2, 12) + Date.now().toString(36); localStorage.setItem('vr_id', v); }
    const body = JSON.stringify({ t: name, p: location.pathname, l: sessionStorage.getItem('landing') || location.href, r: sessionStorage.getItem('referrer') || document.referrer, v });
    if (!(navigator.sendBeacon && navigator.sendBeacon(VISIT_REPORT, body))) fetch(VISIT_REPORT, { method: 'POST', body, keepalive: true, mode: 'no-cors' }).catch(() => {});
  } catch (_) {}
}
function track(name, params) {
  if (typeof window.gtag === 'function') window.gtag('event', name, Object.assign({ transport_type: 'beacon' }, params || {}));
  visitReport(name);
}
// 상담 신청 전송: 1순위 구글 웹 앱(시트 기록 + Gmail로 바로 메일), 실패하거나 12초 안에 답이 없으면 FormSubmit으로 다시 보냄.
// 화면은 서버를 기다리지 않고 바로 '접수 완료'로 넘어가고, 전송은 뒤에서 끝까지 진행(keepalive: 창을 닫아도 계속).
// 두 곳 모두 실패한 것이 확인될 때만 신청서를 다시 보여 주고 전화 안내.
const LEAD_URL = 'https://script.google.com/macros/s/AKfycbxHS7EFXZ78KR0ELkyaZBQ5JhEK8n0QpnNkr7JI0jArQwIes0A8JrZwj60AkCJWAcRUag/exec';
async function postLead(url, body, headers, ms) {
  const ac = typeof AbortController === 'function' ? new AbortController() : null;
  const timer = ac ? setTimeout(() => ac.abort(), ms) : 0;
  try {
    const res = await fetch(url, { method: 'POST', headers, body, keepalive: true, signal: ac ? ac.signal : undefined });
    let json = null; try { json = await res.json(); } catch (_) {}
    return !!(res.ok && json && String(json.success) === 'true');
  } catch (_) { return false; } finally { if (timer) clearTimeout(timer); }
}
async function deliverLead(data, backupUrl) {
  const body = JSON.stringify(data);
  if (LEAD_URL && await postLead(LEAD_URL, body, { 'Content-Type': 'text/plain;charset=utf-8' }, 12000)) return 'sheet';
  if (backupUrl && await postLead(backupUrl, body, { 'Content-Type': 'application/json', 'Accept': 'application/json' }, 20000)) return 'formsubmit';
  return '';
}
function leadId() { return 'GN-' + Date.now().toString(36).toUpperCase() + '-' + Math.random().toString(36).slice(2, 5).toUpperCase(); }
const offline = () => ('onLine' in navigator) && navigator.onLine === false;

document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-track]');
  if (a) track(a.dataset.track, { page_path: location.pathname });
});

// 0. 처음 들어온 페이지와 유입 경로를 이 브라우저 탭 동안만 기억(상담 신청서에 함께 보냄. 개인정보 아님)
(() => {
  try {
    if (!sessionStorage.getItem('landing')) {
      sessionStorage.setItem('landing', location.href);
      sessionStorage.setItem('referrer', document.referrer || '(직접 접속)');
    }
  } catch (_) {}
  visitReport('pageview');
})();

// 1. 모바일 메뉴
(() => {
  const btn = document.querySelector('.menu-btn');
  if (!btn) return;
  const head = document.querySelector('.site-head');
  btn.addEventListener('click', () => {
    const open = head.classList.toggle('menu-open');
    btn.setAttribute('aria-expanded', String(open));
    btn.setAttribute('aria-label', open ? '메뉴 닫기' : '메뉴 열기');
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && head.classList.contains('menu-open')) btn.click(); });
})();

// 2. 상담 신청서: 검증 → 바로 완료 화면 → 뒤에서 구글 웹 앱(시트+메일) 전송, 실패 시 FormSubmit. 둘 다 실패해야 신청서로 돌아감. 중복 전송 방지, 허니팟.
(() => {
  const form = document.getElementById('apply-form');
  if (!form) return;
  const err = document.getElementById('apply-error');
  const done = document.getElementById('apply-done');
  const submit = document.getElementById('apply-submit');
  const name = document.getElementById('f-name');
  const phone = document.getElementById('f-phone');
  const address = document.getElementById('f-address');
  const address2 = document.getElementById('f-address2');
  let sending = false;

  const showError = (msg, el) => {
    err.textContent = msg; err.hidden = false;
    if (el) { el.setAttribute('aria-invalid', 'true'); el.focus(); }
    err.scrollIntoView({ block: 'nearest' });
  };
  form.querySelectorAll('.field').forEach((el) => el.addEventListener('input', () => el.removeAttribute('aria-invalid')));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (sending) return;
    err.hidden = true;
    if (form.querySelector('input[name="_honey"]').value) return; // 봇
    if (name.value.trim().length < 2) return showError('아이 이름을 입력해 주세요.', name);
    const digits = phone.value.replace(/\D/g, '');
    if (digits.length < 9 || digits.length > 11) return showError('부모님 연락처를 숫자 9~11자리로 입력해 주세요.', phone);
    const grade = document.getElementById('f-grade');
    if (!grade.value) return showError('학년을 선택해 주세요.', grade);
    if (!form.querySelector('input[name="과목"]:checked')) return showError('희망 과목을 하나 이상 선택해 주세요.', form.querySelector('input[name="과목"]'));
    const mode = form.querySelector('input[name="방식"]:checked');
    if (!mode) return showError('수업 방식을 선택해 주세요.', form.querySelector('input[name="방식"]'));
    if (address.value.trim().length < 5) return showError('자택 주소를 시·구·동과 도로명 또는 아파트·건물명까지 입력해 주세요.', address);
    if (!address2.value.trim()) return showError('상세 주소(동·호수, 층 등)를 입력해 주세요.', address2);
    const agree = form.querySelector('input[name="개인정보동의"]');
    if (!agree.checked) return showError('개인정보 수집·이용에 동의해 주세요.', agree);

    // 신청 페이지 = 실제 현재 주소, 처음 들어온 페이지·유입 경로는 별도 항목
    form.querySelector('input[name="신청 페이지"]').value = location.href;
    try {
      form.querySelector('input[name="처음 들어온 페이지"]').value = sessionStorage.getItem('landing') || location.href;
      form.querySelector('input[name="유입 경로"]').value = sessionStorage.getItem('referrer') || '(확인 안 됨)';
    } catch (_) {}
    const fd = new FormData(form);
    const data = {};
    for (const [k, v] of fd.entries()) {
      if (k === '_honey') continue;
      data[k] = data[k] ? data[k] + ', ' + v : v;
    }
    data['부모님 연락처'] = digits.replace(/(\d{3})(\d{3,4})(\d{4})/, '$1-$2-$3');
    data['접수시각'] = new Date().toLocaleString('ko-KR');

    if (!data['신청경로']) data['신청경로'] = '신청서';
    data['접수번호'] = leadId();
    if (offline()) return showError('인터넷 연결이 끊겨 있습니다. 연결을 확인하시거나 전화 010-2068-5776로 연락 주세요.');

    // 서버를 기다리지 않고 바로 완료 화면. 전송은 뒤에서 진행.
    sending = true; submit.disabled = true;
    form.hidden = true; done.hidden = false; done.focus();
    const via = await deliverLead(data, form.action);
    if (via) {
      track('form_submit_success', { page_path: location.pathname, via });
    } else {
      track('form_submit_error', { page_path: location.pathname });
      done.hidden = true; form.hidden = false;
      showError('전송이 확인되지 않았습니다. 입력하신 내용은 그대로 있으니 한 번 더 눌러 주시거나, 전화 010-2068-5776 또는 문자로 남겨 주세요.');
    }
    submit.disabled = false; sending = false;
  });
})();

// 4. 빠른 상담 신청 팝업: 절반 스크롤 또는 40초 뒤 세션당 1회 자동으로 열림(신청서 페이지 제외), 왼쪽 아래 버튼으로 다시 열기.
//    과목 → 학년·방식·아이 이름·부모님 연락처·자택 주소·상세 주소 → 전송(메인 신청서와 같은 FormSubmit AJAX, 성공 응답일 때만 완료 화면).
(() => {
  const modal = document.getElementById('qModal');
  if (!modal) return;
  const box = modal.querySelector('.quick');
  const steps = { s1: box.querySelector('.q-s1'), s2: box.querySelector('.q-s2'), s3: box.querySelector('.q-s3') };
  const err = box.querySelector('.q-error');
  const name = box.querySelector('#q-name');
  const phone = box.querySelector('#q-phone');
  const address = box.querySelector('#q-address');
  const address2 = box.querySelector('#q-address2');
  let lastFocus = null, sending = false;
  const show = (k) => { Object.values(steps).forEach((s) => s.classList.remove('on')); steps[k].classList.add('on'); };
  const open = () => {
    lastFocus = document.activeElement;
    modal.classList.add('open'); modal.setAttribute('aria-hidden', 'false'); document.body.classList.add('q-open');
    box.querySelector('.q-close').focus();
    track('quick_open', { page_path: location.pathname });
  };
  const close = () => {
    modal.classList.remove('open'); modal.setAttribute('aria-hidden', 'true'); document.body.classList.remove('q-open');
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  };
  const fab = document.getElementById('qFab');
  if (fab) fab.addEventListener('click', open);
  box.querySelector('.q-close').addEventListener('click', close);
  box.querySelector('.q-done-close').addEventListener('click', close);
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && modal.classList.contains('open')) close(); });
  modal.addEventListener('click', (e) => { if (e.target.closest('[data-chat]')) close(); });   // 실시간 상담으로 넘어가면 팝업은 닫기
  try {
    // 들어오자마자 화면을 가리지 않도록, 페이지를 절반쯤 읽었거나 40초가 지났을 때 세션당 한 번만 연다.
    // 전화·상담 신청·실시간 상담 버튼을 이미 누른 방문자에게는 띄우지 않는다.
    if (modal.dataset.auto === '1' && !sessionStorage.getItem('gn_quick')) {
      let done = false, timer = 0;
      const stop = () => { done = true; clearTimeout(timer); window.removeEventListener('scroll', onScroll); };
      const fire = () => {
        if (done) return; stop();
        if (sessionStorage.getItem('gn_quick') || modal.classList.contains('open')) return;
        sessionStorage.setItem('gn_quick', '1'); open();
      };
      const onScroll = () => { const h = document.documentElement.scrollHeight - window.innerHeight; if (h > 0 && window.scrollY / h >= 0.5) fire(); };
      timer = setTimeout(fire, 40000);
      window.addEventListener('scroll', onScroll, { passive: true });
      document.addEventListener('click', (e) => {
        if (!done && e.target.closest('a[href^="tel:"], a[href*="contact/"], [data-chat], #qFab')) { stop(); try { sessionStorage.setItem('gn_quick', '1'); } catch (_) {} }
      }, true);
    }
  } catch (_) {}

  box.querySelectorAll('.q-tiles button').forEach((b) => b.addEventListener('click', () => {
    box.querySelector('.q-in-sub').value = b.dataset.s;
    box.querySelector('.q-chosen').textContent = b.dataset.s;
    box.querySelector('.q-hint').textContent = b.dataset.h;
    show('s2');
    box.querySelector('.q-back').focus();
  }));
  box.querySelector('.q-back').addEventListener('click', () => show('s1'));
  const chips = (sel, input) => {
    const all = box.querySelectorAll(sel + ' button');
    all.forEach((b) => b.addEventListener('click', () => {
      all.forEach((x) => x.classList.remove('sel')); b.classList.add('sel');
      box.querySelector(input).value = b.textContent;
    }));
  };
  chips('.q-grades', '.q-in-grade'); chips('.q-modes', '.q-in-mode');

  const showError = (msg, el) => { err.textContent = msg; err.hidden = false; if (el) { el.setAttribute && el.setAttribute('aria-invalid', 'true'); el.focus(); } };
  [name, phone, address, address2].forEach((el) => el.addEventListener('input', () => el.removeAttribute('aria-invalid')));
  box.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (sending) return;
    err.hidden = true;
    if (box.querySelector('input[name="_honey"]').value) return;
    if (!box.querySelector('.q-in-grade').value) return showError('학년을 선택해 주세요.', box.querySelector('.q-grades button'));
    if (name.value.trim().length < 2) return showError('아이 이름을 입력해 주세요.', name);
    const digits = phone.value.replace(/\D/g, '');
    if (digits.length < 9 || digits.length > 11) return showError('부모님 연락처를 숫자 9~11자리로 입력해 주세요.', phone);
    if (address.value.trim().length < 5) return showError('자택 주소를 시·구·동과 도로명 또는 아파트·건물명까지 입력해 주세요.', address);
    if (!address2.value.trim()) return showError('상세 주소(동·호수, 층 등)를 입력해 주세요.', address2);
    const agree = box.querySelector('input[name="개인정보동의"]');
    if (!agree.checked) return showError('개인정보 수집·이용에 동의해 주세요.', agree);
    const data = {};
    for (const [k, v] of new FormData(box).entries()) { if (k !== '_honey') data[k] = v; }
    if (!data['방식']) data['방식'] = '상담 후 결정';
    data['부모님 연락처'] = digits.replace(/(\d{3})(\d{3,4})(\d{4})/, '$1-$2-$3');
    data['신청 페이지'] = location.href;
    try { data['처음 들어온 페이지'] = sessionStorage.getItem('landing') || location.href; data['유입 경로'] = sessionStorage.getItem('referrer') || '(확인 안 됨)'; } catch (_) {}
    data['접수시각'] = new Date().toLocaleString('ko-KR');
    data['접수번호'] = leadId();
    if (offline()) return showError('인터넷 연결이 끊겨 있습니다. 연결을 확인하시거나 전화 010-2068-5776로 연락 주세요.');
    // 서버를 기다리지 않고 바로 완료 화면. 전송은 뒤에서 진행.
    sending = true;
    show('s3'); steps.s3.focus();
    const via = await deliverLead(data, box.action);
    if (via) {
      track('form_submit_success', { page_path: location.pathname, form: 'quick', via });
    } else {
      track('form_submit_error', { page_path: location.pathname, form: 'quick' });
      show('s2');
      showError('전송이 확인되지 않았습니다. 입력하신 내용은 그대로 있으니 한 번 더 눌러 주시거나, 전화 010-2068-5776로 연락 주세요.');
    }
    sending = false;
  });
})();

// 3. 하단 고정 버튼: 신청서나 푸터가 보이면 숨겨서 입력창을 가리지 않게
(() => {
  const bar = document.getElementById('quickbar');
  if (!bar || !('IntersectionObserver' in window)) return;
  const targets = [document.getElementById('apply-form'), document.querySelector('.site-foot')].filter(Boolean);
  if (!targets.length) return;
  const vis = new Map();
  const io = new IntersectionObserver((entries) => {
    entries.forEach((en) => vis.set(en.target, en.isIntersecting));
    bar.classList.toggle('is-hidden', [...vis.values()].some(Boolean));
  }, { threshold: 0.05 });
  targets.forEach((t) => io.observe(t));
})();

/* 방문 통계(site-stats): 통계 화면용 스크립트를 불러옵니다. 입력 내용·이름·연락처는 보내지 않습니다. */
(function () { try { if (window.__va) return; window.__va = 1; var s = document.createElement('script'); s.async = true;
  s.src = 'https://site-stats.ookkoo12.workers.dev/v.js';
  document.head.appendChild(s); } catch (e) {} })();
