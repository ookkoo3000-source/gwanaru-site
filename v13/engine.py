# -*- coding: utf-8 -*-
"""공통 페이지 렌더러. 마천동 V12 렌더러를 지역 단계(시·도/시·군·구/법정동)와 학교 페이지까지 일반화한 것.

출력 셸(헤더·푸터·빠른 상담 팝업)은 build.py의 head/foot, 수업료 계산기·가격 문구·CSS는 V10(geo_v10_release)을 그대로 쓴다.
V12 마천동 원고를 이 엔진으로 렌더링하면 운영 페이지와 동일한 HTML이 나오는 것을 `python -m v13 compare-v12`로 확인한다.
"""
import html
import json
import re

from . import config as C
from . import registry as R

e = html.escape


# ---------------------------------------------------------------- 이름·링크

def labels(page_id):
    """페이지의 표시 이름들. place=동/구/학교명, grade_word, subject_word."""
    p = R.parse_id(page_id)
    reg = R.region(p["slug"])
    if p["kind"] == "school":
        place = p["school"]["name"]
    else:
        place = p["dong"] or reg["sgg"]
    return {"p": p, "region": reg, "place": place,
            "grade_word": C.GRADES.get(p["grade"], ""), "subject_word": C.SUBJECTS.get(p["subject"], "")}


def short_label(page_id):
    L = labels(page_id)
    p = L["p"]
    if p["kind"] == "school":
        return f"{L['place']} {L['subject_word']}과외" if p["subject"] else f"{L['place']} 안내"
    if not p["tail"]:
        return f"{L['place']} 종합"
    return f"{L['grade_word']} {L['subject_word']}" if p["subject"] else f"{L['grade_word']} 전체"


def sido_link(reg):
    path = f"area/{reg['sido_short']}/"
    return path if (C.ROOT / path / "index.html").exists() else "area/"


def crumb(page_id):
    L = labels(page_id)
    p, reg = L["p"], L["region"]
    # 시·도/시·군·구 링크는 기존 지역 페이지와 같은 한글 경로 그대로(브라우저가 인코딩), 하위 링크는 퍼센트 인코딩
    parts = ['<a href="/">홈</a>', f'<a href="/{sido_link(reg)}">{e(reg["sido_short"])}</a>',
             f'<a href="/{R.area_path(p["slug"])}">{e(reg["sgg"])}</a>']
    if p["kind"] == "school":
        s = p["school"]
        if s.get("dong"):
            dpath = R.area_path(p["slug"], s["dong"])
            if (C.ROOT / dpath / "index.html").exists():
                parts.append(f'<a href="/{R.enc(dpath)}">{e(s["dong"])}</a>')
        if p["subject"]:
            parts.append(f'<a href="/{R.enc(R.school_path(p["code"]))}">{e(s["name"])}</a>')
            parts.append(e(L["subject_word"]))
        else:
            parts.append(e(s["name"]))
        return '<p class="crumb">' + " / ".join(parts) + "</p>"
    if p["dong"]:
        if p["tail"]:
            parts.append(f'<a href="/{R.enc(R.area_path(p["slug"], p["dong"]))}">{e(p["dong"])}</a>')
        else:
            parts.append(e(p["dong"]))
    base = R.area_path(p["slug"], p["dong"])
    if p["tail"]:
        if p["subject"] and not p["dong"] and not (C.ROOT / base / p["grade"] / "index.html").exists():
            # 구 단위 학년·과목 페이지: 구 단위 학년 대표 페이지가 없으면 링크 없이 표시
            parts.append(e(L["grade_word"]))
            parts.append(e(L["subject_word"]))
        elif p["subject"]:
            parts.append(f'<a href="/{R.enc(base + p["grade"] + "/")}">{e(L["grade_word"])}</a>')
            parts.append(e(L["subject_word"]))
        else:
            parts.append(e(L["grade_word"]))
    return '<p class="crumb">' + " / ".join(parts) + "</p>"


def related_ids(page_id, available=None):
    """관련 링크 대상 id 목록. available(존재하는 id 집합)이 주어지면 그 안의 것만."""
    L = labels(page_id)
    p = L["p"]
    out = []
    if p["kind"] == "school":
        base = R.school_path(p["code"])
        if p["subject"]:
            out.append(base)
            out += [base + s + "/" for s in C.SUBJECTS if s != p["subject"]]
        else:
            out += [base + s + "/" for s in C.SUBJECTS]
        if p["school"].get("dong"):
            out.append(R.area_path(p["slug"], p["school"]["dong"]))
            out.append(R.area_path(p["slug"], p["school"]["dong"], p["grade"] + ("-" + p["subject"] if p["subject"] else "")))
    else:
        base = R.area_path(p["slug"], p["dong"])
        grades, subjects = list(C.GRADES), list(C.SUBJECTS)
        if not p["tail"]:
            out += [base + g + "/" for g in grades]
            out += [base + f"{g}-{s}/" for g in grades for s in subjects]
            # V12와 같은 순서: 중학생 전체, 고등학생 전체, 중 4과목, 고 4과목
            out = [base + "middle/", base + "high/"] + [base + f"middle-{s}/" for s in subjects] + [base + f"high-{s}/" for s in subjects]
        else:
            other = "high" if p["grade"] == "middle" else "middle"
            if p["subject"]:
                out = [base, base + p["grade"] + "/"] + [base + f"{p['grade']}-{s}/" for s in subjects if s != p["subject"]] + [base + f"{other}-{p['subject']}/"]
            else:
                out = [base] + [base + f"{p['grade']}-{s}/" for s in subjects] + [base + other + "/"]
    if available is not None:
        out = [i for i in out if i in available or (C.ROOT / i / "index.html").exists()]
    return out


def related(page_id, available=None):
    L = labels(page_id)
    links = "".join(f'<a href="{R.enc(R.url(t))}">{e(short_label(t))}</a>' for t in related_ids(page_id, available))
    links += f'<a href="/{R.area_path(L["p"]["slug"])}">{e(L["region"]["sgg"])} 전체</a>'
    return ('<section class="r-section"><div class="r-wrap"><h2>관련 지역·학년별 수업 안내</h2>'
            f'<div class="pilot-links">{links}</div></div></section>')


# ---------------------------------------------------------------- 조각(V12와 동일 출력)

def hero(page_id, d):
    facts = "".join(f"<span>{e(x)}</span>" for x in d["facts"])
    return ('<section class="r-hero"><div class="r-wrap">' + crumb(page_id)
            + '<div class="r-kicker">GWANARU · PERSONAL TUTORING</div>'
            + f'<h1>{e(d["h1"])}</h1><p>{d["hero"]}</p>'
            + f'<div class="r-facts">{facts}</div>'
            + '<div class="r-cta-row"><a class="r-btn" href="/contact/">우리 아이 학습 상담 →</a>'
            + '<a class="r-jump" href="#tuition">수업료 확인 ↓</a></div></div></section>')


def prose_html(items):
    out = []
    for it in items:
        if isinstance(it, str):
            out.append(f"<p>{it}</p>")
        elif "h3" in it:
            out.append(f"<h3>{e(it['h3'])}</h3>")
        elif "ul" in it:
            out.append("<ul>" + "".join(f"<li>{x}</li>" for x in it["ul"]) + "</ul>")
        elif "ol" in it:
            out.append("<ol>" + "".join(f"<li>{x}</li>" for x in it["ol"]) + "</ol>")
        else:
            raise ValueError(("알 수 없는 본문 항목", it))
    return '<div class="r-prose">' + "".join(out) + "</div>"


def section_html(sec, shared=False):
    cls = "r-section alt" if sec.get("alt") else "r-section"
    marker = ' data-shared="1"' if shared else ""
    out = [f'<section class="{cls}"{marker}><div class="r-wrap"><h2>{e(sec["h2"])}</h2>']
    if sec.get("lead"):
        out.append(f'<p class="r-lead">{sec["lead"]}</p>')
    if sec.get("prose"):
        out.append(prose_html(sec["prose"]))
    if sec.get("cards"):
        cards = []
        for c in sec["cards"]:
            link = f' <a href="{R.enc(c["href"])}">{e(c.get("link", "자세히 보기 →"))}</a>' if c.get("href") else ""
            cards.append(f'<article class="r-card"><h3>{e(c["h3"])}</h3><p>{c["p"]}{link}</p></article>')
        out.append('<div class="r-grid">' + "".join(cards) + "</div>")
    if sec.get("example"):
        ex = sec["example"]
        out.append('<div class="r-example"><strong>' + e(ex["title"]) + "</strong>"
                   + "".join(f"<p>{p}</p>" for p in ex["p"]) + "</div>")
    if sec.get("table"):
        t = sec["table"]
        head = "".join(f'<th scope="col">{e(h)}</th>' for h in t["head"])
        rows = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in t["rows"])
        out.append(f'<div class="r-table"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>')
    if sec.get("after"):
        out.append(prose_html(sec["after"]))
    if sec.get("note"):
        out.append(f'<p class="r-note">{sec["note"]}</p>')
    out.append("</div></section>")
    return "".join(out)


def faq_block(faq):
    items = "".join(f"<details><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in faq)
    return f'<section class="r-section"><div class="r-wrap"><h2>자주 묻는 질문</h2><div class="r-faq">{items}</div></div></section>'


def end_block(d):
    return ('<section class="r-section"><div class="r-wrap"><h2>우리 아이에게 맞는 수업 찾기</h2>'
            f'<div class="r-end"><p>{d["end"]}</p>'
            '<a class="r-btn" href="/contact/">무료 체험·과외 상담하기 →</a></div></div></section>')


# ---------------------------------------------------------------- 학교 공식 정보(자동, 수집 자료만)

def _fmt_range(ev):
    a, b = ev["start"], ev["end"]
    return a if a == b else f"{a} ~ {b}"


def school_info_section(code):
    """수집된 학교기본정보·학사일정만으로 만든 섹션. 수집되지 않은 항목은 표에 넣지 않는다."""
    s = R.school(code)
    d = R.school_detail(code)
    from .schedules import is_current, korea_today

    sch = R.school_schedule(code)
    schedule_fetched = (sch or {}).get("fetched") or R.schedule()["fetched"].get(s["region"], "")
    schedule_current = is_current(sch, korea_today(), schedule_fetched)
    det = R.details()
    fetched = det["fetched"].get(s["region"], "")
    rows = [["학교명", e(s["name"])], ["구분", e(" · ".join(x for x in (s["level"], s.get("type", ""), s.get("coedu", ""), s.get("hs_type", "")) if x))]]
    if d:
        if d.get("address"):
            rows.append(["도로명 주소", e(d["address"]) + (f' <small>{e(d["address_detail"])}</small>' if d.get("address_detail") else "")])
        if d.get("homepage"):
            hp = d["homepage"] if d["homepage"].startswith("http") else "http://" + d["homepage"]
            rows.append(["공식 홈페이지", f'<a href="{e(hp)}" rel="noopener">{e(d["homepage"])}</a>'])
        if d.get("office"):
            rows.append(["관할 교육지원청", e(d["office"])])
        if d.get("founded") and len(d["founded"]) == 8:
            rows.append(["개교", e(f"{d['founded'][:4]}년 {int(d['founded'][4:6])}월 {int(d['founded'][6:])}일")])
    parts = ['<section class="r-section alt" data-auto="1"><div class="r-wrap"><h2>' + e(s["name"]) + ' 공식 정보</h2>',
             '<div class="r-table"><table><thead><tr><th scope="col">항목</th><th scope="col">내용</th></tr></thead><tbody>'
             + "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows) + "</tbody></table></div>"]
    if not schedule_current:
        parts.append('<p class="r-note">현재 학년도 학사일정의 최신 조회 결과를 확인할 수 없습니다. 시험과 방학 날짜는 학교 공지에서 확인해 주세요.</p>')
    elif sch.get("registered"):
        exams = [x for x in sch["events"] if x["kind"] == "exam"]
        cal = [x for x in sch["events"] if x["kind"] != "exam"]
        if exams:
            parts.append('<h3 style="margin:26px 0 10px;font-size:21px">나이스에 등록된 시험 일정</h3>'
                         '<div class="r-table"><table><thead><tr><th scope="col">일정명</th><th scope="col">날짜</th></tr></thead><tbody>'
                         + "".join(f"<tr><td>{e(x['name'])}</td><td>{_fmt_range(x)}</td></tr>" for x in exams) + "</tbody></table></div>")
        if cal:
            parts.append('<h3 style="margin:26px 0 10px;font-size:21px">방학·개학·입학·졸업</h3>'
                         '<div class="r-table"><table><thead><tr><th scope="col">일정명</th><th scope="col">날짜</th></tr></thead><tbody>'
                         + "".join(f"<tr><td>{e(x['name'])}</td><td>{_fmt_range(x)}</td></tr>" for x in cal) + "</tbody></table></div>")
        parts.append(f'<p class="r-note">학사일정: 나이스 교육정보 개방포털 학사일정({sch["from"][:4]}-{sch["from"][4:6]}-{sch["from"][6:]} ~ {sch["to"][:4]}-{sch["to"][4:6]}-{sch["to"][6:]}, {e(schedule_fetched)} 조회). '
                     '학교가 등록한 그대로 옮겼고 시험 범위·과목은 담지 않습니다. 변경될 수 있으므로 학교 공지를 우선하세요.</p>')
    else:
        parts.append(f'<p class="r-note">{e(schedule_fetched)} 조회 기준, 나이스에서 등록된 학사일정을 찾을 수 없습니다. 시험과 방학 날짜는 학교 공지에서 확인해 주세요.</p>')
    parts.append(f'<p class="r-note">학교 기본 정보: 나이스 교육정보 개방포털 학교기본정보({e(fetched)} 수집). {C.DISCLAIMER}. 재학 여부와 배정은 교육지원청·학교 기준을 따릅니다.</p>')
    parts.append("</div></section>")
    return "".join(parts)


def dong_schools(slug, dong, grade=""):
    level = {"middle": "중학교", "high": "고등학교"}.get(grade)
    out = []
    for s in R.region_schools(slug):
        s = R.school(s["code"])
        if s.get("dong") == dong and (not level or s.get("level") == level):
            out.append(s)
    return sorted(out, key=lambda x: (x.get("level", ""), x["name"]))


def dong_schools_section(page_id, available=None, alt=True):
    """동 대표·학년 대표 페이지에 자동 삽입: 나이스에 그 동 소재로 기록된 학교 목록. 학교 페이지가 있으면 링크(지역 → 학교 자동 연결).
    소재 학교가 없는 동(마천동 등)은 빈 문자열을 돌려 기존 출력이 바뀌지 않는다."""
    p = R.parse_id(page_id)
    if p["kind"] == "school" or not p["dong"] or p["subject"]:
        return ""
    schools = dong_schools(p["slug"], p["dong"], p["grade"])
    if not schools:
        return ""
    fetched = R.details()["fetched"].get(p["slug"], "")
    cards = []
    for s in schools:
        pid = R.school_path(s["code"])
        exists = (available is not None and pid in available) or (C.ROOT / pid / "index.html").exists()
        link = f' <a href="{R.enc(R.url(pid))}">{e(s["name"])} 학생 과외 안내 →</a>' if exists else ""
        kind = " · ".join(x for x in (s.get("level", ""), s.get("type", ""), s.get("coedu", ""), s.get("hs_type", "")) if x)
        cards.append(f'<article class="r-card"><h3>{e(s["name"])}</h3><p>{e(kind)}{link}</p></article>')
    word = {"middle": "중학교", "high": "고등학교"}.get(p["grade"], "중·고등학교")
    cls = "r-section alt" if alt else "r-section"
    return (f'<section class="{cls}" data-auto="1"><div class="r-wrap"><h2>{e(p["dong"])} 소재 {word}</h2>'
            f'<p class="r-lead">나이스 학교기본정보에 {e(p["dong"])} 소재로 기록된 {word}입니다. 학교별 안내 페이지가 있는 학교는 링크로 이동할 수 있습니다.</p>'
            '<div class="r-grid">' + "".join(cards) + "</div>"
            f'<p class="r-note">자료: 나이스 교육정보 개방포털 학교기본정보({e(fetched)} 수집). 거주 동과 재학 학교의 소재지는 다를 수 있고, 배정은 교육지원청·학교 기준을 따릅니다. {C.DISCLAIMER}.</p>'
            "</div></section>")


# ---------------------------------------------------------------- 본문·전체 페이지

def render_body(page_id, d, tuition_block, available=None):
    p = R.parse_id(page_id)
    mark = ' data-v13="1"' if d.get("v13_mark", True) else ""
    body = [f'<div class="gn-v10-region"{mark}>', hero(page_id, d)]
    sections = list(d["sections"])
    cut = d.get("tuition_after", len(sections) - 1)
    info_after = d.get("school_info_after", 0) if p["kind"] == "school" else None
    schools_after = d.get("schools_after", 0) if p["kind"] != "school" else None
    for i, sec in enumerate(sections):
        body.append(section_html(sec))
        if info_after is not None and i == info_after:
            body.append(school_info_section(p["code"]))
        if schools_after is not None and i == schools_after:
            body.append(dong_schools_section(page_id, available, alt=not sec.get("alt")))
        if i == cut:
            body.append(tuition_block(int(d["grade"]), d["tuition_title"]))
    body.extend(section_html(sec, shared=True) for sec in d.get("shared_sections", ()))
    body += [faq_block(d["faq"]), related(page_id, available), end_block(d), "</div>"]
    return "".join(body)


def render_page(page_id, d, api, available=None):
    """완성 HTML. api = build.py 전역(head, foot, faq_ld, D 등)."""
    from data.geo_v10_release import tuition_block, add_assets, patch_price
    body = render_body(page_id, d, tuition_block, available)
    title = d["title"] + " | 과외나루"
    desc = d["description"]
    site = api["D"].SITE_URL
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
          "url": site + R.enc(R.url(page_id)), "inLanguage": "ko",
          "publisher": {"@type": "Organization", "name": "과외나루", "url": site + "/"}}
    lds = [ld, api["faq_ld"](d["faq"])]
    p = R.parse_id(page_id)
    if p["kind"] == "school":
        det = R.school_detail(p["code"])
        about = {"@type": "School", "name": p["school"]["name"]}
        if det and det.get("address"):
            about["address"] = {"@type": "PostalAddress", "streetAddress": det["address"], "addressCountry": "KR"}
        if det and det.get("homepage"):
            about["url"] = det["homepage"] if det["homepage"].startswith("http") else "http://" + det["homepage"]
        ld["about"] = about
    if p["kind"] == "area" and not p["dong"] and p["subject"]:
        lds += gu_subject_ld(page_id, d, site)
    depth = page_id.count("/")
    s = api["head"](title, desc, page_id, depth=depth, jsonld=lds) + body + api["foot"](depth)
    s = add_assets(patch_price(s))
    low = s.lower()
    bad = [w for w in C.FORBIDDEN if w.lower() in low]
    assert not bad, (page_id, "운영 페이지 금지 문구", bad)
    assert re.search(r'<link rel="canonical"[^>]+>', s), page_id
    assert "data-tuition" in s and 'class="tuition-data"' in s, (page_id, "수업료 계산기 누락")
    return s, body


def gu_subject_ld(page_id, d, site):
    """구 단위 학년·과목 페이지 전용 구조화 데이터(Service·BreadcrumbList). 기존 동·학교 페이지 출력은 바꾸지 않는다."""
    L = labels(page_id)
    reg = L["region"]
    area = f"{reg['sido']} {reg['sgg']}"
    service_name = f"{reg['sgg']} {C.GRADE_SHORT[L['p']['grade']]} {L['subject_word']} 과외"
    url = site + R.enc(R.url(page_id))
    service = {"@context": "https://schema.org", "@type": "Service", "name": service_name,
               "serviceType": f"{C.GRADES[L['p']['grade']]} {L['subject_word']} 1:1 과외(방문·화상)",
               "description": d["description"], "url": url,
               "areaServed": {"@type": "AdministrativeArea", "name": area},
               "provider": {"@type": "Organization", "name": "과외나루", "url": site + "/"},
               "availableChannel": {"@type": "ServiceChannel", "serviceUrl": site + "/contact/"}}
    crumbs = [("홈", site + "/"), ("지역별 과외", site + "/area/"), (reg["sido_short"], site + "/" + R.enc(sido_link(reg))),
              (reg["sgg"], site + R.enc(R.url(R.area_path(L["p"]["slug"])))), (service_name, url)]
    bc = {"@context": "https://schema.org", "@type": "BreadcrumbList",
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(crumbs)]}
    return [service, bc]


def core_text(body_html):
    """핵심 본문: 히어로·수업료·FAQ·관련 링크·마무리 제외, 태그 제거."""
    s = re.sub(r'<section class="r-hero">.*?</section>', "", body_html, count=1, flags=re.S)
    s = re.sub(r'<section class="tuition".*?</section>', "", s, flags=re.S)
    s = re.sub(r'<section class="r-section(?: alt)?" data-(?:auto|shared)="1">.*?</section>', "", s, flags=re.S)
    s = re.sub(r'<section class="r-section"><div class="r-wrap"><h2>(자주 묻는 질문|관련 지역·학년별 수업 안내|우리 아이에게 맞는 수업 찾기)</h2>.*?</section>', "", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def write_pages(ids, contents, api, out_root=None, lastmod_prior=None, available=None):
    """ids를 렌더링해 api['write']로 저장하고 api['pages']에 등록. out_root는 검증 출력용 경로 표시에만 쓴다."""
    import pathlib
    done = []
    for page_id in ids:
        d = contents[page_id][0]
        s, body = render_page(page_id, d, api, available)
        target = page_id + "index.html"
        api["write"](target, s)
        if lastmod_prior is not None:
            if page_id in lastmod_prior:
                api["LASTMOD"][page_id] = lastmod_prior[page_id]
            else:
                api["LASTMOD"].pop(page_id, None)
        mod = api["lastmod_for"](page_id, body)
        pages = api["pages"]
        idx = [i for i, x in enumerate(pages) if x[0] == page_id]
        if idx:
            pages[idx[0]] = (page_id, mod, pages[idx[0]][2])
        else:
            pages.append((page_id, mod, "0.6"))
        done.append((page_id, len(core_text(body))))
    return done
