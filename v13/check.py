# -*- coding: utf-8 -*-
"""자동 품질 검사. 검증 출력(build_v13) 또는 운영 트리의 V13 페이지를 검사하고 상태를 갱신한다.

검사 항목: 분량, 문장·문단 중복, 학교 정보 출처, 수학·과학 예제 수치, 내부 관리 문구, 제목·메타 중복, canonical,
구조화 데이터, sitemap, 내부 링크, HTML 태그 오류, 수업료 계산기, 상담 기능, 모바일 디자인, 대상 외 변경, 기존 URL 보존.
자동으로 확인할 수 없는 사실관계·글 품질은 별도 검토 항목으로 보고에 남긴다.
"""
import ast
import html
import json
import operator
import re
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from itertools import combinations
from pathlib import Path

from . import config as C
from . import engine as E
from . import registry as R

VOID = {"meta", "link", "br", "img", "input", "hr", "source", "wbr"}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.USub: operator.neg, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}


def safe_eval(expr):
    """숫자·사칙연산·거듭제곱·괄호·round/abs/min/max만 허용."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("round", "abs", "min", "max"):
            return {"round": round, "abs": abs, "min": min, "max": max}[n.func.id](*[ev(a) for a in n.args])
        raise ValueError(f"허용되지 않는 식: {ast.dump(n)}")
    return ev(ast.parse(expr, mode="eval"))


class TagBalance(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors = [], []

    def handle_starttag(self, t, a):
        if t not in VOID:
            self.stack.append(t)

    def handle_endtag(self, t):
        if t in VOID:
            return
        if self.stack and self.stack[-1] == t:
            self.stack.pop()
        else:
            self.errors.append(t)


def strip_tags(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def sentences(text):
    return {s.strip() for s in re.split(r"(?<=[.다요죠까])\s+|(?<=[.!?])\s+", text) if len(s.strip()) >= 18}


def core_sentences(page_html):
    main = re.search(r'<main id="main">(.*?)</main>', page_html, re.S)
    main = main.group(1) if main else page_html
    main = re.sub(r'<p class="r-note">.*?</p>', "", main, flags=re.S)
    main = re.sub(r'<section class="tuition".*?</section>', "", main, flags=re.S)
    main = re.sub(r'<section class="r-section(?: alt)?" data-(?:auto|shared)="1">.*?</section>', "", main, flags=re.S)
    main = re.sub(r'<section class="r-section"><div class="r-wrap"><h2>(관련 지역·학년별 수업 안내|우리 아이에게 맞는 수업 찾기)</h2>.*?</section>', "", main, flags=re.S)
    return sentences(strip_tags(main))


def git(*args):
    return subprocess.check_output(["git", "-c", "core.quotepath=false", *args], text=True, encoding="utf-8", cwd=C.ROOT)


def check_page(page_id, s, spec, out_root):
    """한 페이지의 문제 목록. 빈 목록이면 통과."""
    issues = []
    main = re.search(r'<main id="main">(.*?)</main>', s, re.S)
    if not main:
        return ["main 없음"]
    body = main.group(1)
    region = re.search(r'<div class="gn-v10-region"[^>]*>.*</div>', body, re.S)
    core = E.core_text(region.group(0) if region else body)
    n = len(core)
    if not (C.MIN_CORE <= n <= C.MAX_CORE):
        issues.append(f"핵심 본문 {n}자(기준 {C.MIN_CORE}~{C.MAX_CORE})")
    title = re.search(r"<title>(.*?)</title>", s).group(1)
    desc = re.search(r'<meta name="description" content="(.*?)">', s).group(1)
    if len(title) > C.MAX_TITLE:
        issues.append(f"제목 {len(title)}자")
    if len(desc) > C.MAX_DESC:
        issues.append(f"설명 {len(desc)}자")
    p = R.parse_id(page_id)
    place = E.labels(page_id)["place"]
    if place not in title:
        issues.append(f"제목에 지역·학교명({place}) 없음")
    structure = {
        "canonical": 'rel="canonical"' in s, "viewport": 'name="viewport"' in s,
        "WebPage 구조화": '"@type": "WebPage"' in s, "FAQPage 구조화": '"@type": "FAQPage"' in s,
        "og 메타": 'property="og:title"' in s,
        "수업료 계산기": "data-tuition" in s and 'class="tuition-data"' in s and "v10-tuition.js" in s,
        "지역 CSS": "v10-region.css" in s, "상담 링크": 'href="/contact/"' in s,
        "빠른 상담 팝업": 'id="q-name"' in s and 'id="q-address2"' in s and 'id="q-phone"' in s,
        "헤더·푸터": "<header" in s and "<footer" in s, "h1 1개": s.count("<h1") == 1,
        "noindex 없음": "noindex" not in s.lower(), "학교 무관 고지": C.DISCLAIMER in s,
        "h3 소제목": "<h3" in body, "FAQ 3개 이상": s.count("<details><summary>") >= 3,
        "무료 체험 안내": "무료 체험" in body,
    }
    issues += [k for k, v in structure.items() if not v]
    if p["kind"] == "school" and '"@type": "School"' not in s:
        issues.append("School 구조화 데이터")
    low = s.lower()
    claim_body = body
    for term in getattr(C, "CLAIM_TERM_OK", ()):
        claim_body = claim_body.replace(term, "")
    hits = [w for w in C.FORBIDDEN if w.lower() in low] + [w for w in C.CLAIM_FORBIDDEN if w in claim_body]
    if hits:
        issues.append(f"금지 문구 {hits}")
    # 출처: 나이스 + 날짜가 r-note에 있어야 함(학교·동 페이지)
    notes = " ".join(re.findall(r'<p class="r-note">(.*?)</p>', body, re.S))
    if "나이스" not in notes or not re.search(r"\d{4}-\d{2}-\d{2}", notes):
        issues.append("학교 정보 출처(나이스·확인일) 고지 없음")
    if spec and spec.get("sources"):
        for src in spec["sources"]:
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(src.get("date", ""))):
                issues.append(f"출처 날짜 형식 {src}")
    # 수치 예제
    for item in (spec or {}).get("checks", []):
        expr, expected = item[0], item[1]
        try:
            got = safe_eval(str(expr))
        except Exception as ex:
            issues.append(f"예제 식 오류 {expr}: {ex}")
            continue
        if abs(float(got) - float(expected)) > 1e-6 * max(1.0, abs(float(expected))):
            issues.append(f"예제 수치 불일치 {expr} = {got} ≠ {expected}")
    # HTML 태그 균형
    tb = TagBalance()
    tb.feed(body)
    if tb.errors or tb.stack:
        issues.append(f"HTML 태그 불균형 {tb.errors[:3]} {tb.stack[:3]}")
    # 모바일: 표는 스크롤 래퍼 안, 고정 폭 인라인 금지
    tables = len(re.findall(r"<table", body))
    wrapped = len(re.findall(r'<div class="(?:r-table|t-tablewrap)"><table', body))
    if tables != wrapped:
        issues.append(f"표 {tables}개 중 스크롤 래퍼 밖 {tables - wrapped}개")
    for w in re.findall(r'style="[^"]*width:\s*(\d+)px', body):
        if int(w) > 600:
            issues.append(f"인라인 고정 폭 {w}px")
    if not re.search(r"<img\b", body) is None:
        for tag in re.findall(r"<img\b[^>]*>", body):
            if 'alt="' not in tag or 'loading="lazy"' not in tag:
                issues.append("img alt/lazy 누락")
                break
    # 내부 링크
    for href in re.findall(r'href="([^"#]+)(?:#[^"]*)?"', body):
        if href.startswith(("http", "mailto:", "tel:")):
            continue
        target = urllib.parse.unquote(href)
        rels = [out_root / target.lstrip("/"), C.ROOT / target.lstrip("/")] if target.startswith("/") else [(out_root / page_id / target), (C.ROOT / page_id / target)]
        ok = False
        for fp in rels:
            fp = fp.resolve()
            if fp.is_dir():
                fp = fp / "index.html"
            if fp.exists():
                ok = True
                break
        if not ok:
            issues.append(f"깨진 내부 링크 {href}")
    return issues


def run(ids, out_root, contents, base=None, prod=False):
    """ids 검사. 반환 {id: {"issues": [...], "core": n, "title": ...}}, 전역 결과 dict."""
    results, texts, sent = {}, {}, {}
    for page_id in ids:
        f = Path(out_root) / page_id / "index.html"
        if not f.exists():
            results[page_id] = {"issues": ["파일 없음"], "core": 0, "title": "", "desc": ""}
            continue
        s = f.read_text(encoding="utf-8")
        texts[page_id] = s
        spec = contents.get(page_id, (None, None))[0]
        issues = check_page(page_id, s, spec, Path(out_root))
        main = re.search(r'<main id="main">(.*?)</main>', s, re.S).group(1)
        results[page_id] = {"issues": issues, "core": len(E.core_text(main)),
                            "title": re.search(r"<title>(.*?)</title>", s).group(1),
                            "desc": re.search(r'<meta name="description" content="(.*?)">', s).group(1)}
        sent[page_id] = core_sentences(s)
    # 중복 문장: 검사 대상끼리 + 운영 트리의 지역 상세 페이지(V10·V12)와
    ref = {}
    for d in ("area/서울-송파구/잠실동", "area/서울-송파구/마천동", "school"):
        if (C.ROOT / d).exists():
            for f in (C.ROOT / d).rglob("index.html"):
                ref["prod:" + f.parent.relative_to(C.ROOT).as_posix()] = core_sentences(f.read_text(encoding="utf-8"))
    # 검증 출력에 이미 있는 다른 V13 페이지(이전 묶음)와도 대조
    if C.STAGING_DIR.exists():
        for f in C.STAGING_DIR.rglob("index.html"):
            rid = f.parent.relative_to(C.STAGING_DIR).as_posix() + "/"
            if rid.startswith("_"):      # _compare_v12 등 보조 출력 제외
                continue
            if rid not in ids and "prod:" + rid.rstrip("/") not in ref:
                ref["prod:" + rid.rstrip("/")] = core_sentences(f.read_text(encoding="utf-8"))
    pairs = []
    allsent = {**sent, **{k: v for k, v in ref.items() if k.replace("prod:", "") + "/" not in sent}}
    for a, b in combinations(allsent, 2):
        if a.startswith("prod:") and b.startswith("prod:"):
            continue
        shared = allsent[a] & allsent[b]
        ratio = len(shared) / max(1, min(len(allsent[a]), len(allsent[b])))
        if shared:
            pairs.append((ratio, len(shared), a, b, sorted(shared, key=len)[-2:]))
    pairs.sort(reverse=True)
    for ratio, k, a, b, ex in pairs:
        if ratio > C.DUP_RATIO_MAX:
            for x in (a, b):
                if x in results:
                    results[x]["issues"].append(f"중복 문장 {ratio:.0%} ({a} ↔ {b})")
    # 제목·설명 중복: 검사 대상 + 운영 전체
    seen_t, seen_d = {}, {}
    for f in C.ROOT.rglob("index.html"):
        rel = f.parent.relative_to(C.ROOT).as_posix() + "/"
        if rel in results or any(part.startswith((".", "build_v13", "node_modules")) for part in f.parts):
            continue
        s = f.read_text(encoding="utf-8", errors="ignore")
        mt = re.search(r"<title>(.*?)</title>", s)
        md = re.search(r'<meta name="description" content="(.*?)">', s)
        if mt:
            seen_t.setdefault(mt.group(1), rel)
        if md:
            seen_d.setdefault(md.group(1), rel)
    for page_id, r in results.items():
        if r["title"] in seen_t:
            r["issues"].append(f"제목 중복({seen_t[r['title']]})")
        if r["desc"] in seen_d:
            r["issues"].append(f"설명 중복({seen_d[r['desc']]})")
        seen_t.setdefault(r["title"], page_id)
        seen_d.setdefault(r["desc"], page_id)
    glob = {"dup_top": [(round(p[0], 3), p[1], p[2], p[3]) for p in pairs[:5]]}
    # 운영 검사: 대상 외 변경·사이트맵·기존 URL 보존
    if prod and base:
        allowed_prefix = tuple(ids) + ("data/v13/", "v13/", "v13_content/", "build_v13/")
        allowed_exact = {"sitemap.xml", "rss.xml", ".lastmod.json", "build.py", ".gitignore", "CLAUDE.md"}
        changed = set(git("diff", "--name-only", base).splitlines()) | set(git("ls-files", "--others", "--exclude-standard").splitlines())
        bad = sorted(f for f in changed if not (f.startswith(allowed_prefix) or f in allowed_exact))
        glob["non_target_changes"] = bad
        old = {u.find("{*}loc").text for u in ET.fromstring(git("show", f"{base}:sitemap.xml")).findall("{*}url")}
        new = {u.find("{*}loc").text for u in ET.fromstring((C.ROOT / "sitemap.xml").read_text(encoding="utf-8")).findall("{*}url")}
        glob["sitemap_removed"] = sorted(old - new)
        glob["sitemap_added"] = sorted(new - old)
        missing_files = [u for u in old if not (C.ROOT / urllib.parse.unquote(u.replace("https://edumegong.co.kr/", "")) / "index.html").exists()
                         and not urllib.parse.unquote(u).endswith((".xml", ".txt"))]
        glob["url_missing"] = missing_files
    return results, glob
