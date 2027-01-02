#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""사이트 빌드: templates/ + data/content.py + posts/*.md  →  정적 HTML, sitemap.xml, rss.xml, robots.txt, 404.html

    python build.py

- 블로그 글은 posts/ 폴더에 .md 파일을 넣기만 하면 됩니다 (형식은 posts/README.md 참고).
- sitemap의 lastmod는 .lastmod.json에 페이지 본문 해시를 저장해 두고, 본문이 실제로 바뀐 날만 갱신합니다.
"""
import html, os, re, sys, json, hashlib, datetime, pathlib, email.utils, urllib.parse
import markdown, yaml

ROOT = pathlib.Path(__file__).parent
sys.path.insert(0, str(ROOT / "data"))
import content as D  # noqa: E402

OUT = ROOT
TODAY = datetime.date.today().isoformat()
esc = html.escape
pages = []   # (path, lastmod, priority)

LASTMOD_FILE = ROOT / ".lastmod.json"
try: LASTMOD = json.loads(LASTMOD_FILE.read_text(encoding="utf-8"))
except Exception: LASTMOD = {}

def read(p): return (ROOT / p).read_text(encoding="utf-8")
_GOOGLE_NOINDEX = None

def _google_noindex(p, s):
    """data/v13/google_noindex.json 의 pages(예: "area/부산-강서구/")에 있는 페이지만 Google 검색에서 빼는 표시를 붙인다.
    robots(index) 는 그대로라 Bing·ChatGPT·방문자에게는 변화가 없다. sitemap 에는 남겨 Google 이 다시 들러 표시를 읽게 한다."""
    global _GOOGLE_NOINDEX
    if _GOOGLE_NOINDEX is None:
        try: _GOOGLE_NOINDEX = set(json.loads((ROOT / "data" / "v13" / "google_noindex.json").read_text(encoding="utf-8")).get("pages", []))
        except Exception: _GOOGLE_NOINDEX = set()
    key = str(p).replace("\\", "/")
    if not key.endswith("index.html") or key[:-len("index.html")] not in _GOOGLE_NOINDEX: return s
    tag = '<meta name="robots" content="index, follow">'
    if tag in s and 'name="googlebot"' not in s:
        s = s.replace(tag, tag + '\n<meta name="googlebot" content="noindex, follow">', 1)
    return s

_SCHOOL_SUBJECT_WORDS = (("math", "수학"), ("english", "영어"), ("korean", "국어"), ("science", "과학"), ("social", "사회"))   # v13.config.SCHOOL_SUBJECTS 순서

def school_page_links(s):
    """학교 목록 한 줄용: V13 학교 대표 페이지가 운영 배포 대상이면 (학교명 링크, 과목 페이지 링크) 를 돌려준다.
    학교 페이지가 없는 학교는 (이름만, "") 이라 기존 출력이 그대로다. 링크 대상은 v13.release.live_id_set()."""
    try:
        from v13 import release as _RL, registry as _R
        code = (s.get("code") or "").strip()
        if not _R.CODE_RE.match(code):
            return esc(s["name"]), ""
        live = _RL.live_id_set()
        pid = _R.school_path(code)
        if pid not in live:
            return esc(s["name"]), ""
        links = [f'<a href="/{urllib.parse.quote(pid + sub + "/")}">{word}과외</a>'
                 for sub, word in _SCHOOL_SUBJECT_WORDS if pid + sub + "/" in live]
        # <small> 이 블록 요소라 과목 링크는 새 줄에서 시작한다. 줄 앞에 '·' 가 오지 않게 링크 사이에만 둔다.
        subs = (' <span class="school-subs">' + " · ".join(links) + "</span>") if links else ""
        return f'<a href="/{urllib.parse.quote(pid)}">{esc(s["name"])}</a>', subs
    except Exception:
        return esc(s["name"]), ""

def school_li(s):
    """동 페이지 학교 목록 <li>. 학교 페이지가 있으면 학교명과 과목 페이지에 링크."""
    name, subs = school_page_links(s)
    return f'<li>{name} <small>{esc(s["level"])} · {esc(s["type"])}</small>{subs}</li>'

def write(p, s):
    s = _with_dong_schedule(str(p), s)
    s = _google_noindex(p, s)
    p = OUT / p; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(s, encoding="utf-8")

# ---------------------------------------------------------------- 동 안내 페이지: 학교별 겨울방학·2학기 시험 일정
# data/v13/schedule_rollout.json 의 "dongs" {"서울-강남구/대치동": "YYYY-MM-DD"} 에 있는 동만, 그 날짜(한국 시간) 이후 빌드부터.
# 동 페이지는 구마다 만드는 함수가 달라서, 쓰기 단계에서 '자주 묻는 질문' 제목 앞에 끼워 넣는다. lastmod 해시에도 반영한다.
_DONG_SCHED = {}

def _korea_today():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).date().isoformat()

def _dong_schedule_cfg():
    if "cfg" not in _DONG_SCHED:
        try: cfg = json.loads((ROOT / "data" / "v13" / "schedule_rollout.json").read_text(encoding="utf-8")).get("dongs", {})
        except Exception: cfg = {}
        today = _korea_today()
        _DONG_SCHED["cfg"] = {k: v for k, v in cfg.items() if v <= today}
    return _DONG_SCHED["cfg"]

def _dong_key(path):
    m = re.match(r"^area/(서울-[^/]+)/([^/]+)/(index\.html)?$", path.replace("\\", "/"))
    if not m: return None
    key = m.group(1) + "/" + m.group(2)
    return key if key in _dong_schedule_cfg() else None

def _sched_json(name):
    if name not in _DONG_SCHED:
        try: _DONG_SCHED[name] = json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8"))
        except Exception: _DONG_SCHED[name] = {"regions": {}, "fetched": {}}
    return _DONG_SCHED[name]

def _md_ko(iso): return f"{int(iso[5:7])}월 {int(iso[8:10])}일"

def dong_schedule_section(key):
    if key in _DONG_SCHED: return _DONG_SCHED[key]
    slug, dong = key.split("/")
    V, X = _sched_json("vacation_schedule"), _sched_json("exam_schedule")
    vr, xr = V["regions"].get(slug), X["regions"].get(slug)
    out = ""
    if vr:
        vs = [s for s in vr["schools"] if s.get("dong") == dong]
        xs = {s["name"]: s for s in (xr["schools"] if xr else []) if s.get("dong") == dong}
        if vs:
            gu = vr["sgg"]
            def fmt(ev):
                return "<br>".join(f'{esc(e["name"])} <span class="muted">{_md_ko(e["start"])}{(" ~ " + _md_ko(e["end"])) if e["end"] != e["start"] else ""}</span>' for e in ev)
            NA = '<span class="muted">나이스 학사일정 미등록</span>'
            starts, rows, x_last = [], [], []
            for s in vs:
                ev = s["events"] or []
                vac = [e for e in ev if "겨울방학" in e["name"] and "식" not in e["name"]]
                if vac: starts.append((vac[0]["start"], s["name"]))
                xev = (xs.get(s["name"]) or {}).get("events") or []
                ex = [e for e in xev if "고사" in e["name"] or "시험" in e["name"] or "평가" in e["name"]]
                if ex: x_last.append(max(e["start"] for e in ex))
                rows.append(f'<tr><th scope="row">{esc(s["name"])}<small>{esc(s["type"])}</small></th>'
                            f'<td>{fmt(ev) or NA}</td>'
                            f'<td>{fmt(xev) or NA}</td></tr>')
            names = "·".join(re.sub(r"(여자)?중학교$", lambda m: "여중" if m.group(1) else "중", s["name"]) for s in vs)
            lead = [f"나이스 학교 자료에 {esc(dong)} 소재로 기록된 중학교는 {len(vs)}곳({esc(names)})입니다."]
            if starts:
                ds = sorted(d for d, _ in starts)
                if ds[0] == ds[-1]:
                    lead.append(f"겨울방학 기간을 올린 {len(ds)}곳은 모두 {_md_ko(ds[0])}부터 방학입니다.")
                else:
                    first = sorted(n for d, n in starts if d == ds[0])
                    gap = (datetime.date.fromisoformat(ds[-1]) - datetime.date.fromisoformat(ds[0])).days
                    lead.append(f"겨울방학 기간을 올린 {len(ds)}곳의 방학 시작일은 {_md_ko(ds[0])}부터 {_md_ko(ds[-1])}까지로, 같은 동 안에서도 {gap}일 차이가 납니다. 가장 먼저 방학하는 학교는 {esc('·'.join(first))}입니다.")
            if x_last:
                xl = sorted(x_last)
                lead.append(f"2학기 시험 일정은 {len(xl)}곳이 올렸고, 학교별 마지막 시험 시작일은 {_md_ko(xl[0])}" + (f"부터 {_md_ko(xl[-1])}까지입니다." if xl[0] != xl[-1] else "로 같습니다."))
            lead.append("과외 요일과 방학 중 수업량은 동 이름이 아니라 아이가 다니는 학교의 방학·개학 날짜를 기준으로 정합니다.")
            enc = lambda p: urllib.parse.quote(p, safe="/-_.")
            links = []
            for sub, word in (("middle-math", "중등 수학"), ("middle-english", "중등 영어"), ("high-math", "고등 수학"), ("high-english", "고등 영어")):
                if (ROOT / "v13_content" / slug / f"gu-{sub}.json").exists():
                    links.append(f'<a href="{enc(f"/area/{slug}/{sub}/")}">{esc(gu)} {word} 과외</a>')
            more = []
            if links:
                more.append(f'{esc(gu)} 전체 중학교의 방학·시험 일정과 과목별 수업 안내는 ' + " · ".join(links) + " 페이지에서 볼 수 있습니다.")
            try:
                from v13 import engine as _v13e
                post = _v13e.schedule_post(slug, "vacation")
            except Exception:
                post = ""
            if post:
                more.append(f'{esc(gu)} 중학교 겨울방학 공부 계획은 <a href="{enc(post)}">과외나루 블로그 글</a>에 정리했습니다.')
            vf, xf = vr["range"], (xr["range"] if xr else None)
            cap = (f'{esc(dong)} 소재 중학교 {len(vs)}곳. 나이스 교육정보 개방포털 학사일정(겨울방학 {vf[0][:4]}.{vf[0][4:6]}~{vf[1][:4]}.{vf[1][4:6]} 범위 {V["fetched"].get(slug, "")} 조회'
                   + (f', 시험 {xf[0][4:6]}~{xf[1][4:6]}월 범위 {X["fetched"].get(slug, "")} 조회' if xf else "")
                   + '). 학교가 등록한 일정명을 그대로 옮겼고 학교 사정으로 바뀔 수 있으니 학교 공지가 우선입니다. 과외나루는 학교와 관계가 없습니다.')
            out = (f'<h2 data-dong-schedule="1">{esc(dong)} 중학교 겨울방학·2학기 시험 일정</h2><p>{" ".join(lead)}</p>'
                   f'<div class="exam-wrap"><table class="exam"><caption>{cap}</caption><thead><tr><th scope="col">학교</th><th scope="col">겨울방학 관련 일정</th><th scope="col">2학기 시험 일정</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
                   + (f'<p>{" ".join(more)}</p>' if more else ""))
    _DONG_SCHED[key] = out
    return out

_FAQ_H2 = re.compile(r"<h2[^>]*>[^<]*자주 묻는 질문</h2>")

def _with_dong_schedule(path, s):
    key = _dong_key(path)
    if not key: return s
    sec = dong_schedule_section(key)
    m = _FAQ_H2.search(s)
    if not sec or not m: return s
    return s[:m.start()] + sec + s[m.start():]

def lastmod_for(path, body, fixed=None):
    """본문 해시가 바뀐 날을 lastmod로. fixed(블로그 글 날짜)가 있으면 그 날과 변경일 중 늦은 쪽."""
    _k = _dong_key(path)
    if _k: body = body + dong_schedule_section(_k)   # 동 학사일정 섹션이 붙는 날 lastmod 갱신
    h = hashlib.sha1(body.replace("\r\n", "\n").encode("utf-8")).hexdigest()   # OS별 줄바꿈 차이로 해시가 달라지지 않게
    rec = LASTMOD.get(path)
    if not rec or rec.get("hash") != h:
        rec = {"hash": h, "date": TODAY}
        LASTMOD[path] = rec
    d = rec["date"]
    if fixed and fixed > d: d = fixed
    return d

# ---------------------------------------------------------------- 공통 조각
FONTS = """<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css" rel="stylesheet">"""

FAVICON = """<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%2310243a'/%3E%3Cpath d='M7 20c3-3 6-3 9 0s6 3 9 0' stroke='%2345c2b6' stroke-width='3' fill='none' stroke-linecap='round'/%3E%3Cpath d='M7 13c3-3 6-3 9 0s6 3 9 0' stroke='%23fff' stroke-width='3' fill='none' stroke-linecap='round'/%3E%3C/svg%3E">"""

LOGO_MARK = ('<svg class="logo__mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#10243a"/>'
             '<path d="M7 20c3-3 6-3 9 0s6 3 9 0" stroke="#45c2b6" stroke-width="3" fill="none" stroke-linecap="round"/>'
             '<path d="M7 13c3-3 6-3 9 0s6 3 9 0" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round"/></svg>')

def analytics():
    if not D.GA_ID: return ""
    return f"""<script async src="https://www.googletagmanager.com/gtag/js?id={D.GA_ID}"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}gtag('js',new Date());gtag('config','{D.GA_ID}',{{anonymize_ip:true}});</script>"""

CHAT_ON = bool(getattr(D, "CHANNEL_KEY", ""))
CHAT_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.4 3.3A.75.75 0 0 1 4.4 18.7V16A2.5 2.5 0 0 1 4 13.5v-8Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>'

def chat_btn(cls="btn btn--line", label="실시간 상담하기", icon=False):
    """채널톡 메신저를 여는 버튼. 키가 없으면 빈 문자열."""
    if not CHAT_ON: return ""
    return f'<button type="button" class="{cls}" data-chat data-track="chat_click">{CHAT_ICON if icon else ""}<span>{esc(label)}</span></button>'

def chat_widget(rel=""):
    """채널톡 실시간 상담. 기본 버튼은 숨기고 사이트 디자인에 맞춘 버튼(data-chat)으로 엽니다. 키가 없으면 아무것도 넣지 않습니다.
    /chat/ 페이지(#chat-page)에서는 들어오자마자 메신저를 엽니다."""
    if not CHAT_ON: return ""
    return f"""{chat_btn("chat-fab", "실시간 상담", icon=True)}
<script>
(function(){{var w=window;if(w.ChannelIO){{return;}}var ch=function(){{ch.c(arguments);}};ch.q=[];ch.c=function(a){{ch.q.push(a);}};w.ChannelIO=ch;function l(){{if(w.ChannelIOInitialized){{return;}}w.ChannelIOInitialized=true;var s=document.createElement("script");s.type="text/javascript";s.async=true;s.src="https://cdn.channel.io/plugin/ch-plugin-web.js";var x=document.getElementsByTagName("script")[0];if(x.parentNode){{x.parentNode.insertBefore(s,x);}}}}if(document.readyState==="complete"){{l();}}else{{w.addEventListener("DOMContentLoaded",l);w.addEventListener("load",l);}}}})();
ChannelIO('boot', {{"pluginKey": "{D.CHANNEL_KEY}", "hideChannelButtonOnBoot": true}});
document.addEventListener('click', function(e){{var b=e.target.closest('[data-chat]');if(b){{e.preventDefault();ChannelIO('showMessenger');}}}});
if(document.getElementById('chat-page')){{ChannelIO('showMessenger');}}
</script>"""

def verify_tags():
    t = f'<meta name="naver-site-verification" content="{D.NAVER_VERIFY}">' if D.NAVER_VERIFY else ""
    if D.GOOGLE_VERIFY: t += f'\n<meta name="google-site-verification" content="{D.GOOGLE_VERIFY}">'
    return t

ORG_LD = {"@context": "https://schema.org", "@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/",
          "telephone": D.PHONE_INTL, "description": "초·중·고 1:1 방문·화상 과외 상담 및 선생님 연결",
          "contactPoint": [{"@type": "ContactPoint", "telephone": D.PHONE_INTL, "contactType": "customer service", "availableLanguage": "ko"}]}

def head(title, desc, path, extra="", depth=1, jsonld=None, og_type="website"):
    rel = "../" * depth
    url = f"{D.SITE_URL}/{urllib.parse.quote(path, safe='/-_.')}"   # 한글 경로는 퍼센트 인코딩
    lds = [ORG_LD] if path == "" else []
    if jsonld: lds += jsonld if isinstance(jsonld, list) else [jsonld]
    ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in lds)
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta name="robots" content="index, follow">
{verify_tags()}
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{D.SITE_NAME}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{D.SITE_URL}/img/og.png">
<meta property="og:locale" content="ko_KR">
<meta name="theme-color" content="#10243a">
{extra}
<link rel="alternate" type="application/rss+xml" title="{D.SITE_NAME} 블로그" href="{D.SITE_URL}/rss.xml">
{FAVICON}
{FONTS}
<link rel="stylesheet" href="{rel}css/site.css?v={CSS_VER}">
{ld}
{analytics()}
</head>
<body>
<a class="skip" href="#main">본문으로 바로가기</a>
{header(rel)}
<main id="main">
"""

CSS_VER = __import__("hashlib").md5((ROOT / "css" / "site.css").read_bytes()).hexdigest()[:8] if (ROOT / "css" / "site.css").exists() else "1"  # CSS 바뀌면 주소가 바뀌어 옛 캐시를 안 씀
GRADE_NAV = [("초등 과외", "elementary/"), ("중등 과외", "middle/"), ("고등 과외", "high/")]
NAV = [("화상과외", "online/"), ("방문과외", "visit/"), ("지역별", "area/"), ("수업료 안내", "cost/"), ("블로그", "blog/")] + ([("실시간 상담", "chat/")] if CHAT_ON else [])

def header(rel=""):
    home = rel or "./"
    links = "".join(f'<a href="{rel}{h}"{" class=\"gnb__chat\"" if h == "chat/" else ""}>{esc(t)}</a>' for t, h in NAV)
    grade_dd = ('<div class="gnb__dd"><button type="button" class="gnb__dd-btn" aria-haspopup="true">학년별 과외</button><div class="gnb__dd-menu">'
                + "".join(f'<a href="{rel}{h}">{esc(t)}</a>' for t, h in GRADE_NAV) + '</div></div>')
    links = grade_dd + links
    return f"""<header class="site-head">
  <div class="container site-head__in">
    <a class="logo" href="{home}">{LOGO_MARK}<span>{D.SITE_NAME}</span></a>
    <nav class="gnb" id="gnb" aria-label="주요 메뉴">{links}</nav>
    <div class="site-head__cta">
      <a class="btn btn--line btn--sm" href="tel:{D.PHONE_RAW}" data-track="tel_click">전화 {D.PHONE}</a>
      <a class="btn btn--primary btn--sm" href="{rel}contact/">상담 신청</a>
    </div>
    <button class="menu-btn" type="button" aria-controls="gnb" aria-expanded="false" aria-label="메뉴 열기"><span></span><span></span><span></span></button>
  </div>
</header>"""

QUICK_TILES = [("수학", "연산·개념·서술형"), ("영어", "단어·문법·독해"), ("국어", "문학·비문학·문법"), ("과학", "개념·실험·계산"), ("사회", "역사·지리·자료 해석"), ("여러 과목·미정", "상담하며 정하기")]
QUICK_GRADES = ["초1~3", "초4~6", "중1", "중2", "중3", "고1", "고2", "고3"]

def quick_modal(rel="", auto=True):
    """들어오자마자(세션당 1회) 전면에 뜨는 2단계 빠른 상담 신청 팝업 + 다시 여는 버튼. 전송은 메인 신청서와 같은 FormSubmit AJAX."""
    tiles = "".join(f'<button type="button" data-s="{esc(s)}" data-h="{esc(h)}"><b>{esc(s)}</b><i>{esc(h)}</i></button>' for s, h in QUICK_TILES)
    grades = "".join(f'<button type="button">{g}</button>' for g in QUICK_GRADES)
    modes = "".join(f'<button type="button">{m}</button>' for m in ["방문", "화상", "상담 후 결정"])
    chat = f'<button type="button" data-chat data-track="chat_click">실시간 상담</button>' if CHAT_ON else f'<a href="sms:{D.PHONE_RAW}?body={html.escape("과외 상담 신청합니다. 학년/과목/지역: ")}" data-track="sms_click">문자 보내기</a>'
    return f"""<div class="q-modal" id="qModal" data-auto="{'1' if auto else '0'}" aria-hidden="true">
  <form class="quick" role="dialog" aria-modal="true" aria-labelledby="q-title" action="{D.FORM_ENDPOINT}" method="post" novalidate>
    <input type="hidden" name="_subject" value="{D.FORM_SUBJECT} (빠른 신청)">
    <input type="hidden" name="_template" value="table">
    <input type="hidden" name="_captcha" value="false">
    <input type="hidden" name="신청경로" value="팝업">
    <input type="hidden" name="과목" class="q-in-sub">
    <input type="hidden" name="학년" class="q-in-grade">
    <input type="hidden" name="방식" class="q-in-mode">
    <p class="hp" aria-hidden="true"><label>이 칸은 비워 두세요<input type="text" name="_honey" tabindex="-1" autocomplete="off"></label></p>
    <button type="button" class="q-close" aria-label="닫기">✕</button>
    <div class="q-step q-s1 on">
      <span class="q-badge">{D.TRIAL} 무료</span>
      <div class="q-title" id="q-title">어떤 과목이 고민이세요?<small>과목을 고르시면 확인 후 상담 연락을 드립니다.</small></div>
      <div class="q-tiles">{tiles}</div>
      <div class="q-alt"><a href="tel:{D.PHONE_RAW}" data-track="tel_click">전화 {D.PHONE}</a>{chat}</div>
    </div>
    <div class="q-step q-s2">
      <button type="button" class="q-back">← 다시 고르기</button>
      <div class="q-chosen"></div><div class="q-hint"></div>
      <span class="q-lbl">학년 <b>*</b></span>
      <div class="q-chips q-grades">{grades}</div>
      <span class="q-lbl">수업 방식 <small>(선택)</small></span>
      <div class="q-chips q-modes">{modes}</div>
      <label class="q-lbl" for="q-name">아이 이름 <b>*</b></label>
      <input type="text" class="q-field" id="q-name" name="아이 이름" autocomplete="off" placeholder="예: 김민준" maxlength="20" required>
      <label class="q-lbl" for="q-phone">부모님 연락처 <b>*</b></label>
      <input type="tel" id="q-phone" name="부모님 연락처" inputmode="tel" autocomplete="tel" placeholder="010-0000-0000" required>
      <label class="q-lbl" for="q-address">사는 동네 <b>*</b> <small>(구·동까지만 적어도 돼요)</small></label>
      <input type="text" class="q-field" id="q-address" name="자택 주소" autocomplete="street-address" placeholder="예: 서울 양천구 목동" maxlength="120" required>
      <label class="q-lbl" for="q-address2">상세 주소 <small>(선택 · 상담 통화 때 알려 주셔도 돼요)</small></label>
      <input type="text" class="q-field" id="q-address2" name="상세 주소" autocomplete="address-line2" placeholder="예: OO아파트 101동" maxlength="60">
      <label class="q-agree"><input type="checkbox" name="개인정보동의" value="동의" required> <span>개인정보 수집·이용에 동의합니다. <b>*</b> <small>수집 항목: 아이 이름, 부모님 연락처, 사는 동네(상세 주소는 선택), 학년, 과목, 수업 방식 · 목적: 과외 상담 연락과 선생님 배정</small></span></label>
      <p class="q-error" role="alert" hidden></p>
      <button type="submit" class="q-submit">{D.TRIAL} 신청하기</button>
      <p class="q-note">상담과 체험 수업에는 비용이 없습니다. 수업료는 상담을 통해 안내해 드립니다.</p>
    </div>
    <div class="q-step q-s3" tabindex="-1">
      <div class="q-title">신청이 접수되었습니다<small>남겨 주신 연락처로 확인 후 연락드리겠습니다. 급하시면 <a href="tel:{D.PHONE_RAW}" data-track="tel_click">{D.PHONE}</a>로 전화 주세요.</small></div>
      <button type="button" class="btn btn--primary q-done-close">닫기</button>
    </div>
  </form>
</div>
<button type="button" class="q-fab" id="qFab">{D.TRIAL} 신청</button>"""

def footer(rel="", auto_quick=True):
    home = rel or "./"
    grades = "".join(f'<li><a href="{rel}{gk}/">{g["name"]} 과외</a></li>' for gk, g in D.GRADES.items())
    return f"""</main>
<footer class="site-foot">
  <div class="container site-foot__in">
    <div class="site-foot__brand">
      <a class="logo logo--light" href="{home}">{LOGO_MARK}<span>{D.SITE_NAME}</span></a>
      <p>초·중·고 1:1 방문·화상 과외 상담과 선생님 연결을 안내합니다.</p>
      <p class="site-foot__tel"><a href="tel:{D.PHONE_RAW}" data-track="tel_click">{D.PHONE}</a><br><small>전화 연결이 어려우면 화면의 실시간 상담 버튼, 문자, <a href="{rel}contact/">상담 신청서</a>를 이용해 주세요. 확인 후 연락드립니다.</small></p>
    </div>
    <div class="site-foot__cols">
      <div><h2>학년별</h2><ul>{grades}</ul></div>
      <div><h2>안내</h2><ul><li><a href="{rel}online/">화상과외</a></li><li><a href="{rel}visit/">방문과외</a></li><li><a href="{rel}area/">지역별 과외 안내</a></li><li><a href="{rel}cost/">수업료 상담 안내</a></li><li><a href="{rel}contact/">상담 신청</a></li>{'<li><a href="' + rel + 'chat/">실시간 상담</a></li>' if CHAT_ON else ''}</ul></div>
      <div><h2>읽을거리</h2><ul><li><a href="{rel}blog/">블로그</a></li><li><a href="{rel}rss.xml">RSS</a></li><li><a href="{rel}sitemap.xml">사이트맵</a></li></ul></div>
    </div>
  </div>
  <div class="container site-foot__bottom">© 2026 {D.SITE_NAME}</div>
</footer>
<div class="quickbar{' quickbar--chat' if getattr(D, 'CHANNEL_KEY', '') else ''}" id="quickbar">
  <a href="tel:{D.PHONE_RAW}" data-track="tel_click">전화 상담</a>{'<a class="quickbar__chat" href="' + rel + 'chat/" data-chat data-track="chat_click">실시간 상담</a>' if CHAT_ON else ''}
  <a class="quickbar__main" href="{rel}contact/">무료 체험 상담 신청</a>
</div>
{quick_modal(rel, auto_quick)}
{chat_widget(rel)}
<script src="{rel}js/site.js" defer></script>
</body>
</html>
"""

def foot(depth=1, auto_quick=True):
    return footer("../" * depth, auto_quick)

def faq_html(items):
    return '<div class="faq">' + "\n".join(f'<details class="qa"><summary>{esc(q)}</summary><div class="qa__a"><p>{esc(a)}</p></div></details>' for q, a in items) + "</div>"

def basic_faq(name):
    """핵심 페이지가 아닌 안내 페이지용 짧은 FAQ. 수업료는 여기 한 번만."""
    return [(f"{name}는 어떻게 시작하나요?", f"전화·문자·신청서로 학년, 과목, 지금 어려운 부분을 알려주시면 조건에 맞는 선생님을 안내하고, {D.TRIAL} 뒤에 계속할지 정하시면 됩니다."),
            (f"{name} 수업료는 얼마인가요?", D.PRICE_NOTE + " 수업료를 정하는 조건은 수업료 상담 안내 페이지에 있습니다.")]

def faq_ld(items):
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items]}

def crumbs(depth, *parts):
    rel = "../" * depth
    out = [f'<a href="{rel}">홈</a>']
    for t, h in parts:
        out.append(f'<a href="{rel}{h}">{esc(t)}</a>' if h else f"<span>{esc(t)}</span>")
    return '<nav class="crumbs" aria-label="현재 위치">' + " › ".join(out) + "</nav>"

def picture(src_base, w, h, alt, lazy=True, cls=""):
    """img/foo.jpg + img/foo.webp 가 있으면 <picture>. 첫 화면 이미지는 lazy=False."""
    lz = ' loading="lazy" decoding="async"' if lazy else ' fetchpriority="high" decoding="async"'
    c = f' class="{cls}"' if cls else ""
    webp = f'<source type="image/webp" srcset="{src_base}.webp">' if (ROOT / (src_base.split("/", 1)[-1] if src_base.startswith("../") else src_base)).with_suffix(".webp").exists() else ""
    return f'<picture{c}>{webp}<img src="{src_base}.jpg" width="{w}" height="{h}" alt="{esc(alt)}"{lz}></picture>'

def form_html(rel="", page_url=None):
    subj = "".join(f'<label class="chk"><input type="checkbox" name="과목" value="{s["name"]}"> {s["name"]}</label>' for s in D.SUBJECTS.values())
    grades = "".join(f'<option>{o}</option>' for o in ["초등 1~3학년", "초등 4~6학년", "중학교 1학년", "중학교 2학년", "중학교 3학년", "고등학교 1학년", "고등학교 2학년", "고등학교 3학년", "기타"])
    return f"""<form class="apply" id="apply-form" method="post" action="{D.FORM_ENDPOINT}" novalidate>
  <input type="hidden" name="_subject" value="{D.FORM_SUBJECT}">
  <input type="hidden" name="_template" value="table">
  <input type="hidden" name="_captcha" value="false">
  <input type="hidden" name="신청 페이지" value="{page_url or D.SITE_URL + "/"}">
  <input type="hidden" name="처음 들어온 페이지" value="">
  <input type="hidden" name="유입 경로" value="">
  <p class="hp" aria-hidden="true"><label>이 칸은 비워 두세요<input type="text" name="_honey" tabindex="-1" autocomplete="off"></label></p>
  <div class="apply__grid">
    <div class="field-wrap">
      <label for="f-name">아이 이름 <b>*</b></label>
      <input class="field" id="f-name" name="아이 이름" type="text" autocomplete="off" placeholder="예: 김민준" maxlength="20" required>
    </div>
    <div class="field-wrap">
      <label for="f-grade">학년 <b>*</b></label>
      <select class="field" id="f-grade" name="학년" required><option value="">선택</option>{grades}</select>
    </div>
    <div class="field-wrap">
      <label for="f-phone">부모님 연락처 <b>*</b></label>
      <input class="field" id="f-phone" name="부모님 연락처" type="tel" inputmode="tel" autocomplete="tel" placeholder="010-0000-0000" required>
    </div>
  </div>
  <div class="apply__grid apply__grid--addr">
    <div class="field-wrap">
      <label for="f-address">사는 동네 <b>*</b> <small>(구·동까지만 적어도 돼요)</small></label>
      <input class="field" id="f-address" name="자택 주소" type="text" autocomplete="street-address" placeholder="예: 서울 양천구 목동" maxlength="120" required>
    </div>
    <div class="field-wrap">
      <label for="f-address2">상세 주소 <small>(선택 · 상담 통화 때 알려 주셔도 돼요)</small></label>
      <input class="field" id="f-address2" name="상세 주소" type="text" autocomplete="address-line2" placeholder="예: OO아파트 101동" maxlength="60">
    </div>
  </div>
  <fieldset class="field-wrap">
    <legend>희망 과목 <b>*</b> <small>(여러 개 선택 가능)</small></legend>
    <div class="chks">{subj}</div>
  </fieldset>
  <fieldset class="field-wrap">
    <legend>수업 방식 <b>*</b></legend>
    <div class="chks">
      <label class="chk"><input type="radio" name="방식" value="방문" required> 방문</label>
      <label class="chk"><input type="radio" name="방식" value="화상"> 화상</label>
      <label class="chk"><input type="radio" name="방식" value="상담 후 결정"> 상담 후 결정</label>
    </div>
  </fieldset>
  <div class="field-wrap">
    <label for="f-note">학생의 고민 또는 연락 가능한 시간 <small>(선택)</small></label>
    <textarea class="field" id="f-note" name="내용" rows="3" placeholder="예: 중2 수학 함수 단원부터 막혀요 / 평일 저녁 7시 이후 통화 가능"></textarea>
  </div>
  <label class="chk chk--agree"><input type="checkbox" name="개인정보동의" value="동의" required> <span>개인정보 수집·이용에 동의합니다. <b>*</b></span></label>
  <p class="apply__privacy">수집 항목: 아이 이름, 부모님 연락처, 사는 동네(상세 주소는 선택), 학년, 희망 과목, 수업 방식, 남기신 내용 · 목적: 과외 상담 연락과 선생님 배정 · 상담 목적 외에는 사용하지 않으며, 삭제를 원하시면 {D.PHONE}로 알려주세요.</p>
  <p class="apply__error" id="apply-error" role="alert" hidden></p>
  <button class="btn btn--primary btn--lg apply__submit" type="submit" id="apply-submit">상담 신청 보내기</button>
  <p class="apply__alt">문자로 남기시려면 <a href="sms:{D.PHONE_RAW}?body={html.escape('과외 상담 신청합니다. 학년/과목/지역: ')}" data-track="sms_click">문자 보내기</a> (문자 앱이 열리고 직접 전송하셔야 접수됩니다) · 전화 <a href="tel:{D.PHONE_RAW}" data-track="tel_click">{D.PHONE}</a></p>
</form>
<div class="apply__done" id="apply-done" hidden tabindex="-1">
  <h3>상담 신청이 접수되었습니다</h3>
  <p>남겨 주신 연락처로 확인 후 연락드리겠습니다. 급하시면 <a href="tel:{D.PHONE_RAW}" data-track="tel_click">{D.PHONE}</a>로 전화 주세요.</p>
</div>"""

def cta_box(rel="", title="상담 신청", lead=None):
    lead = lead or "학년, 과목, 지금 어려운 부분을 알려주시면 조건에 맞는 선생님을 안내해 드립니다. 상담과 " + D.TRIAL + "은 무료입니다."
    return f"""<section class="cta-box" aria-labelledby="cta-h">
  <div>
    <h2 id="cta-h">{esc(title)}</h2>
    <p>{esc(lead)}</p>
  </div>
  <div class="cta-box__actions">
    <a class="btn btn--primary btn--lg" href="{rel}contact/">무료 체험 상담하기</a>
    {chat_btn("btn btn--chat btn--lg", "실시간 상담하기", icon=True)}
    <a class="btn btn--line btn--lg" href="tel:{D.PHONE_RAW}" data-track="tel_click">전화 상담하기</a>
  </div>
</section>"""

def aside(depth=1, links=()):
    rel = "../" * depth
    li = "".join(f'<li><a href="{rel}{h}">{esc(t)}</a></li>' for t, h in links)
    return f"""<aside class="page__aside">
  <div class="aside-card">
    <h2>무료 체험 상담</h2>
    <p>학년, 과목, 지금 어려운 부분을 알려주시면 조건에 맞는 선생님을 안내해 드립니다.</p>
    <a class="btn btn--primary" href="{rel}contact/">상담 신청하기</a>
    {chat_btn("btn btn--chat", "실시간 상담하기", icon=True)}
    <a class="btn btn--ghost" href="tel:{D.PHONE_RAW}" data-track="tel_click">전화 {D.PHONE}</a>
  </div>
  <nav class="aside-links" aria-label="함께 보기">
    <h2>함께 보기</h2>
    <ul>{li}</ul>
  </nav>
</aside>"""

def related_posts_html(posts, rel, grade=None, subject=None, slugs=None, n=3):
    if slugs:
        sel = [p for s in slugs for p in posts if p["slug"] == s]
    else:
        sel = [p for p in posts if (grade and p["grade"] == grade) or (subject and p["subject"] == subject)]
        sel = sorted(sel, key=lambda p: ((p["grade"] == grade) + (p["subject"] == subject), p["date"]), reverse=True)
    sel = sel[:n]
    if not sel: return ""
    li = "".join(f'<li><a href="{rel}blog/{p["slug"]}/">{esc(p["title"])}</a><span>{p["date"].isoformat()}</span></li>' for p in sel)
    return f'<h2>관련 글</h2><ul class="post-list">{li}</ul>'

# ---------------------------------------------------------------- 메인
def build_index(posts):
    # ② 학년×과목 찾기: 행=과목, 열=학년. 버튼 이름 = 도착 페이지 이름
    rows = []
    for sk, s in D.SUBJECTS.items():
        cells = "".join(f'<td><a href="{gk}-{sk}/">{g["name"]} {s["name"]}</a></td>' for gk, g in D.GRADES.items())
        rows.append(f'<tr><th scope="row">{esc(s["name"])}<small>{esc(s["desc"])}</small></th>{cells}</tr>')
    heads = "".join(f'<th scope="col"><a href="{gk}/">{g["name"]} 과외<small>{g["range"]}</small></a></th>' for gk, g in D.GRADES.items())
    find = f'<div class="find-wrap"><table class="find"><thead><tr><th scope="col">과목</th>{heads}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
    concerns = "".join(f'<li><h3>{esc(q)}</h3><p>{esc(a)}</p><a href="{h}">관련 수업 안내 →</a></li>' for q, a, h in D.CONCERNS)
    proc = {t: p for t, p in D.PROCESS}
    how_keys = ["상담에서 확인하는 것", "체험 수업에서 확인할 수 있는 것", "진도와 교재", "숙제와 오답", "학부모님께 전달"]
    how = "".join(f'<div class="dl__row"><dt>{esc(k)}</dt><dd>{esc(proc[k])}</dd></div>' for k in how_keys)
    teacher = "".join(f'<div class="dl__row"><dt>{esc(k)}</dt><dd>{esc(proc[k])}</dd></div>' for k in ["선생님을 연결하는 기준", "선생님과 맞지 않을 때"])
    steps = "".join(f'<li><span class="step__no">{i}</span><h3>{esc(t)}</h3><p>{esc(d)}</p></li>' for i, (t, d) in enumerate(D.STEPS, 1))
    latest = "".join(f'<li><a href="blog/{p["slug"]}/">{esc(p["title"])}</a><span>{p["date"].isoformat()}</span></li>' for p in posts[:4])
    page = read("templates/index.html")
    rep = {"{{HEADER}}": header(""), "{{FOOTER}}": footer(""), "{{SITE_URL}}": D.SITE_URL, "{{SITE_NAME}}": D.SITE_NAME,
           "{{TAGLINE}}": esc(D.TAGLINE).replace("\n", "<br>"), "{{TAGLINE_SUB}}": esc(D.TAGLINE_SUB).replace("\n", "<br> "), "{{PHONE}}": D.PHONE, "{{PHONE_RAW}}": D.PHONE_RAW,
           "{{TRIAL}}": D.TRIAL, "{{PRICE_NOTE}}": esc(D.PRICE_NOTE), "{{VERIFY}}": verify_tags(), "{{FONTS}}": FONTS, "{{FAVICON}}": FAVICON, "{{ANALYTICS}}": analytics(),
           "{{HERO_PIC}}": picture("img/hero", 1500, 1000, "책상에서 선생님과 학생이 수학 문제집을 함께 보며 풀이하는 1:1 수업 장면", lazy=False),
           "{{CHAT_BTN}}": chat_btn("btn btn--chat btn--lg", "실시간 상담하기", icon=True),
           "{{FIND}}": find, "{{CONCERNS}}": concerns, "{{HOW}}": how, "{{TEACHER}}": teacher, "{{STEPS}}": steps,
           "{{LATEST_POSTS}}": latest, "{{FAQ}}": faq_html(D.FAQ), "{{FORM}}": form_html("", D.SITE_URL + "/#apply"),
           "{{LD}}": "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in [ORG_LD, faq_ld(D.FAQ)])}
    for k, v in rep.items(): page = page.replace(k, v)
    write("index.html", page)
    body = page.split("<main", 1)[1].split("</main>", 1)[0]
    pages.append(("", lastmod_for("", body), "1.0"))

# ---------------------------------------------------------------- 학년×과목 · 학년 · 안내 페이지
def service_page(slug, title, desc, body, links, depth=1, jsonld=None, extra=""):
    full = f'<div class="page container"><div class="page__grid"><article class="page__main">{body}</article>{aside(depth, links)}</div></div>'
    write(slug + "index.html", head(title, desc, slug, extra, depth, jsonld) + full + foot(depth, auto_quick=(slug not in ("contact/", "chat/"))))   # 신청서·실시간 상담 페이지에선 자동 팝업 안 띄움
    return body

def build_keyword_pages(posts):
    for gk, g in D.GRADES.items():
        for sk, s in D.SUBJECTS.items():
            slug = f"{gk}-{sk}/"
            name = f'{g["name"]} {s["name"]} 과외'
            f = D.FOCUS[(gk, sk)]
            core = D.CORE_PAGES.get(f"{gk}-{sk}")
            title = f'{name} | 1:1 방문·화상, {D.TRIAL} | {D.SITE_NAME}'
            desc = f'{g["full"]} {s["name"]} 1:1 과외 상담. {f["p"][0][:70]}… 방문·화상 선택, 상담과 체험 수업은 무료.'
            b = [crumbs(1, (g["name"] + " 과외", gk + "/"), (name, None)),
                 f"<h1>{esc(name)}</h1>",
                 f'<p class="lead">{esc(g["full"])} {esc(s["name"])} 1:1 과외를 방문 또는 화상으로 상담하고, 조건에 맞는 선생님을 안내합니다. 상담과 {D.TRIAL}은 무료입니다.</p>',
                 f'<h2>{esc(f["h"])}</h2>' + "".join(f"<p>{esc(x)}</p>" for x in f["p"]),
                 "<h2>이런 학생에게 맞습니다</h2><ul class=\"plain\">" + "".join(f"<li>{esc(x)}</li>" for x in g["fit"]) + "</ul>",
                 "<h2>상담과 체험 수업에서 확인하는 것</h2><p>상담에서는 아래를 여쭤보고, 체험 수업에서는 선생님이 직접 점검합니다.</p><ul class=\"plain\">" + "".join(f"<li>{esc(x)}</li>" for x in f["check"]) + "</ul>",
                 f'<h2>{esc(s["name"])} 수업은 이렇게 진행합니다</h2><p>{esc(s["intro"])}</p><ul class="plain">' + "".join(f"<li>{esc(x)}</li>" for x in s["points"]) + "</ul>"]
            if core:
                b += [f'<h2>{esc(core["example"]["h"])}</h2><p class="example">{esc(core["example"]["p"])}</p>',
                      f'<h2>학습 계획과 교재, 숙제 관리</h2><p>{esc(core["plan"])}</p>',
                      f'<h2>방문과 화상, 어느 쪽이 맞을까</h2><p>{esc(core["mode"])}</p>',
                      f'<h2>{esc(name)} 자주 묻는 질문</h2>' + faq_html(core["faq"]),
                      related_posts_html(posts, "../", slugs=core["related"])]
            else:
                b += [f'<h2>진행 순서</h2><p>상담 → 선생님 안내 → {D.TRIAL} → 수업 결정 순서로 진행됩니다. 자세한 과정은 <a href="../#steps">진행 순서 안내</a>에 있습니다.</p>',
                      f'<h2>{esc(name)} 자주 묻는 질문</h2>' + faq_html(basic_faq(name)),
                      related_posts_html(posts, "../", grade=gk, subject=sk)]
            links = [(f'{g["name"]} {o["name"]} 과외', f"{gk}-{ok}/") for ok, o in D.SUBJECTS.items() if ok != sk] + \
                    [(f'{o["name"]} {s["name"]} 과외', f"{ok}-{sk}/") for ok, o in D.GRADES.items() if ok != gk] + \
                    [("화상과외", "online/"), ("방문과외", "visit/"), ("수업료 상담 안내", "cost/")]
            body = service_page(slug, title, desc, "\n".join(b), links, 1, faq_ld(core["faq"]) if core else None)
            pages.append((slug, lastmod_for(slug, body), "0.9" if core else "0.8"))

        # 학년 허브
        slug = f"{gk}/"
        title = f'{g["name"]} 과외 | 국어·영어·수학·과학·사회 1:1 방문·화상 | {D.SITE_NAME}'
        desc = f'{g["full"]} 1:1 과외 상담. {g["intro"][:60]}… 과목별 수업 안내와 방문·화상 선택, 상담과 체험 수업은 무료.'
        subj = "".join(f'<li><a href="../{gk}-{sk}/">{esc(g["name"])} {esc(s["name"])} 과외</a><p>{esc(D.FOCUS[(gk, sk)]["p"][0][:90])}…</p></li>' for sk, s in D.SUBJECTS.items())
        b = [crumbs(1, (g["name"] + " 과외", None)),
             f'<h1>{esc(g["name"])} 과외 <span class="muted">{esc(g["range"])}</span></h1>',
             f'<p class="lead">{esc(g["intro"])}</p>',
             f'<h2>과목별 안내</h2><ul class="subject-list">{subj}</ul>',
             "<h2>이런 학생에게 맞습니다</h2><ul class=\"plain\">" + "".join(f"<li>{esc(p)}</li>" for p in g["fit"]) + "</ul>",
             f'<h2>진행 순서</h2><p>상담 → 선생님 안내 → {D.TRIAL} → 수업 결정 순서로 진행됩니다. 자세한 과정은 <a href="../#steps">진행 순서 안내</a>에 있습니다.</p>',
             f'<h2>{esc(g["name"])} 과외 자주 묻는 질문</h2>' + faq_html(basic_faq(g["name"] + " 과외")),
             related_posts_html(posts, "../", grade=gk, n=4)]
        body = service_page(slug, title, desc, "\n".join(b), [(f'{o["name"]} 과외', f"{ok}/") for ok, o in D.GRADES.items() if ok != gk] + [("화상과외", "online/"), ("방문과외", "visit/")], 1)
        pages.append((slug, lastmod_for(slug, body), "0.9"))

    for key, p in D.EXTRA_PAGES.items():
        slug = f"{key}/"
        title = f'{p["title"]} | {D.SITE_NAME}' if key == "cost" else f'{p["title"]} | 초중고 1:1, {D.TRIAL} | {D.SITE_NAME}'
        secs = "".join(f"<h2>{esc(h)}</h2><p>{esc(t)}</p>" for h, t in p["sections"])
        b = [crumbs(1, (p["title"], None)), f'<h1>{esc(p["h1"])}</h1>', f'<p class="lead">{esc(p["intro"])}</p>', secs,
             "<h2>이런 경우에 맞습니다</h2><ul class=\"plain\">" + "".join(f"<li>{esc(x)}</li>" for x in p["fit"]) + "</ul>",
             "<h2>자주 묻는 질문</h2>" + faq_html(p["faq"]),
             related_posts_html(posts, "../", slugs={"online": ["2026-10-19-online-vs-visit-tutoring", "2026-10-21-pre-high-english-prep"], "visit": ["2026-10-19-online-vs-visit-tutoring", "2026-10-24-elementary-math-tutoring-cost"], "cost": ["2026-10-23-middle-math-tutoring-cost", "2026-10-24-high-math-tutoring-cost", "2026-10-24-elementary-math-tutoring-cost"]}[key])]
        if key == "visit":
            b.insert(3, '<h2>사는 지역에서 방문과외 찾기</h2>'
                     '<p><a href="../area/">전국 지역별 과외 안내</a>에서 시·도와 시·군·구를 선택하세요. '
                     '학년·과목과 희망 요일을 알려주시면 방문 가능한 선생님이 있는지 확인해 드립니다.</p>')
        body = service_page(slug, title, p["desc"], "\n".join(b), [(f'{o["name"]} 과외', f"{ok}/") for ok, o in D.GRADES.items()] + [(q["title"], f"{qk}/") for qk, q in D.EXTRA_PAGES.items() if qk != key], 1, faq_ld(p["faq"]))
        pages.append((slug, lastmod_for(slug, body), "0.9"))

    # 상담 신청 페이지
    slug = "contact/"
    ask = "".join(f"<li>{esc(x)}</li>" for x in ["학년과 학교, 과목", "최근 시험 결과나 지금 막히는 단원", "학원·학습지 병행 여부", "희망 요일과 시간대", "방문·화상 선호(방문이면 지역)", "아이 성향"])
    b = [crumbs(1, ("상담 신청", None)), "<h1>무료 체험 상담 신청</h1>",
         f'<p class="lead">아래 신청서를 남기시면 확인 후 연락드립니다. 전화 <a href="tel:{D.PHONE_RAW}" data-track="tel_click">{D.PHONE}</a>로 바로 상담하셔도 됩니다. 상담과 {D.TRIAL}은 무료입니다.</p>',
         form_html("../", D.SITE_URL + "/contact/"),
         f'<h2>상담에서 여쭤보는 것</h2><p>미리 생각해 두시면 상담이 빨라집니다.</p><ul class="plain">{ask}</ul>']
    body = service_page(slug, f"상담 신청 | 초중고 1:1 과외 {D.TRIAL} | {D.SITE_NAME}", f"초·중·고 1:1 과외 무료 체험 상담 신청. 아이 이름, 부모님 연락처, 사는 동네, 학년, 희망 과목을 남기시면 확인 후 연락드립니다. 전화 {D.PHONE}", "\n".join(b),
                        [(f'{o["name"]} 과외', f"{ok}/") for ok, o in D.GRADES.items()] + [("화상과외", "online/"), ("방문과외", "visit/"), ("수업료 상담 안내", "cost/")], 1)
    pages.append((slug, lastmod_for(slug, body), "0.8"))

    # 실시간 상담 페이지(채널톡). 들어오면 메신저가 열리고, 안 열리면 큰 버튼과 다른 연락 방법을 안내
    if CHAT_ON:
        slug = "chat/"
        faq = [("실시간 상담에서 무엇을 물어볼 수 있나요?", "학년과 과목, 지금 막히는 부분, 방문·화상 중 어느 쪽이 맞을지, 선생님 안내 절차와 체험 수업 진행 방법 등 과외 시작 전에 궁금한 것은 모두 물어보실 수 있습니다. 특정 선생님을 지정하거나 수업을 바로 확정하는 창구는 아니고, 상담 뒤 조건에 맞는 선생님을 안내해 드립니다."),
               ("바로 답이 오나요?", "상담 가능한 시간에는 채팅으로 바로 답변드립니다. 바로 답변이 어려운 시간에 남기신 메시지도 사라지지 않고 그대로 남아 있어, 확인 후 순서대로 답변드립니다. 급하시면 전화 " + D.PHONE + "로 연락 주세요."),
               ("수업료도 채팅으로 알 수 있나요?", D.PRICE_NOTE + " 채팅에서 학년·과목·희망 시간을 알려주시면 상담을 통해 안내해 드립니다."),
               ("채팅창이 안 열리면 어떻게 하나요?", "광고 차단 프로그램이나 회사·학교 네트워크에서 채팅 스크립트가 막히는 경우가 있습니다. 이때는 이 페이지의 전화·문자 버튼이나 상담 신청서를 이용해 주세요. 어느 쪽으로 남기셔도 같은 담당자가 확인합니다.")]
        steps = [("1. 채팅창에서 학년·과목을 남깁니다", "예: “중2 수학, 함수 단원부터 막혀요” 처럼 한 줄이면 충분합니다. 이름이나 자세한 개인정보는 처음부터 남기지 않으셔도 됩니다."),
                 ("2. 방문·화상과 희망 시간을 정합니다", "아이 성향과 집중 시간, 사는 지역(방문 희망 시)을 여쭤보고 어느 방식이 맞을지 함께 정합니다. 바로 정하기 어려우면 ‘상담 후 결정’으로 두셔도 됩니다."),
                 ("3. 조건에 맞는 선생님을 안내합니다", "채팅에서 확인한 조건으로 선생님을 안내해 드리고, " + D.TRIAL + " 뒤에 계속할지 정하시면 됩니다. 상담과 체험 수업에는 비용이 없습니다.")]
        ask = "".join(f"<li>{esc(x)}</li>" for x in ["학년과 학교, 과목", "최근 시험 결과나 지금 막히는 단원", "학원·학습지 병행 여부", "희망 요일과 시간대", "방문·화상 선호(방문이면 지역)", "아이 성향"])
        b = [crumbs(1, ("실시간 상담", None)), '<div id="chat-page">', "<h1>실시간 상담</h1>",
             f'<p class="lead">궁금한 것을 채팅으로 바로 물어보세요. 학년, 과목, 지금 어려운 부분만 알려주시면 조건에 맞는 선생님을 안내해 드립니다. 상담과 {D.TRIAL}은 무료입니다.</p>',
             f"""<section class="chat-hero" aria-labelledby="chat-hero-h">
  <h2 id="chat-hero-h">지금 바로 채팅 상담</h2>
  <p>아래 버튼을 누르면 화면 오른쪽 아래에 채팅창이 열립니다. 이 페이지에 들어오면 채팅창이 자동으로 열리기도 합니다.</p>
  {chat_btn("btn btn--chat btn--xl", "채팅 상담 시작하기", icon=True)}
  <p class="chat-hero__alt">채팅창이 열리지 않으면 전화 <a href="tel:{D.PHONE_RAW}" data-track="tel_click">{D.PHONE}</a> · <a href="sms:{D.PHONE_RAW}?body={html.escape('과외 상담 신청합니다. 학년/과목/지역: ')}" data-track="sms_click">문자 보내기</a> · <a href="../contact/">상담 신청서</a></p>
</section>""",
             "<h2>이렇게 진행됩니다</h2>" + "".join(f"<h3>{esc(h)}</h3><p>{esc(t)}</p>" for h, t in steps),
             "<h2>이런 분께 맞습니다</h2><ul class=\"plain\">" + "".join(f"<li>{esc(x)}</li>" for x in ["전화 통화가 어려운 시간에 짧게 물어보고 싶은 분", "신청서를 쓰기 전에 방문·화상 중 어느 쪽이 맞을지 먼저 확인하고 싶은 분", "학년·과목만 정해졌고 나머지는 상담하며 정하고 싶은 분", "아이가 직접 수업 방식이나 선생님에 대해 묻고 싶어 하는 경우"]) + "</ul>",
             f'<h2>상담에서 여쭤보는 것</h2><p>미리 생각해 두시면 상담이 빨라집니다.</p><ul class="plain">{ask}</ul>',
             "<h2>실시간 상담 자주 묻는 질문</h2>" + faq_html(faq),
             "</div>"]
        body = service_page(slug, f"실시간 상담 | 초중고 1:1 과외 채팅 상담, {D.TRIAL} | {D.SITE_NAME}", f"초·중·고 1:1 과외 실시간 채팅 상담. 학년, 과목, 지금 어려운 부분을 남기시면 방문·화상 선택부터 선생님 안내까지 바로 상담합니다. 상담과 체험 수업은 무료, 전화 {D.PHONE}", "\n".join(b),
                            [("상담 신청서", "contact/")] + [(f'{o["name"]} 과외', f"{ok}/") for ok, o in D.GRADES.items()] + [("화상과외", "online/"), ("방문과외", "visit/"), ("수업료 상담 안내", "cost/")], 1, faq_ld(faq))
        pages.append((slug, lastmod_for(slug, body), "0.8"))

    # 404 (GitHub Pages가 자동 사용). 과거 도메인 주소로 들어온 방문자 안내용 — 색인 제외
    nf = f"""<div class="page container"><div class="page__grid"><article class="page__main">
<h1>찾으시는 페이지가 없습니다</h1>
<p class="lead">주소가 바뀌었거나 삭제된 페이지입니다. 이 주소(edumegong.co.kr)는 현재 초·중·고 1:1 과외 상담 사이트 <strong>{D.SITE_NAME}</strong>로 운영되고 있으며, 이전에 운영되던 사이트의 페이지는 제공하지 않습니다.</p>
<h2>이런 내용을 찾고 계셨다면</h2>
<ul class="plain"><li><a href="/">과외나루 홈</a> — 초·중·고 1:1 과외 상담 안내</li><li><a href="/online/">화상과외</a> · <a href="/visit/">방문과외</a></li><li><a href="/blog/">블로그</a> — 학년별·과목별 공부와 과외 선택에 관한 글</li><li><a href="/contact/">상담 신청</a></li></ul>
</article>{aside(1, [(f'{o["name"]} 과외', f"{ok}/") for ok, o in D.GRADES.items()])}</div></div>"""
    h = head(f"페이지를 찾을 수 없습니다 | {D.SITE_NAME}", "요청하신 페이지가 없습니다.", "404.html", "", 0).replace('<meta name="robots" content="index, follow">', '<meta name="robots" content="noindex, follow">').replace(f'<link rel="canonical" href="{D.SITE_URL}/404.html">', "")
    page404 = h + nf + foot(0)
    page404 = re.sub(r'(href|src)="(?!https?:|//|/|#|tel:|sms:|mailto:|data:)(\./)?', r'="/', page404)
    write("404.html", page404)


# ---------------------------------------------------------------- 지역별 페이지 (data/schools.json)

def dongdaemun_neighborhoods(region, names, source):
    """동대문구 시범 적용: 동별 대표 페이지에 8개 검색 주제를 제공."""
    district, slug = region["sgg"], region["slug"]
    topics = [
        ("middle", "math", "최근 오답의 계산, 식 세우기, 개념 이해를 구분하고 학교 시험 범위와 서술형 풀이를 점검합니다."),
        ("middle", "english", "교과서 본문, 단어, 문법, 독해 중 어려운 부분과 내신 서술형을 확인합니다."),
        ("middle", "korean", "교과서 작품, 설명문, 문법과 서술형에서 어려운 부분을 확인합니다. 최근 시험지와 수행평가 안내가 상담에 도움이 됩니다."),
        ("middle", "science", "학교 진도에 맞춰 과학 개념, 실험 결과 해석, 그래프와 서술형에서 어려운 부분을 확인합니다."),
        ("high", "math", "현재 수강 과목과 학교 시험 범위, 모의고사 오답을 바탕으로 개념·유형·서술형 및 수능 준비 방향을 상담합니다."),
        ("high", "english", "교과서와 부교재, 시험 지문, 모의고사를 바탕으로 어법·독해·서술형과 수능 준비 방향을 상담합니다."),
        ("high", "korean", "문학·독서·문법 등 학교 수강 과목과 내신 범위, 모의고사에서 어려운 지문을 확인합니다."),
        ("high", "science", "통합과학 또는 실제 선택 과목을 확인하고 개념, 자료 해석, 탐구 문제와 내신·수능 준비 방향을 상담합니다."),
    ]
    pilot_topics = {
        ("middle", "math"): ["중1: 정수·유리수 계산과 문자식에서 틀린 이유를 설명하고, 식을 세우는 연습으로 연결합니다.","중2: 방정식과 함수의 관계, 도형의 조건과 풀이 근거를 함께 정리합니다.","중3: 제곱근·이차방정식·함수 등 현재 진도를 점검하고 고등수학에 필요한 계산과 식 변형을 복습합니다."],
        ("middle", "english"): ["중1: 교과서 문장을 주어와 동사 중심으로 읽고 기본 어휘와 문장 쓰기를 연습합니다.","중2: 문법 규칙을 문장에 적용하고 본문 내용을 자기 말로 설명하는 연습을 합니다.","중3: 긴 문장의 구조를 분석하고 지문 근거를 찾아 답하는 습관을 고등 영어 독해와 연결합니다."],
        ("middle", "korean"): ["중1: 문단별 중심 내용을 찾고 자신의 말로 요약하는 연습을 합니다.","중2: 문학의 인물·갈등과 설명문 구조를 구분하고 답의 근거를 표시합니다.","중3: 문법 개념과 작품 해석을 서술형 답안으로 연결하고 고등 국어의 긴 지문에 대비합니다."],
        ("middle", "science"): ["중1: 관찰한 현상과 과학 용어를 연결하고 그림과 표를 읽는 연습을 합니다.","중2: 개념 사이의 관계와 실험에서 바꾸는 조건을 구분해 설명합니다.","중3: 그래프와 실험 결과에서 결론을 도출하고 통합과학에 필요한 기초 개념을 정리합니다."],
        ("high", "math"): ["고1: 공통수학의 식 변형과 방정식, 함수 등 실제 수강 범위에서 개념과 오답을 점검합니다.","고2: 학교에서 선택한 수학 과목에 맞춰 정의와 공식의 적용 조건, 내신 서술형을 연습합니다.","고3: 해당 수능 응시 체제와 학교 과목에 맞춰 기출 오답을 개념 부족·조건 해석·시간 부족으로 나누어 복습합니다."],
        ("high", "english"): ["고1: 교과서와 모의고사 지문에서 문장 구조와 글의 논리 전개를 파악합니다.","고2: 학교 부교재와 시험 범위에 맞춰 변형 문제와 서술형을 연습하고 취약 어법을 정리합니다.","고3: 빈칸·순서·삽입 등 취약 유형의 근거를 찾아보고 제한 시간 안에서 풀이 순서를 점검합니다."],
        ("high", "korean"): ["고1: 공통국어의 문학·독서·문법을 학교 시험 범위에 맞추어 정리합니다.","고2: 실제 선택 과목에 따라 작품 비교, 정보 관계 파악, 문법 적용을 연습합니다.","고3: 응시 과목과 시험 체제에 맞춰 기출 지문의 근거와 오답 선택지의 오류를 분석합니다."],
        ("high", "science"): ["고1: 통합과학에서 개념 간 연결과 자료 해석, 탐구 활동의 근거를 정리합니다.","고2: 실제 선택한 과학 과목에 따라 계산·모형·실험 자료 중 취약 영역을 집중 점검합니다.","고3: 학교 과목과 해당 수능 체제에 맞춰 자료 해석 및 문제 풀이 전략을 정리합니다."],
    }
    local_guidance = {
        "신설동": "대광중학교·대광고등학교 등 재학 학교의 시험 범위표와 교과서 정보를 준비해 주세요. 진학을 앞둔 학생은 이전 오답과 새 학교의 과목 편성을 함께 확인하면 좋습니다.",
        "용두동": "다른 동으로 통학하는 학생은 귀가 시간과 학교 시험 일정을 기준으로 방문·화상 수업 시간을 비교해 보세요.",
        "제기동": "교과서 출판사와 수행평가 안내, 최근 시험에서 어려웠던 문항을 준비해 주세요. 시험 범위 확정 전에는 취약 단원 복습을 우선할 수 있습니다.",
        "전농동": "중학생은 개념 설명과 학교 진도, 고등학생은 수강 과목과 내신·모의고사 성적을 나누어 상담하면 필요한 지도를 구체화할 수 있습니다.",
        "답십리동": "학교와 학원 일정이 겹친다면 귀가 시간과 과제·복습 가능 시간을 정리해 주세요. 수업 횟수보다 복습 시간을 확보할 수 있는 일정인지 먼저 확인하세요.",
        "장안동": "여러 과목을 보완하려면 최근 성적표와 과목별 오답으로 우선순위를 정하세요. 수학 개념 부족과 영어 어휘 부족처럼 원인이 다르면 목표도 분리하는 편이 좋습니다.",
        "청량리동": "거주지와 재학 학교, 실제 수업 희망 장소를 구분해 알려 주세요. 통학 일정에 맞춰 방문 가능 시간과 화상 수업 환경을 비교하세요.",
        "회기동": "고등학교 진학을 앞둔 중학생은 현재 학년 시험 대비와 고등 과정 기초 준비를 구분하세요. 선행보다 기존 개념을 설명하고 적용할 수 있는지 먼저 점검하세요.",
        "휘경동": "수행평가와 지필평가를 함께 준비한다면 평가 안내문과 제출 일정을 확인하세요. 국어·영어는 답의 근거를 문장으로 쓰고 수학·과학은 풀이와 자료 해석을 설명해 보세요.",
        "이문동": "학기 전환이나 방학에는 지난 학기 오답과 다음 학기 수강 과목을 준비하세요. 복습할 단원과 새로 공부할 단원을 나누면 수업 목표를 구체화하기 좋습니다.",
    }
    links = []
    for dong in sorted(names):
        schools = [x for x in region["schools"] if x["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 학교별 내신과 고등 수능 준비, 방문 가능 여부 확인, 화상 수업 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        if schools:
            school_html = '<ul class="schools">' + "".join(school_li(x) for x in schools) + "</ul>"
        else:
            school_html = f'<p>현재 학교 데이터에 {esc(dong)} 소재 중·고등학교가 등록되어 있지 않습니다. 다른 동에 있는 학교에 다니는 학생도 재학 학교와 학년을 기준으로 상담합니다.</p>'
        sections = []
        for grade in ("middle", "high"):
            g = D.GRADES[grade]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for gk, sk, detail in topics:
                if gk != grade:
                    continue
                subject = D.SUBJECTS[sk]["name"]
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>{esc(detail)} <a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
                if dong in local_guidance:
                    sections.append("<ul>" + "".join(f"<li>{esc(item)}</li>" for item in pilot_topics[(gk, sk)]) + "</ul>")
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "방문 수업은 거주 지역, 학년, 과목, 희망 요일과 시간대에 맞는 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            (f"{dong}에 거주하지만 다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교는 구분하며, 수업 상담은 학생의 학교와 학년, 실제 시험 범위를 기준으로 진행합니다."),
            ("수업료와 체험 수업은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담과 무료 체험 수업 후 수업 여부를 결정할 수 있습니다."),
        ]
        pilot_extra = ""
        if dong in local_guidance:
            local_school_names = "·".join(x["name"] for x in schools)
            school_context = (f"현재 학교 자료에 등록된 {local_school_names} 등 재학 학교의 실제 시험 범위를 기준으로 상담합니다." if local_school_names else "현재 소재 학교 자료가 없는 경우에는 학생이 실제 다니는 학교와 학년을 기준으로 상담합니다.")
            pilot_extra = f"<h2>{esc(dong)} 과외 상담 전 확인할 학습 계획</h2><p>{esc(school_context)} {esc(local_guidance[dong])}</p><h3>학생 수준에 맞는 수업 목표</h3><ul><li>기초가 부족한 학생: 이전 단원에서 막힌 개념을 찾고 기본 문제를 혼자 설명할 수 있는지 점검합니다.</li><li>중위권 학생: 반복되는 오답 유형을 분류하고 학교 시험 범위의 기본·응용 문제와 서술형을 연습하는 계획을 세웁니다.</li><li>상위권 학생: 낯선 조건의 문제, 풀이 근거, 시간 배분을 점검해 취약 영역을 보완하는 방향을 상담합니다.</li></ul><h3>선생님 연결과 수업 조건 확인</h3><p>과외나루 상담에서는 학교·학년·과목·희망 시간과 방문 또는 화상 수업 조건을 알려 주시면 됩니다. 선생님을 선택할 때는 해당 과목 지도 가능 범위, 설명 방식, 과제와 오답 관리, 학부모 소통 가능 여부를 확인해 보세요. 구체적인 수업료와 체험 가능 조건은 상담에서 확인합니다.</p><p>첫 상담에는 최근 시험지나 오답, 학교 진도, 목표를 준비하면 도움이 됩니다. 학습 계획은 학생의 실제 진도와 수준에 맞게 조정해야 합니다.</p>"
            faq.extend([["기초가 부족해도 상담할 수 있나요?","현재 어려운 단원과 이전 학년의 취약 개념을 알려 주세요. 선행보다 기초 복습이 필요한지 상담에서 확인할 수 있습니다."],["내신과 수능을 함께 준비할 수 있나요?","학교 시험 일정과 수강 과목, 모의고사 결과에 따라 우선순위를 정하는 것이 좋습니다. 구체적인 수업 계획은 상담에서 확인합니다."],["상담할 때 무엇을 준비하면 좋나요?","재학 학교, 학년, 희망 과목, 최근 시험이나 오답, 가능한 시간대를 준비해 주세요. 개인정보가 포함된 자료는 공개 게시하지 마세요."]])
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)}에 거주하는 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 수학·영어·국어·과학 중 필요한 과목과 학교, 학년, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없으며 특정 학교 전담 선생님을 보유했다고 안내하지 않습니다.</p>
{"".join(sections)}
<h2>과외 상담 및 수업 방식</h2>
<p>학년·과목, 최근 시험 결과, 어려운 단원과 희망 요일을 알려 주세요. <a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a>에서 자세한 내용을 확인할 수 있습니다.</p>
{pilot_extra + chr(10) if pilot_extra else ""}<h2>{esc(dong)} 과외 자주 묻는 질문</h2>
{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p>
<p><a href="../">동대문구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title,
              "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),
              "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def seongdong_neighborhoods(region, names, source):
    """성동구 전용: 학교 소재지와 거주지를 구분하는 동별 상담 안내."""
    district, slug = region["sgg"], region["slug"]
    local = {
        "상왕십리동": ("왕십리", "다른 동 학교로 통학하는 경우 학교에서 집까지 이동하는 시간과 방과 후 일정부터 확인하세요."),
        "하왕십리동": ("왕십리", "도선고등학교 등 재학 학교의 실제 선택 과목과 내신 범위를 확인하고 중학생은 진학 준비와 현재 시험 대비를 구분하세요."),
        "홍익동": ("왕십리", "소재 학교 목록과 실제 재학 학교가 다를 수 있으므로 시험 범위표와 교과서 출판사를 상담 때 알려 주세요."),
        "도선동": ("왕십리", "학교와 학원에서 돌아오는 시간, 숙제와 복습에 쓸 수 있는 시간을 나누어 수업 일정을 정해 보세요."),
        "마장동": ("마장동", "동마중학교·마장중학교 등 학생이 다니는 학교의 진도와 수행평가 안내를 기준으로 중등 내신 목표를 정하세요."),
        "사근동": ("사근동", "한양대학교사범대학부속중학교·고등학교 등 재학 학교에 맞춰 중등 시험 대비와 고등 선택 과목 준비를 구분하세요."),
        "행당동": ("행당동", "무학중학교·행당중학교·무학여자고등학교 등 재학 학교의 시험 일정과 과목별 평가 방식을 먼저 확인하세요."),
        "응봉동": ("응봉동", "광희중학교 등 재학 학교에서 받은 실험 보고서나 수행평가 안내가 있다면 과학·국어 상담에 활용하세요."),
        "금호동1가": ("금호동", "금호고등학교 등 재학 학교의 선택 과목과 모의고사 오답을 준비하고 중학생은 현재 학교 진도를 별도로 알려 주세요."),
        "금호동2가": ("금호동", "금호동이라는 생활권 이름만으로 학교를 판단하지 않고 학생의 재학 학교와 실제 수업 희망 장소를 확인합니다."),
        "금호동3가": ("금호동", "여러 과목을 보완할 때는 최근 시험에서 가장 큰 어려움을 겪은 과목부터 목표와 복습 시간을 정해 보세요."),
        "금호동4가": ("금호동", "방문 수업을 원하면 실제 수업 장소와 가능한 시간대를, 화상 수업을 원하면 집중할 수 있는 환경을 확인하세요."),
        "옥수동": ("옥수동", "옥정중학교·서울방송고등학교 등 실제 재학 학교의 교육과정과 시험 범위에 따라 필요한 교과 지도를 구분하세요."),
        "성수동1가": ("성수동", "경일중학교·성수중학교·경일고등학교·성수고등학교 등 재학 학교의 교과서와 수강 과목을 확인해 주세요."),
        "성수동2가": ("성수동", "경수중학교·성원중학교 등 재학 학교의 중등 내신과 고등 진학 준비에 필요한 기초 개념을 구분하세요."),
        "송정동": ("송정동", "다른 동으로 통학하는 학생도 학교별 시험 범위를 기준으로 상담하고 귀가 후 복습 가능한 시간을 확인하세요."),
        "용답동": ("용답동", "재학 학교와 거주지가 다른 경우 실제 시험 일정과 희망 수업 시간을 함께 알려 주세요."),
    }
    grade_notes = {
        ("middle", "math"): ["정수·유리수와 문자식의 계산 근거", "방정식·함수·도형에서 조건을 식으로 표현하기", "제곱근·이차방정식 등 고등 과정에 필요한 기초"],
        ("middle", "english"): ["기초 어휘와 문장 성분", "교과서 본문과 문법의 문장 적용", "긴 문장 구조와 지문 근거 찾기"],
        ("middle", "korean"): ["문단 요약과 중심 내용", "인물·갈등·설명문 구조", "작품 해석과 문법 서술형"],
        ("middle", "science"): ["관찰과 과학 용어, 표 읽기", "실험 조건과 개념의 관계", "그래프 해석과 통합과학 기초"],
        ("high", "math"): ["공통수학의 식 변형과 개념", "실제 선택 과목의 공식 적용과 서술형", "응시 체제에 맞는 기출 오답과 시간 배분"],
        ("high", "english"): ["교과서와 모의고사 문장 구조", "부교재·어법·내신 서술형", "수능 독해 취약 유형과 풀이 순서"],
        ("high", "korean"): ["공통국어의 문학·독서·문법", "선택 과목별 작품 비교와 정보 관계", "응시 과목에 맞는 기출 지문과 오답 근거"],
        ("high", "science"): ["통합과학의 개념 연결과 탐구", "선택 과목의 계산·모형·실험 자료", "실제 응시 체제에 맞춘 자료 해석과 문제 풀이"],
    }
    if set(names) != set(local):
        raise ValueError("성동구 동 목록 변경: 검토 필요")
    links = []
    for dong in sorted(names):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        alias, guidance = local[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = ('<ul class="schools">' + ''.join(school_li(s) for s in schools) + '</ul>') if schools else '<p>현재 학교 자료에 이 동 소재 중·고등학교가 등록되어 있지 않습니다. 다른 동에 있는 학교에 다니는 학생도 실제 재학 학교와 학년을 기준으로 상담합니다.</p>'
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = ''.join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>현재 학교 진도와 학생 수준에 따라 아래 항목을 상담에서 점검할 수 있습니다. 실제 수업 범위는 학생마다 다릅니다.</p><ul>{notes}</ul><p><a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("기초가 부족한 학생도 상담할 수 있나요?", "최근 오답과 막히는 단원을 알려 주세요. 이전 학년 복습이 필요한지 먼저 확인하는 것이 좋습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 상담에서 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        alias_html = f'<p>{esc(alias)} 생활권에서 찾는 경우에도 정확한 거주 동과 재학 학교를 알려 주세요.</p>' if alias != dong else ''
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 필요한 과목과 재학 학교, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
{alias_html}
<h2>{esc(dong)} 소재 중·고등학교와 학습 상담</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없습니다.</p>
<p>{esc(guidance)}</p>
{"".join(sections)}
<h2>학생 수준별 학습 계획</h2><ul><li>기초 보완: 이전 단원의 오답 원인과 기본 개념을 먼저 확인합니다.</li><li>내신 대비: 학교 시험 범위, 서술형과 반복 오답을 중심으로 목표를 정합니다.</li><li>심화 학습: 낯선 조건의 문제와 풀이 근거, 시간 배분을 점검합니다.</li></ul>
<h2>선생님 연결 및 상담 절차</h2><p>학교·학년·과목·희망 시간과 방문 또는 화상 조건을 전달하고, 가능한 수업과 선생님의 지도 범위 및 소통 방식을 확인하세요. 무료 체험 일정과 구체적인 수업료는 상담에서 확인합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">성동구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def gwangjin_neighborhoods(region, names, source):
    """광진구 전용: 학교 소재지와 거주지를 구분하는 동별 상담 안내."""
    district, slug = region["sgg"], region["slug"]
    local = {
        "중곡동": ("중곡동", "학교와 거주지가 다를 수 있으므로 중학교·고등학교 이름, 귀가 시간, 최근 평가 범위를 함께 확인하세요. 특히 시험 기간과 평소 학습 일정을 구분하면 수업 시간을 정하는 데 도움이 됩니다."),
        "능동": ("능동", "능동에 거주해도 주변 다른 동의 학교로 통학할 수 있습니다. 정확한 학교명과 교과서, 수행평가 일정이 중요하며 동 이름만으로 학교별 출제 경향을 단정하지 않습니다."),
        "구의동": ("구의동", "학기별 시험 범위와 수업 장소를 먼저 확인해 주세요. 학생이 최근 틀린 문제를 스스로 설명할 수 있는지를 보면 개념 부족과 실수 유형을 구분하는 데 도움이 됩니다."),
        "광장동": ("광장동", "학교별 내신을 준비할 때는 교과서와 부교재, 수행평가 기준을 구분해 주세요. 고등학생은 실제 선택 과목에 따라 수학·과학 학습 계획이 달라질 수 있습니다."),
        "자양동": ("자양동", "중등 내신 대비인지 고등 내신·수능 준비인지 먼저 알려 주세요. 학년 전환기에는 이전 단원의 빈틈과 다음 학기 과목을 나누어 상담하면 좋습니다."),
        "화양동": ("화양동", "실제 재학 학교와 통학·학원 일정을 확인하고 과외를 진행할 장소를 따로 알려 주세요. 시험 직전 보완과 평소 기본기 학습은 목표와 복습 방식이 다릅니다."),
        "군자동": ("군자동", "거주하는 동과 실제 재학 학교가 다를 수 있습니다. 학교명과 학년, 희망 방문 장소를 정확히 구분해 주시고 학교 자료가 없는 경우에도 통학 학교를 기준으로 상담해 주세요."),
    }
    grade_notes = {
        ("middle", "math"): ["정수·유리수와 문자식의 계산 근거", "방정식·함수·도형에서 조건을 식으로 표현하기", "제곱근·이차방정식 등 고등 과정에 필요한 기초"],
        ("middle", "english"): ["기초 어휘와 문장 성분", "교과서 본문과 문법의 문장 적용", "긴 문장 구조와 지문 근거 찾기"],
        ("middle", "korean"): ["문단 요약과 중심 내용", "인물·갈등·설명문 구조", "작품 해석과 문법 서술형"],
        ("middle", "science"): ["관찰과 과학 용어, 표 읽기", "실험 조건과 개념의 관계", "그래프 해석과 통합과학 기초"],
        ("high", "math"): ["공통수학의 식 변형과 개념", "실제 선택 과목의 공식 적용과 서술형", "응시 체제에 맞는 기출 오답과 시간 배분"],
        ("high", "english"): ["교과서와 모의고사 문장 구조", "부교재·어법·내신 서술형", "수능 독해 취약 유형과 풀이 순서"],
        ("high", "korean"): ["공통국어의 문학·독서·문법", "선택 과목별 작품 비교와 정보 관계", "응시 과목에 맞는 기출 지문과 오답 근거"],
        ("high", "science"): ["통합과학의 개념 연결과 탐구", "선택 과목의 계산·모형·실험 자료", "실제 응시 체제에 맞춘 자료 해석과 문제 풀이"],
    }
    if set(names) != set(local):
        raise ValueError("광진구 동 목록 변경: 검토 필요")
    links = []
    for dong in sorted(names):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        alias, guidance = local[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = ('<ul class="schools">' + ''.join(school_li(s) for s in schools) + '</ul>') if schools else '<p>현재 학교 자료에 이 동 소재 중·고등학교가 등록되어 있지 않습니다. 다른 동에 있는 학교에 다니는 학생도 실제 재학 학교와 학년을 기준으로 상담합니다.</p>'
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = ''.join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>현재 학교 진도와 학생 수준에 따라 아래 항목을 상담에서 점검할 수 있습니다. 실제 수업 범위는 학생마다 다릅니다.</p><ul>{notes}</ul><p><a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("기초가 부족한 학생도 상담할 수 있나요?", "최근 오답과 막히는 단원을 알려 주세요. 이전 학년 복습이 필요한지 먼저 확인하는 것이 좋습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 상담에서 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        alias_html = ""
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 필요한 과목과 재학 학교, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
{alias_html}
<h2>{esc(dong)} 소재 중·고등학교와 학습 상담</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없습니다.</p>
<p>{esc(guidance)}</p>
{"".join(sections)}
<h2>학생 수준별 학습 계획</h2><ul><li>기초 보완: 이전 단원의 오답 원인과 기본 개념을 먼저 확인합니다.</li><li>내신 대비: 학교 시험 범위, 서술형과 반복 오답을 중심으로 목표를 정합니다.</li><li>심화 학습: 낯선 조건의 문제와 풀이 근거, 시간 배분을 점검합니다.</li></ul>
<h2>선생님 연결 및 상담 절차</h2><p>학교·학년·과목·희망 시간과 방문 또는 화상 조건을 전달하고, 가능한 수업과 선생님의 지도 범위 및 소통 방식을 확인하세요. 무료 체험 일정과 구체적인 수업료는 상담에서 확인합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">광진구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def jungnang_neighborhoods(region, names, source):
    """중랑구 전용: 학교 소재지와 거주지를 구분하는 동별 상담 안내."""
    district, slug = region["sgg"], region["slug"]
    local = {
        "면목동": ("면목동", "면목중·용마중·중화중·면목고 등 실제 재학 학교를 확인하고 중3에서 고1로 넘어가는 경우 이전 시험지와 새 교재를 비교해 수학 식 변형과 영어 구문 기초를 점검하세요."),
        "상봉동": ("상봉동", "상봉중·신현중·신현고 등 실제 학교의 교과서 출판사와 수행평가 일정을 준비하고 귀가 후 가능한 수업 시간을 함께 알려 주세요."),
        "중화동": ("중화동", "장안중·중랑중·중화고 등 실제 학교에서 받은 서술형 감점 문항이나 학교 프린트를 준비해 풀이 근거를 표현하는 연습이 필요한지 확인하세요."),
        "묵동": ("묵동", "원묵중·태릉중·원묵고·태릉고 등 실제 학교와 학년을 확인하고 고등학생은 이수 중인 수학·과학 선택 과목명을 정확히 알려 주세요."),
        "망우동": ("망우동", "학교 자료에는 일반고와 특성화고 등이 포함되어 있습니다. 실제 학교 교육과정 및 진학 목표에 따라 내신과 수능 준비의 우선순위를 상담하세요."),
        "신내동": ("신내동", "현재 학교 자료에서 신내동 소재지로 분류된 학교는 확인되지 않습니다. 실제 학교가 없다는 의미는 아니므로 재학 학교명과 방문 희망 장소를 따로 알려 주세요."),
    }
    grade_notes = {
        ("middle", "math"): ["정수·유리수와 문자식의 계산 근거", "방정식·함수·도형에서 조건을 식으로 표현하기", "제곱근·이차방정식 등 고등 과정에 필요한 기초"],
        ("middle", "english"): ["기초 어휘와 문장 성분", "교과서 본문과 문법의 문장 적용", "긴 문장 구조와 지문 근거 찾기"],
        ("middle", "korean"): ["문단 요약과 중심 내용", "인물·갈등·설명문 구조", "작품 해석과 문법 서술형"],
        ("middle", "science"): ["관찰과 과학 용어, 표 읽기", "실험 조건과 개념의 관계", "그래프 해석과 통합과학 기초"],
        ("high", "math"): ["공통수학의 식 변형과 개념", "실제 선택 과목의 공식 적용과 서술형", "응시 체제에 맞는 기출 오답과 시간 배분"],
        ("high", "english"): ["교과서와 모의고사 문장 구조", "부교재·어법·내신 서술형", "수능 독해 취약 유형과 풀이 순서"],
        ("high", "korean"): ["공통국어의 문학·독서·문법", "선택 과목별 작품 비교와 정보 관계", "응시 과목에 맞는 기출 지문과 오답 근거"],
        ("high", "science"): ["통합과학의 개념 연결과 탐구", "선택 과목의 계산·모형·실험 자료", "실제 응시 체제에 맞춘 자료 해석과 문제 풀이"],
    }
    if set(names) != set(local):
        raise ValueError("중랑구 동 목록 변경: 검토 필요")
    links = []
    for dong in sorted(names):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        alias, guidance = local[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = ('<ul class="schools">' + ''.join(school_li(s) for s in schools) + '</ul>') if schools else '<p>현재 학교 자료에서 이 동 소재 중·고등학교를 확인하지 못했습니다. 실제 학교명과 학년을 기준으로 상담합니다.</p>'
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = ''.join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>현재 학교 진도와 학생 수준에 따라 아래 항목을 상담에서 점검할 수 있습니다. 실제 수업 범위는 학생마다 다릅니다. {esc(guidance)}</p><ul>{notes}</ul><p><a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("기초가 부족한 학생도 상담할 수 있나요?", "최근 오답과 막히는 단원을 알려 주세요. 이전 학년 복습이 필요한지 먼저 확인하는 것이 좋습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 상담에서 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        alias_html = ""
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 필요한 과목과 재학 학교, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
{alias_html}
<h2>{esc(dong)} 소재 중·고등학교와 학습 상담</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없습니다.</p>
<p>{esc(guidance)}</p>
{"".join(sections)}
<h2>학생 수준별 학습 계획</h2><ul><li>기초 보완: 이전 단원의 오답 원인과 기본 개념을 먼저 확인합니다.</li><li>내신 대비: 학교 시험 범위, 서술형과 반복 오답을 중심으로 목표를 정합니다.</li><li>심화 학습: 낯선 조건의 문제와 풀이 근거, 시간 배분을 점검합니다.</li></ul>
<h2>선생님 연결 및 상담 절차</h2><p>학교·학년·과목·희망 시간과 방문 또는 화상 조건을 전달하고, 가능한 수업과 선생님의 지도 범위 및 소통 방식을 확인하세요. 무료 체험 일정과 구체적인 수업료는 상담에서 확인합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">중랑구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def gangbuk_neighborhoods(region, names, source):
    """강북구 전용: 학교 소재지와 거주지를 구분하는 동별 상담 안내."""
    district, slug = region["sgg"], region["slug"]
    local = {
        "미아동": ("미아동", "학교 자료에는 삼각산중·솔샘중·영훈국제중과 여러 고등학교가 등록되어 있습니다. 학생의 실제 교육과정, 교과서와 시험 자료를 먼저 확인하세요. 특성화고 학생은 이수 과목과 진로 목표도 함께 알려 주세요."),
        "번동": ("번동", "번동중·수송중 등 실제 재학 학교의 시험 범위표와 최근 서술형 답안을 준비하세요. 다른 동의 고등학교에 진학하는 학생은 새 학교의 이수 과목을 확인하고 중등 학습의 빈틈을 점검하세요."),
        "수유동": ("수유동", "강북중·수유중·인수중·화계중과 혜화여고 등 학교 자료를 참고하되 출제 경향은 실제 시험지로 확인하세요. 내신 시험과 수행평가 일정이 겹칠 때 과목별 우선순위를 정하는 것이 중요합니다."),
        "우이동": ("우이동", "현재 자료에 서라벌중학교가 등록되어 있습니다. 고등학생은 실제 통학 학교와 귀가 시간, 희망 방문 장소를 구분하여 전달하고 방문 수업과 화상 수업의 가능한 시간을 비교하세요."),
    }
    grade_notes = {
        ("middle", "math"): ["정수·유리수 계산과 문자식의 풀이 근거", "연립방정식·일차함수에서 조건을 식과 그래프로 표현하기", "제곱근·이차방정식의 오답을 다시 풀어 고등 과정 준비하기"],
        ("middle", "english"): ["기초 어휘와 문장 성분을 구별하고 짧은 문장 만들기", "교과서 본문을 읽고 문법을 변형 문장에 적용하기", "긴 문장의 주절과 수식어를 구분하고 서술형 답안 작성하기"],
        ("middle", "korean"): ["문단 요약과 중심 내용", "인물·갈등·설명문 구조", "작품 해석과 문법 서술형"],
        ("middle", "science"): ["관찰과 과학 용어, 표 읽기", "실험 조건과 개념의 관계", "그래프 해석과 통합과학 기초"],
        ("high", "math"): ["공통수학의 식 변형과 개념", "실제 선택 과목의 공식 적용과 서술형", "응시 체제에 맞는 기출 오답과 시간 배분"],
        ("high", "english"): ["교과서와 모의고사 문장 구조", "부교재·어법·내신 서술형", "수능 독해 취약 유형과 풀이 순서"],
        ("high", "korean"): ["공통국어의 문학·독서·문법", "선택 과목별 작품 비교와 정보 관계", "응시 과목에 맞는 기출 지문과 오답 근거"],
        ("high", "science"): ["통합과학의 개념 연결과 탐구", "선택 과목의 계산·모형·실험 자료", "실제 응시 체제에 맞춘 자료 해석과 문제 풀이"],
    }
    if set(names) != set(local):
        raise ValueError("강북구 동 목록 변경: 검토 필요")
    links = []
    for dong in sorted(names):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        alias, guidance = local[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = ('<ul class="schools">' + ''.join(school_li(s) for s in schools) + '</ul>') if schools else '<p>현재 학교 자료에서 이 동 소재 중·고등학교를 확인하지 못했습니다. 실제 학교명과 학년을 기준으로 상담합니다.</p>'
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = ''.join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>현재 학교 진도와 학생 수준에 따라 아래 항목을 상담에서 점검할 수 있습니다. 실제 수업 범위는 학생마다 다릅니다.</p><ul>{notes}</ul><p><a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("기초가 부족한 학생도 상담할 수 있나요?", "최근 오답과 막히는 단원을 알려 주세요. 이전 학년 복습이 필요한지 먼저 확인하는 것이 좋습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 상담에서 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        alias_html = ""
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 필요한 과목과 재학 학교, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
{alias_html}
<h2>{esc(dong)} 소재 중·고등학교와 학습 상담</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없습니다.</p>
<p>{esc(guidance)}</p>
{"".join(sections)}
<h2>학생 수준별 학습 계획</h2><ul><li>기초 보완: 이전 단원의 오답 원인과 기본 개념을 먼저 확인합니다.</li><li>내신 대비: 학교 시험 범위, 서술형과 반복 오답을 중심으로 목표를 정합니다.</li><li>심화 학습: 낯선 조건의 문제와 풀이 근거, 시간 배분을 점검합니다.</li></ul>
<h2>선생님 연결 및 상담 절차</h2><p>학교·학년·과목·희망 시간과 방문 또는 화상 조건을 전달하고, 가능한 수업과 선생님의 지도 범위 및 소통 방식을 확인하세요. 무료 체험 일정과 구체적인 수업료는 상담에서 확인합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">강북구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def dobong_neighborhoods(region, names, source):
    """도봉구 전용: 학교 소재지와 거주지를 구분하는 동별 상담 안내."""
    district, slug = region["sgg"], region["slug"]
    local = {
        "쌍문동": ("쌍문동", "백운중·선덕중·신도봉중·정의여중·효문중 등 실제 재학 학교의 시험 범위와 서술형 채점 자료를 확인하세요. 고등학생은 일반 교과와 특성화 과목의 이수 내용을 구분해 상담하세요."),
        "방학동": ("방학동", "방학중·신방학중·창동중 및 서울문화고 등 자료에 등록된 학교를 참고하되 실제 재학 학교의 교과서와 수행평가 일정을 확인하세요. 영어는 본문 암기와 변형 문장 적용을 구분해 점검하세요."),
        "창동": ("창동", "노곡중·창북중·창일중·서울외고·자운고·창동고 등 학교 자료가 등록되어 있습니다. 국어는 실제 시험 지문과 서술형 감점 근거를, 영어는 이수 과목과 교재를 함께 준비하세요."),
        "도봉동": ("도봉동", "도봉중·북서울중·누원고 등 실제 학교명을 확인하세요. 과학은 학교별 이수 과목과 실험 자료, 그래프 해석의 취약점을 구분하고 통학 시간에 맞는 방문 또는 화상 일정을 상담하세요."),
    }
    grade_notes = {
        ("middle", "math"): ["정수·유리수 계산과 문자식의 풀이 근거", "연립방정식·일차함수에서 조건을 식과 그래프로 표현하기", "제곱근·이차방정식의 오답을 다시 풀어 고등 과정 준비하기"],
        ("middle", "english"): ["기초 어휘와 문장 성분을 구별하고 짧은 문장 만들기", "교과서 본문을 읽고 문법을 변형 문장에 적용하기", "긴 문장의 주절과 수식어를 구분하고 서술형 답안 작성하기"],
        ("middle", "korean"): ["문단 요약과 중심 내용", "인물·갈등·설명문 구조", "작품 해석과 문법 서술형"],
        ("middle", "science"): ["관찰 기록에서 사실과 해석 구별하기", "실험의 독립·통제 조건과 결과 비교하기", "그래프 축·단위와 개념을 연결해 통합과학 준비하기"],
        ("high", "math"): ["공통수학의 식 변형과 개념", "실제 선택 과목의 공식 적용과 서술형", "응시 체제에 맞는 기출 오답과 시간 배분"],
        ("high", "english"): ["교과서와 모의고사 문장 구조", "부교재·어법·내신 서술형", "수능 독해 취약 유형과 풀이 순서"],
        ("high", "korean"): ["공통국어의 문학·독서·문법", "선택 과목별 작품 비교와 정보 관계", "응시 과목에 맞는 기출 지문과 오답 근거"],
        ("high", "science"): ["통합과학의 개념 연결과 탐구", "선택 과목의 계산·모형·실험 자료", "실제 응시 체제에 맞춘 자료 해석과 문제 풀이"],
    }
    if set(names) != set(local):
        raise ValueError("도봉구 동 목록 변경: 검토 필요")
    links = []
    for dong in sorted(names):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        alias, guidance = local[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = ('<ul class="schools">' + ''.join(school_li(s) for s in schools) + '</ul>') if schools else '<p>현재 학교 자료에서 이 동 소재 중·고등학교를 확인하지 못했습니다. 실제 학교명과 학년을 기준으로 상담합니다.</p>'
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = ''.join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>현재 학교 진도와 학생 수준에 따라 아래 항목을 상담에서 점검할 수 있습니다. 실제 수업 범위는 학생마다 다릅니다.</p><ul>{notes}</ul><p><a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("기초가 부족한 학생도 상담할 수 있나요?", "최근 오답과 막히는 단원을 알려 주세요. 이전 학년 복습이 필요한지 먼저 확인하는 것이 좋습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 상담에서 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        alias_html = ""
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 필요한 과목과 재학 학교, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
{alias_html}
<h2>{esc(dong)} 소재 중·고등학교와 학습 상담</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없습니다.</p>
<p>{esc(guidance)}</p>
{"".join(sections)}
<h2>학생 수준별 학습 계획</h2><ul><li>기초 보완: 이전 단원의 오답 원인과 기본 개념을 먼저 확인합니다.</li><li>내신 대비: 학교 시험 범위, 서술형과 반복 오답을 중심으로 목표를 정합니다.</li><li>심화 학습: 낯선 조건의 문제와 풀이 근거, 시간 배분을 점검합니다.</li></ul>
<h2>선생님 연결 및 상담 절차</h2><p>학교·학년·과목·희망 시간과 방문 또는 화상 조건을 전달하고, 가능한 수업과 선생님의 지도 범위 및 소통 방식을 확인하세요. 무료 체험 일정과 구체적인 수업료는 상담에서 확인합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">도봉구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def nowon_neighborhoods(region, names, source):
    """노원구 전용: 학교 소재지와 거주지를 구분하는 동별 상담 안내."""
    district, slug = region["sgg"], region["slug"]
    local = {
        "월계동": ("월계동", "광운중·녹천중·월계중·염광중·월계고 등 실제 재학 학교의 시험 범위와 오답을 준비하세요. 특성화고 학생은 전공 교과와 일반 교과의 이수 내용, 진학 목표를 구분해 상담하세요."),
        "공릉동": ("공릉동", "공릉중·태랑중·한천중·한국삼육고·서울동산고 등 학교 자료가 등록되어 있습니다. 고등 영어는 학교 교재와 부교재를 구분하고 어휘·구문·서술형 중 부족한 부분을 확인하세요."),
        "하계동": ("하계동", "불암중·중평중·하계중·대진고·혜성여고 등 실제 학교의 국어 시험 지문과 수행평가 기준을 준비하세요. 경기기계공고 등 특성화고 학생은 실제 이수 과목에 맞춰 학습 목표를 정하세요."),
        "상계동": ("상계동", "노원중·노일중·상계중·수락중·청원중과 여러 고등학교가 등록되어 있습니다. 행정동과 실제 방문 장소를 구분하고 과학은 이수 과목별 실험 자료·그래프·계산 오답을 함께 확인하세요."),
        "중계동": ("중계동", "상명중·을지중·재현중·중계중 및 불암고·상명고·재현고 등 실제 재학 학교와 교과서를 확인하세요. 학원 수업을 병행하는 학생은 이미 배운 단원과 스스로 풀지 못하는 문제를 나누어 과외의 목표를 정하세요."),
    }
    grade_notes = {
        ("middle", "math"): ["정수·유리수 계산과 문자식의 풀이 근거", "연립방정식·일차함수에서 조건을 식과 그래프로 표현하기", "제곱근·이차방정식의 오답을 다시 풀어 고등 과정 준비하기"],
        ("middle", "english"): ["기초 어휘와 문장 성분을 구별하고 짧은 문장 만들기", "교과서 본문을 읽고 문법을 변형 문장에 적용하기", "긴 문장의 주절과 수식어를 구분하고 서술형 답안 작성하기"],
        ("middle", "korean"): ["문단 요약과 중심 내용", "인물·갈등·설명문 구조", "작품 해석과 문법 서술형"],
        ("middle", "science"): ["관찰 기록에서 사실과 해석 구별하기", "실험의 독립·통제 조건과 결과 비교하기", "그래프 축·단위와 개념을 연결해 통합과학 준비하기"],
        ("high", "math"): ["공통수학의 개념을 말로 설명하고 식 변형 오류 찾기", "이수 과목의 조건별 풀이 비교와 서술형 검산", "응시 과목의 기출 오답을 유형별로 구분하고 시간 배분 연습"],
        ("high", "english"): ["교과서와 모의고사 문장 구조", "부교재·어법·내신 서술형", "수능 독해 취약 유형과 풀이 순서"],
        ("high", "korean"): ["공통국어의 문학·독서·문법", "선택 과목별 작품 비교와 정보 관계", "응시 과목에 맞는 기출 지문과 오답 근거"],
        ("high", "science"): ["통합과학의 개념 연결과 탐구", "선택 과목의 계산·모형·실험 자료", "실제 응시 체제에 맞춘 자료 해석과 문제 풀이"],
    }
    if set(names) != set(local):
        raise ValueError("노원구 동 목록 변경: 검토 필요")
    links = []
    for dong in sorted(names):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        alias, guidance = local[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = ('<ul class="schools">' + ''.join(school_li(s) for s in schools) + '</ul>') if schools else '<p>현재 학교 자료에서 이 동 소재 중·고등학교를 확인하지 못했습니다. 실제 학교명과 학년을 기준으로 상담합니다.</p>'
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(dong)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = ''.join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                sections.append(f'<h3 id="{gk}-{sk}">{esc(dong)} {esc(g["name"])} {esc(subject)}과외</h3><p>현재 학교 진도와 학생 수준에 따라 아래 항목을 상담에서 점검할 수 있습니다. 실제 수업 범위는 학생마다 다릅니다.</p><ul>{notes}</ul><p><a href="../../../{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("기초가 부족한 학생도 상담할 수 있나요?", "최근 오답과 막히는 단원을 알려 주세요. 이전 학년 복습이 필요한지 먼저 확인하는 것이 좋습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 상담에서 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        alias_html = ""
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 필요한 과목과 재학 학교, 희망 시간을 알려 주세요. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
{alias_html}
<h2>{esc(dong)} 소재 중·고등학교와 학습 상담</h2>
{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루는 학교와 공식 관계가 없습니다.</p>
<p>{esc(guidance)}</p>
{"".join(sections)}
<h2>학생 수준별 학습 계획</h2><ul><li>기초 보완: 이전 단원의 오답 원인과 기본 개념을 먼저 확인합니다.</li><li>내신 대비: 학교 시험 범위, 서술형과 반복 오답을 중심으로 목표를 정합니다.</li><li>심화 학습: 낯선 조건의 문제와 풀이 근거, 시간 배분을 점검합니다.</li></ul>
<h2>선생님 연결 및 상담 절차</h2><p>학교·학년·과목·희망 시간과 방문 또는 화상 조건을 전달하고, 가능한 수업과 선생님의 지도 범위 및 소통 방식을 확인하세요. 무료 체험 일정과 구체적인 수업료는 상담에서 확인합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">노원구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=ld) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    return f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'

def seongbuk_neighborhoods(region, names, source):
    """성북구 전용. 학교 소재 법정동은 기존 URL 유지, 나머지는 공식 행정동별 안내로 통합."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-성북구":
        raise ValueError("성북구 전용 함수")
    local = {
        "성북동": "동구여중·홍익대부중·홍익대부고·서울동구고 재학생은 일반 교과와 특성화 교과의 이수 내용이 다를 수 있습니다. 시험 범위와 교재를 확인하고 일반 교과 중 필요한 과목을 정하세요.",
        "돈암동": "개운중·고명중·성신여중·성신여고가 등록되어 있습니다. 거주 주소와 재학 학교를 구분하고 학교 프린트와 최근 서술형 감점 문항을 준비하세요.",
        "동소문동4가": "삼선중학교 소재지입니다. 중학생은 학교 시험의 오답과 수행평가 기준을 확인하고, 고등학생은 실제 재학 학교와 이수 과목을 알려 주세요.",
        "삼선동2가": "한성여중·한성여고 소재지입니다. 중3에서 고1로 넘어가는 경우 중학교에서 놓친 단원과 고교 공통 과목을 나누어 진단하세요.",
        "삼선동3가": "경동고등학교 소재지입니다. 고등 내신 준비에서는 실제 시험 범위와 학교 부교재, 모의고사 오답을 구분해 상담하세요. 중학생은 다니는 학교를 별도로 확인합니다.",
        "동선동4가": "고명외식고등학교 소재지입니다. 특성화고 학생은 전공 실습과 일반 교과 시간표를 고려해 학습 목표를 정하고 실제 이수하는 과목의 도움을 요청하세요.",
        "안암동2가": "용문중·용문고 소재지입니다. 학교 이름만으로 시험 난이도를 단정하지 않고 최근 시험지에서 개념 오류와 시간 부족을 구분하는 것이 좋습니다.",
        "정릉동": "고려대부중·북악중·고려대부고·대일외고가 등록되어 있습니다. 일반고와 외고의 이수 과목 및 학습 목표가 다를 수 있으므로 실제 시간표를 기준으로 상담하세요.",
        "길음동": "길음중·계성고 소재지입니다. 학원과 과외를 병행할 때 이미 배운 진도와 혼자 풀기 어려운 문제를 구분하고 과외에서 다룰 범위를 정하세요.",
        "종암동": "서울사대부중·종암중·서울사대부고 소재지입니다. 국어와 영어는 지문 근거, 수학과 과학은 풀이·자료 해석에서 어디에 어려움이 있는지 실제 답안으로 확인하세요.",
        "하월곡동": "숭곡중·서울도시과학기술고 소재지입니다. 특목고의 실제 이수 과목이나 전공 관련 과목과 일반 교과를 구분하여 필요한 지도 범위를 상담하세요.",
        "상월곡동": "월곡중학교 소재지입니다. 중학생은 실험 기록, 그래프와 단위 등 과학 자료를 읽는 과정과 학교 수업 진도를 점검하고, 고등학생은 재학 학교를 확인하세요.",
        "장위동": "남대문중·장위중 소재지입니다. 중3은 학교 시험 준비와 고등 공통 과목에 필요한 기초 복습을 분리하고, 고등학생은 실제 교재와 학교 시험 범위를 준비하세요.",
        "석관동": "석관중·석관고 소재지입니다. 고등 수학은 이수 과목과 모의고사 오답을, 영어는 교과서와 외부 지문을 나누어 준비하면 상담 목표를 정하기 쉽습니다.",
    }
    # 서울시 자치구별 동 현황: https://www.seoul.go.kr/seoul/autonomy_sub.do
    # 행정동 관할 관계는 학교 배정이나 통학권을 뜻하지 않는다.
    groups = [
        ("성북동", ("성북동1가", "동소문동1가"), ("성북동", "동소문동4가"), "중·고등학교가 있는 법정동과 거주 법정동을 구분하세요. 중학교 시험 자료와 고교 교재를 확인한 뒤 필요한 학년의 지도를 상담할 수 있습니다."),
        ("삼선동", ("삼선동1가", "삼선동4가", "삼선동5가", "동소문동2가", "동소문동3가", "동소문동5가"), ("삼선동2가", "삼선동3가", "돈암동"), "한성여중·한성여고·경동고 등이 등록된 관련 법정동 안내를 참고하되, 실제 재학 학교의 내신 범위와 수행평가 기준을 준비하세요."),
        ("동선동", ("동선동1가", "동선동2가", "동선동3가", "동선동5가", "동소문동6가", "동소문동7가"), ("동선동4가", "돈암동"), "특성화고와 일반 중·고등학교의 이수 과목이 다를 수 있습니다. 학교명, 교과서, 학습 목표 및 가능한 수업 시간을 함께 알려 주세요."),
        ("안암동", ("안암동1가", "안암동3가", "안암동4가", "안암동5가"), ("안암동2가",), "용문중·용문고 소재 법정동 안내를 참고할 수 있습니다. 과외는 대학 인근이라는 이유만으로 선생님 경력이나 방문 가능 여부를 단정하지 않고 필요한 과목의 지도 조건을 확인하세요."),
        ("보문동", tuple(f"보문동{i}가" for i in range(1, 8)), (), "현재 학교 데이터에는 보문동1~7가 소재 중·고등학교가 없습니다. 다른 법정동이나 다른 구 학교에 다니는 학생도 실제 학교와 학년을 기준으로 상담하며, 학교 배정이나 선생님 거주지는 추정하지 않습니다."),
    ]
    covered = [dong for _, missing, _, _ in groups for dong in missing]
    actual_school_dongs = {s["dong"] for s in region["schools"]}
    if (set(local) != actual_school_dongs or len(covered) != len(set(covered))
            or set(covered) & set(local) or set(names) != set(local) | set(covered)):
        raise ValueError("성북구 법정동·학교 소재지 변경: 검토 필요")
    grade_notes = {
        ("middle", "math"): ("정수와 문자식에서 계산 및 식 세우기", "연립방정식·함수·도형의 풀이 근거", "제곱근·이차방정식 오답과 고등 과정 연결"),
        ("middle", "english"): ("기초 어휘와 문장 성분", "교과서 문법을 변형 문장에 적용", "긴 문장 구조와 서술형 답안"),
        ("middle", "korean"): ("문단 요약과 핵심 근거", "인물·갈등과 설명문 구조", "문법과 작품 해석을 서술형으로 정리"),
        ("middle", "science"): ("관찰 사실과 개념 구분", "실험 조건·결과를 비교하여 설명", "그래프·단위·계산과 통합과학 준비"),
        ("high", "math"): ("공통수학의 개념과 식 변형", "이수 과목에 맞는 조건별 풀이", "응시 과목 기출 오답과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사의 문장 구조", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 풀이 순서"),
        ("high", "korean"): ("공통국어 문학·독서·문법", "실제 선택 과목의 작품·지문 비교", "응시 과목에 맞는 기출 지문과 근거"),
        ("high", "science"): ("통합과학의 개념과 탐구 자료", "이수 과목별 실험·모형·계산", "응시 체제에 맞는 자료 해석과 오답"),
    }

    def subject_sections(label, depth):
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                prefix = "../" * depth
                sections.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(subject)}과외</h3><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        return "".join(sections)

    links = []
    for dong in sorted(local):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = '<ul class="schools">' + "".join(school_li(s) for s in schools) + '</ul>'
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2>{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준이며 학교 배정이나 과외나루와의 공식 관계를 의미하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{subject_sections(dong, 3)}
<h2>학생 수준에 따라 무엇부터 확인할까요?</h2><ul><li>기초: 이전 단원의 개념과 오답 원인</li><li>내신: 재학 학교 시험 범위·수행평가와 서술형</li><li>심화: 낯선 조건의 문제, 풀이 근거와 시간 관리</li></ul>
<h2>방문·화상과외 및 선생님 상담</h2><p>학교·학년·과목·희망 시간과 수업 방식을 전달하고, 가능한 선생님의 지도 범위와 설명 방식, 과제 관리 및 소통 조건을 확인하세요. 실제 수업 계획은 학생의 수준과 이수 과정에 따라 조정합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">성북구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    grouped = []
    for admin, missing, related, guidance in groups:
        names_text = " · ".join(missing)
        related_links = " · ".join(f'<a href="{urllib.parse.quote(dong)}/">{esc(dong)} 과외 안내</a>' for dong in related)
        related_html = f'<p>관련 법정동 안내: {related_links}</p>' if related_links else ""
        grouped.append(f'<h3>{esc(admin)} 행정동 관할 법정동 과외 상담</h3><p>{esc(names_text)}</p><p>{esc(guidance)}</p>{related_html}')
    group_faq = [
        ("학교가 없는 법정동에 살아도 상담할 수 있나요?", "재학 학교와 거주지를 구분하여 상담하며, 방문 가능 여부와 화상 수업 조건을 확인합니다."),
        ("방문과외 비용과 화상과외 비용은 어떻게 비교하나요?", "학년, 과목, 주당 횟수, 회당 시간과 월 수업 횟수를 같은 기준으로 비교하세요. 실제 비용은 상담에서 확인합니다."),
        ("무료 체험 때 무엇을 확인하나요?", "학생이 질문하기 편한지, 설명을 이해할 수 있는지, 필요한 단원과 지도 범위가 맞는지 확인하세요."),
    ]
    return (f'<h2>{esc(district)} 39개 법정동 과외 상담</h2><p>학교 소재 법정동 14곳의 상세 안내와 학교 소재 자료가 없는 25곳의 행정동별 상담 안내입니다.</p><ul class="schools">{"".join(links)}</ul>'
            + '<h2>학교 소재 자료가 없는 법정동 거주 학생 안내</h2><p class="note">행정동 관할은 <a href="https://www.seoul.go.kr/seoul/autonomy_sub.do">서울시 자치구별 동 현황</a>을 기준으로 묶었습니다. 학교 배정이나 통학권을 뜻하지 않습니다.</p>'
            + "".join(grouped) + '<p>위 25개 법정동의 중학생·고등학생 모두 아래 8개 과목·학년별 안내를 참고할 수 있습니다. 실제 수업은 학교와 학생 수준에 맞게 상담합니다.</p>'
            + subject_sections("성북구", 2) + '<h2>성북구 과외 자주 묻는 질문</h2>' + faq_html(group_faq) + '<p><a class="btn btn--primary" href="../../contact/">방문 가능 시간과 무료 체험 문의</a></p>')

def jongno_neighborhoods(region, names, source):
    """종로구 전용. 학교 소재 법정동은 기존 URL 유지, 나머지는 공식 행정동별 안내로 통합."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-종로구":
        raise ValueError("종로구 전용 함수")
    local = {
    "혜화동": "중·고등학교가 함께 등록된 지역입니다. 학생이 실제 다니는 학교의 시험 범위와 학년을 먼저 확인하고, 학교별 지도 가능 여부는 상담으로 구분하세요.",
    "행촌동": "중학교와 고등학교가 모두 등록되어 있습니다. 중3에서 고1로 이동할 때는 이전 오답과 새로 이수하는 과목을 구분해 계획을 세우세요.",
    "송현동": "덕성여자중학교 소재지입니다. 중학생은 서술형과 수행평가 자료를 준비하고 고등학생은 실제 재학 학교의 내신 교재를 확인하세요.",
    "누상동": "배화여자중학교 소재지입니다. 중학생에게는 최근 시험지의 지문 독해와 개념 이해가 출발점이고, 고등학생은 학교명과 선택 과목을 따로 확인해야 합니다.",
    "홍지동": "중·고등학교가 함께 있는 법정동입니다. 같은 학교법인 여부와 무관하게 실제 교과서, 수행평가 기준, 과목별 시험범위를 별도로 확인하세요.",
    "동숭동": "서울대학교사범대학부설여자중학교 소재지입니다. 중학교 교과서·수업 자료를 바탕으로 상담하고 고등학생은 다른 소재지 재학 학교를 확인하세요.",
    "계동": "중학교와 여러 고등학교가 있는 지역입니다. 일반 교과와 학교별 교육과정 차이를 확인해 해당 학생이 실제 이수하는 과목부터 계획하세요.",
    "청운동": "중학교 및 고등학교가 등록되어 있습니다. 학년과 학교를 바탕으로 기초 오답·내신 서술형·고등 모의고사를 구분해 상담하세요.",
    "안국동": "덕성여자고등학교 소재지입니다. 고등학생은 교과서 및 실제 선택 과목을 확인하고, 중학생은 다니는 학교에 따라 시험범위를 따로 살펴야 합니다.",
    "누하동": "배화여자고등학교 소재지입니다. 실제 이수 과목과 학교 부교재를 준비하면 고등 과외의 범위를 정하기 쉽고, 중학생은 재학 중학교를 확인해야 합니다.",
    "명륜1가": "서울국제고등학교 소재지입니다. 학교명만으로 수업 범위나 입시 성적을 추정하지 않고 학생의 실제 이수 과목, 교재, 상담 목표를 확인합니다.",
    "평창동": "서울예술고등학교 소재지입니다. 예술 교과와 일반 교과의 수업 일정이 다를 수 있어 희망 과목과 시간표를 분리해 확인하세요.",
    "창신동": "서일문화예술고등학교 소재지입니다. 학년과 실제 일반 교과 이수 여부를 확인하여 수학·영어·국어·과학 중 필요한 과목만 상담하세요."
}
    # 서울시 자치구별 동 현황: https://www.seoul.go.kr/seoul/autonomy_sub.do
    # 행정동 관할 관계는 학교 배정이나 통학권을 뜻하지 않는다.
    groups = [
    [
        "청운효자동",
        [
            "신교동",
            "궁정동",
            "세종로",
            "효자동",
            "창성동",
            "통인동",
            "옥인동"
        ],
        [
            "청운동",
            "누상동",
            "누하동"
        ],
        "청운·누상·누하 등에서 거주지는 법정동으로, 실제 학습 목표는 재학 학교와 학년으로 확인합니다."
    ],
    [
        "사직동",
        [
            "사직동",
            "체부동",
            "필운동",
            "내자동",
            "통의동",
            "적선동",
            "도렴동",
            "당주동",
            "내수동",
            "신문로1가",
            "신문로2가"
        ],
        [],
        "사직·신문로 생활권에서는 거주지와 학교 소재지가 다를 수 있어 통학권이나 방문 가능 여부를 추정하지 않습니다."
    ],
    [
        "삼청동",
        [
            "삼청동",
            "팔판동",
            "소격동",
            "화동",
            "사간동"
        ],
        [
            "안국동",
            "송현동"
        ],
        "삼청·안국·송현 생활권의 학생은 실제 재학 학교 교재와 최근 시험 오답을 준비해 주세요."
    ],
    [
        "부암동",
        [
            "부암동",
            "신영동"
        ],
        [
            "홍지동"
        ],
        "부암·홍지·신영 생활권에서 중등과 고등 지도 조건은 과목과 희망 시간대별로 별도 확인합니다."
    ],
    [
        "평창동",
        [
            "구기동"
        ],
        [
            "평창동"
        ],
        "평창·구기 생활권 학생은 고등학교 유형이나 거주 주소보다 실제 이수 과목을 기준으로 상담합니다."
    ],
    [
        "무악동",
        [
            "무악동"
        ],
        [],
        "무악동 소재 학교가 별도 등록되지 않아도 거주 학생은 재학 학교 정보를 바탕으로 상담할 수 있습니다."
    ],
    [
        "교남동",
        [
            "교남동",
            "평동",
            "송월동",
            "홍파동",
            "교북동"
        ],
        [
            "행촌동"
        ],
        "교남·행촌 생활권에서는 시험 준비와 학년 전환을 구분하고 학생의 최근 답안을 우선 확인합니다."
    ],
    [
        "가회동",
        [
            "가회동",
            "재동",
            "원서동"
        ],
        [
            "계동"
        ],
        "가회·계동·원서 생활권에서는 학교별 교육과정에 따라 어떤 과목을 지도받을지 확인합니다."
    ],
    [
        "종로1·2·3·4가동",
        [
            "종로1가",
            "종로2가",
            "종로3가",
            "종로4가",
            "청진동",
            "서린동",
            "수송동",
            "중학동",
            "공평동",
            "관훈동",
            "견지동",
            "권농동",
            "운니동",
            "익선동",
            "경운동",
            "관철동",
            "인사동",
            "낙원동",
            "와룡동",
            "훈정동",
            "묘동",
            "봉익동",
            "돈의동",
            "장사동",
            "관수동",
            "인의동",
            "예지동",
            "원남동"
        ],
        [],
        "종로 도심의 여러 법정동에서 거주하는 학생은 학교가 다른 법정동에 있어도 실제 학교 자료로 상담합니다."
    ],
    [
        "종로5·6가동",
        [
            "종로5가",
            "종로6가",
            "효제동",
            "연지동",
            "충신동"
        ],
        [],
        "종로5·6가 및 효제·연지·충신 생활권은 학교 시험 일정과 학생의 과목별 기초 수준을 확인합니다."
    ],
    [
        "이화동",
        [
            "이화동",
            "연건동"
        ],
        [
            "동숭동"
        ],
        "이화·연건·동숭 생활권은 국어 독해와 과학 탐구 자료 등 과목별 어려움을 최근 답안으로 파악하세요."
    ],
    [
        "혜화동",
        [
            "명륜2가",
            "명륜3가",
            "명륜4가"
        ],
        [
            "혜화동",
            "명륜1가"
        ],
        "혜화·명륜 생활권에서 학교 소재지와 학생이 실제 다니는 학교는 서로 다를 수 있습니다."
    ],
    [
        "창신1·2·3동",
        [],
        [
            "창신동"
        ],
        "창신동의 중학생과 고등학생은 재학 학교·학년·희망 시간대를 개별 확인합니다."
    ],
    [
        "숭인1·2동",
        [
            "숭인동"
        ],
        [],
        "숭인동은 해당 법정동에 등록된 중·고등학교가 없더라도 다른 소재지 학교 재학생의 상담을 안내합니다."
    ]
]
    covered = [dong for _, missing, _, _ in groups for dong in missing]
    actual_school_dongs = {s["dong"] for s in region["schools"]}
    if (set(local) != actual_school_dongs or len(covered) != len(set(covered))
            or set(covered) & set(local) or set(names) != set(local) | set(covered)):
        raise ValueError("종로구 법정동·학교 소재지 변경: 검토 필요")
    grade_notes = {
        ("middle", "math"): ("정수와 문자식에서 계산 및 식 세우기", "연립방정식·함수·도형의 풀이 근거", "제곱근·이차방정식 오답과 고등 과정 연결"),
        ("middle", "english"): ("기초 어휘와 문장 성분", "교과서 문법을 변형 문장에 적용", "긴 문장 구조와 서술형 답안"),
        ("middle", "korean"): ("문단 요약과 핵심 근거", "인물·갈등과 설명문 구조", "문법과 작품 해석을 서술형으로 정리"),
        ("middle", "science"): ("관찰 사실과 개념 구분", "실험 조건·결과를 비교하여 설명", "그래프·단위·계산과 통합과학 준비"),
        ("high", "math"): ("공통수학의 개념과 식 변형", "이수 과목에 맞는 조건별 풀이", "응시 과목 기출 오답과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사의 문장 구조", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 풀이 순서"),
        ("high", "korean"): ("공통국어 문학·독서·문법", "실제 선택 과목의 작품·지문 비교", "응시 과목에 맞는 기출 지문과 근거"),
        ("high", "science"): ("통합과학의 개념과 탐구 자료", "이수 과목별 실험·모형·계산", "응시 체제에 맞는 자료 해석과 오답"),
    }

    def subject_sections(label, depth):
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                prefix = "../" * depth
                sections.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(subject)}과외</h3><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        return "".join(sections)

    links = []
    for dong in sorted(local):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = '<ul class="schools">' + "".join(school_li(s) for s in schools) + '</ul>'
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2>{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준이며 학교 배정이나 과외나루와의 공식 관계를 의미하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{subject_sections(dong, 3)}
<h2>학생 수준에 따라 무엇부터 확인할까요?</h2><ul><li>기초: 이전 단원의 개념과 오답 원인</li><li>내신: 재학 학교 시험 범위·수행평가와 서술형</li><li>심화: 낯선 조건의 문제, 풀이 근거와 시간 관리</li></ul>
<h2>방문·화상과외 및 선생님 상담</h2><p>학교·학년·과목·희망 시간과 수업 방식을 전달하고, 가능한 선생님의 지도 범위와 설명 방식, 과제 관리 및 소통 조건을 확인하세요. 실제 수업 계획은 학생의 수준과 이수 과정에 따라 조정합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">종로구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    grouped = []
    for admin, missing, related, guidance in groups:
        names_text = " · ".join(missing)
        related_links = " · ".join(f'<a href="{urllib.parse.quote(dong)}/">{esc(dong)} 과외 안내</a>' for dong in related)
        related_html = f'<p>관련 법정동 안내: {related_links}</p>' if related_links else ""
        grouped.append(f'<h3>{esc(admin)} 행정동 관할 법정동 과외 상담</h3><p>{esc(names_text)}</p><p>{esc(guidance)}</p>{related_html}')
    group_faq = [
        ("학교가 없는 법정동에 살아도 상담할 수 있나요?", "재학 학교와 거주지를 구분하여 상담하며, 방문 가능 여부와 화상 수업 조건을 확인합니다."),
        ("방문과외 비용과 화상과외 비용은 어떻게 비교하나요?", "학년, 과목, 주당 횟수, 회당 시간과 월 수업 횟수를 같은 기준으로 비교하세요. 실제 비용은 상담에서 확인합니다."),
        ("무료 체험 때 무엇을 확인하나요?", "학생이 질문하기 편한지, 설명을 이해할 수 있는지, 필요한 단원과 지도 범위가 맞는지 확인하세요."),
    ]
    return (f'<h2>{esc(district)} 87개 법정동 과외 상담</h2><p>학교 소재 법정동 13곳의 상세 안내와 학교 소재 자료가 없는 74곳의 행정동별 상담 안내입니다.</p><ul class="schools">{"".join(links)}</ul>'
            + '<h2>학교 소재 자료가 없는 법정동 거주 학생 안내</h2><p class="note">행정동 관할은 <a href="https://www.seoul.go.kr/seoul/autonomy_sub.do">서울시 자치구별 동 현황</a>을 기준으로 묶었습니다. 학교 배정이나 통학권을 뜻하지 않습니다.</p>'
            + "".join(grouped) + '<p>위 74개 법정동의 중학생·고등학생 모두 아래 8개 과목·학년별 안내를 참고할 수 있습니다. 실제 수업은 학교와 학생 수준에 맞게 상담합니다.</p>'
            + subject_sections("종로구", 2) + '<h2>종로구 과외 자주 묻는 질문</h2>' + faq_html(group_faq) + '<p><a class="btn btn--primary" href="../../contact/">방문 가능 시간과 무료 체험 문의</a></p>')

def jung_neighborhoods(region, names, source):
    """중구 전용. 학교 소재 법정동은 기존 URL 유지, 나머지는 공식 행정동별 안내로 통합."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-중구":
        raise ValueError("중구 전용 함수")
    local = {
    "신당동": "중학교·고등학교가 여러 곳 등록된 동입니다. 학교마다 교육과정이 다를 수 있으므로 학교명, 실제 이수 과목, 시험 범위를 구체적으로 확인하세요.",
    "인현동2가": "덕수중학교가 등록된 법정동입니다. 중학교 서술형과 수행평가 자료를 준비하고 고등학생은 실제 재학 학교를 별도로 확인하세요.",
    "정동": "창덕여자중학교와 이화여자고등학교가 등록되어 있습니다. 중등과 고등 교육과정을 나누어 최근 오답과 시험 교재를 확인하세요.",
    "만리동2가": "환일중학교 소재 법정동으로 등록되어 있습니다. 중학생은 기초 개념과 오답을 우선 확인하고 고등학생은 학교명을 별도로 알려 주세요.",
    "예장동": "리라아트고등학교가 등록되어 있습니다. 특성화 교과와 일반 교과의 구분 및 실제 시간표를 확인해 과외 목표를 정하세요.",
    "중림동": "서울의료보건고등학교가 등록되어 있습니다. 일반 교과에서 지원이 필요한 과목이 무엇인지 실제 학교 교육과정과 시험 범위를 확인하세요.",
    "흥인동": "성동공업고등학교가 등록되어 있습니다. 학생이 이수하는 일반 교과와 학년을 기준으로 수업 목표를 상담하세요.",
    "순화동": "이화여자외국어고등학교가 등록되어 있습니다. 외국어계열 학습과 일반 교과의 시험 범위를 구별하고 실제 필요한 교과를 상담하세요."
}
    # 서울시 자치구별 동 현황: https://www.seoul.go.kr/seoul/autonomy_sub.do
    # 행정동 관할 관계는 학교 배정이나 통학권을 뜻하지 않는다.
    groups = [
    [
        "소공동",
        [
            "소공동",
            "북창동",
            "태평로2가",
            "남대문로2가",
            "남대문로3가",
            "남대문로4가",
            "서소문동",
            "의주로1가",
            "충정로1가",
            "봉래동1가"
        ],
        [
            "정동",
            "순화동"
        ],
        "소공·서소문·정동·순화 생활권은 학생이 실제 다니는 학교의 시험 범위와 수준을 기준으로 과외를 상담합니다."
    ],
    [
        "회현동",
        [
            "회현동1가",
            "회현동2가",
            "남창동",
            "남대문로5가",
            "봉래동2가",
            "충무로1가"
        ],
        [],
        "회현·남창 생활권의 거주지와 학교 소재지는 다를 수 있으므로 방문 가능 여부를 주소만으로 단정하지 않습니다."
    ],
    [
        "명동",
        [
            "명동1가",
            "명동2가",
            "충무로2가",
            "저동1가",
            "남산동1가",
            "남산동2가",
            "남산동3가",
            "태평로1가",
            "무교동",
            "다동",
            "을지로1가",
            "을지로2가",
            "삼각동",
            "남대문로1가",
            "수하동",
            "장교동",
            "수표동",
            "회현동3가"
        ],
        [],
        "명동·시청 일대 주소는 작은 법정동이 많습니다. 학생의 재학 학교와 과목별 현재 수준을 함께 확인해 주세요."
    ],
    [
        "필동",
        [
            "필동1가",
            "필동2가",
            "필동3가",
            "남학동",
            "주자동",
            "충무로3가",
            "충무로4가",
            "충무로5가",
            "묵정동"
        ],
        [
            "예장동"
        ],
        "필동·예장 생활권은 학교별 일반 교과와 특성화 교과의 이수 차이를 확인하고 실제 필요한 과목을 우선 선택하세요."
    ],
    [
        "장충동",
        [
            "장충동1가",
            "장충동2가"
        ],
        [],
        "장충 생활권 학생은 시험 날짜와 서술형·탐구 자료를 준비하여 중등과 고등 과외 목표를 구분하세요."
    ],
    [
        "광희동",
        [
            "광희동1가",
            "광희동2가",
            "쌍림동",
            "을지로6가",
            "을지로7가",
            "예관동",
            "오장동"
        ],
        [
            "인현동2가"
        ],
        "광희·인현 생활권은 재학 학교의 부교재와 최근 시험지를 확인하고 방문 수업 가능 요일을 별도 상담합니다."
    ],
    [
        "을지로동",
        [
            "을지로3가",
            "을지로4가",
            "을지로5가",
            "주교동",
            "방산동",
            "입정동",
            "산림동",
            "초동",
            "인현동1가",
            "저동2가"
        ],
        [],
        "을지로 일대 법정동 거주자는 학교 소재지 대신 학교명·학년·시험 목표를 기준으로 수업 범위를 정하세요."
    ],
    [
        "신당동·다산동·약수동·청구동·신당5동·동화동",
        [
            "무학동"
        ],
        [
            "신당동",
            "흥인동"
        ],
        "신당동은 여러 행정동이 나뉘어도 같은 법정동 이름을 사용합니다. 중학생·고등학생의 재학 학교와 개별 학년을 분리해 확인합니다."
    ],
    [
        "황학동",
        [
            "황학동"
        ],
        [],
        "황학동 거주 학생도 다른 법정동 소재 학교에 다닐 수 있습니다. 실제 학교 기준으로 수업을 상담하세요."
    ],
    [
        "중림동",
        [
            "의주로2가",
            "만리동1가"
        ],
        [
            "중림동",
            "만리동2가"
        ],
        "중림·만리 생활권에서는 거주 법정동과 학교의 실제 주소를 구별하고 시험 자료를 바탕으로 학습 계획을 세웁니다."
    ]
]
    covered = [dong for _, missing, _, _ in groups for dong in missing]
    actual_school_dongs = {s["dong"] for s in region["schools"] if s["dong"] in names}
    # 학교 원본에는 법정동 미기재 2건, 중구 법정동 목록 밖 표기 1건이 있어 이 3건은 동 상세 URL 생성에서 제외합니다.
    if (set(local) != actual_school_dongs or len(covered) != len(set(covered))
            or set(covered) & set(local) or set(names) != set(local) | set(covered)):
        raise ValueError("중구 법정동·학교 소재지 변경: 검토 필요")
    grade_notes = {
        ("middle", "math"): ("정수와 문자식에서 계산 및 식 세우기", "연립방정식·함수·도형의 풀이 근거", "제곱근·이차방정식 오답과 고등 과정 연결"),
        ("middle", "english"): ("기초 어휘와 문장 성분", "교과서 문법을 변형 문장에 적용", "긴 문장 구조와 서술형 답안"),
        ("middle", "korean"): ("문단 요약과 핵심 근거", "인물·갈등과 설명문 구조", "문법과 작품 해석을 서술형으로 정리"),
        ("middle", "science"): ("관찰 사실과 개념 구분", "실험 조건·결과를 비교하여 설명", "그래프·단위·계산과 통합과학 준비"),
        ("high", "math"): ("공통수학의 개념과 식 변형", "이수 과목에 맞는 조건별 풀이", "응시 과목 기출 오답과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사의 문장 구조", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 풀이 순서"),
        ("high", "korean"): ("공통국어 문학·독서·문법", "실제 선택 과목의 작품·지문 비교", "응시 과목에 맞는 기출 지문과 근거"),
        ("high", "science"): ("통합과학의 개념과 탐구 자료", "이수 과목별 실험·모형·계산", "응시 체제에 맞는 자료 해석과 오답"),
    }

    def subject_sections(label, depth):
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                prefix = "../" * depth
                sections.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(subject)}과외</h3><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        return "".join(sections)

    links = []
    for dong in sorted(local):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = '<ul class="schools">' + "".join(school_li(s) for s in schools) + '</ul>'
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2>{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준이며 학교 배정이나 과외나루와의 공식 관계를 의미하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{subject_sections(dong, 3)}
<h2>학생 수준에 따라 무엇부터 확인할까요?</h2><ul><li>기초: 이전 단원의 개념과 오답 원인</li><li>내신: 재학 학교 시험 범위·수행평가와 서술형</li><li>심화: 낯선 조건의 문제, 풀이 근거와 시간 관리</li></ul>
<h2>방문·화상과외 및 선생님 상담</h2><p>학교·학년·과목·희망 시간과 수업 방식을 전달하고, 가능한 선생님의 지도 범위와 설명 방식, 과제 관리 및 소통 조건을 확인하세요. 실제 수업 계획은 학생의 수준과 이수 과정에 따라 조정합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">중구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    grouped = []
    for admin, missing, related, guidance in groups:
        names_text = " · ".join(missing)
        related_links = " · ".join(f'<a href="{urllib.parse.quote(dong)}/">{esc(dong)} 과외 안내</a>' for dong in related)
        related_html = f'<p>관련 법정동 안내: {related_links}</p>' if related_links else ""
        grouped.append(f'<h3>{esc(admin)} 행정동 관할 법정동 과외 상담</h3><p>{esc(names_text)}</p><p>{esc(guidance)}</p>{related_html}')
    group_faq = [
        ("학교가 없는 법정동에 살아도 상담할 수 있나요?", "재학 학교와 거주지를 구분하여 상담하며, 방문 가능 여부와 화상 수업 조건을 확인합니다."),
        ("방문과외 비용과 화상과외 비용은 어떻게 비교하나요?", "학년, 과목, 주당 횟수, 회당 시간과 월 수업 횟수를 같은 기준으로 비교하세요. 실제 비용은 상담에서 확인합니다."),
        ("무료 체험 때 무엇을 확인하나요?", "학생이 질문하기 편한지, 설명을 이해할 수 있는지, 필요한 단원과 지도 범위가 맞는지 확인하세요."),
    ]
    return (f'<h2>{esc(district)} 74개 법정동 과외 상담</h2><p>학교 소재 법정동 8곳의 상세 안내와 학교 소재 자료가 없는 66곳의 행정동별 상담 안내입니다.</p><ul class="schools">{"".join(links)}</ul>'
            + '<h2>학교 소재지 상세 안내가 없는 법정동 거주 학생 안내</h2><p class="note">행정동 관할은 <a href="https://www.seoul.go.kr/seoul/autonomy_sub.do">서울시 자치구별 동 현황</a>을 기준으로 묶었습니다. 학교 배정이나 통학권을 뜻하지 않습니다.</p>'
            + "".join(grouped) + '<p>위 66개 법정동의 중학생·고등학생 모두 아래 8개 과목·학년별 안내를 참고할 수 있습니다. 실제 수업은 학교와 학생 수준에 맞게 상담합니다.</p>'
            + subject_sections("중구", 2) + '<h2>중구 과외 자주 묻는 질문</h2>' + faq_html(group_faq) + '<p><a class="btn btn--primary" href="../../contact/">방문 가능 시간과 무료 체험 문의</a></p>')

def yongsan_neighborhoods(region, names, source):
    """용산구 전용. 학교 소재 법정동은 기존 URL 유지, 나머지는 공식 행정동별 안내로 통합."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-용산구":
        raise ValueError("용산구 전용 함수")
    local = {
    "서계동": "배문중학교·배문고등학교가 등록되어 있습니다. 중등 과정의 기초 오답과 고등 과정의 실제 이수 과목을 나누어 준비하세요.",
    "용산동2가": "보성여중·용산중·보성여고·용산고가 등록된 법정동입니다. 학교 소재지와 실제 재학 학교를 구분하고 학교별 교재·시험 범위를 확인하세요.",
    "청파동3가": "선린중·신광여중·선린인터넷고·신광여고가 등록되어 있습니다. 고등학교 유형에 따라 실제 이수 교과가 다를 수 있어 학생의 시간표를 확인하세요.",
    "원효로4가": "성심여자중학교·성심여자고등학교 소재지입니다. 중3에서 고1로 진학할 때 학년별 공통 기초와 고교 과목을 구분해 상담하세요.",
    "보광동": "오산중학교·오산고등학교가 등록되어 있습니다. 재학 학교의 내신 서술형 자료와 최근 오답으로 과목별 부족한 개념을 확인하세요.",
    "이촌동": "용강중학교·중경고등학교가 등록된 지역입니다. 중학생 국어는 지문 근거와 서술형을, 고등 과목은 학교 시험 범위와 응시 체제를 확인하세요.",
    "서빙고동": "한강중학교가 등록된 법정동입니다. 중등 학생은 교과서와 수행평가 기준을 준비하고 고등학생은 실제 재학 고등학교를 알려 주세요.",
    "이태원동": "서울디지텍고등학교가 등록되어 있습니다. 전공 관련 수업과 일반 교과의 학습 목표를 나누어 실제 지원이 필요한 과목을 확인하세요.",
    "한강로3가": "용산철도고등학교가 등록되어 있습니다. 학생의 실제 이수 과목과 학교 교재를 확인하고 중학생은 재학 중학교에 맞춰 별도로 상담하세요."
}
    # 서울시 자치구별 동 현황: https://www.seoul.go.kr/seoul/autonomy_sub.do
    # 행정동 관할 관계는 학교 배정이나 통학권을 뜻하지 않는다.
    groups = [
    [
        "후암동",
        [
            "후암동"
        ],
        [],
        "후암동 거주 중학생·고등학생은 학교 소재지 대신 실제 학교·학년·희망 과목을 알려 주세요."
    ],
    [
        "용산2가동",
        [
            "용산동4가"
        ],
        [
            "용산동2가"
        ],
        "용산동2가·4가 생활권은 거주 법정동과 재학 학교를 구분하고 중등·고등 시험 범위를 따로 확인합니다."
    ],
    [
        "남영동",
        [
            "갈월동",
            "남영동",
            "동자동",
            "용산동1가"
        ],
        [],
        "남영·갈월·동자 생활권은 재학 학교의 교과서와 최근 오답 자료를 기준으로 학습 범위를 정하세요."
    ],
    [
        "청파동",
        [
            "청파동1가",
            "청파동2가"
        ],
        [
            "청파동3가",
            "서계동"
        ],
        "청파·서계 생활권에는 다양한 학교 유형이 있을 수 있어 실제 이수 과목과 수업 목표를 확인하는 것이 좋습니다."
    ],
    [
        "원효로1동",
        [
            "원효로1가",
            "원효로2가",
            "문배동",
            "신계동"
        ],
        [],
        "원효로1가·2가와 문배·신계 생활권은 학년별 기초 진단, 서술형 및 수행평가 준비를 구분합니다."
    ],
    [
        "원효로2동",
        [
            "원효로3가",
            "신창동",
            "산천동",
            "청암동"
        ],
        [
            "원효로4가"
        ],
        "원효로3가·4가와 신창·산천·청암 생활권은 학교가 어느 법정동에 있는지보다 실제 교육과정과 학생 수준을 먼저 확인합니다."
    ],
    [
        "효창동",
        [
            "효창동"
        ],
        [],
        "효창동 거주 학생은 다른 법정동 소재 학교에 다녀도 학년과 실제 재학 학교 기준으로 상담할 수 있습니다."
    ],
    [
        "용문동",
        [
            "용문동",
            "도원동"
        ],
        [],
        "용문·도원 생활권은 시험 시기와 희망하는 학습 목표를 구체적으로 알려 주면 상담 범위를 정하기 좋습니다."
    ],
    [
        "한강로동",
        [
            "한강로1가",
            "한강로2가",
            "용산동3가",
            "용산동5가"
        ],
        [
            "한강로3가"
        ],
        "한강로·용산동 일부 지역의 학생은 중학교 시험 자료와 고등학교 이수 과목을 구분해 상담합니다."
    ],
    [
        "이촌1·2동",
        [],
        [
            "이촌동"
        ],
        "이촌동은 중학교와 고등학교가 등록되어 있으며 중등 국어부터 고등 과학까지 실제 학년·과목을 바탕으로 상담합니다."
    ],
    [
        "이태원1·2동",
        [],
        [
            "이태원동"
        ],
        "이태원동은 학교 유형과 무관하게 학생이 실제 수강하는 일반 교과의 목표를 확인합니다."
    ],
    [
        "한남동",
        [
            "한남동"
        ],
        [],
        "한남동에는 현재 저장소의 해당 법정동 소재 중·고등학교 자료가 없습니다. 다니는 학교와 학년을 알려 주세요."
    ],
    [
        "서빙고동",
        [
            "동빙고동",
            "주성동",
            "용산동6가"
        ],
        [
            "서빙고동"
        ],
        "서빙고·동빙고·주성 생활권에서는 거주지와 재학 학교가 다를 수 있으므로 방문과외 가능 여부를 상담에서 확인합니다."
    ],
    [
        "보광동",
        [],
        [
            "보광동"
        ],
        "보광동은 중학교·고등학교가 함께 등록되어 있어 학생의 학년과 과목별 목표를 분리해서 확인하세요."
    ]
]
    covered = [dong for _, missing, _, _ in groups for dong in missing]
    actual_school_dongs = {s["dong"] for s in region["schools"]}
    if (set(local) != actual_school_dongs or len(covered) != len(set(covered))
            or set(covered) & set(local) or set(names) != set(local) | set(covered)):
        raise ValueError("용산구 법정동·학교 소재지 변경: 검토 필요")
    grade_notes = {
        ("middle", "math"): ("정수와 문자식에서 계산 및 식 세우기", "연립방정식·함수·도형의 풀이 근거", "제곱근·이차방정식 오답과 고등 과정 연결"),
        ("middle", "english"): ("기초 어휘와 문장 성분", "교과서 문법을 변형 문장에 적용", "긴 문장 구조와 서술형 답안"),
        ("middle", "korean"): ("문단 요약과 핵심 근거", "인물·갈등과 설명문 구조", "문법과 작품 해석을 서술형으로 정리"),
        ("middle", "science"): ("관찰 사실과 개념 구분", "실험 조건·결과를 비교하여 설명", "그래프·단위·계산과 통합과학 준비"),
        ("high", "math"): ("공통수학의 개념과 식 변형", "이수 과목에 맞는 조건별 풀이", "응시 과목 기출 오답과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사의 문장 구조", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 풀이 순서"),
        ("high", "korean"): ("공통국어 문학·독서·문법", "실제 선택 과목의 작품·지문 비교", "응시 과목에 맞는 기출 지문과 근거"),
        ("high", "science"): ("통합과학의 개념과 탐구 자료", "이수 과목별 실험·모형·계산", "응시 체제에 맞는 자료 해석과 오답"),
    }

    def subject_sections(label, depth):
        sections = []
        for gk, grade in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            sections.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 안내 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{grade}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                prefix = "../" * depth
                sections.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(subject)}과외</h3><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(subject)} 과외 수업 안내</a></p>')
        return "".join(sections)

    links = []
    for dong in sorted(local):
        schools = [s for s in region["schools"] if s["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 1:1 중등·고등 수학 영어 국어 과학 과외 상담. 학교 내신, 수능 준비, 방문 가능 여부, 화상 수업, 수업료 및 무료 체험 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_html = '<ul class="schools">' + "".join(school_li(s) for s in schools) + '</ul>'
        faq = [
            (f"{dong} 방문과외가 가능한가요?", "학년·과목·희망 시간에 맞는 방문 선생님이 있는지 상담에서 확인합니다. 화상과외도 상담할 수 있습니다."),
            ("다른 동의 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 재학 학교를 구분하여 실제 교과서와 시험 범위를 확인합니다."),
            ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 상담에서 체험 일정과 조건을 확인할 수 있습니다."),
            ("선생님을 선택할 때 무엇을 확인하나요?", "과목 지도 범위, 설명 방식, 과제 및 오답 관리와 학부모 소통 가능 여부를 확인하세요."),
            ("상담할 때 무엇을 준비하나요?", "재학 학교, 학년, 희망 과목, 최근 시험 결과와 가능한 시간을 준비해 주세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">과외나루는 {esc(dong)} 거주 중1~중3, 고1~고3 학생의 1:1 과외를 상담합니다. 방문 가능 여부는 상담에서 확인하며 화상과외도 안내합니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2>{school_html}
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준이며 학교 배정이나 과외나루와의 공식 관계를 의미하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{subject_sections(dong, 3)}
<h2>학생 수준에 따라 무엇부터 확인할까요?</h2><ul><li>기초: 이전 단원의 개념과 오답 원인</li><li>내신: 재학 학교 시험 범위·수행평가와 서술형</li><li>심화: 낯선 조건의 문제, 풀이 근거와 시간 관리</li></ul>
<h2>방문·화상과외 및 선생님 상담</h2><p>학교·학년·과목·희망 시간과 수업 방식을 전달하고, 가능한 선생님의 지도 범위와 설명 방식, 과제 관리 및 소통 조건을 확인하세요. 실제 수업 계획은 학생의 수준과 이수 과정에 따라 조정합니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p><p><a href="../">용산구 전체 동별 과외 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 과외</a> · 수학·영어·국어·과학</li>')
    grouped = []
    for admin, missing, related, guidance in groups:
        names_text = " · ".join(missing)
        related_links = " · ".join(f'<a href="{urllib.parse.quote(dong)}/">{esc(dong)} 과외 안내</a>' for dong in related)
        related_html = f'<p>관련 법정동 안내: {related_links}</p>' if related_links else ""
        grouped.append(f'<h3>{esc(admin)} 행정동 관할 법정동 과외 상담</h3><p>{esc(names_text)}</p><p>{esc(guidance)}</p>{related_html}')
    group_faq = [
        ("학교가 없는 법정동에 살아도 상담할 수 있나요?", "재학 학교와 거주지를 구분하여 상담하며, 방문 가능 여부와 화상 수업 조건을 확인합니다."),
        ("방문과외 비용과 화상과외 비용은 어떻게 비교하나요?", "학년, 과목, 주당 횟수, 회당 시간과 월 수업 횟수를 같은 기준으로 비교하세요. 실제 비용은 상담에서 확인합니다."),
        ("무료 체험 때 무엇을 확인하나요?", "학생이 질문하기 편한지, 설명을 이해할 수 있는지, 필요한 단원과 지도 범위가 맞는지 확인하세요."),
    ]
    return (f'<h2>{esc(district)} 36개 법정동 과외 상담</h2><p>학교 소재 법정동 9곳의 상세 안내와 학교 소재 자료가 없는 27곳의 행정동별 상담 안내입니다.</p><ul class="schools">{"".join(links)}</ul>'
            + '<h2>학교 소재 자료가 없는 법정동 거주 학생 안내</h2><p class="note">행정동 관할은 <a href="https://www.seoul.go.kr/seoul/autonomy_sub.do">서울시 자치구별 동 현황</a>을 기준으로 묶었습니다. 학교 배정이나 통학권을 뜻하지 않습니다.</p>'
            + "".join(grouped) + '<p>위 27개 법정동의 중학생·고등학생 모두 아래 8개 과목·학년별 안내를 참고할 수 있습니다. 실제 수업은 학교와 학생 수준에 맞게 상담합니다.</p>'
            + subject_sections("용산구", 2) + '<h2>용산구 과외 자주 묻는 질문</h2>' + faq_html(group_faq) + '<p><a class="btn btn--primary" href="../../contact/">방문 가능 시간과 무료 체험 문의</a></p>')

def eunpyeong_neighborhoods(region, names, source):
    """은평구: 학교 소재 8개 법정동은 개별 URL, 나머지 3개 법정동은 구 대표 페이지에서 안내."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-은평구":
        raise ValueError("은평구 전용 함수")
    notes = {
        "갈현동": "대성중·선일여중·선정중과 대성고·선정고 등 일반고 및 특성화고가 함께 등록되어 있습니다. 실제 학교 유형과 이수 교과를 확인하고 일반 교과의 학습 목표를 정하세요.",
        "구산동": "구산중·예일여중·은평중 및 예일여고·은평고 등이 등록되어 있습니다. 중학생은 최근 서술형 답안, 고등학생은 이수 과목의 교재와 시험 범위를 준비하세요.",
        "대조동": "동명여고와 동명생활경영고가 등록된 법정동입니다. 중학생은 거주지와 별개로 다니는 학교를 알려 주고, 고등학생은 일반 교과와 전공 관련 교과를 구분해 상담하세요.",
        "불광동": "불광중·연신중·연천중 및 세명컴퓨터고가 등록되어 있습니다. 중등은 교과서와 수행평가 자료, 고등은 실제 이수 교과와 학습 목표를 구분해 준비하세요.",
        "신사동": "덕산중·상신중·숭실중과 숭실고가 등록되어 있습니다. 학년별 학교 시험 범위, 자주 틀린 문항, 수업 가능 시간대를 구분해 상담하세요.",
        "응암동": "영락중·충암중과 충암고·신진과학기술고가 등록되어 있습니다. 학생이 다니는 학교의 공통 교과와 전공 교과, 서술형·탐구 과제를 따로 확인하세요.",
        "증산동": "연서중·증산중이 등록되어 있습니다. 고등학생은 다른 법정동에 있는 실제 재학 고등학교와 이수 과목을 알려 주세요.",
        "진관동": "신도중·진관중 및 신도고·진관고·하나고·은평메디텍고가 등록되어 있습니다. 학교 유형으로 수업 난도를 단정하지 말고 실제 수업 교재·시험 범위와 학습 목표를 확인하세요.",
    }
    missing_notes = {
        "녹번동": "현재 은평구 학교 데이터에는 녹번동 소재 중·고등학교가 없습니다. 거주지와 재학 학교를 분리해서 최근 오답, 학년, 수업 희망 시간을 준비하세요.",
        "수색동": "현재 은평구 학교 데이터에는 수색동 소재 중·고등학교가 없습니다. 다른 법정동에 소재한 학교 재학생도 학교명과 학년별 교재를 기준으로 상담할 수 있습니다.",
        "역촌동": "현재 은평구 학교 데이터에는 역촌동 소재 중·고등학교가 없습니다. 중학생은 실제 학교의 수행평가·서술형, 고등학생은 이수 과목과 모의고사 오답을 확인하세요.",
    }
    school_dongs = {s["dong"] for s in region["schools"]}
    if set(notes) != school_dongs or set(names) != school_dongs | set(missing_notes):
        raise ValueError("은평구 법정동 또는 학교 데이터가 달라져 확인이 필요합니다")
    grade_notes = {
        ("middle", "math"): ("정수·문자식의 풀이 과정과 계산 오류", "연립방정식·함수의 식과 그래프 연결", "제곱근·이차방정식의 오답과 고등 기초"),
        ("middle", "english"): ("기초 어휘와 문장 구조를 확인", "학교 본문·문법의 변형 문항과 서술형", "긴 지문 구조와 어법 오류를 설명"),
        ("middle", "korean"): ("문단별 핵심 주장과 근거 찾기", "문학의 인물·갈등과 비문학의 구조 비교", "문법·작품 해석을 근거와 함께 서술"),
        ("middle", "science"): ("관찰 결과와 개념 설명 구분", "실험 조건·변인·결과를 비교", "그래프·단위·계산의 오답을 교정"),
        ("high", "math"): ("공통수학 개념과 식 변형의 이유", "실제 이수 과목별 서술형 풀이 검산", "응시 과목별 기출 오답·시간 배분"),
        ("high", "english"): ("교과서·모의고사 지문 구조 분석", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 근거 확인"),
        ("high", "korean"): ("공통국어의 독서·문학·문법 핵심", "이수 과목별 작품·정보 구조 비교", "기출 지문에서 오답 근거를 분석"),
        ("high", "science"): ("통합과학 개념과 탐구 자료 해석", "이수 과목의 모형·실험·계산 확인", "응시 체제에 맞춘 자료형 문항 복습"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            out.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                sn = D.SUBJECTS[sk]["name"]
                steps = "".join(f'<li>{marker}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                out.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(sn)}과외</h3><p>실제 학생의 교과서·시험 범위와 현재 수준을 확인한 뒤 지도 내용을 조정합니다.</p><ul>{steps}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(sn)} 수업 안내</a></p>')
        return "".join(out)
    links = []
    for dong in sorted(school_dongs):
        schools = [school for school in region["schools"] if school["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 수학 영어 국어 과학 1:1 과외 상담. 학교별 내신 및 이수 과목, 방문·화상 수업, 무료 체험과 수업료 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        items = "".join(school_li(x) for x in schools)
        faq = [
            (f"{dong} 방문과외 가능한 선생님이 있나요?", "재학 학교, 학년, 과목, 희망 요일과 정확한 방문 위치를 알려 주시면 실제 가능한지 상담에서 확인합니다. 화상 수업도 상담할 수 있습니다."),
            ("다른 동의 중학교나 고등학교에 다녀도 되나요?", "거주지와 학교 소재지를 구분합니다. 실제 재학 학교 교과서·부교재와 최근 오답을 기준으로 상담하세요."),
            ("국어·과학도 중등·고등 수업을 문의할 수 있나요?", "네. 중학생은 문학·독서·문법 및 과학 탐구·자료 해석을, 고등학생은 실제 이수 과목과 시험 범위의 지도 가능 여부를 상담할 수 있습니다."),
            ("선생님은 어떤 기준으로 확인하나요?", "과목과 학년의 지도 범위, 설명 방식, 오답·과제 관리 방식, 학부모와 소통할 방법을 상담 과정에서 확인하세요."),
            ("무료 체험 및 수업료는 어떻게 안내하나요?", D.PRICE_NOTE + " 무료 체험의 일정과 조건도 상담 과정에서 확인하세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)}에 거주하는 중1~중3·고1~고3 학생의 수학·영어·국어·과학 1:1 과외 상담을 안내합니다. 실제 방문 가능 여부는 선생님과 시간대 확인이 필요하며, 화상 수업도 문의할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{items}</ul>
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 학교별 전담 교사를 뜻하지 않습니다.</p>
<p>{esc(notes[dong])}</p>
{sections(dong, 3)}
<h2>학생 수준에 맞는 상담</h2><ul><li>기초 보완: 학생이 직접 풀어 본 문제에서 개념 누락과 풀이 오류 확인</li><li>내신 대비: 실제 학교의 시험 범위와 수행평가, 서술형 준비</li><li>심화·수능: 이수 과목과 응시 과목의 기출·시간 관리 구분</li></ul>
<h2>선생님·수업 방식 선택과 상담 순서</h2><p>거주 주소와 재학 학교, 학년, 과목, 최근 어려운 단원, 희망 요일을 전달하세요. 지도 범위와 수업 방식, 오답 관리 및 소통 조건을 확인하고 무료 체험의 가능 일정과 수업료를 상담에서 안내받으세요.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 기준 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">무료 체험 및 방문 가능 여부 상담</a></p><p><a href="../">은평구 전체 동별 과외 안내</a></p>"""
        ld = {"@context":"https://schema.org","@type":"WebPage","name":title,"description":desc,"url":D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),"inLanguage":"ko","publisher":{"@type":"Organization","name":D.SITE_NAME,"url":D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 중·고등학교 {len(schools)}곳</li>')
    missing = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 안내</h3><p>{esc(note)}</p><p>필요한 수학·영어·국어·과학 수업은 아래 8개 과목 안내를 참고하고 실제 학교와 시간대를 기준으로 상담하세요.</p>' for dong, note in missing_notes.items())
    group_faq = [
        ("학교가 없는 법정동에서도 과외 상담이 가능한가요?", "녹번동·수색동·역촌동 거주 학생도 학교 소재지와 별개로 실제 다니는 학교와 희망 과목을 알려 상담할 수 있습니다. 방문 가능 여부는 확인해야 합니다."),
        ("학년별 수학·영어·국어·과학 상담은 어떻게 나뉘나요?", "중1~중3은 학교 진도와 서술형·탐구 과제, 고1~고3은 실제 이수 과목·부교재와 응시 목표를 확인하세요."),
        ("무료 체험과 비용은 얼마인가요?", D.PRICE_NOTE + " 무료 체험 조건은 상담 시 확인하세요."),
    ]
    return (f'<h2>은평구 11개 법정동 중학생·고등학생 과외</h2><p>8개 법정동은 학교 소재 자료가 있어 개별 안내를 제공하고, 녹번동·수색동·역촌동은 학교 소재 자료가 없어 이 페이지에서 통합 안내합니다. 거주지와 재학 학교는 다를 수 있습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 자료가 없는 법정동의 학생 안내</h2>' + missing
            + '<h2>은평구 중학생·고등학생 8개 검색 주제별 학습 안내</h2>' + sections("은평구", 2)
            + '<h2>은평구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">학년·과목·거주지 상담 신청</a></p>')

def seodaemun_neighborhoods(region, names, source):
    """서대문구: 학교 소재 8개 법정동은 개별 URL, 나머지 3개 법정동은 구 대표 페이지에서 안내."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-서대문구":
        raise ValueError("서대문구 전용 함수")
    notes = {
        "남가좌동": "연희중학교가 등록되어 있습니다. 중학생은 실제 교과서와 수행평가 범위를, 고등학생은 다니는 학교의 과목 선택과 모의고사 자료를 별도로 준비하세요.",
        "대신동": "이화여자대학교사범대학부속이화금란고등학교가 등록되어 있습니다. 고등학생은 재학 학교의 실제 교재와 과목별 평가 범위를 확인하고 중학생은 학교명을 별도로 알려 주세요.",
        "북가좌동": "가재울중학교와 가재울고등학교가 등록되어 있습니다. 중학생 서술형 오답과 고등학생의 이수 과목·부교재를 나눠 상담하세요.",
        "북아현동": "중앙여중·한성중 및 중앙여고·한성고가 등록되어 있습니다. 학교마다 다른 서술형 평가와 문학·수학 진도를 자료로 확인하세요.",
        "연희동": "서연중·신연중·연북중이 등록되어 있습니다. 고등학생은 실제 다른 동 소재 고등학교의 교과서·선택 과목과 수능 준비 상황을 알려 주세요.",
        "천연동": "동명여자중학교가 등록되어 있습니다. 중등 학습은 최근 문제 풀이와 수행평가를 준비하고 고등학생은 재학 학교를 확인하세요.",
        "충정로2가": "인창중학교와 인창고등학교가 등록되어 있습니다. 거주지와 재학 학교를 구분하고 학년별 실제 시험 범위·모의고사 오답을 확인하세요.",
        "현저동": "한성과학고등학교가 등록되어 있습니다. 과학고 학생은 실제 이수하는 심화·전문 과목의 지도 가능 범위를 상담에서 먼저 확인하세요. 일반 중등 과외와 동일한 교육과정으로 추정하지 마세요.",
        "홍은동": "명지중·정원여중·홍은중과 명지고가 등록되어 있습니다. 중학생은 개념과 수행평가, 고등학생은 학교 부교재와 시험 범위를 나눠 상담하세요.",
        "홍제동": "인왕중학교가 등록되어 있습니다. 실제 재학 중학교에서 사용 중인 교과서와 오답을 기준으로 학습 목표를 정하고 고등학생은 학교명과 이수 과목을 별도로 확인하세요.",
    }
    missing_notes = {
        "충정로3가": "충정로3가에는 현재 학교 데이터상 중·고등학교 소재 자료가 없습니다. 거주지와 실제 재학 학교를 구별해 학년별 과목을 문의하세요.",
        "합동": "합동 거주 학생은 실제 재학 중·고등학교와 교과서·수행평가 범위를 알려 주세요. 학교 소재지가 없는 법정동이라는 이유로 상담 대상을 제외하지 않습니다.",
        "미근동": "미근동은 학교 소재 법정동 자료가 없어 실제 학생의 학교명과 시험 범위로 상담합니다. 방문 수업 가능 여부는 별도로 확인하세요.",
        "냉천동": "냉천동 거주 중학생·고등학생은 재학 학교와 최근 오답, 과목별 현재 수준을 구분해 상담할 수 있습니다.",
        "옥천동": "옥천동 학생은 다른 법정동 소재 중·고등학교에 재학할 수 있으므로 거주 주소보다 재학 학교와 학년을 먼저 확인하세요.",
        "영천동": "영천동에서는 수학·영어·국어·과학의 학년별 필요 지도 범위와 희망 요일을 알려 주세요. 해당 동에 학교가 없다는 뜻은 아닙니다.",
        "대현동": "대현동의 대학가 생활권 특성만으로 과외 교사의 전공이나 경력을 단정하지 않습니다. 실제 학교 시험 자료와 희망 수업 방식을 확인하세요.",
        "신촌동": "신촌동 거주 학생의 학교 배정을 추정하지 않고 실제 재학 학교의 교과서·서술형·탐구 범위를 바탕으로 상담하세요.",
        "봉원동": "봉원동은 현재 학교 데이터의 중·고등 소재지 목록에 없습니다. 다른 동 학교에 다니는 학생도 실제 이수 과목에 맞춰 상담합니다.",
        "창천동": "창천동 거주 중학생·고등학생은 학교 소재지와 별개로 시험 범위, 최근 오답과 방문·화상 선호를 알려 주세요.",
    }
    school_dongs = {s["dong"] for s in region["schools"] if s["dong"]}
    # 원본 학교 1곳의 dong 값은 공란이므로 임의로 법정동을 지정하지 않습니다.
    if set(notes) != school_dongs or set(names) != school_dongs | set(missing_notes):
        raise ValueError("서대문구 법정동 또는 학교 데이터가 달라져 확인이 필요합니다")
    grade_notes = {
        ("middle", "math"): ("정수·문자식의 풀이 과정과 계산 오류", "연립방정식·함수의 식과 그래프 연결", "제곱근·이차방정식의 오답과 고등 기초"),
        ("middle", "english"): ("기초 어휘와 문장 구조를 확인", "학교 본문·문법의 변형 문항과 서술형", "긴 지문 구조와 어법 오류를 설명"),
        ("middle", "korean"): ("문단별 핵심 주장과 근거 찾기", "문학의 인물·갈등과 비문학의 구조 비교", "문법·작품 해석을 근거와 함께 서술"),
        ("middle", "science"): ("관찰 결과와 개념 설명 구분", "실험 조건·변인·결과를 비교", "그래프·단위·계산의 오답을 교정"),
        ("high", "math"): ("공통수학 개념과 식 변형의 이유", "실제 이수 과목별 서술형 풀이 검산", "응시 과목별 기출 오답·시간 배분"),
        ("high", "english"): ("교과서·모의고사 지문 구조 분석", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 근거 확인"),
        ("high", "korean"): ("공통국어의 독서·문학·문법 핵심", "이수 과목별 작품·정보 구조 비교", "기출 지문에서 오답 근거를 분석"),
        ("high", "science"): ("통합과학 개념과 탐구 자료 해석", "이수 과목의 모형·실험·계산 확인", "응시 체제에 맞춘 자료형 문항 복습"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            out.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                sn = D.SUBJECTS[sk]["name"]
                steps = "".join(f'<li>{marker}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                out.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(sn)}과외</h3><p>실제 학생의 교과서·시험 범위와 현재 수준을 확인한 뒤 지도 내용을 조정합니다.</p><ul>{steps}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(sn)} 수업 안내</a></p>')
        return "".join(out)
    links = []
    for dong in sorted(school_dongs):
        schools = [school for school in region["schools"] if school["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 수학 영어 국어 과학 1:1 과외 상담. 학교별 내신 및 이수 과목, 방문·화상 수업, 무료 체험과 수업료 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        items = "".join(school_li(x) for x in schools)
        faq = [
            (f"{dong} 방문과외 가능한 선생님이 있나요?", "재학 학교, 학년, 과목, 희망 요일과 정확한 방문 위치를 알려 주시면 실제 가능한지 상담에서 확인합니다. 화상 수업도 상담할 수 있습니다."),
            ("다른 동의 중학교나 고등학교에 다녀도 되나요?", "거주지와 학교 소재지를 구분합니다. 실제 재학 학교 교과서·부교재와 최근 오답을 기준으로 상담하세요."),
            ("국어·과학도 중등·고등 수업을 문의할 수 있나요?", "네. 중학생은 문학·독서·문법 및 과학 탐구·자료 해석을, 고등학생은 실제 이수 과목과 시험 범위의 지도 가능 여부를 상담할 수 있습니다."),
            ("선생님은 어떤 기준으로 확인하나요?", "과목과 학년의 지도 범위, 설명 방식, 오답·과제 관리 방식, 학부모와 소통할 방법을 상담 과정에서 확인하세요."),
            ("무료 체험 및 수업료는 어떻게 안내하나요?", D.PRICE_NOTE + " 무료 체험의 일정과 조건도 상담 과정에서 확인하세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)}에 거주하는 중1~중3·고1~고3 학생의 수학·영어·국어·과학 1:1 과외 상담을 안내합니다. 실제 방문 가능 여부는 선생님과 시간대 확인이 필요하며, 화상 수업도 문의할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{items}</ul>
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 학교별 전담 교사를 뜻하지 않습니다.</p>
<p>{esc(notes[dong])}</p>
{sections(dong, 3)}
<h2>학생 수준에 맞는 상담</h2><ul><li>기초 보완: 학생이 직접 풀어 본 문제에서 개념 누락과 풀이 오류 확인</li><li>내신 대비: 실제 학교의 시험 범위와 수행평가, 서술형 준비</li><li>심화·수능: 이수 과목과 응시 과목의 기출·시간 관리 구분</li></ul>
<h2>선생님·수업 방식 선택과 상담 순서</h2><p>거주 주소와 재학 학교, 학년, 과목, 최근 어려운 단원, 희망 요일을 전달하세요. 지도 범위와 수업 방식, 오답 관리 및 소통 조건을 확인하고 무료 체험의 가능 일정과 수업료를 상담에서 안내받으세요.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 기준 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">무료 체험 및 방문 가능 여부 상담</a></p><p><a href="../">서대문구 전체 동별 과외 안내</a></p>"""
        ld = {"@context":"https://schema.org","@type":"WebPage","name":title,"description":desc,"url":D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),"inLanguage":"ko","publisher":{"@type":"Organization","name":D.SITE_NAME,"url":D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 중·고등학교 {len(schools)}곳</li>')
    missing = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 안내</h3><p>{esc(note)}</p><p>필요한 수학·영어·국어·과학 수업은 아래 8개 과목 안내를 참고하고 실제 학교와 시간대를 기준으로 상담하세요.</p>' for dong, note in missing_notes.items())
    group_faq = [
        ("학교가 없는 법정동에서도 과외 상담이 가능한가요?", "충정로3가·합동·미근동·냉천동·옥천동·영천동·대현동·신촌동·봉원동·창천동 거주 학생도 학교 소재지와 별개로 실제 다니는 학교와 희망 과목을 알려 상담할 수 있습니다. 방문 가능 여부는 확인해야 합니다."),
        ("학년별 수학·영어·국어·과학 상담은 어떻게 나뉘나요?", "중1~중3은 학교 진도와 서술형·탐구 과제, 고1~고3은 실제 이수 과목·부교재와 응시 목표를 확인하세요."),
        ("무료 체험과 비용은 얼마인가요?", D.PRICE_NOTE + " 무료 체험 조건은 상담 시 확인하세요."),
    ]
    return (f'<h2>서대문구 20개 법정동 중학생·고등학생 과외</h2><p>10개 법정동은 학교 소재 자료가 있어 개별 안내를 제공하고, 충정로3가·합동·미근동·냉천동·옥천동·영천동·대현동·신촌동·봉원동·창천동은 학교 소재 자료가 없어 이 페이지에서 통합 안내합니다. 거주지와 재학 학교는 다를 수 있습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 자료가 없는 법정동의 학생 안내</h2>' + missing
            + '<h2>서대문구 중학생·고등학생 8개 검색 주제별 학습 안내</h2>' + sections("서대문구", 2)
            + '<h2>서대문구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">학년·과목·거주지 상담 신청</a></p>')

def mapo_neighborhoods(region, names, source):
    """마포구: 학교 소재 8개 법정동은 개별 URL, 나머지 3개 법정동은 구 대표 페이지에서 안내."""
    district, slug = region["sgg"], region["slug"]
    if slug != "서울-마포구":
        raise ValueError("마포구 전용 함수")
    notes = {
        "아현동": "아현중학교와 한세사이버보안고등학교가 등록되어 있습니다. 중등 일반 교과와 특성화고 전공 관련 교과를 구분하고 학교별 시험 자료를 확인하세요.",
        "대흥동": "숭문중학교와 숭문고등학교가 등록되어 있습니다. 실제 학교 교과서, 수학 서술형 오답과 영어 부교재 범위를 확인하세요.",
        "염리동": "동도중·서울여중과 서울디자인고·서울여고가 등록되어 있습니다. 고등학교의 일반 교과와 전공·실습 관련 과목이 다를 수 있어 실제 이수 과목을 확인하세요.",
        "노고산동": "창천중학교가 등록되어 있습니다. 중학생은 학교 수행평가·서술형 자료를, 고등학생은 실제 재학 고등학교와 선택 과목을 구분해 알려 주세요.",
        "신수동": "광성중·신수중 및 광성고가 등록되어 있습니다. 중등 과정의 기초와 고등 과정의 이수 과목을 나누고 최근 시험지·부교재를 준비하세요.",
        "합정동": "성산중학교가 등록되어 있습니다. 거주 동이 합정동이라도 재학 학교의 법정동은 다를 수 있으므로 학교 이름과 시험 범위를 먼저 확인하세요.",
        "연남동": "경성중·경성고 및 홍익디자인고가 등록되어 있습니다. 학생이 실제로 이수하는 일반 교과와 특성화 교과를 확인하고 국어 독서·영어 지문·수학 오답을 구분하세요.",
        "성산동": "성사중·성서중·홍익대부여중과 홍익대부여고가 등록되어 있습니다. 중학생은 학교별 수행평가 자료를, 고등학생은 이수 과목과 시험 범위를 중심으로 상담하세요.",
        "중동": "중암중학교가 등록되어 있습니다. 중학생은 최근 국어 독해·과학 탐구 오답을 포함한 실제 학교 자료로 상담하고 고등학생은 재학 고등학교를 확인하세요.",
        "상암동": "상암중학교와 상암고등학교가 등록되어 있습니다. 학년별 기초 복습과 학교 시험 범위를 분리하고, 고등학생은 실제 선택 과목과 부교재를 함께 준비하세요.",
    }
    missing_notes = {
        "공덕동": "공덕동 거주 학생은 실제 중·고등학교와 이수 과목을 확인한 뒤 지도 범위를 상담하세요. 학교 소재지 데이터만으로 학습 수준이나 선생님 배치를 추정하지 않습니다.",
        "신공덕동": "신공덕동은 현재 데이터에 중·고등학교 소재 기록이 없습니다. 재학 학교와 과목, 희망 요일을 기준으로 상담할 수 있습니다.",
        "도화동": "도화동 거주 학생은 다른 법정동의 학교에 재학할 수 있으므로 실제 학교 시험 범위와 최근 오답 자료를 준비하세요.",
        "용강동": "용강동은 학교 소재지가 아니라 학생이 실제 다니는 학교·학년·수업 필요 과목을 중심으로 상담합니다.",
        "토정동": "토정동의 학교 소재 자료가 없더라도 중·고등학생 상담 대상에서 제외되지 않습니다. 방문 가능 여부는 별도 확인해야 합니다.",
        "마포동": "마포동 학생은 실제 재학 중학교나 고등학교의 교과서·서술형·탐구 자료를 준비해 과목별로 상담하세요.",
        "현석동": "현석동은 현재 학교 소재지 자료에 포함되지 않습니다. 학교명과 학생 수준을 확인하고 방문·화상 수업 방식을 문의하세요.",
        "구수동": "구수동 거주 학생의 학교 배정을 추정하지 않고 실제 학교와 시험 범위, 수업 희망 시간대를 기준으로 안내합니다.",
        "창전동": "창전동 학생의 중등 수학·영어·국어·과학과 고등 이수 과목은 재학 학교·시험 자료에 따라 상담하세요.",
        "상수동": "상수동 생활권과 실제 학교 소재지는 다를 수 있습니다. 거주 주소와 학교명, 최근 오답을 구분해 알려 주세요.",
        "하중동": "하중동 거주 학생도 인접 법정동 소재 학교 재학생일 수 있으므로 실제 학교의 학년·과목 자료를 준비하세요.",
        "신정동": "신정동은 법정동 기준으로 안내합니다. 다른 지역의 동명과 혼동하지 않도록 서울 마포구 주소와 실제 학교를 확인하세요.",
        "당인동": "당인동의 학교 소재 자료가 없더라도 학생의 실제 재학 학교와 수업 가능 시간을 확인해 과외 상담을 진행할 수 있습니다.",
        "서교동": "서교동의 상업지역 특성만으로 학생의 학교·교과 과정을 추정하지 않습니다. 실제 학교명과 시험 목표를 먼저 확인하세요.",
        "동교동": "동교동 학생은 재학 학교와 학년별 수학·영어·국어·과학 지도 범위 및 희망 시간을 전달해 주세요.",
        "망원동": "망원동 중학생·고등학생은 거주지와 실제 학교 소재지 차이를 확인하고, 학교 교과서·부교재·수행평가로 학습 목표를 정하세요.",
    }
    school_dongs = {s["dong"] for s in region["schools"] if s["dong"]}
    if set(notes) != school_dongs or set(names) != school_dongs | set(missing_notes):
        raise ValueError("마포구 법정동 또는 학교 데이터가 달라져 확인이 필요합니다")
    grade_notes = {
        ("middle", "math"): ("정수·문자식의 풀이 과정과 계산 오류", "연립방정식·함수의 식과 그래프 연결", "제곱근·이차방정식의 오답과 고등 기초"),
        ("middle", "english"): ("기초 어휘와 문장 구조를 확인", "학교 본문·문법의 변형 문항과 서술형", "긴 지문 구조와 어법 오류를 설명"),
        ("middle", "korean"): ("문단별 핵심 주장과 근거 찾기", "문학의 인물·갈등과 비문학의 구조 비교", "문법·작품 해석을 근거와 함께 서술"),
        ("middle", "science"): ("관찰 결과와 개념 설명 구분", "실험 조건·변인·결과를 비교", "그래프·단위·계산의 오답을 교정"),
        ("high", "math"): ("공통수학 개념과 식 변형의 이유", "실제 이수 과목별 서술형 풀이 검산", "응시 과목별 기출 오답·시간 배분"),
        ("high", "english"): ("교과서·모의고사 지문 구조 분석", "부교재·어법·서술형 내신 준비", "수능 독해 취약 유형과 근거 확인"),
        ("high", "korean"): ("공통국어의 독서·문학·문법 핵심", "이수 과목별 작품·정보 구조 비교", "기출 지문에서 오답 근거를 분석"),
        ("high", "science"): ("통합과학 개념과 탐구 자료 해석", "이수 과목의 모형·실험·계산 확인", "응시 체제에 맞춘 자료형 문항 복습"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            g = D.GRADES[gk]
            out.append(f'<h2>{esc(label)} {esc(g["full"])} 과외 ({esc(g["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                sn = D.SUBJECTS[sk]["name"]
                steps = "".join(f'<li>{marker}{i}: {esc(n)}</li>' for i, n in enumerate(grade_notes[gk, sk], 1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                out.append(f'<h3{ident}>{esc(label)} {esc(g["name"])} {esc(sn)}과외</h3><p>실제 학생의 교과서·시험 범위와 현재 수준을 확인한 뒤 지도 내용을 조정합니다.</p><ul>{steps}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(g["name"])} {esc(sn)} 수업 안내</a></p>')
        return "".join(out)
    links = []
    for dong in sorted(school_dongs):
        schools = [school for school in region["schools"] if school["dong"] == dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 수학 영어 국어 과학 1:1 과외 상담. 학교별 내신 및 이수 과목, 방문·화상 수업, 무료 체험과 수업료 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        items = "".join(school_li(x) for x in schools)
        faq = [
            (f"{dong} 방문과외 가능한 선생님이 있나요?", "재학 학교, 학년, 과목, 희망 요일과 정확한 방문 위치를 알려 주시면 실제 가능한지 상담에서 확인합니다. 화상 수업도 상담할 수 있습니다."),
            ("다른 동의 중학교나 고등학교에 다녀도 되나요?", "거주지와 학교 소재지를 구분합니다. 실제 재학 학교 교과서·부교재와 최근 오답을 기준으로 상담하세요."),
            ("국어·과학도 중등·고등 수업을 문의할 수 있나요?", "네. 중학생은 문학·독서·문법 및 과학 탐구·자료 해석을, 고등학생은 실제 이수 과목과 시험 범위의 지도 가능 여부를 상담할 수 있습니다."),
            ("선생님은 어떤 기준으로 확인하나요?", "과목과 학년의 지도 범위, 설명 방식, 오답·과제 관리 방식, 학부모와 소통할 방법을 상담 과정에서 확인하세요."),
            ("무료 체험 및 수업료는 어떻게 안내하나요?", D.PRICE_NOTE + " 무료 체험의 일정과 조건도 상담 과정에서 확인하세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)}에 거주하는 중1~중3·고1~고3 학생의 수학·영어·국어·과학 1:1 과외 상담을 안내합니다. 실제 방문 가능 여부는 선생님과 시간대 확인이 필요하며, 화상 수업도 문의할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{items}</ul>
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 학교별 전담 교사를 뜻하지 않습니다.</p>
<p>{esc(notes[dong])}</p>
{sections(dong, 3)}
<h2>학생 수준에 맞는 상담</h2><ul><li>기초 보완: 학생이 직접 풀어 본 문제에서 개념 누락과 풀이 오류 확인</li><li>내신 대비: 실제 학교의 시험 범위와 수행평가, 서술형 준비</li><li>심화·수능: 이수 과목과 응시 과목의 기출·시간 관리 구분</li></ul>
<h2>선생님·수업 방식 선택과 상담 순서</h2><p>거주 주소와 재학 학교, 학년, 과목, 최근 어려운 단원, 희망 요일을 전달하세요. 지도 범위와 수업 방식, 오답 관리 및 소통 조건을 확인하고 무료 체험의 가능 일정과 수업료를 상담에서 안내받으세요.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 기준 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">무료 체험 및 방문 가능 여부 상담</a></p><p><a href="../">마포구 전체 동별 과외 안내</a></p>"""
        ld = {"@context":"https://schema.org","@type":"WebPage","name":title,"description":desc,"url":D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),"inLanguage":"ko","publisher":{"@type":"Organization","name":D.SITE_NAME,"url":D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 중·고등학교 {len(schools)}곳</li>')
    missing = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 안내</h3><p>{esc(note)}</p><p>필요한 수학·영어·국어·과학 수업은 아래 8개 과목 안내를 참고하고 실제 학교와 시간대를 기준으로 상담하세요.</p>' for dong, note in missing_notes.items())
    group_faq = [
        ("학교가 없는 법정동에서도 과외 상담이 가능한가요?", "공덕동·신공덕동·도화동·용강동·토정동·마포동·현석동·구수동·창전동·상수동·하중동·신정동·당인동·서교동·동교동·망원동 거주 학생도 학교 소재지와 별개로 실제 다니는 학교와 희망 과목을 알려 상담할 수 있습니다. 방문 가능 여부는 확인해야 합니다."),
        ("학년별 수학·영어·국어·과학 상담은 어떻게 나뉘나요?", "중1~중3은 학교 진도와 서술형·탐구 과제, 고1~고3은 실제 이수 과목·부교재와 응시 목표를 확인하세요."),
        ("무료 체험과 비용은 얼마인가요?", D.PRICE_NOTE + " 무료 체험 조건은 상담 시 확인하세요."),
    ]
    return (f'<h2>마포구 26개 법정동 중학생·고등학생 과외</h2><p>10개 법정동은 학교 소재 자료가 있어 개별 안내를 제공하고, 공덕동·신공덕동·도화동·용강동·토정동·마포동·현석동·구수동·창전동·상수동·하중동·신정동·당인동·서교동·동교동·망원동은 학교 소재 자료가 없어 이 페이지에서 통합 안내합니다. 거주지와 재학 학교는 다를 수 있습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 자료가 없는 법정동의 학생 안내</h2>' + missing
            + '<h2>마포구 중학생·고등학생 8개 검색 주제별 학습 안내</h2>' + sections("마포구", 2)
            + '<h2>마포구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">학년·과목·거주지 상담 신청</a></p>')


def gangseo_neighborhoods(region, names, source):
    """강서구 13개 법정동 전용. 학교 소재 8개 동 상세 페이지, 나머지 5개 동 구 대표 안내."""
    if region["slug"] != "서울-강서구":
        raise ValueError("강서구 전용 함수")
    district, slug = region["sgg"], region["slug"]
    local = {
        "염창동": "염경중·염창중 등 실제 재학 학교의 교과서와 시험 범위를 확인하세요. 고등학생은 다른 동에 있는 학교로 통학할 수 있으므로 학교명과 귀가 시간을 별도로 알려 주세요.",
        "등촌동": "등명중·등원중·등촌중·마포중·백석중 및 여러 고등학교가 자료에 등록되어 있습니다. 학교마다 중등 수행평가와 고등 이수 과목이 다르므로 시험 범위·부교재를 확인하세요.",
        "화곡동": "신정여중·화원중·서울신정고·한광고 등이 등록되어 있습니다. 화곡본동·화곡1~8동 같은 행정동 표현과 법정동 화곡동을 구분하고 실제 주소를 알려 주세요.",
        "가양동": "경서중·성재중과 동양고·세현고·영등포공업고 등의 학교 자료를 참고하되, 일반 교과와 전문·실습 교과의 요구를 동일하게 취급하지 마세요.",
        "마곡동": "마곡중·마곡하늬중·공항고가 등록되어 있습니다. 중학생의 기초·서술형과 고등학생의 실제 선택 과목을 구분해 상담하세요. 마곡동 거주지와 통학 학교 소재지는 다를 수 있습니다.",
        "내발산동": "덕원중·명덕여중·수명중·화곡중과 명덕외고·덕원예고 등 다양한 학교가 등록되어 있습니다. 외국어고·예술고·일반고 등 실제 교육과정에 맞게 과목·시험 자료를 확인하세요.",
        "외발산동": "현재 학교 데이터에는 외발산동 소재 중·고등학교 기록이 없습니다. 발산 생활권으로 통학하는 학교와 거주지·방문 희망 장소를 구분하고 최근 과목별 오답을 준비해 주세요.",
        "공항동": "공항중·송정중 소재 기록을 참고하세요. 고등학생은 실제 재학 고등학교의 교과서와 선택 과목을 확인해야 하며, 공항동 외 지역으로 통학할 수 있습니다.",
        "방화동": "방원중·방화중·삼정중과 한서고가 등록되어 있습니다. 학교별 서술형·탐구 평가 자료를 준비하고 방화1~3동 행정동 표현과 법정동 방화동을 구분하세요.",
        "개화동": "현재 데이터에 개화동 소재 중·고등학교는 기록되지 않았습니다. 방화 생활권 등으로 통학하는 학생은 실제 학교와 귀가 시간, 희망 장소를 기준으로 상담하세요.",
        "과해동": "공항동 행정 관할에 속하는 과해동의 학교 소재 기록은 현재 데이터에 없습니다. 재학 학교 및 과목, 통학 일정과 방문 가능 여부를 구분해 문의하세요.",
        "오곡동": "공항동 관할 오곡동은 현재 중·고등학교 소재 데이터가 없습니다. 학생의 실제 재학 학교와 교재·시험 범위를 확인하고 화상 수업도 비교하세요.",
        "오쇠동": "공항동 관할 오쇠동은 학교 소재 기록과 거주 학생의 재학 학교를 동일시할 수 없습니다. 정확한 학교명, 학년, 과목과 희망 시간을 준비해 주세요.",
    }
    if set(names) != set(local) or len(names) != 13:
        raise ValueError("강서구 법정동 데이터 변경: 확인 필요")
    by_dong = {}
    unknown = []
    for school in region["schools"]:
        if school["dong"]:
            by_dong.setdefault(school["dong"], []).append(school)
        else:
            unknown.append(school)
    if set(by_dong) != {"염창동", "등촌동", "화곡동", "가양동", "마곡동", "내발산동", "공항동", "방화동"}:
        raise ValueError("강서구 학교 소재지 데이터 변경: 확인 필요")
    topics = {
        ("middle", "math"): ("정수·유리수와 문자식의 식 세우기", "방정식과 함수의 그래프·서술형", "제곱근·이차방정식과 고등 기초 연결"),
        ("middle", "english"): ("교과서 핵심 어휘와 문장 성분", "본문 문법을 활용한 서술형 문장", "긴 지문에서 근거를 찾아 독해"),
        ("middle", "korean"): ("문단의 중심 생각 요약", "문학의 인물·갈등과 설명문 전개 비교", "문법 개념과 작품 해석을 근거로 작성"),
        ("middle", "science"): ("관찰·실험과 개념의 관계", "변인 통제·자료의 단위 및 표 읽기", "그래프 해석과 고등 통합과학 기초"),
        ("high", "math"): ("공통수학의 식 변형·함수와 방정식", "실제 이수 과목의 개념·서술형·오답", "해당 응시 체제의 기출과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사 문장 구조", "부교재·어법·변형 문항의 근거", "빈칸·순서·삽입 등 취약 독해 유형"),
        ("high", "korean"): ("공통국어의 문학·독서·문법", "학교 이수 과목별 작품·자료 분석", "기출 지문과 오답 선지의 근거"),
        ("high", "science"): ("통합과학 개념과 탐구 자료", "실제 이수 과학 과목의 실험·모형·계산", "해당 응시 체제의 자료 해석·풀이"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        parts = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            parts.append(f'<h2>{esc(label)} {esc(grade["full"])} 과외 ({esc(grade["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{marker}{i}: {esc(note)}</li>' for i, note in enumerate(topics[gk, sk], 1))
                anchor = f' id="{gk}-{sk}"' if depth == 3 else ""
                parts.append(f'<h3{anchor}>{esc(label)} {esc(grade["name"])} {esc(subject)}과외</h3><p>재학 학교의 실제 수업·시험 범위와 학생의 최근 오답에 따라 지도 내용을 조정합니다.</p><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(parts)
    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3, 고1~고3 1:1 수학·영어·국어·과학 과외 상담. 실제 학교 내신·수능 준비, 방문·화상 수업, 수업료·무료 체험 조건 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_items = "".join(school_li(x) for x in schools)
        faq = [
            (f"{dong} 방문과외는 가능한가요?", "재학 학교·학년·과목·희망 요일·방문 장소를 확인해 가능한 선생님이 있는지 상담에서 확인합니다. 화상 수업도 문의할 수 있습니다."),
            ("다른 동 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 실제 재학 학교를 구분하고 교과서·부교재·최근 평가 범위를 기준으로 상담합니다."),
            ("중학생과 고등학생의 수학·영어·국어·과학 상담이 다른가요?", "중학생은 기초와 내신·탐구·서술형을, 고등학생은 실제 이수 과목·내신·수능 준비 필요를 각각 확인합니다."),
            ("선생님을 선택할 때 확인할 사항은?", "해당 학년과 과목의 지도 범위, 설명 방식, 과제·오답 관리 및 학부모 소통 방법을 상담에서 확인하세요."),
            ("수업료와 무료 체험은 어떻게 안내되나요?", D.PRICE_NOTE + " 무료 체험의 일정 및 적용 조건도 상담에서 확인하세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생의 학년·과목별 1:1 상담입니다. 방문 수업은 담당 선생님의 실제 가능 여부를 확인해야 하며 화상 수업도 비교할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_items}</ul>
<p class="note">학교 정보는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 전담 선생님 보유를 뜻하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{sections(dong, 3)}
<h2>학습 수준별 상담 기준</h2><ul><li>기초 보완: 이전 학년의 개념과 풀이 오류를 구분합니다.</li><li>학교 내신: 실제 시험 범위, 수행평가·서술형과 오답을 확인합니다.</li><li>심화·수능: 이수 과목·시험 체제와 풀이 시간의 우선순위를 정합니다.</li></ul>
<h2>수업 방식·선생님 선정·상담 절차</h2><p>학생의 거주 동과 재학 학교, 학년, 과목, 최근 오답과 희망 시간을 알려 주세요. 지도 범위·수업 방식·과제 관리 및 소통 조건을 확인하고 방문 가능 여부, 수업료, 무료 체험 조건을 상담에서 확인할 수 있습니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 여부 및 무료 체험 상담</a></p><p><a href="../">강서구 전체 법정동 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중·고등 학년·과목별 상담</a> · 학교 소재 기록 {len(schools)}곳</li>')
    missing = sorted(set(names) - set(by_dong))
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생</h3><p>{esc(local[dong])} 중학생 수학·영어·국어·과학 및 고등학생 수학·영어·국어·과학의 구체적 수업 범위는 아래 학년별 안내와 실제 재학 학교 정보를 함께 확인하세요.</p>' for dong in missing)
    group_faq = [
        ("학교 소재 기록이 없는 동에서도 과외 상담을 할 수 있나요?", "외발산동·개화동·과해동·오곡동·오쇠동 거주 학생도 실제 학교와 학년·과목, 희망 시간을 알려 상담할 수 있습니다. 방문 가능 여부는 별도로 확인합니다."),
        ("강서구 내 다른 동 학교에 다녀도 되나요?", "거주지와 재학 학교가 달라도 해당 학교의 실제 과목·교과서·시험 범위를 기준으로 상담할 수 있습니다."),
        ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 체험 조건과 가능 일정은 상담에서 확인합니다."),
    ]
    return (f'<h2>강서구 13개 법정동 중학생·고등학생 8개 과목별 안내</h2><p>학교 소재 자료가 있는 8개 법정동은 독립 상세 안내를 제공하며, 나머지 5개 법정동은 이 페이지에서 통합 안내합니다. 학교 소재 데이터가 없는 것은 거주 학생이나 재학 학교가 없다는 의미가 아닙니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 기록이 없는 법정동 거주자 안내</h2>' + missing_html
            + '<h2>강서구 중학생·고등학생 수학·영어·국어·과학 학년별 상담</h2>' + sections("강서구", 2)
            + f'<p class="note">학교 소재지 미기재 {len(unknown)}건은 임의로 법정동을 배정하지 않았습니다. 실제 재학 학교를 확인해 주세요.</p>'
            + '<h2>강서구 과외 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">거주지·학년·과목 상담 신청</a></p>')

def yangcheon_neighborhoods(region, names, source):
    """양천구 3개 법정동 전용: 학교 소재 자료를 바탕으로 각 동 상세 페이지 안내."""
    if region["slug"] != "서울-양천구":
        raise ValueError("양천구 전용 함수")
    district, slug = region["sgg"], region["slug"]
    local = {
        "목동": "목운중·신목중·양동중·양정중·영도중·월촌중 및 강서고·양정고·진명여고·한가람고 등이 목동 소재로 등록되어 있습니다. 실제 재학 학교와 학교별 부교재·수행평가 기준을 확인하고, 특히 중3에서 고1로 넘어갈 때 이전 오답과 새 이수 과목을 구분하세요.",
        "신정동": "금옥중·목동중·목일중·봉영여중·신서중과 목동고·신목고·신서고·양천고 등 학교 자료가 있습니다. 법정동 신정동과 신정1~7동 같은 행정동 표현을 구분하고 통학 학교의 평가 일정, 선택 과목, 귀가 시간을 확인하세요.",
        "신월동": "강신중·신남중·신원중·신월중·양강중·양서중·양천중과 광영고·광영여고·서울금융고가 등록되어 있습니다. 학교별 일반 교과와 전문 교과의 성격이 다를 수 있어 실제 수업과 시험 범위를 확인하세요.",
    }
    if set(names) != set(local) or len(names) != 3:
        raise ValueError("양천구 법정동 데이터 변경: 확인 필요")
    by_dong = {}
    unknown = []
    for school in region["schools"]:
        if school["dong"]:
            by_dong.setdefault(school["dong"], []).append(school)
        else:
            unknown.append(school)
    if set(by_dong) != {"목동", "신정동", "신월동"}:
        raise ValueError("양천구 학교 소재지 데이터 변경: 확인 필요")
    topics = {
        ("middle", "math"): ("정수·유리수와 문자식의 식 세우기", "방정식과 함수의 그래프·서술형", "제곱근·이차방정식과 고등 기초 연결"),
        ("middle", "english"): ("교과서 핵심 어휘와 문장 성분", "본문 문법을 활용한 서술형 문장", "긴 지문에서 근거를 찾아 독해"),
        ("middle", "korean"): ("문단의 중심 생각 요약", "문학의 인물·갈등과 설명문 전개 비교", "문법 개념과 작품 해석을 근거로 작성"),
        ("middle", "science"): ("관찰·실험과 개념의 관계", "변인 통제·자료의 단위 및 표 읽기", "그래프 해석과 고등 통합과학 기초"),
        ("high", "math"): ("공통수학의 식 변형·함수와 방정식", "실제 이수 과목의 개념·서술형·오답", "해당 응시 체제의 기출과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사 문장 구조", "부교재·어법·변형 문항의 근거", "빈칸·순서·삽입 등 취약 독해 유형"),
        ("high", "korean"): ("공통국어의 문학·독서·문법", "학교 이수 과목별 작품·자료 분석", "기출 지문과 오답 선지의 근거"),
        ("high", "science"): ("통합과학 개념과 탐구 자료", "실제 이수 과학 과목의 실험·모형·계산", "해당 응시 체제의 자료 해석·풀이"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        parts = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            parts.append(f'<h2>{esc(label)} {esc(grade["full"])} 과외 ({esc(grade["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{marker}{i}: {esc(note)}</li>' for i, note in enumerate(topics[gk, sk], 1))
                anchor = f' id="{gk}-{sk}"' if depth == 3 else ""
                parts.append(f'<h3{anchor}>{esc(label)} {esc(grade["name"])} {esc(subject)}과외</h3><p>재학 학교의 실제 수업·시험 범위와 학생의 최근 오답에 따라 지도 내용을 조정합니다.</p><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(parts)
    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3, 고1~고3 1:1 수학·영어·국어·과학 과외 상담. 실제 학교 내신·수능 준비, 방문·화상 수업, 수업료·무료 체험 조건 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_items = "".join(school_li(x) for x in schools)
        faq = [
            (f"{dong} 방문과외는 가능한가요?", "재학 학교·학년·과목·희망 요일·방문 장소를 확인해 가능한 선생님이 있는지 상담에서 확인합니다. 화상 수업도 문의할 수 있습니다."),
            ("다른 동 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 실제 재학 학교를 구분하고 교과서·부교재·최근 평가 범위를 기준으로 상담합니다."),
            ("중학생과 고등학생의 수학·영어·국어·과학 상담이 다른가요?", "중학생은 기초와 내신·탐구·서술형을, 고등학생은 실제 이수 과목·내신·수능 준비 필요를 각각 확인합니다."),
            ("선생님을 선택할 때 확인할 사항은?", "해당 학년과 과목의 지도 범위, 설명 방식, 과제·오답 관리 및 학부모 소통 방법을 상담에서 확인하세요."),
            ("수업료와 무료 체험은 어떻게 안내되나요?", D.PRICE_NOTE + " 무료 체험의 일정 및 적용 조건도 상담에서 확인하세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생의 학년·과목별 1:1 상담입니다. 방문 수업은 담당 선생님의 실제 가능 여부를 확인해야 하며 화상 수업도 비교할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_items}</ul>
<p class="note">학교 정보는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 전담 선생님 보유를 뜻하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{sections(dong, 3)}
<h2>학습 수준별 상담 기준</h2><ul><li>기초 보완: 이전 학년의 개념과 풀이 오류를 구분합니다.</li><li>학교 내신: 실제 시험 범위, 수행평가·서술형과 오답을 확인합니다.</li><li>심화·수능: 이수 과목·시험 체제와 풀이 시간의 우선순위를 정합니다.</li></ul>
<h2>수업 방식·선생님 선정·상담 절차</h2><p>학생의 거주 동과 재학 학교, 학년, 과목, 최근 오답과 희망 시간을 알려 주세요. 지도 범위·수업 방식·과제 관리 및 소통 조건을 확인하고 방문 가능 여부, 수업료, 무료 체험 조건을 상담에서 확인할 수 있습니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 여부 및 무료 체험 상담</a></p><p><a href="../">양천구 전체 법정동 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중·고등 학년·과목별 상담</a> · 학교 소재 기록 {len(schools)}곳</li>')
    if set(names) != set(by_dong):
        raise ValueError("양천구 학교 소재지 법정동 확인 필요")
    group_faq = [
        ("목동·신정동·신월동에 거주하면 학교가 달라도 상담할 수 있나요?", "거주 주소와 실제 재학 학교, 교과서·부교재·평가 일정을 구분해 상담합니다."),
        ("중등과 고등 수학·영어·국어·과학을 모두 문의할 수 있나요?", "학년과 실제 이수 과목 및 학생 수준에 따라 각 과목의 지도 가능 조건을 확인하세요."),
        ("수업료와 무료 체험은 어떻게 안내되나요?", D.PRICE_NOTE + " 체험 수업 일정과 조건은 상담에서 확인하세요."),
    ]
    return (f'<h2>양천구 3개 법정동 중학생·고등학생 8개 과목별 안내</h2><p>목동·신정동·신월동의 중·고등학교 소재 자료를 바탕으로 각각의 상세 안내를 제공하며, 거주지와 재학 학교가 다를 수 있다는 점을 구분해 안내합니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>양천구 중학생·고등학생 수학·영어·국어·과학 학년별 상담</h2>' + sections("양천구", 2)
            + f'<p class="note">학교 소재지 미기재 {len(unknown)}건은 임의로 법정동을 배정하지 않았습니다. 실제 재학 학교를 확인해 주세요.</p>'
            + '<h2>양천구 과외 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">거주지·학년·과목 상담 신청</a></p>')

def yeongdeungpo_neighborhoods(region, names, source):
    """영등포구 34개 법정동 전용: 학교 소재 11개 동 상세, 나머지 23개 동 통합 안내."""
    if region["slug"] != "서울-영등포구":
        raise ValueError("영등포구 전용 함수")
    district, slug = region["sgg"], region["slug"]
    local = {
        "영등포동": "영원중학교 소재 자료가 있습니다. 영등포동1~8가와 법정동 영등포동은 주소 단위가 달라 방문 희망 장소를 정확히 확인하고 실제 통학 학교를 기준으로 상담하세요.",
        "영등포동1가": "영등포동1가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
        "영등포동2가": "영등포동2가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학교 시험 범위와 수행평가 기준을 먼저 확인하고 방문을 원한다면 실제 희망 수업 장소와 요일을 구체적으로 알려 주세요.",
        "영등포동3가": "영등포동3가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학원 일정과 귀가 시간을 고려해 기초 복습, 내신 서술형, 고등 모의고사 대비 중 우선 목표를 정해 주세요.",
        "영등포동4가": "영등포동4가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 중학생은 최근 수학 오답의 식 세우기와 영어 교과서 본문을, 고등학생은 실제 이수 과목과 부교재를 확인해 주세요.",
        "영등포동5가": "영등포동5가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
        "영등포동6가": "영등포동6가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학교 시험 범위와 수행평가 기준을 먼저 확인하고 방문을 원한다면 실제 희망 수업 장소와 요일을 구체적으로 알려 주세요.",
        "영등포동7가": "영등포동7가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학원 일정과 귀가 시간을 고려해 기초 복습, 내신 서술형, 고등 모의고사 대비 중 우선 목표를 정해 주세요.",
        "영등포동8가": "영등포동8가은 영등포동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 중학생은 최근 수학 오답의 식 세우기와 영어 교과서 본문을, 고등학생은 실제 이수 과목과 부교재를 확인해 주세요.",
        "여의도동": "여의도중·윤중중과 여의도고·여의도여고가 등록되어 있습니다. 중학생의 교과서·탐구 평가와 고등학생의 실제 수강 과목·부교재·모의고사 결과를 따로 확인하세요.",
        "당산동1가": "당산동1가은 당산 생활권 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학교 시험 범위와 수행평가 기준을 먼저 확인하고 방문을 원한다면 실제 희망 수업 장소와 요일을 구체적으로 알려 주세요.",
        "당산동2가": "당산동2가은 당산 생활권 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학원 일정과 귀가 시간을 고려해 기초 복습, 내신 서술형, 고등 모의고사 대비 중 우선 목표를 정해 주세요.",
        "당산동3가": "당산동3가은 당산 생활권 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 중학생은 최근 수학 오답의 식 세우기와 영어 교과서 본문을, 고등학생은 실제 이수 과목과 부교재를 확인해 주세요.",
        "당산동4가": "당산동4가은 당산 생활권 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
        "당산동5가": "당산서중학교 소재 자료가 있습니다. 학생이 실제로 다니는 중·고등학교와 교과서·시험 범위를 확인하고 당산동과 당산동1~6가를 혼동하지 않도록 정확한 주소를 알려 주세요.",
        "당산동6가": "당산동6가은 당산 생활권 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학원 일정과 귀가 시간을 고려해 기초 복습, 내신 서술형, 고등 모의고사 대비 중 우선 목표를 정해 주세요.",
        "당산동": "당산중학교 소재 자료가 있습니다. 법정동 당산동과 당산동1~6가의 주소가 다르므로 정확한 수업 희망 장소, 학교명 및 중등 서술형 준비 범위를 구분하세요.",
        "도림동": "도림동은 도림동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
        "문래동1가": "문래동1가은 문래동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학교 시험 범위와 수행평가 기준을 먼저 확인하고 방문을 원한다면 실제 희망 수업 장소와 요일을 구체적으로 알려 주세요.",
        "문래동2가": "문래동2가은 문래동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학원 일정과 귀가 시간을 고려해 기초 복습, 내신 서술형, 고등 모의고사 대비 중 우선 목표를 정해 주세요.",
        "문래동3가": "양화중학교 소재 자료가 있습니다. 학교에서 진행한 수행평가 안내와 수학·과학의 풀이 과정, 영어·국어의 서술형 오답을 구분해 준비하세요.",
        "문래동4가": "문래동4가은 문래동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
        "문래동5가": "문래동5가은 문래동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학교 시험 범위와 수행평가 기준을 먼저 확인하고 방문을 원한다면 실제 희망 수업 장소와 요일을 구체적으로 알려 주세요.",
        "문래동6가": "문래중학교가 소재지로 등록되어 있습니다. 문래동1~6가 중 실제 거주 주소와 통학 학교의 소재지를 구분하고 중등 과학 탐구와 국어 서술형 자료도 준비하세요.",
        "양평동1가": "양평동1가은 양평동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 중학생은 최근 수학 오답의 식 세우기와 영어 교과서 본문을, 고등학생은 실제 이수 과목과 부교재를 확인해 주세요.",
        "양평동2가": "관악고등학교 소재 자료가 있습니다. 고등학생의 과목 선택과 교과서·학교 시험지, 수능 대비 목표를 확인하고 중학생은 실제 재학 중학교를 별도로 알려 주세요.",
        "양평동3가": "선유중학교가 소재지로 등록되어 있습니다. 학생의 실제 재학 학교가 다른 동일 수 있으므로 학년별 최근 시험지와 희망 수업 시간을 함께 확인하세요.",
        "양평동4가": "선유고등학교와 한강미디어고등학교 소재 자료가 있습니다. 고등학교 유형과 교육과정이 다를 수 있으므로 일반 교과와 전문·실습 교과를 혼동하지 않고 실제 이수 과목을 확인하세요.",
        "양평동5가": "양평동5가은 양평동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 중학생은 최근 수학 오답의 식 세우기와 영어 교과서 본문을, 고등학생은 실제 이수 과목과 부교재를 확인해 주세요.",
        "양평동6가": "양평동6가은 양평동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
        "양화동": "양화동은 양화동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 학교 시험 범위와 수행평가 기준을 먼저 확인하고 방문을 원한다면 실제 희망 수업 장소와 요일을 구체적으로 알려 주세요.",
        "신길동": "대영중·신길중과 대영고·영등포여고·영신고·장훈고가 등록되어 있습니다. 학교별 이수 과목 및 평가 일정이 다를 수 있으므로 중등 서술형과 고등 내신·수능 준비 목표를 나누세요.",
        "대림동": "대림중학교와 영남중학교 소재 자료가 있습니다. 고등학생은 실제 통학 중인 학교의 이수 과목과 부교재를 확인하고, 학년별 국어·영어·수학·과학 학습 수준을 구분하세요.",
        "양평동": "양평동은 양평동 세부 법정동으로 현재 학교 소재지 데이터에 중·고등학교가 기록되지 않았습니다. 이는 재학 학생이 없다는 뜻이 아니므로 실제 학교를 확인해야 합니다. 국어는 독서·문학 지문 근거를, 과학은 실험·자료 해석의 약점을 최근 평가 자료로 구분해 주세요.",
    }
    if set(names) != set(local) or len(names) != 34:
        raise ValueError("영등포구 법정동 데이터 변경: 확인 필요")
    by_dong = {}
    unknown = []
    for school in region["schools"]:
        if school["dong"]:
            by_dong.setdefault(school["dong"], []).append(school)
        else:
            unknown.append(school)
    if set(by_dong) != {"당산동5가", "당산동", "대림동", "신길동", "문래동6가", "양평동3가", "문래동3가", "여의도동", "영등포동", "양평동2가", "양평동4가"}:
        raise ValueError("영등포구 학교 소재지 데이터 변경: 확인 필요")
    topics = {
        ("middle", "math"): ("정수·유리수와 문자식의 식 세우기", "방정식과 함수의 그래프·서술형", "제곱근·이차방정식과 고등 기초 연결"),
        ("middle", "english"): ("교과서 핵심 어휘와 문장 성분", "본문 문법을 활용한 서술형 문장", "긴 지문에서 근거를 찾아 독해"),
        ("middle", "korean"): ("문단의 중심 생각 요약", "문학의 인물·갈등과 설명문 전개 비교", "문법 개념과 작품 해석을 근거로 작성"),
        ("middle", "science"): ("관찰·실험과 개념의 관계", "변인 통제·자료의 단위 및 표 읽기", "그래프 해석과 고등 통합과학 기초"),
        ("high", "math"): ("공통수학의 식 변형·함수와 방정식", "실제 이수 과목의 개념·서술형·오답", "해당 응시 체제의 기출과 시간 배분"),
        ("high", "english"): ("교과서와 모의고사 문장 구조", "부교재·어법·변형 문항의 근거", "빈칸·순서·삽입 등 취약 독해 유형"),
        ("high", "korean"): ("공통국어의 문학·독서·문법", "학교 이수 과목별 작품·자료 분석", "기출 지문과 오답 선지의 근거"),
        ("high", "science"): ("통합과학 개념과 탐구 자료", "실제 이수 과학 과목의 실험·모형·계산", "해당 응시 체제의 자료 해석·풀이"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        parts = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            parts.append(f'<h2>{esc(label)} {esc(grade["full"])} 과외 ({esc(grade["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                notes = "".join(f'<li>{marker}{i}: {esc(note)}</li>' for i, note in enumerate(topics[gk, sk], 1))
                anchor = f' id="{gk}-{sk}"' if depth == 3 else ""
                parts.append(f'<h3{anchor}>{esc(label)} {esc(grade["name"])} {esc(subject)}과외</h3><p>재학 학교의 실제 수업·시험 범위와 학생의 최근 오답에 따라 지도 내용을 조정합니다.</p><ul>{notes}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(parts)
    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3, 고1~고3 1:1 수학·영어·국어·과학 과외 상담. 실제 학교 내신·수능 준비, 방문·화상 수업, 수업료·무료 체험 조건 안내."
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        school_items = "".join(school_li(x) for x in schools)
        faq = [
            (f"{dong} 방문과외는 가능한가요?", "재학 학교·학년·과목·희망 요일·방문 장소를 확인해 가능한 선생님이 있는지 상담에서 확인합니다. 화상 수업도 문의할 수 있습니다."),
            ("다른 동 학교에 다녀도 상담할 수 있나요?", "네. 거주지와 실제 재학 학교를 구분하고 교과서·부교재·최근 평가 범위를 기준으로 상담합니다."),
            ("중학생과 고등학생의 수학·영어·국어·과학 상담이 다른가요?", "중학생은 기초와 내신·탐구·서술형을, 고등학생은 실제 이수 과목·내신·수능 준비 필요를 각각 확인합니다."),
            ("선생님을 선택할 때 확인할 사항은?", "해당 학년과 과목의 지도 범위, 설명 방식, 과제·오답 관리 및 학부모 소통 방법을 상담에서 확인하세요."),
            ("수업료와 무료 체험은 어떻게 안내되나요?", D.PRICE_NOTE + " 무료 체험의 일정 및 적용 조건도 상담에서 확인하세요."),
        ]
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생의 학년·과목별 1:1 상담입니다. 방문 수업은 담당 선생님의 실제 가능 여부를 확인해야 하며 화상 수업도 비교할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_items}</ul>
<p class="note">학교 정보는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 전담 선생님 보유를 뜻하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{sections(dong, 3)}
<h2>학습 수준별 상담 기준</h2><ul><li>기초 보완: 이전 학년의 개념과 풀이 오류를 구분합니다.</li><li>학교 내신: 실제 시험 범위, 수행평가·서술형과 오답을 확인합니다.</li><li>심화·수능: 이수 과목·시험 체제와 풀이 시간의 우선순위를 정합니다.</li></ul>
<h2>수업 방식·선생님 선정·상담 절차</h2><p>학생의 거주 동과 재학 학교, 학년, 과목, 최근 오답과 희망 시간을 알려 주세요. 지도 범위·수업 방식·과제 관리 및 소통 조건을 확인하고 방문 가능 여부, 수업료, 무료 체험 조건을 상담에서 확인할 수 있습니다.</p>
<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 여부 및 무료 체험 상담</a></p><p><a href="../">영등포구 전체 법정동 안내</a></p>"""
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."), "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)]) + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중·고등 학년·과목별 상담</a> · 학교 소재 기록 {len(schools)}곳</li>')
    missing = sorted(set(names) - set(by_dong))
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생</h3><p>{esc(local[dong])} 중학생 수학·영어·국어·과학 및 고등학생 수학·영어·국어·과학의 구체적 수업 범위는 아래 학년별 안내와 실제 재학 학교 정보를 함께 확인하세요.</p>' for dong in missing)
    group_faq = [
        ("학교 소재 기록이 없는 영등포구 법정동에서도 상담할 수 있나요?", "학교 소재 기록과 학생 거주지를 구분합니다. 실제 재학 학교와 학년·과목·희망 시간, 정확한 방문 주소를 알려 상담할 수 있습니다."),
        ("영등포구 내 다른 동 학교에 다녀도 되나요?", "거주지와 재학 학교가 달라도 해당 학교의 실제 과목·교과서·시험 범위를 기준으로 상담할 수 있습니다."),
        ("수업료와 무료 체험은 어떻게 확인하나요?", D.PRICE_NOTE + " 체험 조건과 가능 일정은 상담에서 확인합니다."),
    ]
    return (f'<h2>영등포구 34개 법정동 중학생·고등학생 8개 과목별 안내</h2><p>학교 소재 자료가 있는 11개 법정동은 독립 상세 안내를 제공하며, 나머지 23개 법정동은 이 페이지에서 통합 안내합니다. 학교 소재 데이터가 없는 것은 거주 학생이나 재학 학교가 없다는 의미가 아닙니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 기록이 없는 법정동 거주자 안내</h2>' + missing_html
            + '<h2>영등포구 중학생·고등학생 수학·영어·국어·과학 학년별 상담</h2>' + sections("영등포구", 2)
            + f'<p class="note">학교 소재지 미기재 {len(unknown)}건은 임의로 법정동을 배정하지 않았습니다. 실제 재학 학교를 확인해 주세요.</p>'
            + '<h2>영등포구 과외 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">거주지·학년·과목 상담 신청</a></p>')


def guro_neighborhoods(region, names, source):
    """구로구 법정동별 중·고등 8개 과목 안내. 학교 미소재 동은 구 허브에서 통합 안내."""
    if region["slug"] != "서울-구로구":
        raise ValueError("구로구 전용 함수")
    slug, district = region["slug"], region["sgg"]
    by_dong = {}
    for school in region["schools"]:
        if school["dong"]:
            by_dong.setdefault(school["dong"], []).append(school)
    missing = sorted(set(names) - set(by_dong))
    if len(names) != 10 or len(by_dong) != 8 or set(missing) != {"가리봉동", "온수동"}:
        raise ValueError("구로구 법정동과 학교 자료 확인 필요")
    local = {
        "개봉동": "개봉중·개웅중·경인중의 학교별 교과서 및 실제 평가 자료를 구분해 주세요. 이 동에 소재한 고등학교 기록은 없으므로 고등학생은 실제 재학 학교와 선택 과목을 별도로 확인합니다.",
        "고척동": "고척중·오류중과 경인고·고척고의 중등 내신 및 고등 이수 과목을 구분합니다. 거주지와 학교 소재지가 반드시 일치하는 것은 아닙니다.",
        "구로동": "구로중·구일중·영림중·영서중 및 구로고·구일고·구현고의 실제 교과서·부교재와 최근 오답을 중심으로 상담 자료를 준비하세요.",
        "궁동": "우신중과 세종과학고·서울공연예술고·서서울생활과학고·예림디자인고·오류고·우신고가 등록되어 있습니다. 학교 유형만으로 교과목을 추정하지 말고 실제 이수 과목과 시험 범위를 확인합니다.",
        "신도림동": "신도림중과 신도림고의 중등·고등 자료를 구분해 주세요. 중학생은 수행평가와 서술형, 고등학생은 실제 학교 시험 범위와 모의고사 오답을 함께 확인합니다.",
        "오류동": "오남중과 덕일전자공업고가 등록되어 있습니다. 특성화고의 전공·실습 과정은 일반 교과와 구분해 실제 과외 지도 가능한 과목부터 확인합니다.",
        "천왕동": "천왕중이 등록되어 있으며 고등학생의 재학 학교는 다른 지역일 수 있습니다. 실제 이수 과목·부교재를 확인하고 방문 장소와 시간대를 별도로 알려 주세요.",
        "항동": "항동중과 유한공업고가 등록되어 있습니다. 중등 수학·과학과 고등 교과 및 전공 과목을 구분하고 선생님의 해당 과목 지도 가능 범위를 확인하세요.",
        "가리봉동": "가리봉동에는 현재 수집한 중·고등학교 소재 기록이 없습니다. 거주지와 실제 재학 학교·시험 범위·희망 요일을 나누어 상담해 주세요.",
        "온수동": "온수동 거주 학생은 실제 다니는 학교의 교과서와 내신 범위를 확인하세요. 소재 학교 기록 유무만으로 방문 수업 가능 여부를 판단하지 않습니다.",
    }
    grade_notes = {
        ("middle", "math"): ("정수·문자식과 풀이 순서를 점검", "연립방정식·함수와 그래프의 연결 확인", "제곱근·이차방정식 오답과 고등 기초 연결"),
        ("middle", "english"): ("어휘·문장 구조 및 교과서 본문 확인", "학교 문법·독해·서술형 변형 문항", "장문 독해·어법 오류와 문장 근거 찾기"),
        ("middle", "korean"): ("독서 지문 주장과 근거 구별", "문학 표현과 비문학 글 구조 분석", "문법·작품 비교와 근거 중심 서술형"),
        ("middle", "science"): ("관찰 사실과 과학 개념 구분", "실험 변인·조건·결과 해석", "그래프·단위·계산 오답 교정"),
        ("high", "math"): ("공통수학 개념과 풀이 근거 점검", "실제 이수 과목의 함수·확률 등 취약 유형", "응시 과목 기출과 풀이 시간 분석"),
        ("high", "english"): ("교과서·모의고사 지문의 구조 파악", "부교재·어법·서술형과 학교 내신", "수능 독해 취약 유형 및 근거 확인"),
        ("high", "korean"): ("공통국어 독서·문학·문법 개념", "선택·이수 과목의 작품과 정보 구조", "기출 지문 오답 근거 및 시간 관리"),
        ("high", "science"): ("통합과학 개념·탐구 자료 해석", "실제 이수 과학 과목별 계산·실험 검토", "응시 체제에 따른 기출 자료형 문제"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            out.append(f'<h2>{esc(label)} {esc(grade["full"])} 과외 ({esc(grade["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                steps = "".join(f'<li>{marker}{i}: {esc(v)}</li>' for i,v in enumerate(grade_notes[gk,sk],1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                out.append(f'<h3{ident}>{esc(label)} {esc(grade["name"])} {esc(subject)}과외</h3><p>학생의 실제 교과서·시험 범위와 최근 오답을 확인한 뒤 필요한 진도를 조정합니다.</p><ul>{steps}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(out)
    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 수학 영어 국어 과학 과외 상담. 학교별 내신·실제 이수 과목, 방문·화상 수업, 무료 체험과 수업료 확인."
        school_items = "".join(school_li(s) for s in schools)
        faq = [
            (f"{dong} 방문과외는 가능한가요?", "정확한 방문 장소, 실제 재학 학교·학년·과목·희망 요일을 확인한 뒤 가능한 선생님이 있는지 상담합니다. 화상 수업도 비교할 수 있습니다."),
            ("거주지와 재학 학교가 달라도 괜찮나요?", "네. 이 페이지의 목록은 해당 법정동에 소재하는 학교 정보이며 학생의 학교 배정이 아닙니다. 실제 재학 학교의 교과서와 시험 범위를 알려 주세요."),
            ("중학생과 고등학생의 국어·과학 과외도 문의할 수 있나요?", "중학생은 독서·문학·문법과 과학 탐구·자료 해석, 고등학생은 실제 이수 과목과 시험 체제를 기준으로 지도 가능 여부를 확인합니다."),
            ("선생님과 수업 관리는 어떻게 확인하나요?", "지도 가능 학년·과목과 설명 방식, 숙제·오답 관리 및 학부모 소통 방법을 상담 때 확인하세요. 확정된 교사 배정으로 안내하지 않습니다."),
            ("무료 체험과 수업료는 어떻게 되나요?", D.PRICE_NOTE + " 무료 체험의 일정과 적용 조건도 상담을 통해 확인해 주세요."),
        ]
        nav = crumbs(3, ("서울 지역별 과외","area/서울/"), (district,f"area/{slug}/"), (dong,None))
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생의 1:1 과외 상담 안내입니다. 실제 방문 가능 여부는 선생님·시간대를 확인해야 하며 화상 수업도 비교할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_items}</ul>
<p class="note">학교 정보는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 해당 학교 전담 교사 보유를 뜻하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{sections(dong,3)}
<h2>학생 수준별 상담 준비</h2><ul><li>개념 보완: 학생이 직접 푼 문제로 개념 누락과 계산·독해 실수를 구별합니다.</li><li>학교 내신: 실제 시험 범위, 수행평가와 서술형, 교과서·부교재 자료를 확인합니다.</li><li>심화·수능: 이수 과목과 시험 체제, 기출 오답 및 시간 관리를 나눠 봅니다.</li></ul>
<h2>선생님 선정·수업 방식·비용 상담 순서</h2><p>거주 동과 재학 학교·학년·과목·최근 어려운 단원·희망 요일을 알려 주세요. 학년·과목별 지도 가능 범위와 오답·과제 관리, 학부모 소통 방식 및 방문·화상 조건을 상담에서 확인합니다. 수업료와 무료 체험 조건은 선생님과 수업 시간에 따라 안내합니다.</p>
<p><a href="../../../visit/">방문과외 안내</a> · <a href="../../../online/">화상과외 안내</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 여부·무료 체험 상담</a></p><p><a href="../">구로구 전체 법정동 안내</a></p>"""
        ld = {"@context":"https://schema.org","@type":"WebPage","name":title,"description":desc,"url":D.SITE_URL + "/" + urllib.parse.quote(path,safe="/-_."),"inLanguage":"ko","publisher":{"@type":"Organization","name":D.SITE_NAME,"url":D.SITE_URL+"/"}}
        write(path+"index.html",head(title,desc,path,depth=3,jsonld=[ld,faq_ld(faq)])+f'<div class="page container"><article class="page__main">{body}</article></div>'+foot(3))
        pages.append((path,lastmod_for(path,body),"0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 소재 학교 {len(schools)}곳</li>')
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 상담</h3><p>{esc(local[dong])} 중학생·고등학생 수학·영어·국어·과학 상담은 실제 재학 학교와 아래 학년별 과목 안내를 기준으로 진행합니다.</p>' for dong in missing)
    group_faq = [
        ("가리봉동과 온수동도 과외 상담이 가능한가요?", "네. 학교 소재 기록 여부와 거주 학생의 과외 상담은 별개입니다. 실제 재학 학교와 희망 시간에 따른 방문 가능 여부를 확인합니다."),
        ("구로구에서 다른 동 학교에 다녀도 되나요?", "거주 동과 재학 학교 소재지를 구분합니다. 학생의 교과서·부교재·학교 시험 범위를 기준으로 상담하세요."),
        ("무료 체험 및 수업료는 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험의 조건과 가능한 일정은 상담에서 확인합니다."),
    ]
    return (f'<h2>구로구 10개 법정동 중학생·고등학생 8개 과목 안내</h2><p>학교 소재 자료가 있는 8개 법정동에는 상세 안내를 제공하며, 가리봉동과 온수동 거주 학생은 이 페이지에서 통합 안내합니다. 학교 소재 기록 없음은 재학 학생이나 수업이 없다는 뜻이 아닙니다.</p>'
        + '<ul class="schools">' + "".join(links) + '</ul>'
        + '<h2>학교 소재 기록이 없는 법정동 거주 학생 안내</h2>' + missing_html
        + '<h2>구로구 중학생·고등학생 학년별 수학·영어·국어·과학</h2>' + sections("구로구",2)
        + '<h2>구로구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
        + '<p><a class="btn btn--primary" href="../../contact/">거주 동·학년·과목 상담 신청</a></p>')

def geumcheon_neighborhoods(region, names, source):
    """금천구 법정동별 중·고등 8개 과목 안내. 학교 미소재 동은 구 허브에서 통합 안내."""
    if region["slug"] != "서울-금천구":
        raise ValueError("금천구 전용 함수")
    slug, district = region["slug"], region["sgg"]
    by_dong = {}
    for school in region["schools"]:
        if school["dong"]:
            by_dong.setdefault(school["dong"], []).append(school)
    missing = sorted(set(names) - set(by_dong))
    if len(names) != 3 or len(by_dong) != 2 or set(missing) != {"가산동"}:
        raise ValueError("금천구 법정동과 학교 자료 확인 필요")
    local = {
        "독산동": "가산중·난곡중·문성중·세일중·안천중과 독산고가 등록되어 있습니다. 중학생은 실제 학교 교과서·수행평가를, 고등학생은 이수 과목과 부교재·시험 범위를 구별해 알려 주세요.",
        "시흥동": "동일중·문일중·시흥중·한울중과 국립전통예술고·금천고·동일여고·문일고·서울매그넷고가 등록되어 있습니다. 예술·특성화 교육과정을 일반 교과와 혼동하지 않고 실제 지도 희망 과목을 확인하세요.",
        "가산동": "현재 학교 데이터에 가산동 소재 중·고등학교 기록이 없지만, 가산동 거주 학생도 다른 동의 학교에 재학할 수 있습니다. 학생의 재학 학교·학년·수업 과목·희망 시간을 기준으로 상담하세요.",
    }
    grade_notes = {
        ("middle", "math"): ("정수·문자식과 풀이 순서를 점검", "연립방정식·함수와 그래프의 연결 확인", "제곱근·이차방정식 오답과 고등 기초 연결"),
        ("middle", "english"): ("어휘·문장 구조 및 교과서 본문 확인", "학교 문법·독해·서술형 변형 문항", "장문 독해·어법 오류와 문장 근거 찾기"),
        ("middle", "korean"): ("독서 지문 주장과 근거 구별", "문학 표현과 비문학 글 구조 분석", "문법·작품 비교와 근거 중심 서술형"),
        ("middle", "science"): ("관찰 사실과 과학 개념 구분", "실험 변인·조건·결과 해석", "그래프·단위·계산 오답 교정"),
        ("high", "math"): ("공통수학 개념과 풀이 근거 점검", "실제 이수 과목의 함수·확률 등 취약 유형", "응시 과목 기출과 풀이 시간 분석"),
        ("high", "english"): ("교과서·모의고사 지문의 구조 파악", "부교재·어법·서술형과 학교 내신", "수능 독해 취약 유형 및 근거 확인"),
        ("high", "korean"): ("공통국어 독서·문학·문법 개념", "선택·이수 과목의 작품과 정보 구조", "기출 지문 오답 근거 및 시간 관리"),
        ("high", "science"): ("통합과학 개념·탐구 자료 해석", "실제 이수 과학 과목별 계산·실험 검토", "응시 체제에 따른 기출 자료형 문제"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            out.append(f'<h2>{esc(label)} {esc(grade["full"])} 과외 ({esc(grade["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                steps = "".join(f'<li>{marker}{i}: {esc(v)}</li>' for i,v in enumerate(grade_notes[gk,sk],1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                out.append(f'<h3{ident}>{esc(label)} {esc(grade["name"])} {esc(subject)}과외</h3><p>학생의 실제 교과서·시험 범위와 최근 오답을 확인한 뒤 필요한 진도를 조정합니다.</p><ul>{steps}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(out)
    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 수학 영어 국어 과학 과외 상담. 학교별 내신·실제 이수 과목, 방문·화상 수업, 무료 체험과 수업료 확인."
        school_items = "".join(school_li(s) for s in schools)
        faq = [
            (f"{dong} 방문과외는 가능한가요?", "정확한 방문 장소, 실제 재학 학교·학년·과목·희망 요일을 확인한 뒤 가능한 선생님이 있는지 상담합니다. 화상 수업도 비교할 수 있습니다."),
            ("거주지와 재학 학교가 달라도 괜찮나요?", "네. 이 페이지의 목록은 해당 법정동에 소재하는 학교 정보이며 학생의 학교 배정이 아닙니다. 실제 재학 학교의 교과서와 시험 범위를 알려 주세요."),
            ("중학생과 고등학생의 국어·과학 과외도 문의할 수 있나요?", "중학생은 독서·문학·문법과 과학 탐구·자료 해석, 고등학생은 실제 이수 과목과 시험 체제를 기준으로 지도 가능 여부를 확인합니다."),
            ("선생님과 수업 관리는 어떻게 확인하나요?", "지도 가능 학년·과목과 설명 방식, 숙제·오답 관리 및 학부모 소통 방법을 상담 때 확인하세요. 확정된 교사 배정으로 안내하지 않습니다."),
            ("무료 체험과 수업료는 어떻게 되나요?", D.PRICE_NOTE + " 무료 체험의 일정과 적용 조건도 상담을 통해 확인해 주세요."),
        ]
        nav = crumbs(3, ("서울 지역별 과외","area/서울/"), (district,f"area/{slug}/"), (dong,None))
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생의 1:1 과외 상담 안내입니다. 실제 방문 가능 여부는 선생님·시간대를 확인해야 하며 화상 수업도 비교할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_items}</ul>
<p class="note">학교 정보는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 해당 학교 전담 교사 보유를 뜻하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{sections(dong,3)}
<h2>학생 수준별 상담 준비</h2><ul><li>개념 보완: 학생이 직접 푼 문제로 개념 누락과 계산·독해 실수를 구별합니다.</li><li>학교 내신: 실제 시험 범위, 수행평가와 서술형, 교과서·부교재 자료를 확인합니다.</li><li>심화·수능: 이수 과목과 시험 체제, 기출 오답 및 시간 관리를 나눠 봅니다.</li></ul>
<h2>선생님 선정·수업 방식·비용 상담 순서</h2><p>거주 동과 재학 학교·학년·과목·최근 어려운 단원·희망 요일을 알려 주세요. 학년·과목별 지도 가능 범위와 오답·과제 관리, 학부모 소통 방식 및 방문·화상 조건을 상담에서 확인합니다. 수업료와 무료 체험 조건은 선생님과 수업 시간에 따라 안내합니다.</p>
<p><a href="../../../visit/">방문과외 안내</a> · <a href="../../../online/">화상과외 안내</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 여부·무료 체험 상담</a></p><p><a href="../">금천구 전체 법정동 안내</a></p>"""
        ld = {"@context":"https://schema.org","@type":"WebPage","name":title,"description":desc,"url":D.SITE_URL + "/" + urllib.parse.quote(path,safe="/-_."),"inLanguage":"ko","publisher":{"@type":"Organization","name":D.SITE_NAME,"url":D.SITE_URL+"/"}}
        write(path+"index.html",head(title,desc,path,depth=3,jsonld=[ld,faq_ld(faq)])+f'<div class="page container"><article class="page__main">{body}</article></div>'+foot(3))
        pages.append((path,lastmod_for(path,body),"0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 소재 학교 {len(schools)}곳</li>')
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 상담</h3><p>{esc(local[dong])} 중학생·고등학생 수학·영어·국어·과학 상담은 실제 재학 학교와 아래 학년별 과목 안내를 기준으로 진행합니다.</p>' for dong in missing)
    group_faq = [
        ("가산동도 과외 상담이 가능한가요?", "네. 학교 소재 기록 여부와 거주 학생의 과외 상담은 별개입니다. 실제 재학 학교와 희망 시간에 따른 방문 가능 여부를 확인합니다."),
        ("금천구에서 다른 동 학교에 다녀도 되나요?", "거주 동과 재학 학교 소재지를 구분합니다. 학생의 교과서·부교재·학교 시험 범위를 기준으로 상담하세요."),
        ("무료 체험 및 수업료는 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험의 조건과 가능한 일정은 상담에서 확인합니다."),
    ]
    return (f'<h2>금천구 3개 법정동 중학생·고등학생 8개 과목 안내</h2><p>학교 소재 자료가 있는 독산동·시흥동은 독립 상세 안내를 제공하며, 가산동 거주 학생은 이 페이지에서 통합 안내합니다. 학교 소재 기록 없음은 재학 학생이나 수업이 없다는 뜻이 아닙니다.</p>'
        + '<ul class="schools">' + "".join(links) + '</ul>'
        + '<h2>학교 소재 기록이 없는 법정동 거주 학생 안내</h2>' + missing_html
        + '<h2>금천구 중학생·고등학생 학년별 수학·영어·국어·과학</h2>' + sections("금천구",2)
        + '<h2>금천구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
        + '<p><a class="btn btn--primary" href="../../contact/">거주 동·학년·과목 상담 신청</a></p>')

def gwanak_neighborhoods(region, names, source):
    """관악구 법정동별 중·고등 8개 과목 안내. 학교 미소재 동은 구 허브에서 통합 안내."""
    if region["slug"] != "서울-관악구":
        raise ValueError("관악구 전용 함수")
    slug, district = region["slug"], region["sgg"]
    by_dong = {}
    for school in region["schools"]:
        if school["dong"]:
            by_dong.setdefault(school["dong"], []).append(school)
    missing = sorted(set(names) - set(by_dong))
    if len(names) != 3 or len(by_dong) != 2 or set(missing) != {"남현동"}:
        raise ValueError("관악구 법정동과 학교 자료 확인 필요")
    local = {
        "봉천동": "관악중·구암중·당곡중·봉림중·봉원중·서울문영여중·인헌중과 구암고·당곡고·서울관광고·서울문영여고·서울미술고·서울여자상업고·영락고·영락의료과학고·인헌고가 등록되어 있습니다. 학교 유형과 실제 이수 과목을 구분하고 학생의 시험 범위·부교재를 확인하세요.",
        "신림동": "광신중·난우중·남강중·남서울중·미성중·삼성중·성보중·신관중·신림중과 광신고·광신방송예술고·남강고·미림마이스터고·미림여고·삼성고·성보고·신림고가 등록되어 있습니다. 일반교과·직업계열 학습 목표를 추정하지 않고 실제 수업 과목과 시험 자료를 확인합니다.",
        "남현동": "현재 학교 데이터에 남현동 소재 중·고등학교가 별도로 기록되어 있지 않습니다. 남현동 거주 학생도 다른 동의 학교에 다닐 수 있으므로 실제 재학 학교·교과서·시험 범위 및 희망 수업 방식을 기준으로 상담하세요.",
    }
    grade_notes = {
        ("middle", "math"): ("정수·문자식과 풀이 순서를 점검", "연립방정식·함수와 그래프의 연결 확인", "제곱근·이차방정식 오답과 고등 기초 연결"),
        ("middle", "english"): ("어휘·문장 구조 및 교과서 본문 확인", "학교 문법·독해·서술형 변형 문항", "장문 독해·어법 오류와 문장 근거 찾기"),
        ("middle", "korean"): ("독서 지문 주장과 근거 구별", "문학 표현과 비문학 글 구조 분석", "문법·작품 비교와 근거 중심 서술형"),
        ("middle", "science"): ("관찰 사실과 과학 개념 구분", "실험 변인·조건·결과 해석", "그래프·단위·계산 오답 교정"),
        ("high", "math"): ("공통수학 개념과 풀이 근거 점검", "실제 이수 과목의 함수·확률 등 취약 유형", "응시 과목 기출과 풀이 시간 분석"),
        ("high", "english"): ("교과서·모의고사 지문의 구조 파악", "부교재·어법·서술형과 학교 내신", "수능 독해 취약 유형 및 근거 확인"),
        ("high", "korean"): ("공통국어 독서·문학·문법 개념", "선택·이수 과목의 작품과 정보 구조", "기출 지문 오답 근거 및 시간 관리"),
        ("high", "science"): ("통합과학 개념·탐구 자료 해석", "실제 이수 과학 과목별 계산·실험 검토", "응시 체제에 따른 기출 자료형 문제"),
    }
    def sections(label, depth):
        prefix = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            out.append(f'<h2>{esc(label)} {esc(grade["full"])} 과외 ({esc(grade["range"])})</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                steps = "".join(f'<li>{marker}{i}: {esc(v)}</li>' for i,v in enumerate(grade_notes[gk,sk],1))
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                out.append(f'<h3{ident}>{esc(label)} {esc(grade["name"])} {esc(subject)}과외</h3><p>학생의 실제 교과서·시험 범위와 최근 오답을 확인한 뒤 필요한 진도를 조정합니다.</p><ul>{steps}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(out)
    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/{slug}/{dong}/"
        label = f"서울 {district} {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 수학 영어 국어 과학 과외 상담. 학교별 내신·실제 이수 과목, 방문·화상 수업, 무료 체험과 수업료 확인."
        school_items = "".join(school_li(s) for s in schools)
        faq = [
            (f"{dong} 방문과외는 가능한가요?", "정확한 방문 장소, 실제 재학 학교·학년·과목·희망 요일을 확인한 뒤 가능한 선생님이 있는지 상담합니다. 화상 수업도 비교할 수 있습니다."),
            ("거주지와 재학 학교가 달라도 괜찮나요?", "네. 이 페이지의 목록은 해당 법정동에 소재하는 학교 정보이며 학생의 학교 배정이 아닙니다. 실제 재학 학교의 교과서와 시험 범위를 알려 주세요."),
            ("중학생과 고등학생의 국어·과학 과외도 문의할 수 있나요?", "중학생은 독서·문학·문법과 과학 탐구·자료 해석, 고등학생은 실제 이수 과목과 시험 체제를 기준으로 지도 가능 여부를 확인합니다."),
            ("선생님과 수업 관리는 어떻게 확인하나요?", "지도 가능 학년·과목과 설명 방식, 숙제·오답 관리 및 학부모 소통 방법을 상담 때 확인하세요. 확정된 교사 배정으로 안내하지 않습니다."),
            ("무료 체험과 수업료는 어떻게 되나요?", D.PRICE_NOTE + " 무료 체험의 일정과 적용 조건도 상담을 통해 확인해 주세요."),
        ]
        nav = crumbs(3, ("서울 지역별 과외","area/서울/"), (district,f"area/{slug}/"), (dong,None))
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>
<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생의 1:1 과외 상담 안내입니다. 실제 방문 가능 여부는 선생님·시간대를 확인해야 하며 화상 수업도 비교할 수 있습니다.</p>
<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_items}</ul>
<p class="note">학교 정보는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 과외나루와 학교의 제휴 또는 해당 학교 전담 교사 보유를 뜻하지 않습니다.</p>
<p>{esc(local[dong])}</p>
{sections(dong,3)}
<h2>학생 수준별 상담 준비</h2><ul><li>개념 보완: 학생이 직접 푼 문제로 개념 누락과 계산·독해 실수를 구별합니다.</li><li>학교 내신: 실제 시험 범위, 수행평가와 서술형, 교과서·부교재 자료를 확인합니다.</li><li>심화·수능: 이수 과목과 시험 체제, 기출 오답 및 시간 관리를 나눠 봅니다.</li></ul>
<h2>선생님 선정·수업 방식·비용 상담 순서</h2><p>거주 동과 재학 학교·학년·과목·최근 어려운 단원·희망 요일을 알려 주세요. 학년·과목별 지도 가능 범위와 오답·과제 관리, 학부모 소통 방식 및 방문·화상 조건을 상담에서 확인합니다. 수업료와 무료 체험 조건은 선생님과 수업 시간에 따라 안내합니다.</p>
<p><a href="../../../visit/">방문과외 안내</a> · <a href="../../../online/">화상과외 안내</a> · <a href="../../../cost/">수업료 안내</a></p>
<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{faq_html(faq)}
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 여부·무료 체험 상담</a></p><p><a href="../">관악구 전체 법정동 안내</a></p>"""
        ld = {"@context":"https://schema.org","@type":"WebPage","name":title,"description":desc,"url":D.SITE_URL + "/" + urllib.parse.quote(path,safe="/-_."),"inLanguage":"ko","publisher":{"@type":"Organization","name":D.SITE_NAME,"url":D.SITE_URL+"/"}}
        write(path+"index.html",head(title,desc,path,depth=3,jsonld=[ld,faq_ld(faq)])+f'<div class="page container"><article class="page__main">{body}</article></div>'+foot(3))
        pages.append((path,lastmod_for(path,body),"0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 소재 학교 {len(schools)}곳</li>')
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 상담</h3><p>{esc(local[dong])} 중학생·고등학생 수학·영어·국어·과학 상담은 실제 재학 학교와 아래 학년별 과목 안내를 기준으로 진행합니다.</p>' for dong in missing)
    group_faq = [
        ("남현동도 과외 상담이 가능한가요?", "네. 학교 소재 기록 여부와 거주 학생의 과외 상담은 별개입니다. 실제 재학 학교와 희망 시간에 따른 방문 가능 여부를 확인합니다."),
        ("관악구에서 다른 동 학교에 다녀도 되나요?", "거주 동과 재학 학교 소재지를 구분합니다. 학생의 교과서·부교재·학교 시험 범위를 기준으로 상담하세요."),
        ("무료 체험 및 수업료는 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험의 조건과 가능한 일정은 상담에서 확인합니다."),
    ]
    return (f'<h2>관악구 3개 법정동 중학생·고등학생 8개 과목 안내</h2><p>학교 소재 자료가 있는 봉천동·신림동에는 독립 상세 안내를 제공하며, 남현동 거주 학생은 이 페이지에서 통합 안내합니다. 학교 소재 기록 없음은 재학 학생이나 수업이 없다는 뜻이 아닙니다.</p>'
        + '<ul class="schools">' + "".join(links) + '</ul>'
        + '<h2>학교 소재 기록이 없는 법정동 거주 학생 안내</h2>' + missing_html
        + '<h2>관악구 중학생·고등학생 학년별 수학·영어·국어·과학</h2>' + sections("관악구",2)
        + '<h2>관악구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
        + '<p><a class="btn btn--primary" href="../../contact/">거주 동·학년·과목 상담 신청</a></p>')


def gangnam_neighborhoods(region, names, source):
    """강남구 전용: 학교 소재가 확인되는 12개 법정동 상세 + 나머지 2개 통합 안내."""
    if region["slug"] != "서울-강남구":
        raise ValueError("강남구 전용 함수")
    legal = set(["역삼동","개포동","청담동","삼성동","대치동","신사동","논현동","압구정동","세곡동","자곡동","율현동","일원동","수서동","도곡동"])
    if set(names) != legal:
        raise ValueError("강남구 법정동 목록 변경: 재검토 필요")
    by_dong = {}
    unknown = []
    for school in region["schools"]:
        if school["dong"]:
            if school["dong"] not in legal:
                unknown.append(school)
                continue
            by_dong.setdefault(school["dong"], []).append(school)
        else:
            unknown.append(school)
    missing = sorted(legal - set(by_dong))
    if len(region["schools"]) != 45 or len(by_dong) != 12 or set(missing) != {"세곡동", "율현동"} or unknown:
        raise ValueError("강남구 학교 자료 변경: 재검토 필요")

    local = {
        "개포동": "개원중·개포중·구룡중과 개포고·경기여고·국립국악고·수도전기공고가 소재 학교로 기록됩니다. 일반고·특목고의 실제 이수 과목과 진로 목표를 구분해 수업 범위를 확인합니다.",
        "대치동": "단국대사범대부중·대명중·대청중·휘문중과 단국대부속소프트웨어고·단대부고·휘문고가 소재 학교로 기록됩니다. 학원 진도와 학교 내신 진도는 별도로 확인하고 학습 중복보다 오답 원인 분석을 우선합니다.",
        "도곡동": "대치중·도곡중·숙명여중·은성중과 숙명여고·은광여고·중대사범대부고가 소재 학교로 기록됩니다. 학교별 시험 범위와 문항을 확인하되 검증되지 않은 학교별 출제 경향은 단정하지 않습니다.",
        "수서동": "대왕중·수서중과 대진디자인고·서울세종고가 소재 학교로 기록됩니다. 일반고와 특성화고의 실제 이수 교과와 수행평가 자료를 구분합니다.",
        "삼성동": "봉은중·언주중과 경기고가 소재 학교로 기록됩니다. 중학생은 교과서 개념·서술형을, 고등학생은 실제 이수 과목 및 수능 준비 필요 여부를 먼저 확인합니다.",
        "자곡동": "세곡중과 풍문고가 소재 학교로 기록됩니다. 생활권 학교가 다른 동에 있더라도 실제 학교 교과서와 수행평가 공지로 상담 기준을 잡습니다.",
        "신사동": "신구중이 소재 학교로 등록되어 있습니다. 고등학생은 다른 동의 학교에 통학할 수 있으므로 실제 재학 학교와 수업 장소를 나누어 확인합니다.",
        "압구정동": "신사중·압구정중과 압구정고·현대고가 소재 학교로 기록됩니다. 고등 수학·국어 등은 학교별 이수 과목과 평가 자료를 확인해 내신·수능 목표를 분리합니다.",
        "논현동": "언북중이 소재 학교로 기록됩니다. 고등학생 거주 여부를 학교 목록만으로 판단하지 않고 재학 고교의 자료를 상담에서 확인합니다.",
        "역삼동": "역삼중·진선여중·진선여고가 소재 학교로 기록됩니다. 중등 개념 점검과 고등 내신·모의고사 대비를 학생의 실제 학습 상태에 따라 구분합니다.",
        "일원동": "중동중과 서울로봇고·중동고·중산고가 소재 학교로 기록됩니다. 특목고·자율고·일반고의 교육과정을 동일하다고 가정하지 않고 실제 이수 과목과 평가 방식을 확인합니다.",
        "청담동": "청담중과 영동고가 소재 학교로 기록됩니다. 거주지와 재학 학교를 구별하고 교과서와 수행평가 안내를 근거로 수업 상담합니다."
    }
    generic = {
        "세곡동": "현재 학교 데이터에서 세곡동 소재로 기록된 중·고 학교는 없습니다. 자곡동 소재 세곡중학교를 이름만 보고 세곡동으로 옮겨 적지 않습니다.",
        "율현동": "현재 자료에서 율현동 소재로 기록된 중·고 학교는 없습니다. 실제 재학 학교와 방문 장소를 확인하여 가능한 수업을 상담합니다."
    }
    grade_notes = {
        ("middle","math"): ("정수·문자식의 계산과 식 세우기 오류 확인", "연립방정식·일차함수 그래프와 서술형 풀이", "제곱근·이차방정식 및 고등 수학 기초 점검"),
        ("middle","english"): ("어휘·품사·문장 구조와 교과서 본문 이해", "문법·독해·영작 서술형 오답 근거 찾기", "긴 지문·어법·듣기 취약 유형 정리"),
        ("middle","korean"): ("독서 중심 문장과 주장·근거 구별", "시·소설의 표현 방법과 글의 구조 분석", "문법·비문학·작품 비교형 서술형 연습"),
        ("middle","science"): ("과학 용어와 관찰 사실을 분리해 설명", "실험 변인·대조군·결과 표 해석", "자료 그래프·단위·계산형 오답 검토"),
        ("high","math"): ("공통수학 개념·계산 근거와 학교 진도 확인", "실제 이수한 대수·미적분 등 과목의 취약 단원", "응시 과목에 맞는 기출 분석과 풀이 시간 점검"),
        ("high","english"): ("내신 교과서 및 모의고사 문장 구조 분석", "부교재·어법·서술형과 학교 시험 범위 대비", "수능 독해 지문 근거·시간 배분 검토"),
        ("high","korean"): ("공통국어 독서·문학·언어 개념 점검", "학교 이수 과목별 작품·독서 정보 구조 파악", "기출 오답 근거와 독서·문학 시간 관리"),
        ("high","science"): ("통합과학 탐구 자료·기본 개념 이해", "실제 이수 과학 과목별 실험·계산 오답 보완", "응시 체제와 이수 과목에 맞는 자료 해석"),
    }
    def sections(area, depth):
        prefix = "../" * depth
        result = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            result.append(f'<h2>{esc(area)} {esc(grade["full"])} 수학·영어·국어·과학 과외</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                items = "".join(f'<li>{marker}{i}: {esc(t)}</li>' for i, t in enumerate(grade_notes[gk,sk], 1))
                result.append(f'<h3{ident}>{esc(area)} {esc(grade["name"])} {esc(subject)}과외</h3>'
                              f'<p>학생의 실제 교과서·진도·최근 오답을 먼저 확인하고 개인별 보완 순서를 정합니다.</p>'
                              f'<ul>{items}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(result)

    links = []
    for dong in sorted(by_dong):
        path = f'area/{region["slug"]}/{dong}/'
        label = f'서울 강남구 {dong}'
        title = f'{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}'
        desc = f'{label} 중1~중3 고1~고3 4과목 과외. 실제 학교별 내신·서술형·수능 학습 방향, 방문·화상 가능 여부, 선생님 선정과 무료 체험 상담.'
        schools = by_dong[dong]
        school_html = "".join(school_li(s) for s in schools)
        faq = [
            (f"{dong} 방문과외를 받을 수 있나요?", "방문 수업은 거주지, 학년·과목·요일에 맞는 선생님이 있는지 상담 후 확인합니다. 즉시 가능하다고 보장하지 않으며 화상 수업도 비교합니다."),
            ("강남구의 다른 동에 있는 학교에 다녀도 되나요?", "네. 거주지와 재학 학교는 다릅니다. 실제 학교의 교과서·시험 범위·과제 자료를 알려 주시면 상담에 참고합니다."),
            ("중등·고등 국어와 과학도 상담하나요?", "중학생은 독서·문학·문법, 탐구·자료 해석을 살피고 고등학생은 실제 이수 교과와 시험 체제를 확인한 뒤 가능한 지도 과목을 안내합니다."),
            ("선생님은 어떤 기준으로 알아보나요?", "지도 가능한 학년·과목, 설명 방식, 시간대, 숙제·오답 관리와 학부모 소통 방식을 상담에서 확인합니다. 특정 학교 전담 선생님 보유를 주장하지 않습니다."),
            ("무료 체험과 수업료를 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험 적용 조건과 가능한 일정 역시 상담 단계에서 확인합니다."),
        ]
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), ("강남구", "area/서울-강남구/"), (dong, None))
        body = (nav + f'<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>'
                + f'<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생을 위한 1:1 과외 상담 안내입니다. 수학·영어·국어·과학과 방문·화상 수업의 가능 여부는 실제 상담에서 확인합니다.</p>'
                + f'<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_html}</ul>'
                + f'<p class="note">학교 소재 자료: {esc(source["name"])} {esc(source["date"])}. 과외나루와 학교의 제휴 또는 학교 전담 선생님을 의미하지 않습니다.</p>'
                + f'<p>{esc(local[dong])}</p>' + sections(dong, 3)
                + '<h2>학생 수준별 학습 상담</h2><ul>'
                + '<li>기초 단계: 최근 직접 푼 문제로 개념 누락과 계산·독해 실수를 구분합니다.</li>'
                + '<li>학교 내신: 실제 교과서·부교재·수행평가 공지와 서술형 범위를 확인합니다.</li>'
                + '<li>심화 및 수능: 학교 이수 과목과 현재 응시 체제, 기출 오답·시간 배분을 구분합니다.</li></ul>'
                + '<h2>선생님 선정과 수업 관리 확인</h2><p>상담 시 학생의 학교·학년·과목·취약 단원·희망 요일을 확인합니다. 선생님의 과목 지도 가능 범위, 숙제·오답 관리 방법, 학부모와의 수업 소통 방식도 함께 비교하세요. 확인되지 않은 배정이나 성적 향상을 보장하지 않습니다.</p>'
                + '<h2>방문·화상 및 수업료</h2><p>방문은 이동 가능 시간과 담당 선생님을 확인해야 합니다. 화상 수업은 학습 습관과 화면 집중도를 함께 고려합니다. 실제 수업료와 무료 체험 조건은 상담에서 안내합니다.</p>'
                + '<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>'
                + f'<h2>{esc(dong)} 과외 자주 묻는 질문</h2>' + faq_html(faq)
                + '<p><a class="btn btn--primary" href="../../../contact/">무료 체험·가능 시간 상담하기</a></p>'
                + '<p><a href="../">강남구 전체 법정동 안내</a></p>')
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title,
              "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),
              "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)])
              + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 소재 학교 {len(schools)}곳</li>')
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 안내</h3><p>{esc(generic[dong])} 실제 재학 학교와 학생의 학년·과목, 방문 희망 시간대를 확인합니다.</p>' for dong in missing)
    group_faq = [
        ("세곡동·율현동도 과외 상담할 수 있나요?", "네. 학교 소재 데이터에 학교가 없다는 사실은 거주 학생의 과외 상담 가능 여부와 다릅니다. 방문 수업은 실제 가능한 선생님과 일정을 확인합니다."),
        ("반포중학교는 왜 특정 동 목록에 없나요?", "현재 학교 자료에서 반포중학교의 법정동 항목이 비어 있어 임의로 배정하지 않았습니다. 청담고등학교는 압구정동으로 표기되어 강남구 동별 목록에서 제외했습니다. 학교 소재와 재학 학교는 별도로 확인합니다."),
        ("무료 체험과 수업료를 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험 조건과 가능한 시간은 상담 단계에서 확인해 주세요."),
    ]
    return (f'<h2>강남구 14개 법정동 중·고등 8개 과목 안내</h2>'
            + '<p>역삼동·개포동·청담동·삼성동·대치동·신사동·논현동·압구정동·자곡동·일원동·수서동·도곡동은 학교 소재 정보와 학년별 과목 상세 안내를 제공합니다. 세곡동·율현동은 이 페이지에서 통합 안내합니다. 학교가 기록되지 않았다는 이유로 해당 동 거주 학생을 제외하지 않습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 기록이 없는 동의 거주 학생 상담</h2>' + missing_html
            + '<p class="note">현재 자료에서 반포중학교의 동은 비어 있고 청담고등학교는 압구정동으로 기록되어 있어 강남구 동별 학교로 임의 배정하지 않았습니다. 거주 동과 재학 학교·수업 위치를 구분해 상담합니다.</p>'
            + '<h2>강남구 전체 중1~중3·고1~고3 4과목 학습 안내</h2>' + sections("강남구", 2)
            + '<h2>강남구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">강남구 학년·과목별 무료 체험 상담</a></p>')

def seocho_neighborhoods(region, names, source):
    """서초구 전용: 학교 소재가 확인되는 7개 법정동 상세 + 나머지 3개 통합 안내."""
    if region["slug"] != "서울-서초구":
        raise ValueError("서초구 전용 함수")
    legal = set([
    "방배동",
    "양재동",
    "우면동",
    "원지동",
    "잠원동",
    "반포동",
    "서초동",
    "내곡동",
    "염곡동",
    "신원동"
])
    if set(names) != legal:
        raise ValueError("서초구 법정동 목록 변경: 재검토 필요")
    by_dong = {}
    unknown = []
    for school in region["schools"]:
        if school["dong"]:
            if school["dong"] not in legal:
                unknown.append(school)
                continue
            by_dong.setdefault(school["dong"], []).append(school)
        else:
            unknown.append(school)
    missing = sorted(legal - set(by_dong))
    if len(region["schools"]) != 28 or len(by_dong) != 7 or set(missing) != {"내곡동", "염곡동", "원지동"} or len(unknown) != 2:
        raise ValueError("서초구 학교 자료 변경: 재검토 필요")

    local = {
        "방배동": "동덕여중·서문여중·이수중, 동덕여고·상문고·서문여고·서울웹툰애니메이션고가 소재 학교로 기록됩니다. 일반고와 특성화고의 실제 이수 과목을 구분하고 학교 시험 범위를 먼저 확인합니다.",
        "반포동": "방배중·세화여중·신반포중·원촌중과 반포고·세화고·세화여고가 소재 학교로 기록됩니다. 학교별 교과서와 수행평가 공지, 이수 과목을 확인해 내신 준비 범위를 정합니다.",
        "서초동": "서운중·서일중·서초중과 서울고·서초고·양재고가 소재 학교로 기록됩니다. 교과 과정은 학교와 학년에 따라 달라지므로 실제 시험 범위 및 모의고사 오답을 나누어 점검합니다.",
        "잠원동": "경원중·신동중이 소재 학교로 등록되어 있습니다. 고등학교 기록이 없다는 이유로 고등학생을 제외하지 않고 실제 재학 고교의 시험 범위를 기준으로 상담합니다.",
        "양재동": "언남중·언남고가 소재 학교로 기록됩니다. 중등 기초·서술형, 고등학교 내신·수능 학습 요구를 구분해 상담합니다.",
        "신원동": "내곡중이 소재 학교로 기록됩니다. 이 동에 등록된 고등학교가 없더라도 고등학생의 상담 가능 여부는 실제 재학 학교와 방문 장소를 확인해 판단합니다.",
        "우면동": "영동중이 소재 학교로 기록됩니다. 다른 동의 고등학교에 재학하는 학생은 거주지와 학교를 분리해 상담하며 교과서·시험 범위에 맞춘 학습 방향을 확인합니다."
    }
    generic = {
        "내곡동": "현재 중·고 학교 자료에서 내곡동 소재로 기록된 학교가 없습니다. 학생의 재학 학교와 방문 장소를 별도로 확인합니다.",
        "염곡동": "학교 데이터에 염곡동 소재 중·고 학교가 확인되지 않더라도 거주 학생의 4과목 상담 가능성을 제외하지 않습니다.",
        "원지동": "현재 학교 소재 기록이 없는 원지동은 서초구 대표 페이지에서 안내합니다. 실제 학교와 학년·수업 희망 조건을 상담에서 확인합니다."
    }
    grade_notes = {
        ("middle","math"): ("정수·문자식의 계산과 식 세우기 오류 확인", "연립방정식·일차함수 그래프와 서술형 풀이", "제곱근·이차방정식 및 고등 수학 기초 점검"),
        ("middle","english"): ("어휘·품사·문장 구조와 교과서 본문 이해", "문법·독해·영작 서술형 오답 근거 찾기", "긴 지문·어법·듣기 취약 유형 정리"),
        ("middle","korean"): ("독서 중심 문장과 주장·근거 구별", "시·소설의 표현 방법과 글의 구조 분석", "문법·비문학·작품 비교형 서술형 연습"),
        ("middle","science"): ("과학 용어와 관찰 사실을 분리해 설명", "실험 변인·대조군·결과 표 해석", "자료 그래프·단위·계산형 오답 검토"),
        ("high","math"): ("공통수학 개념·계산 근거와 학교 진도 확인", "실제 이수한 대수·미적분 등 과목의 취약 단원", "응시 과목에 맞는 기출 분석과 풀이 시간 점검"),
        ("high","english"): ("내신 교과서 및 모의고사 문장 구조 분석", "부교재·어법·서술형과 학교 시험 범위 대비", "수능 독해 지문 근거·시간 배분 검토"),
        ("high","korean"): ("공통국어 독서·문학·언어 개념 점검", "학교 이수 과목별 작품·독서 정보 구조 파악", "기출 오답 근거와 독서·문학 시간 관리"),
        ("high","science"): ("통합과학 탐구 자료·기본 개념 이해", "실제 이수 과학 과목별 실험·계산 오답 보완", "응시 체제와 이수 과목에 맞는 자료 해석"),
    }
    def sections(area, depth):
        prefix = "../" * depth
        result = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            result.append(f'<h2>{esc(area)} {esc(grade["full"])} 수학·영어·국어·과학 과외</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                items = "".join(f'<li>{marker}{i}: {esc(t)}</li>' for i, t in enumerate(grade_notes[gk,sk], 1))
                result.append(f'<h3{ident}>{esc(area)} {esc(grade["name"])} {esc(subject)}과외</h3>'
                              f'<p>학생의 실제 교과서·진도·최근 오답을 먼저 확인하고 개인별 보완 순서를 정합니다.</p>'
                              f'<ul>{items}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(result)

    links = []
    for dong in sorted(by_dong):
        path = f'area/{region["slug"]}/{dong}/'
        label = f'서울 서초구 {dong}'
        title = f'{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}'
        desc = f'{label} 중1~중3 고1~고3 4과목 과외. 실제 학교별 내신·서술형·수능 학습 방향, 방문·화상 가능 여부, 선생님 선정과 무료 체험 상담.'
        schools = by_dong[dong]
        school_html = "".join(school_li(s) for s in schools)
        faq = [
            (f"{dong} 방문과외를 받을 수 있나요?", "방문 수업은 거주지, 학년·과목·요일에 맞는 선생님이 있는지 상담 후 확인합니다. 즉시 가능하다고 보장하지 않으며 화상 수업도 비교합니다."),
            ("서초구의 다른 동에 있는 학교에 다녀도 되나요?", "네. 거주지와 재학 학교는 다릅니다. 실제 학교의 교과서·시험 범위·과제 자료를 알려 주시면 상담에 참고합니다."),
            ("중등·고등 국어와 과학도 상담하나요?", "중학생은 독서·문학·문법, 탐구·자료 해석을 살피고 고등학생은 실제 이수 교과와 시험 체제를 확인한 뒤 가능한 지도 과목을 안내합니다."),
            ("선생님은 어떤 기준으로 알아보나요?", "지도 가능한 학년·과목, 설명 방식, 시간대, 숙제·오답 관리와 학부모 소통 방식을 상담에서 확인합니다. 특정 학교 전담 선생님 보유를 주장하지 않습니다."),
            ("무료 체험과 수업료를 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험 적용 조건과 가능한 일정 역시 상담 단계에서 확인합니다."),
        ]
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), ("서초구", "area/서울-서초구/"), (dong, None))
        body = (nav + f'<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>'
                + f'<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생을 위한 1:1 과외 상담 안내입니다. 수학·영어·국어·과학과 방문·화상 수업의 가능 여부는 실제 상담에서 확인합니다.</p>'
                + f'<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_html}</ul>'
                + f'<p class="note">학교 소재 자료: {esc(source["name"])} {esc(source["date"])}. 과외나루와 학교의 제휴 또는 학교 전담 선생님을 의미하지 않습니다.</p>'
                + f'<p>{esc(local[dong])}</p>' + sections(dong, 3)
                + '<h2>학생 수준별 학습 상담</h2><ul>'
                + '<li>기초 단계: 최근 직접 푼 문제로 개념 누락과 계산·독해 실수를 구분합니다.</li>'
                + '<li>학교 내신: 실제 교과서·부교재·수행평가 공지와 서술형 범위를 확인합니다.</li>'
                + '<li>심화 및 수능: 학교 이수 과목과 현재 응시 체제, 기출 오답·시간 배분을 구분합니다.</li></ul>'
                + '<h2>선생님 선정과 수업 관리 확인</h2><p>상담 시 학생의 학교·학년·과목·취약 단원·희망 요일을 확인합니다. 선생님의 과목 지도 가능 범위, 숙제·오답 관리 방법, 학부모와의 수업 소통 방식도 함께 비교하세요. 확인되지 않은 배정이나 성적 향상을 보장하지 않습니다.</p>'
                + '<h2>방문·화상 및 수업료</h2><p>방문은 이동 가능 시간과 담당 선생님을 확인해야 합니다. 화상 수업은 학습 습관과 화면 집중도를 함께 고려합니다. 실제 수업료와 무료 체험 조건은 상담에서 안내합니다.</p>'
                + '<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>'
                + f'<h2>{esc(dong)} 과외 자주 묻는 질문</h2>' + faq_html(faq)
                + '<p><a class="btn btn--primary" href="../../../contact/">무료 체험·가능 시간 상담하기</a></p>'
                + '<p><a href="../">서초구 전체 법정동 안내</a></p>')
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title,
              "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),
              "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)])
              + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 소재 학교 {len(schools)}곳</li>')
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 안내</h3><p>{esc(generic[dong])} 실제 재학 학교와 학생의 학년·과목, 방문 희망 시간대를 확인합니다.</p>' for dong in missing)
    group_faq = [
        ("내곡동·염곡동·원지동도 과외 상담할 수 있나요?", "네. 학교 소재 데이터에 학교가 없다는 사실은 거주 학생의 과외 상담 가능 여부와 다릅니다. 방문 수업은 실제 가능한 선생님과 일정을 확인합니다."),
        ("반포중학교는 왜 특정 동 목록에 없나요?", "현재 학교 자료에서 반포중학교의 법정동 항목이 비어 있어 임의로 배정하지 않았습니다. 청담고등학교는 압구정동으로 표기되어 서초구 동별 목록에서 제외했습니다. 학교 소재와 재학 학교는 별도로 확인합니다."),
        ("무료 체험과 수업료를 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험 조건과 가능한 시간은 상담 단계에서 확인해 주세요."),
    ]
    return (f'<h2>서초구 10개 법정동 중·고등 8개 과목 안내</h2>'
            + '<p>방배동·반포동·서초동·잠원동·양재동·신원동·우면동은 학교 소재 정보와 학년별 과목 상세 안내를 제공합니다. 내곡동·염곡동·원지동은 이 페이지에서 통합 안내합니다. 학교가 기록되지 않았다는 이유로 해당 동 거주 학생을 제외하지 않습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 기록이 없는 동의 거주 학생 상담</h2>' + missing_html
            + '<p class="note">현재 자료에서 반포중학교의 동은 비어 있고 청담고등학교는 압구정동으로 기록되어 있어 서초구 동별 학교로 임의 배정하지 않았습니다. 거주 동과 재학 학교·수업 위치를 구분해 상담합니다.</p>'
            + '<h2>서초구 전체 중1~중3·고1~고3 4과목 학습 안내</h2>' + sections("서초구", 2)
            + '<h2>서초구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">서초구 학년·과목별 무료 체험 상담</a></p>')

def dongjak_neighborhoods(region, names, source):
    """동작구 전용: 학교 소재가 확인되는 6개 법정동 상세 + 나머지 3개 통합 안내."""
    if region["slug"] != "서울-동작구":
        raise ValueError("동작구 전용 함수")
    legal = {"노량진동", "상도동", "상도1동", "본동", "흑석동",
             "동작동", "사당동", "대방동", "신대방동"}
    if set(names) != legal:
        raise ValueError("동작구 법정동 목록 변경: 재검토 필요")
    by_dong = {}
    unknown = []
    for school in region["schools"]:
        if school["dong"]:
            if school["dong"] not in legal:
                raise ValueError("동작구 학교 소재 법정동 검토 필요")
            by_dong.setdefault(school["dong"], []).append(school)
        else:
            unknown.append(school)
    missing = sorted(legal - set(by_dong))
    if len(region["schools"]) != 24 or len(by_dong) != 6 or set(missing) != {"노량진동", "상도1동", "본동"}:
        raise ValueError("동작구 학교 자료 변경: 재검토 필요")

    local = {
        "대방동": "강남중·성남중·숭의여중·영등포중과 서울공고·성남고·숭의여고·영등포고가 데이터에 등록되어 있습니다. 학교별 교육과정과 학생의 실제 이수 과목을 먼저 구별해야 합니다.",
        "동작동": "동작중과 경문고가 소재 학교로 기록되어 있습니다. 같은 동에 거주해도 다른 학교에 재학할 수 있으므로 교과서·시험 범위와 수행평가 자료를 확인합니다.",
        "사당동": "남성중·사당중·상도중과 동작고가 데이터에 등록되어 있습니다. 중학교 내신과 고등 내신·모의고사 준비를 구분하여 상담하는 것이 좋습니다.",
        "상도동": "강현중·국사봉중·상현중·장승중이 등록되어 있습니다. 이 목록만으로 고등학생이 없다고 판단하지 않으며 실제 재학 고등학교를 확인해 수업 범위를 정합니다.",
        "신대방동": "대방중·문창중과 수도여고가 소재 학교로 확인됩니다. 거주 동보다 학생이 실제 사용하는 교과서·부교재와 시험 공지를 기준으로 계획을 세웁니다.",
        "흑석동": "동양중과 중앙대사범대부중이 등록되어 있습니다. 고등학교 소재지가 이 데이터에서 비어 있는 항목도 있으므로 주소를 추측해 학교를 추가하지 않습니다.",
    }
    generic = {
        "노량진동": "학교 소재 데이터에 노량진동으로 기록된 중·고등학교는 없습니다. 이 사실은 해당 동 거주 학생이 없거나 수업이 불가능하다는 뜻이 아닙니다.",
        "상도1동": "법정동 상도1동과 상도동은 데이터상 서로 구분됩니다. 이 목록에는 상도1동 소재 중·고등학교 기록이 없으므로 상도동의 학교를 임의로 옮겨 적지 않습니다.",
        "본동": "학교 소재 데이터에 본동으로 기록된 중·고등학교는 없습니다. 거주지와 통학 학교가 다를 수 있으므로 재학 학교명과 수업 장소를 각각 확인합니다.",
    }
    grade_notes = {
        ("middle","math"): ("정수·문자식의 계산과 식 세우기 오류 확인", "연립방정식·일차함수 그래프와 서술형 풀이", "제곱근·이차방정식 및 고등 수학 기초 점검"),
        ("middle","english"): ("어휘·품사·문장 구조와 교과서 본문 이해", "문법·독해·영작 서술형 오답 근거 찾기", "긴 지문·어법·듣기 취약 유형 정리"),
        ("middle","korean"): ("독서 중심 문장과 주장·근거 구별", "시·소설의 표현 방법과 글의 구조 분석", "문법·비문학·작품 비교형 서술형 연습"),
        ("middle","science"): ("과학 용어와 관찰 사실을 분리해 설명", "실험 변인·대조군·결과 표 해석", "자료 그래프·단위·계산형 오답 검토"),
        ("high","math"): ("공통수학 개념·계산 근거와 학교 진도 확인", "실제 이수한 대수·미적분 등 과목의 취약 단원", "응시 과목에 맞는 기출 분석과 풀이 시간 점검"),
        ("high","english"): ("내신 교과서 및 모의고사 문장 구조 분석", "부교재·어법·서술형과 학교 시험 범위 대비", "수능 독해 지문 근거·시간 배분 검토"),
        ("high","korean"): ("공통국어 독서·문학·언어 개념 점검", "학교 이수 과목별 작품·독서 정보 구조 파악", "기출 오답 근거와 독서·문학 시간 관리"),
        ("high","science"): ("통합과학 탐구 자료·기본 개념 이해", "실제 이수 과학 과목별 실험·계산 오답 보완", "응시 체제와 이수 과목에 맞는 자료 해석"),
    }
    def sections(area, depth):
        prefix = "../" * depth
        result = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            grade = D.GRADES[gk]
            result.append(f'<h2>{esc(area)} {esc(grade["full"])} 수학·영어·국어·과학 과외</h2>')
            for sk in ("math", "english", "korean", "science"):
                subject = D.SUBJECTS[sk]["name"]
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                items = "".join(f'<li>{marker}{i}: {esc(t)}</li>' for i, t in enumerate(grade_notes[gk,sk], 1))
                result.append(f'<h3{ident}>{esc(area)} {esc(grade["name"])} {esc(subject)}과외</h3>'
                              f'<p>학생의 실제 교과서·진도·최근 오답을 먼저 확인하고 개인별 보완 순서를 정합니다.</p>'
                              f'<ul>{items}</ul><p><a href="{prefix}{gk}-{sk}/">{esc(grade["name"])} {esc(subject)} 수업 안내</a></p>')
        return "".join(result)

    links = []
    for dong in sorted(by_dong):
        path = f'area/{region["slug"]}/{dong}/'
        label = f'서울 동작구 {dong}'
        title = f'{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}'
        desc = f'{label} 중1~중3 고1~고3 4과목 과외. 실제 학교별 내신·서술형·수능 학습 방향, 방문·화상 가능 여부, 선생님 선정과 무료 체험 상담.'
        schools = by_dong[dong]
        school_html = "".join(school_li(s) for s in schools)
        faq = [
            (f"{dong} 방문과외를 받을 수 있나요?", "방문 수업은 거주지, 학년·과목·요일에 맞는 선생님이 있는지 상담 후 확인합니다. 즉시 가능하다고 보장하지 않으며 화상 수업도 비교합니다."),
            ("동작구의 다른 동에 있는 학교에 다녀도 되나요?", "네. 거주지와 재학 학교는 다릅니다. 실제 학교의 교과서·시험 범위·과제 자료를 알려 주시면 상담에 참고합니다."),
            ("중등·고등 국어와 과학도 상담하나요?", "중학생은 독서·문학·문법, 탐구·자료 해석을 살피고 고등학생은 실제 이수 교과와 시험 체제를 확인한 뒤 가능한 지도 과목을 안내합니다."),
            ("선생님은 어떤 기준으로 알아보나요?", "지도 가능한 학년·과목, 설명 방식, 시간대, 숙제·오답 관리와 학부모 소통 방식을 상담에서 확인합니다. 특정 학교 전담 선생님 보유를 주장하지 않습니다."),
            ("무료 체험과 수업료를 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험 적용 조건과 가능한 일정 역시 상담 단계에서 확인합니다."),
        ]
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), ("동작구", "area/서울-동작구/"), (dong, None))
        body = (nav + f'<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>'
                + f'<p class="lead">{esc(dong)} 거주 중1~중3·고1~고3 학생을 위한 1:1 과외 상담 안내입니다. 수학·영어·국어·과학과 방문·화상 수업의 가능 여부는 실제 상담에서 확인합니다.</p>'
                + f'<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_html}</ul>'
                + f'<p class="note">학교 소재 자료: {esc(source["name"])} {esc(source["date"])}. 과외나루와 학교의 제휴 또는 학교 전담 선생님을 의미하지 않습니다.</p>'
                + f'<p>{esc(local[dong])}</p>' + sections(dong, 3)
                + '<h2>학생 수준별 학습 상담</h2><ul>'
                + '<li>기초 단계: 최근 직접 푼 문제로 개념 누락과 계산·독해 실수를 구분합니다.</li>'
                + '<li>학교 내신: 실제 교과서·부교재·수행평가 공지와 서술형 범위를 확인합니다.</li>'
                + '<li>심화 및 수능: 학교 이수 과목과 현재 응시 체제, 기출 오답·시간 배분을 구분합니다.</li></ul>'
                + '<h2>선생님 선정과 수업 관리 확인</h2><p>상담 시 학생의 학교·학년·과목·취약 단원·희망 요일을 확인합니다. 선생님의 과목 지도 가능 범위, 숙제·오답 관리 방법, 학부모와의 수업 소통 방식도 함께 비교하세요. 확인되지 않은 배정이나 성적 향상을 보장하지 않습니다.</p>'
                + '<h2>방문·화상 및 수업료</h2><p>방문은 이동 가능 시간과 담당 선생님을 확인해야 합니다. 화상 수업은 학습 습관과 화면 집중도를 함께 고려합니다. 실제 수업료와 무료 체험 조건은 상담에서 안내합니다.</p>'
                + '<p><a href="../../../visit/">방문과외</a> · <a href="../../../online/">화상과외</a> · <a href="../../../cost/">수업료 안내</a></p>'
                + f'<h2>{esc(dong)} 과외 자주 묻는 질문</h2>' + faq_html(faq)
                + '<p><a class="btn btn--primary" href="../../../contact/">무료 체험·가능 시간 상담하기</a></p>'
                + '<p><a href="../">동작구 전체 법정동 안내</a></p>')
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title,
              "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),
              "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        write(path + "index.html", head(title, desc, path, depth=3, jsonld=[ld, faq_ld(faq)])
              + f'<div class="page container"><article class="page__main">{body}</article></div>' + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 중등·고등 8개 과목·학년별 안내</a> · 소재 학교 {len(schools)}곳</li>')
    missing_html = "".join(f'<h3>{esc(dong)} 거주 중학생·고등학생 안내</h3><p>{esc(generic[dong])} 실제 재학 학교와 학생의 학년·과목, 방문 희망 시간대를 확인합니다.</p>' for dong in missing)
    group_faq = [
        ("노량진동·상도1동·본동도 과외 상담할 수 있나요?", "네. 학교 소재 기록과 거주 학생의 상담 가능 여부는 별개입니다. 방문 가능 선생님은 실제 시간과 조건에 따라 확인합니다."),
        ("흑석고등학교 소재지는 어디인가요?", "현재 사용한 학교 데이터에는 법정동 항목이 비어 있어 특정 동의 학교로 배정하지 않았습니다. 학교 소재지는 별도 공식 자료 확인이 필요합니다."),
        ("무료 체험과 수업료는 어떻게 확인하나요?", D.PRICE_NOTE + " 체험 시간과 적용 조건은 상담에서 확인해 주세요."),
    ]
    return (f'<h2>동작구 9개 법정동 중·고등 8개 과목 안내</h2>'
            + '<p>대방동·동작동·사당동·상도동·신대방동·흑석동은 학교 소재 정보와 학년별 과목 상세 안내를 제공합니다. 노량진동·상도1동·본동은 이 페이지에서 통합 안내합니다. 학교가 기록되지 않았다는 이유로 해당 동 거주 학생을 제외하지 않습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>학교 소재 기록이 없는 동의 거주 학생 상담</h2>' + missing_html
            + '<p class="note">학교 데이터에 법정동이 비어 있는 학교 1곳은 어느 동에도 임의 배정하지 않았습니다. 거주 동과 재학 학교·수업 위치를 구분해 상담합니다.</p>'
            + '<h2>동작구 전체 중1~중3·고1~고3 4과목 학습 안내</h2>' + sections("동작구", 2)
            + '<h2>동작구 상담 자주 묻는 질문</h2>' + faq_html(group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">동작구 학년·과목별 무료 체험 상담</a></p>')

def seoul_neighborhoods(region, names, source):
    if region["slug"] == "서울-강동구":
        from geo_gangdong import render as gangdong_render
        return gangdong_render(region, names, source, {
            "esc": esc, "D": D, "crumbs": crumbs, "faq_html": faq_html,
            "faq_ld": faq_ld, "write": write, "head": head, "foot": foot,
            "pages": pages, "lastmod_for": lastmod_for, "school_li": school_li,
        })
    if region["slug"] == "서울-송파구":
        from geo_songpa import render as songpa_render
        return songpa_render(region, names, source, {
            "esc": esc, "D": D, "crumbs": crumbs, "faq_html": faq_html,
            "faq_ld": faq_ld, "write": write, "head": head, "foot": foot,
            "pages": pages, "lastmod_for": lastmod_for,
        })
    if region["slug"] == "서울-강남구":
        return gangnam_neighborhoods(region, names, source)
    if region["slug"] == "서울-서초구":
        return seocho_neighborhoods(region, names, source)
    if region["slug"] == "서울-동작구":
        return dongjak_neighborhoods(region, names, source)
    if region["slug"] == "서울-관악구":
        return gwanak_neighborhoods(region, names, source)
    if region["slug"] == "서울-금천구":
        return geumcheon_neighborhoods(region, names, source)
    if region["slug"] == "서울-구로구":
        return guro_neighborhoods(region, names, source)
    if region["slug"] == "서울-영등포구":
        return yeongdeungpo_neighborhoods(region, names, source)
    if region["slug"] == "서울-양천구":
        return yangcheon_neighborhoods(region, names, source)
    if region["slug"] == "서울-강서구":
        return gangseo_neighborhoods(region, names, source)
    if region["slug"] == "서울-마포구":
        return mapo_neighborhoods(region, names, source)
    if region["slug"] == "서울-서대문구":
        return seodaemun_neighborhoods(region, names, source)
    if region["slug"] == "서울-은평구":
        return eunpyeong_neighborhoods(region, names, source)
    if region["slug"] == "서울-용산구":
        return yongsan_neighborhoods(region, names, source)
    if region["slug"] == "서울-중구":
        return jung_neighborhoods(region, names, source)
    if region["slug"] == "서울-종로구":
        return jongno_neighborhoods(region, names, source)
    if region["slug"] == "서울-성북구":
        return seongbuk_neighborhoods(region, names, source)
    if region["slug"] == "서울-노원구":
        return nowon_neighborhoods(region, names, source)
    if region["slug"] == "서울-도봉구":
        return dobong_neighborhoods(region, names, source)
    if region["slug"] == "서울-강북구":
        return gangbuk_neighborhoods(region, names, source)
    if region["slug"] == "서울-중랑구":
        return jungnang_neighborhoods(region, names, source)
    if region["slug"] == "서울-광진구":
        return gwangjin_neighborhoods(region, names, source)
    if region["slug"] == "서울-성동구":
        return seongdong_neighborhoods(region, names, source)
    if region["slug"] == "서울-동대문구":
        return dongdaemun_neighborhoods(region, names, source)
    district = region["sgg"]
    slug = region["slug"]
    schools_by_dong = {}
    for school in region["schools"]:
        schools_by_dong.setdefault(school["dong"], []).append(school)
    links = []
    other_names = []
    for dong in sorted(names):
        schools = schools_by_dong.get(dong, [])
        if not schools:
            other_names.append(esc(dong))
            continue
        path = f"area/{slug}/{dong}/"
        label = f"{district} {dong}"
        school_items = []
        for school in schools:
            school_items.append(school_li(school))
        title = f"{label} 중학생·고등학생 과외 | 수학·영어 방문 수업 상담 | {D.SITE_NAME}"
        desc = f'{label}에서 1:1 방문·화상 과외를 찾는 가정을 위한 안내. {schools[0]["name"]} 등 동네 학교 목록, 중등 수학과 고등 영어 내신 수업, 방문 일정 상담을 확인하세요.'
        nav = crumbs(3, ("서울 지역별 과외", "area/서울/"), (district, f"area/{slug}/"), (dong, None))
        body = f"""{nav}
<h1>{esc(label)} 중학생·고등학생 과외</h1>
<p class="lead">{esc(dong)}에서 수학이나 영어 방문과외를 찾으시면 과외나루에 다니는 학교, 학년, 희망 요일을 알려 주세요. 상담을 통해 해당 시간에 방문할 수 있는 선생님을 확인합니다.</p>
<h2>{esc(dong)}에 있는 중·고등학교</h2>
<ul class="schools">{"".join(school_items)}</ul>
<p class="note">학교 소재지는 {esc(source["name"])} {esc(source["date"])} 기준입니다. 다른 동에 있는 학교에 다녀도 재학 중인 학교 기준으로 상담합니다.</p>
<h2>아이에게 맞는 수업 알아보기</h2>
<ul class="plain"><li><a href="../../../middle-math/">중학생 수학 과외</a> 상담에는 최근 틀린 문제와 풀이를 준비해 주세요. 계산 실수인지, 식을 세우는 과정에서 막혔는지 함께 살펴봅니다.</li>
<li><a href="../../../high-english/">고등학생 영어 내신 과외</a>는 학교 교과서와 시험 범위에 맞춰 상담합니다. 시험에 들어가는 부교재나 모의고사 지문이 있다면 함께 알려 주세요.</li>
<li><a href="../../../middle-english/">중등 영어</a> · <a href="../../../high-math/">고등 수학</a> · <a href="../../../cost/">수업료 안내</a></li></ul>
<p><a class="btn btn--primary" href="../../../contact/">방문 가능 시간과 무료 체험 문의</a></p>"""
        full = f'<div class="page container"><article class="page__main">{body}</article></div>'
        write(path + "index.html", head(title, desc, path, depth=3) + full + foot(3))
        pages.append((path, lastmod_for(path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 과외</a> · 중·고등학교 {len(schools)}곳</li>')
    directory = f'<h2>{esc(district)} 동별 과외 상담</h2><ul class="schools">{"".join(links)}</ul>'
    if other_names:
        directory += f'<p>{" · ".join(other_names)}에 거주하는 학생도 <a href="../../contact/">방문 가능 여부를 문의</a>할 수 있습니다. 다니는 학교와 희망 요일을 알려 주세요.</p>'
    return directory


def build_area(posts):
    import shutil
    if (OUT / "area").exists(): shutil.rmtree(OUT / "area")   # 지역 구분이 바뀌면 옛 페이지가 남지 않게
    S = json.loads(read("data/schools.json")); regs = S["regions"]; src = S["source"]
    Q = lambda x: urllib.parse.quote(x, safe="/-_.")   # 한글 슬러그 링크는 퍼센트 인코딩
    seoul_dongs = json.loads(read("data/seoul_dongs.json"))["districts"]
    by_sido = {}
    for r in regs: by_sido.setdefault((r["sido"], r["sido_short"]), []).append(r)
    subj_links = "".join(f'<li><a href="../../{gk}-{sk}/">{g["name"]} {s["name"]} 과외</a></li>' for gk, g in D.GRADES.items() if gk != "elementary" for sk, s in D.SUBJECTS.items() if sk in ("math", "english", "korean"))
    note = f'<p class="note">학교 목록은 {esc(src["name"])} {src["date"]} 기준이며, 운영 중인 중·고등학교만 실었습니다. 과외나루는 학교와 공식 관계가 없고, 특정 학교 전담 선생님을 보유한 것처럼 안내하지 않습니다. 수업은 각 학교의 교과서와 시험 범위에 맞춰 1:1로 진행합니다.</p>'
    for (sido, short), lst in by_sido.items():
        for r in lst:
            slug = f"area/{r['slug']}/"
            name = f'{r["city"]} {r["gu"]}'.strip() if r["gu"] else r["sgg"]
            short_name = r["gu"] or r["sgg"]
            region_name = f"{short} {name}" if not name.startswith(short + " ") and name != short else name
            title = f"{region_name} 중·고등 수학·영어 과외 | 방문·화상 무료 체험 | {D.SITE_NAME}"
            desc = f"{region_name} 중·고등학생 수학·영어 내신 및 수능 대비 1:1 과외 상담. 화상 수업은 전국 가능하며 방문 가능 여부는 동네·과목·시간대에 따라 확인합니다. 무료 체험과 수업료 안내."
            def school_list(level):
                items = [x for x in r["schools"] if x["level"] == level]
                if not items: return f"<p class=\"muted\">{level} 없음</p>"
                return '<ul class="schools">' + "".join(f'<li>{school_page_links(x)[0]}{" <small>분교</small>" if x["branch"] else ""}<small>{esc(x["type"])}{(" · " + esc(x["dong"])) if x["dong"] else ""}</small>{school_page_links(x)[1]}</li>' for x in items) + "</ul>"
            dongs = " · ".join(r["dongs"]) if r["dongs"] else ""
            neighborhood_guide = seoul_neighborhoods(r, seoul_dongs[r["sgg"]], src) if short == "서울" else ""
            others = sorted((o for o in lst if o is not r), key=lambda o: (o["city"] != r["city"], o["sgg"]))   # 같은 시의 다른 구 먼저
            siblings = [(f'{(o["city"] + " " + o["gu"]) if o["gu"] else o["sgg"]} 과외', f'area/{Q(o["slug"])}/') for o in others][:10]
            # 지역 고유 내용 ① 학교 구성(나이스 데이터) — 설립·남녀공학·고교 유형
            def cnt(items, key): 
                c = {}
                for x in items: c[x[key]] = c.get(x[key], 0) + 1
                return c
            mids = [x for x in r["schools"] if x["level"] == "중학교"]; highs = [x for x in r["schools"] if x["level"] == "고등학교"]
            ty = cnt(r["schools"], "type"); co = cnt(r["schools"], "coedu"); ht = cnt([x for x in highs if x["hs_type"]], "hs_type")
            comp = []
            if len(ty) == 1: comp.append(f"{len(r['schools'])}곳 모두 {next(iter(ty))} 학교입니다")
            elif ty: comp.append("설립 유형은 " + "·".join(f"{k} {v}곳" for k, v in sorted(ty.items(), key=lambda kv: -kv[1])) + "입니다")
            if co.get("남") or co.get("여"): comp.append(f'남녀공학 {co.get("남여공학", 0)}곳 외에 ' + ", ".join(f"{lbl} {co[k]}곳" for k, lbl in (("남", "남학교"), ("여", "여학교")) if co.get(k)) + "이 있어 학교에 따라 학습 분위기가 다릅니다")
            else: comp.append("중·고등학교 모두 남녀공학입니다")
            if len(ht) == 1: comp.append(f"고등학교 {len(highs)}곳은 {'모두 ' if len(highs) > 1 else ''}{next(iter(ht))}입니다")
            elif ht: comp.append("고등학교는 " + "·".join(f"{k} {v}곳" for k, v in sorted(ht.items(), key=lambda kv: -kv[1])) + "으로 나뉘어, 같은 학년이라도 교과서와 내신 범위가 학교마다 다릅니다")
            if r["dongs"]: comp.append(f'학교가 있는 동은 {len(r["dongs"])}곳입니다')
            composition = f'<h2>{esc(short_name)} 학교 구성</h2><p>{esc(". ".join(comp))}.</p>'
            # 지역 고유 내용 ② 이 지역 학교 데이터로 쓴 글(시험·방학 일정)
            region_posts = [p for p in posts if p["region"] == r["slug"]]
            related = ("<h2>" + esc(short_name) + " 학교 일정 글</h2><p>이 지역 학교들의 나이스 학사일정을 학교별로 정리한 글입니다.</p><ul class=\"post-list\">" + "".join(f'<li><a href="../../blog/{p["slug"]}/">{esc(p["title"])}</a><span>{p["date"].isoformat()}</span></li>' for p in region_posts[:4]) + "</ul>") if region_posts else ""
            # 상담 안내 — 방문 가능 지역은 운영자 확인 전이므로 모든 지역에서 "상담에서 확인" (CLAIMS_TO_CONFIRM)
            consult = f'''<section class="cta-box" aria-labelledby="area-cta-h"><div><h2 id="area-cta-h">{esc(short_name)} 학생 상담</h2><p><a href="../../online/">화상과외</a>는 {esc(short_name)} 어디서나 바로 상담할 수 있습니다. <a href="../../visit/">방문과외</a>는 {esc(r["sgg"])} 안에서 가능한 선생님이 있는지 상담에서 확인해 드리고, 어려우면 화상으로 안내합니다. 상담과 {D.TRIAL}은 무료입니다.</p></div><div class="cta-box__actions"><a class="btn btn--primary btn--lg" href="../../contact/">무료 체험 상담하기</a><a class="btn btn--line btn--lg" href="tel:{D.PHONE_RAW}" data-track="tel_click">전화 상담하기</a></div></section>'''
            body = f"""{crumbs(2, ("지역별 과외", "area/"), (sido, f"area/{Q(short)}/"), (short_name, None))}
<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>
<p class="lead">{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다. 중등 내신과 고등 내신·수능 대비 수업을 안내합니다. 화상 수업은 전국에서 가능하며, 방문 수업은 거주 동네·과목·희망 시간대에 맞는 선생님이 있는지 확인해 드립니다.</p>
<h2>중등 수학·영어 수업에서 보는 내용</h2>
<ul class="plain">
<li><a href="../../middle-math/">중등 수학 과외</a>는 최근 오답과 풀이 과정을 보고 막히는 개념을 찾습니다. 학교 시험 범위에 맞춰 유형과 서술형 풀이를 연습합니다.</li>
<li><a href="../../middle-english/">중등 영어 과외</a>는 단어·문법·독해 중 어려운 부분을 확인하고, 학교 교과서 본문과 시험 범위에 맞춰 서술형을 연습합니다.</li>
</ul>
<h2>고등 내신·수능 수업에서 보는 내용</h2>
<ul class="plain">
<li><a href="../../high-math/">고등 수학 과외</a>는 학교 시험 범위의 개념과 서술형을 점검하고, 수능 준비 시에는 모의고사 오답을 바탕으로 취약 유형을 연습합니다.</li>
<li><a href="../../high-english/">고등 영어 과외</a>는 내신 교과서와 시험 지문의 어법·서술형을 살펴보고, 수능 준비 시에는 모의고사 지문으로 독해 전략을 연습합니다.</li>
</ul>
<p>무료 체험에서는 선생님의 설명 방식과 아이가 질문하기 편한지 확인할 수 있습니다. 수업료는 학년·과목·수업 시간과 희망 조건을 확인한 뒤 안내합니다. <a href="../../cost/">수업료 상담 안내</a></p>
{consult}
{neighborhood_guide}
<h2>{esc(short_name)} 중학교 {r["mid"]}곳</h2>
{school_list("중학교")}
<h2>{esc(short_name)} 고등학교 {r["high"]}곳</h2>
{school_list("고등학교")}
{note}
{composition}
{related}
{f'<h2>주요 지역</h2><p>{esc(dongs)} 등 {esc(short_name)} 전역의 학생이 상담 대상입니다. 관할 교육지원청: {esc(", ".join(r["offices"]))}.</p>' if dongs else f'<h2>관할 교육지원청</h2><p>{esc(", ".join(r["offices"]))}</p>'}
<h2>{esc(short_name)} 학생 상담에서 확인하는 것</h2>
<ul class="plain"><li>학교 이름 — 같은 {esc(short_name)} 안에서도 학교마다 교과서 출판사와 시험 범위·출제 방식이 다르므로, 수업은 아이가 다니는 학교 기준으로 맞춥니다</li><li>학년과 과목, 최근 시험에서 틀린 유형</li><li>희망 요일·시간대와 방문·화상 선호 — 방문을 원하시면 {esc(r["sgg"])} 안에서 가능한 선생님이 있는지 확인해 드리고, 어려우면 화상으로 안내합니다</li><li>아이 성향 — 옆에서 봐 줘야 집중이 되는지, 화면으로 소통이 되는지</li></ul>
<h2>과목별 수업 안내</h2>
<ul class="plain">{subj_links}</ul>
<p>초등학생은 <a href="../../elementary/">초등 과외</a> 안내를, 수업 방식은 <a href="../../online/">화상과외</a>·<a href="../../visit/">방문과외</a> 안내를 참고하세요.</p>"""
            if r["slug"] == "서울-강동구":
                title = f"{region_name} 9개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 9개 법정동 중1~중3 고1~고3 수학·영어·국어·과학 1:1 과외. 학교 소재 9개 동 상세, 방문·화상과 무료 체험·수업료 조건 상담."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                science_links = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + science_links, 1)
            if r["slug"] == "서울-송파구":
                title = f"{region_name} 13개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 중1~중3 고1~고3 수학·영어·국어·과학 1:1 상담. 학교 소재 11개 동 상세와 마천동·석촌동 통합 안내, 방문·화상·무료 체험 조건 확인."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                science_links = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + science_links, 1)
            if r["slug"] == "서울-강남구":
                title = f"{region_name} 14개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 14개 법정동 중1~중3 고1~고3 4과목 과외. 학교 소재 12개 동 상세, 세곡동·율현동 통합 안내와 방문·화상 상담."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-서초구":
                title = f"{region_name} 10개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 10개 법정동 중1~중3 고1~고3 4과목 과외. 학교 소재 7개 동 상세, 내곡동·염곡동·원지동 통합 안내와 방문·화상 상담."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-동작구":
                title = f"{region_name} 9개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 9개 법정동 중1~중3 고1~고3 4과목 과외 상담. 학교 소재 6개 동 상세 정보, 3개 동 통합 안내, 방문·화상 수업과 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                science_links = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + science_links, 1)
            if r["slug"] == "서울-관악구":
                title = f"{region_name} 3개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 봉천동·신림동·남현동 중1~중3 고1~고3 수학 영어 국어 과학 1:1 과외 상담. 학교 소재 2개 동 상세 안내와 남현동 통합 안내, 방문·화상 및 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-금천구":
                title = f"{region_name} 3개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 독산동·시흥동·가산동 중1~중3 고1~고3 수학 영어 국어 과학 1:1 과외 상담. 학교 소재 2개 동 상세 안내 및 가산동 통합 안내, 방문·화상과 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-구로구":
                title = f"{region_name} 10개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 10개 법정동 중1~중3 고1~고3 수학 영어 국어 과학 1:1 과외 상담. 학교 소재 8개 동 상세 안내와 가리봉동·온수동 통합 안내, 방문·화상과 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-마포구":
                title = f"{region_name} 26개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 26개 법정동의 중1~중3 고1~고3 수학 영어 국어 과학 과외 상담. 10개 동 학교 안내, 나머지 16개 거주 지역 통합 안내, 방문·화상 및 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-서대문구":
                title = f"{region_name} 20개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 20개 법정동의 중1~중3 고1~고3 수학 영어 국어 과학 과외 상담. 10개 동 학교 안내, 나머지 거주 지역 통합 안내, 방문·화상 및 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-은평구":
                title = f"{region_name} 11개 법정동 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 11개 법정동의 중1~중3 고1~고3 수학 영어 국어 과학 과외 상담. 8개 동 학교 안내, 녹번동·수색동·역촌동 통합 안내, 방문·화상 및 무료 체험."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-동대문구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 10개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-성동구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 17개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-광진구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 7개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-중랑구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 6개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
                body = body.replace("<h2>과목별 수업 안내</h2>", '<h2>중학생 국어·과학과 고등학생 국어·과학 상담</h2><p>중학생은 지문 근거와 서술형, 실험 조건과 그래프 해석을 점검합니다. 고등학생은 실제 이수 과목과 학교 시험 범위, 응시 체제에 맞춰 상담합니다.</p><h2>과목별 수업 안내</h2>', 1)
            if r["slug"] == "서울-강북구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 4개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
                body = body.replace("<h2>과목별 수업 안내</h2>", '<h2>중학생 국어·과학과 고등학생 국어·과학 상담</h2><p>중학생은 지문 근거와 서술형, 실험 조건과 그래프 해석을 점검합니다. 고등학생은 실제 이수 과목과 학교 시험 범위, 응시 체제에 맞춰 상담합니다.</p><h2>과목별 수업 안내</h2>', 1)
            if r["slug"] == "서울-도봉구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 4개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
                body = body.replace("<h2>과목별 수업 안내</h2>", '<h2>중학생 국어·과학과 고등학생 국어·과학 상담</h2><p>중학생은 지문 근거와 서술형, 실험 조건과 그래프 해석을 점검합니다. 고등학생은 실제 이수 과목과 학교 시험 범위, 응시 체제에 맞춰 상담합니다.</p><h2>과목별 수업 안내</h2>', 1)
            if r["slug"] == "서울-종로구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 87개 법정동의 중학생·고등학생 수학·영어·국어·과학 1:1 과외 상담. 학교 소재지와 거주지 구분, 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-중구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 74개 법정동 중학생·고등학생 수학·영어·국어·과학 1:1 과외 상담. 재학 학교와 거주지 구분, 방문·화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-용산구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 36개 법정동 중학생·고등학생 수학·영어·국어·과학 1:1 과외 상담. 재학 학교와 거주지 구분, 방문·화상과외, 무료 체험 및 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-성북구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 39개 법정동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 학교 소재지와 거주지 구분, 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-science/">{D.GRADES[gk]["name"]} 과학 과외</a></li>' for gk in ("middle", "high"))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
            if r["slug"] == "서울-노원구":
                title = f"{region_name} 중등·고등 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
                desc = f"{region_name} 5개 동 중학생·고등학생 1:1 수학·영어·국어·과학 과외 상담. 방문 가능 여부, 화상과외, 무료 체험과 수업료 안내."
                body = body.replace(f"<h1>{esc(region_name)} 중·고등 수학·영어 과외</h1>", f"<h1>{esc(region_name)} 중·고등 수학·영어·국어·과학 과외</h1>", 1)
                body = body.replace(f"{esc(region_name)} 중·고등학생의 1:1 수학·영어 과외를 상담합니다.", f"{esc(region_name)} 중·고등학생의 1:1 수학·영어·국어·과학 과외를 상담합니다.", 1)
                extra_subjects = "".join(f'<li><a href="../../{gk}-{sk}/">{D.GRADES[gk]["name"]} {D.SUBJECTS[sk]["name"]} 과외</a></li>' for gk in ("middle", "high") for sk in ("science",))
                body = body.replace(subj_links, subj_links + extra_subjects, 1)
                body = body.replace("<h2>과목별 수업 안내</h2>", '<h2>중학생 국어·과학과 고등학생 국어·과학 상담</h2><p>중학생은 지문 근거와 서술형, 실험 조건과 그래프 해석을 점검합니다. 고등학생은 실제 이수 과목과 학교 시험 범위, 응시 체제에 맞춰 상담합니다.</p><h2>과목별 수업 안내</h2>', 1)
            full = f'<div class="page container"><div class="page__grid"><article class="page__main">{body}</article>{aside(2, siblings + [(f"{sido} 전체", f"area/{Q(short)}/"), ("화상과외", "online/"), ("방문과외", "visit/")])}</div></div>'
            write(slug + "index.html", head(title, desc, slug, "", 2) + full + foot(2))
            pages.append((slug, lastmod_for(slug, body), "0.6"))

        # 시도 허브
        slug = f"area/{short}/"
        mid = sum(r["mid"] for r in lst); high = sum(r["high"] for r in lst)
        groups = {}
        for r in lst: groups.setdefault(r["city"] if r["gu"] else "", []).append(r)
        li = []
        for r in lst:
            label = f'{r["city"]} {r["gu"]}' if r["gu"] else r["sgg"]
            li.append(f'<li><a href="../{Q(r["slug"])}/">{esc(label)} 중·고등 수학·영어 과외</a><span>중 {r["mid"]} · 고 {r["high"]}</span></li>')
        title = f'{sido} 지역별 중·고등 수학·영어 과외 | 방문·화상 상담 | {D.SITE_NAME}'
        desc = f'{sido} {len(lst)}개 시·군·구의 중학교 {mid}곳·고등학교 {high}곳 학생을 위한 1:1 과외 상담. 지역을 고르면 그 지역 학교 목록과 상담 안내를 볼 수 있습니다.'
        body = f"""{crumbs(2, ("지역별 과외", "area/"), (sido, None))}
<h1>{esc(sido)} 지역별 과외</h1>
<p class="lead">{esc(sido)}에는 중학교 {mid}곳, 고등학교 {high}곳이 있습니다. 시·군·구를 고르면 그 지역 학교 목록과 상담 안내로 이동합니다. 화상 수업은 {esc(sido)} 어디서나 가능하고, 방문은 지역·시간대에 따라 상담에서 확인해 드립니다.</p>
<h2>시·군·구 선택</h2>
<ul class="post-list area-list">{"".join(li)}</ul>
{note}"""
        full = f'<div class="page container"><div class="page__grid"><article class="page__main">{body}</article>{aside(2, [(f"{o[1]} 지역별 과외", f"area/{Q(o[1])}/") for o in by_sido if o[1] != short][:8] + [("화상과외", "online/"), ("방문과외", "visit/")])}</div></div>'
        write(slug + "index.html", head(title, desc, slug, "", 2) + full + foot(2))
        pages.append((slug, lastmod_for(slug, body), "0.6"))

    # 전국 인덱스
    slug = "area/"
    li = "".join(f'<li><a href="{Q(short)}/">{esc(sido)}</a><span>{len(lst)}개 지역 · 중·고 {sum(r["mid"] + r["high"] for r in lst)}곳</span></li>' for (sido, short), lst in by_sido.items())
    total = sum(len(r["schools"]) for r in regs)
    title = f"전국 지역별 중·고등 수학·영어 과외 | 방문·화상 상담 | {D.SITE_NAME}"
    desc = f"전국 {len(regs)}개 시·군·구의 중·고등학교 {total}곳 학생을 위한 1:1 과외 상담 안내. 지역을 고르면 그 지역 학교 목록을 볼 수 있습니다. 화상은 전국, 방문은 상담에서 확인."
    body = f"""{crumbs(1, ("지역별 과외", None))}
<h1>전국 지역별 중·고등 수학·영어 과외</h1>
<p class="lead">사는 지역을 고르면 그 지역 중·고등학교 목록과 상담 안내를 볼 수 있습니다. 화상 수업은 전국 어디서나 가능하고, 방문은 지역·과목·시간대에 따라 상담에서 확인해 드립니다. 해외 거주 학생도 화상으로 한국 교과 과정 수업이 가능합니다.</p>
<h2>시·도 선택</h2>
<ul class="post-list area-list">{li}</ul>
{note.replace("../../", "../")}"""
    full = f'<div class="page container"><div class="page__grid"><article class="page__main">{body}</article>{aside(1, [(f"{g["name"]} 과외", f"{gk}/") for gk, g in D.GRADES.items()] + [("화상과외", "online/"), ("방문과외", "visit/")])}</div></div>'
    write(slug + "index.html", head(title, desc, slug, "", 1) + full + foot(1))
    pages.append((slug, lastmod_for(slug, body), "0.7"))


# ---------------------------------------------------------------- 블로그 치환: 학교별 시험 일정표 ({{EXAM_TABLE:slug}})
def _schedule_backlink(slug, kind):
    """서울 구 일정표 아래 구 단위 중등 과외 페이지 링크(v13/engine.schedule_backlink, 공개 일정 이후만)."""
    try:
        from v13 import engine as _v13e
        return _v13e.schedule_backlink(slug, kind)
    except Exception:
        return ""

def exam_table(slug):
    f = ROOT / "data" / "exam_schedule.json"
    if not f.exists(): return ""
    E = json.loads(f.read_text(encoding="utf-8")); r = E["regions"].get(slug)
    if not r: return ""
    def fmt(e):
        a, z = e["start"], e["end"]
        d1 = f"{int(a[5:7])}월 {int(a[8:])}일"; d2 = f"{int(z[5:7])}월 {int(z[8:])}일" if z != a else ""
        return f'{esc(e["name"])} <span class="muted">{d1}{(" ~ " + d2) if d2 else ""}</span>'
    rows = []
    for sch in r["schools"]:
        ev = sch["events"]
        cell = "<br>".join(fmt(e) for e in ev) if ev else '<span class="muted">나이스 학사일정 미등록</span>'
        rows.append(f'<tr><th scope="row">{esc(sch["name"])}<small>{esc(sch["type"])}{(" · " + esc(sch["dong"])) if sch["dong"] else ""}</small></th><td>{cell}</td></tr>')
    reg_n = sum(1 for x in r["schools"] if x["events"])
    frm, to = r["range"]
    cap = f'{esc(r["sido"])} {esc(r["sgg"])} {esc(r["level"])} {len(r["schools"])}곳의 {int(frm[4:6])}월~{int(to[4:6])}월 시험 관련 학사일정 (나이스 교육정보 개방포털 학사일정, {E["fetched"].get(slug, "")} 조회). 일정을 등록한 학교 {reg_n}곳. 학교 사정으로 바뀔 수 있으니 학교 공지가 우선입니다.'
    return f'<div class="exam-wrap"><table class="exam"><caption>{cap}</caption><thead><tr><th scope="col">학교</th><th scope="col">시험 일정</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>' + _schedule_backlink(slug, "exam")

def vacation_table(slug):
    """학교별 겨울방학 일정표 ({{VACATION_TABLE:slug}}). data/vacation_schedule.json(tools_vacation_schedule.py)."""
    f = ROOT / "data" / "vacation_schedule.json"
    if not f.exists(): return ""
    E = json.loads(f.read_text(encoding="utf-8")); r = E["regions"].get(slug)
    if not r: return ""
    def fmt(e):
        a, z = e["start"], e["end"]
        d1 = f"{int(a[5:7])}월 {int(a[8:])}일"; d2 = f"{int(z[5:7])}월 {int(z[8:])}일" if z != a else ""
        return f'{esc(e["name"])} <span class="muted">{d1}{(" ~ " + d2) if d2 else ""}</span>'
    rows = []
    for sch in r["schools"]:
        ev = sch["events"]
        cell = "<br>".join(fmt(e) for e in ev) if ev else '<span class="muted">나이스 학사일정 미등록</span>'
        rows.append(f'<tr><th scope="row">{esc(sch["name"])}<small>{esc(sch["type"])}{(" · " + esc(sch["dong"])) if sch["dong"] else ""}</small></th><td>{cell}</td></tr>')
    reg_n = sum(1 for x in r["schools"] if x["events"])
    frm, to = r["range"]
    cap = f'{esc(r["sido"])} {esc(r["sgg"])} {esc(r["level"])} {len(r["schools"])}곳의 {int(frm[:4])}년 {int(frm[4:6])}월~{int(to[:4])}년 {int(to[4:6])}월 방학·종업식·졸업식·개학 학사일정 (나이스 교육정보 개방포털 학사일정, {E["fetched"].get(slug, "")} 조회). 일정을 등록한 학교 {reg_n}곳. 학교 사정으로 바뀔 수 있으니 학교 공지가 우선입니다.'
    return f'<div class="exam-wrap"><table class="exam"><caption>{cap}</caption><thead><tr><th scope="col">학교</th><th scope="col">겨울방학 관련 일정</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>' + _schedule_backlink(slug, "vacation")

def expand_shortcodes(html_text):
    html_text = re.sub(r"\{\{EXAM_TABLE:([^}]+)\}\}", lambda m: exam_table(m.group(1).strip()), html_text)
    return re.sub(r"\{\{VACATION_TABLE:([^}]+)\}\}", lambda m: vacation_table(m.group(1).strip()), html_text)

# ---------------------------------------------------------------- 블로그
def slugify(s):
    s = re.sub(r"[^\w\-가-힣]+", "-", s.strip().lower()).strip("-")
    return s[:80] or "post"

def load_posts():
    posts = []
    for f in sorted((ROOT / "posts").glob("*.md")):
        if f.name.lower() in ("readme.md", "keywords.md"): continue
        text = f.read_text(encoding="utf-8")
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
        if not m:
            print(f"[건너뜀] {f.name}: 맨 위에 --- 로 감싼 정보(title, date 등)가 없습니다"); continue
        meta = yaml.safe_load(m.group(1)) or {}
        body_md = m.group(2)
        if "title" not in meta: print(f"[건너뜀] {f.name}: title이 없습니다"); continue
        date = meta.get("date") or datetime.date.fromtimestamp(f.stat().st_mtime)
        if isinstance(date, datetime.datetime): date = date.date()
        if isinstance(date, str): date = datetime.date.fromisoformat(date[:10])
        slug = meta.get("slug") or slugify(f.stem)
        body_html = expand_shortcodes(markdown.markdown(body_md, extensions=["extra", "sane_lists"]))
        region = re.search(r"\{\{(?:EXAM|VACATION)_TABLE:([^}]+)\}\}", body_md)   # 지역 페이지 "관련 글" 연결용
        plain = re.sub(r"<[^>]+>", "", body_html)
        desc = meta.get("description") or re.sub(r"\s+", " ", plain).strip()[:150]
        posts.append({"title": str(meta["title"]), "date": date, "slug": slug, "html": body_html, "desc": desc,
                      "keywords": meta.get("keywords", ""), "grade": meta.get("grade", ""), "subject": meta.get("subject", ""), "updated": str(meta.get("updated", "") or ""), "region": region.group(1).strip() if region else ""})
    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts

def build_blog(posts):
    for p in posts:
        slug = f"blog/{p['slug']}/"
        title = f'{p["title"]} | {D.SITE_NAME} 블로그'
        related = [q for q in posts if q is not p and (q["grade"] == p["grade"] or q["subject"] == p["subject"])][:4] or [q for q in posts if q is not p][:4]
        rel_html = "".join(f'<li><a href="../{q["slug"]}/">{esc(q["title"])}</a><span>{q["date"].isoformat()}</span></li>' for q in related)
        mod = p["updated"] or p["date"].isoformat()
        ld = {"@context": "https://schema.org", "@type": "Article", "headline": p["title"], "description": p["desc"],
              "datePublished": p["date"].isoformat(), "dateModified": mod,
              "author": {"@type": "Organization", "name": D.SITE_NAME}, "publisher": {"@type": "Organization", "name": D.SITE_NAME},
              "mainEntityOfPage": f"{D.SITE_URL}/{slug}"}
        extra = f'<meta property="article:published_time" content="{p["date"].isoformat()}">'
        hubs = []
        if p["grade"] in D.GRADES and p["subject"] in D.SUBJECTS:
            hubs.append((f'{D.GRADES[p["grade"]]["name"]} {D.SUBJECTS[p["subject"]]["name"]} 과외', f'{p["grade"]}-{p["subject"]}/'))
        if p["grade"] in D.GRADES: hubs.append((f'{D.GRADES[p["grade"]]["name"]} 과외', f'{p["grade"]}/'))
        body = f"""{crumbs(2, ("블로그", "blog/"), (p["title"], None))}
<h1>{esc(p["title"])}</h1>
<p class="post-meta"><time datetime="{p["date"].isoformat()}">{p["date"].strftime("%Y년 %m월 %d일")}</time>{(' · 수정 ' + p["updated"]) if p["updated"] else ''}</p>
<div class="post">{p["html"]}</div>
<h2>함께 읽기</h2>
<ul class="post-list">{rel_html}</ul>"""
        full = f'<div class="page container"><div class="page__grid"><article class="page__main">{body}</article>{aside(2, hubs + [("화상과외", "online/"), ("방문과외", "visit/"), ("수업료 상담 안내", "cost/")])}</div></div>'
        write(slug + "index.html", head(title, p["desc"], slug, extra, 2, ld, "article") + full + foot(2))
        pages.append((slug, lastmod_for(slug, p["html"], fixed=mod), "0.7"))

    per = 30
    chunks = [posts[i:i + per] for i in range(0, max(len(posts), 1), per)] or [[]]
    for n, chunk in enumerate(chunks, 1):
        slug = "blog/" if n == 1 else f"blog/page/{n}/"
        depth = 1 if n == 1 else 3
        rel = "../" * depth
        items = "".join(f'<li><a href="{rel}blog/{q["slug"]}/">{esc(q["title"])}</a><span>{q["date"].isoformat()}</span><p>{esc(q["desc"][:110])}</p></li>' for q in chunk) or "<li>첫 글을 준비하고 있습니다.</li>"
        nav = ""
        if n > 1: nav += f'<a href="{rel}blog/{"" if n == 2 else f"page/{n-1}/"}">← 이전</a> '
        if n < len(chunks): nav += f'<a href="{rel}blog/page/{n+1}/">다음 →</a>'
        body = f"""{crumbs(depth, ("블로그", None))}
<h1>과외 블로그</h1>
<p class="lead">학년별·과목별 공부 고민과 과외 선택에 필요한 정보를 정리합니다. 글 {len(posts)}개.</p>
<ul class="post-list post-list--full">{items}</ul>
<p class="crumbs">{nav}</p>"""
        full = f'<div class="page container"><div class="page__grid"><article class="page__main">{body}</article>{aside(depth, [(f"{g["name"]} 과외", f"{gk}/") for gk, g in D.GRADES.items()] + [("화상과외", "online/"), ("방문과외", "visit/"), ("수업료 상담 안내", "cost/")])}</div></div>'
        pg = f" ({n}페이지)" if n > 1 else ""
        write(slug + "index.html", head(f"과외 블로그{pg} | 학년별·과목별 공부와 과외 선택 안내 | {D.SITE_NAME}", f"초중고 과외, 화상과외, 방문과외에 대한 글{pg}. 학년별 공부법, 과외 선택 기준, 선생님 고르는 법.", slug, "", depth) + full + foot(depth))
        pages.append((slug, lastmod_for(slug, items), "0.6"))

# ---------------------------------------------------------------- sitemap / rss / robots
def build_feeds(posts):
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, mod, pri in pages:
        sm.append(f"  <url><loc>{D.SITE_URL}/{urllib.parse.quote(path, safe='/-_.')}</loc><lastmod>{mod}</lastmod><priority>{pri}</priority></url>")
    sm.append("</urlset>")
    write("sitemap.xml", "\n".join(sm))
    now = email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc))
    rss = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>',
           f"<title>{esc(D.SITE_NAME)} 블로그</title><link>{D.SITE_URL}/blog/</link><description>초중고 과외, 화상과외, 방문과외 안내</description><language>ko</language><lastBuildDate>{now}</lastBuildDate>",
           f'<atom:link href="{D.SITE_URL}/rss.xml" rel="self" type="application/rss+xml"/>']
    for p in posts[:50]:
        d = email.utils.format_datetime(datetime.datetime.combine(p["date"], datetime.time(9, 0), tzinfo=datetime.timezone(datetime.timedelta(hours=9))))
        rss.append(f"<item><title>{esc(p['title'])}</title><link>{D.SITE_URL}/blog/{p['slug']}/</link><guid>{D.SITE_URL}/blog/{p['slug']}/</guid><pubDate>{d}</pubDate><description>{esc(p['desc'])}</description></item>")
    rss.append("</channel></rss>")
    write("rss.xml", "\n".join(rss))
    write("robots.txt", f"User-agent: *\nAllow: /\nUser-agent: Yeti\nAllow: /\n\nSitemap: {D.SITE_URL}/sitemap.xml\n")
    LASTMOD_FILE.write_text(json.dumps(LASTMOD, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")

def build_redirects():
    """data/redirects.json 의 옛 주소에 새 주소로 즉시 이동하는 페이지를 만든다(GitHub Pages는 서버 리다이렉트 불가). 사이트맵 제외."""
    f = ROOT / "data" / "redirects.json"
    if not f.exists():
        return 0
    n = 0
    for old, new in json.loads(f.read_text(encoding="utf-8"))["map"].items():
        if not (OUT / new / "index.html").exists() or (OUT / old / "index.html").exists():
            continue
        url = f"{D.SITE_URL}/{urllib.parse.quote(new, safe='/-_.')}"
        write(old + "index.html", f'<!doctype html>\n<!-- gwanaru-redirect -->\n<html lang="ko"><head><meta charset="utf-8"><title>주소가 바뀌었습니다 | {D.SITE_NAME}</title>'
              f'<link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={url}"><script>location.replace("{url}")</script></head>'
              f'<body><p>이 페이지는 <a href="{url}">새 주소</a>로 옮겼습니다.</p></body></html>\n')
        n += 1
    return n

if __name__ == "__main__":
    posts = load_posts()
    build_index(posts)
    build_keyword_pages(posts)
    build_area(posts)
    build_blog(posts)
    from data.geo_v10_release import apply as apply_v10
    apply_v10(globals())
    from data.geo_v12_macheon import apply as apply_v12
    apply_v12(globals())
    from v13.release import apply as apply_v13
    apply_v13(globals())
    build_feeds(posts)
    n_red = build_redirects()
    print(f"옛 주소 이동 페이지 {n_red}개")
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"완료: 페이지 {len(pages)}개 (블로그 글 {len(posts)}개) → {OUT}")
