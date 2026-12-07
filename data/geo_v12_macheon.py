# -*- coding: utf-8 -*-
"""V12 서울 송파구 마천동 개별 집필 페이지 11개.

- 동 대표 1 + 학년 대표 2 + 학년×과목 8 = 11페이지.
- 원고는 data/v12_content/macheon_*.py 에 페이지별로 따로 적는다(지역명 치환 복제 금지).
- 출력 셸·수업료 계산기·CSS는 V10(geo_v10_release)과 공유하고, 다른 지역 파일은 건드리지 않는다.
"""
import html
import importlib.util
import json
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "data" / "v12_content"
BASE = "area/서울-송파구/마천동/"
ORDER = ["", "middle", "high",
         "middle-math", "middle-english", "middle-korean", "middle-science",
         "high-math", "high-english", "high-korean", "high-science"]
LABEL = {"": "마천동 종합", "middle": "중학생 전체", "high": "고등학생 전체",
         "middle-math": "중학생 수학", "middle-english": "중학생 영어",
         "middle-korean": "중학생 국어", "middle-science": "중학생 과학",
         "high-math": "고등학생 수학", "high-english": "고등학생 영어",
         "high-korean": "고등학생 국어", "high-science": "고등학생 과학"}
GRADE_WORD = {"middle": "중학생", "high": "고등학생"}
# 내부 관리용 문구·검수 흔적이 운영 페이지에 남으면 빌드를 멈춘다.
FORBIDDEN = ("검수 상태", "배포 금지", "초안, 배포", "V12", "v12", "TODO", "미리보기", "noindex",
             "검토용", "시범 시안", "데이터 관리", "manifest", "lorem")

e = html.escape


def path_of(slug):
    return BASE + (slug + "/" if slug else "")


def url_of(slug):
    return "/" + path_of(slug)


def enc(u):
    return urllib.parse.quote(u, safe="/-_.#")


def load_pages():
    pages = {}
    for name in ("macheon_hub", "macheon_middle", "macheon_high"):
        spec = importlib.util.spec_from_file_location(name, CONTENT_DIR / (name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for k, v in mod.PAGES.items():
            assert k not in pages, ("중복 슬러그", k)
            pages[k] = v
    missing = [s for s in ORDER if s not in pages]
    assert not missing, ("원고 누락", missing)
    return pages


# ---------------------------------------------------------------- 조각

def crumb(slug):
    parts = ['<a href="/">홈</a>', '<a href="/area/서울/">서울</a>', '<a href="/area/서울-송파구/">송파구</a>']
    if slug == "":
        parts.append("마천동")
    else:
        parts.append(f'<a href="{enc(url_of(""))}">마천동</a>')
        grade, _, subject = slug.partition("-")
        if subject:
            parts.append(f'<a href="{enc(url_of(grade))}">{GRADE_WORD[grade]}</a>')
            parts.append(LABEL[slug].split(" ")[1])
        else:
            parts.append(GRADE_WORD[grade])
    return '<p class="crumb">' + " / ".join(parts) + "</p>"


def hero(slug, d):
    facts = "".join(f"<span>{e(x)}</span>" for x in d["facts"])
    return ('<section class="r-hero"><div class="r-wrap">' + crumb(slug)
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


def section_html(sec):
    cls = "r-section alt" if sec.get("alt") else "r-section"
    out = [f'<section class="{cls}"><div class="r-wrap"><h2>{e(sec["h2"])}</h2>']
    if sec.get("lead"):
        out.append(f'<p class="r-lead">{sec["lead"]}</p>')
    if sec.get("prose"):
        out.append(prose_html(sec["prose"]))
    if sec.get("cards"):
        cards = []
        for c in sec["cards"]:
            link = f' <a href="{enc(c["href"])}">{e(c.get("link", "자세히 보기 →"))}</a>' if c.get("href") else ""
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


def related(slug):
    if slug == "":
        targets = ORDER[1:]
    else:
        grade, _, subject = slug.partition("-")
        other = "high" if grade == "middle" else "middle"
        if subject:
            targets = ["", grade] + [f"{grade}-{s}" for s in ("math", "english", "korean", "science") if s != subject] + [f"{other}-{subject}"]
        else:
            targets = [""] + [f"{grade}-{s}" for s in ("math", "english", "korean", "science")] + [other]
    links = "".join(f'<a href="{enc(url_of(t))}">{e(LABEL[t])}</a>' for t in targets)
    links += '<a href="/area/서울-송파구/">송파구 전체</a>'
    return ('<section class="r-section"><div class="r-wrap"><h2>관련 지역·학년별 수업 안내</h2>'
            f'<div class="pilot-links">{links}</div></div></section>')


def faq_block(faq):
    items = "".join(f"<details><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in faq)
    return f'<section class="r-section"><div class="r-wrap"><h2>자주 묻는 질문</h2><div class="r-faq">{items}</div></div></section>'


def end_block(d):
    return ('<section class="r-section"><div class="r-wrap"><h2>우리 아이에게 맞는 수업 찾기</h2>'
            f'<div class="r-end"><p>{d["end"]}</p>'
            '<a class="r-btn" href="/contact/">무료 체험·과외 상담하기 →</a></div></div></section>')


def render(slug, d, tuition_block):
    body = ['<div class="gn-v10-region">', hero(slug, d)]
    sections = d["sections"]
    cut = d.get("tuition_after", len(sections) - 1)   # 이 번째 섹션 뒤에 계산기
    for i, sec in enumerate(sections):
        body.append(section_html(sec))
        if i == cut:
            body.append(tuition_block(d["grade"], d["tuition_title"]))
    body += [faq_block(d["faq"]), related(slug), end_block(d), "</div>"]
    return "".join(body)


# ---------------------------------------------------------------- 검사용 본문 길이

def core_text(body_html):
    """핵심 본문: 히어로·수업료·FAQ·관련 링크·마무리 제외, 태그 제거 후 공백 정리."""
    s = re.sub(r'<section class="r-hero">.*?</section>', "", body_html, count=1, flags=re.S)
    s = re.sub(r'<section class="tuition".*?</section>', "", s, flags=re.S)
    s = re.sub(r'<section class="r-section"><div class="r-wrap"><h2>(자주 묻는 질문|관련 지역·학년별 수업 안내|우리 아이에게 맞는 수업 찾기)</h2>.*?</section>', "", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- 빌드 훅

def apply(api):
    from data.geo_v10_release import tuition_block, add_assets, patch_price
    prior = json.loads((ROOT / ".lastmod.json").read_text(encoding="utf-8")) if (ROOT / ".lastmod.json").exists() else {}
    pages_list, write, head, foot, lastmod = api["pages"], api["write"], api["head"], api["foot"], api["lastmod_for"]
    site = api["D"].SITE_URL
    data = load_pages()
    for slug in ORDER:
        d = data[slug]
        path = path_of(slug)
        target = path + "index.html"
        body = render(slug, d, tuition_block)
        title = d["title"] + " | 과외나루"
        desc = d["description"]
        assert len(desc) <= 170, (slug, "설명 길이", len(desc))
        depth = path.count("/")
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
              "url": site + enc(url_of(slug)), "inLanguage": "ko",
              "publisher": {"@type": "Organization", "name": "과외나루", "url": site + "/"}}
        faq = api["faq_ld"](d["faq"])
        s = head(title, desc, path, depth=depth, jsonld=[ld, faq]) + body + foot(depth)
        s = add_assets(patch_price(s))
        low = s.lower()
        bad = [w for w in FORBIDDEN if w.lower() in low]
        assert not bad, (target, "운영 페이지 금지 문구", bad)
        assert re.search(r'<link rel="canonical"[^>]+>', s), target
        assert 'data-tuition' in s and 'class="tuition-data"' in s, (target, "수업료 계산기 누락")
        write(target, s)
        if path in prior:
            api["LASTMOD"][path] = prior[path]
        else:
            api["LASTMOD"].pop(path, None)
        mod = lastmod(path, body)
        idx = [i for i, p in enumerate(pages_list) if p[0] == path]
        assert len(idx) <= 1
        if idx:
            pages_list[idx[0]] = (path, mod, pages_list[idx[0]][2])
        else:
            pages_list.append((path, mod, "0.6"))
    print(f"V12: 마천동 {len(ORDER)}개 페이지 생성")
