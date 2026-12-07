# -*- coding: utf-8 -*-
"""V12 마천동 11페이지 검사. 빌드 후 실행: python -X utf8 tools_geo_v12_check.py [base_commit]

검사: 본문 분량, 금지 문구, 메타·구조화 데이터, 계산기·상담 기능, 내부 링크, 페이지 간 중복 문장,
     대상 외 파일 변경 여부(git), 사이트맵 보존.
"""
import html
import json
import re
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from itertools import combinations
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from data import geo_v12_macheon as M  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
MIN_CORE, MAX_CORE = 3000, 5000
fails = []


def fail(msg):
    fails.append(msg)
    print("FAIL", msg)


def git(*args):
    return subprocess.check_output(["git", "-c", "core.quotepath=false", *args], text=True, encoding="utf-8")


def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def sentences(text):
    out = []
    for s in re.split(r"(?<=[.다요죠까])\s+|(?<=[.!?])\s+", text):
        s = s.strip()
        if len(s) >= 18:
            out.append(s)
    return out


pages = {}
for slug in M.ORDER:
    p = ROOT / M.path_of(slug) / "index.html"
    if not p.exists():
        fail(f"{slug or 'hub'}: 파일 없음 {p}")
        continue
    pages[slug] = p.read_text(encoding="utf-8")

# ---------------------------------------------------------------- 1. 페이지별 구조·분량·문구
rows = []
link_errors = []
for slug, s in pages.items():
    name = slug or "hub"
    main = re.search(r'<main id="main">(.*?)</main>', s, re.S)
    if not main:
        fail(f"{name}: main 없음")
        continue
    body = main.group(1)
    region = re.search(r'<div class="gn-v10-region">.*</div>', body, re.S)
    core = M.core_text(region.group(0) if region else body)
    n = len(core)
    if not (MIN_CORE <= n <= MAX_CORE):
        fail(f"{name}: 핵심 본문 {n}자 (기준 {MIN_CORE}~{MAX_CORE})")
    title = re.search(r"<title>(.*?)</title>", s).group(1)
    desc = re.search(r'<meta name="description" content="(.*?)">', s).group(1)
    checks = {
        "canonical": 'rel="canonical"' in s,
        "viewport": 'name="viewport"' in s,
        "WebPage": '"@type": "WebPage"' in s,
        "FAQPage": '"@type": "FAQPage"' in s,
        "og": 'property="og:title"' in s,
        "계산기": 'data-tuition' in s and 'class="tuition-data"' in s and "v10-tuition.js" in s,
        "지역CSS": "v10-region.css" in s,
        "상담링크": 'href="/contact/"' in s,
        "빠른상담팝업": 'id="q-name"' in s and 'id="q-address2"' in s,
        "헤더": '<header' in s and '<footer' in s,
        "h1단일": s.count("<h1") == 1,
        "noindex없음": "noindex" not in s.lower(),
        "출처고지": "과외나루는 학교와 관계가 없고" in s,
        "학년별 cards 또는 h3": "<h3>" in body,
        "FAQ≥3": s.count("<details><summary>") >= 3,
    }
    bad = [k for k, v in checks.items() if not v]
    if bad:
        fail(f"{name}: 구조 검사 실패 {bad}")
    low = s.lower()
    hits = [w for w in M.FORBIDDEN if w.lower() in low]
    # 허위 후기·보장 문구
    for w in ("후기", "성적이 올랐", "등급 상승 보장", "100% ", "합격 보장", "출제 경향을 파악하고 있", "기출을 보유하고 있"):
        if w in body:
            hits.append(w)
    if hits:
        fail(f"{name}: 금지 문구 {hits}")
    if len(title) > 60:
        fail(f"{name}: 제목 {len(title)}자")
    if len(desc) > 170:
        fail(f"{name}: 설명 {len(desc)}자")
    # 내부 링크
    for href in re.findall(r'href="([^"#]+)(?:#[^"]*)?"', body):
        if href.startswith(("http", "mailto:", "tel:")):
            continue
        target = urllib.parse.unquote(href)
        if target.startswith("/"):
            fp = ROOT / target.lstrip("/")
        else:
            fp = (ROOT / M.path_of(slug) / target).resolve()
        if fp.is_dir():
            fp = fp / "index.html"
        if not fp.exists():
            link_errors.append((name, href))
    rows.append((name, n, len(title), len(desc), s.count("<h2>"), s.count("<details><summary>")))

print(f"{'page':16} {'core':>5} {'title':>5} {'desc':>4} {'h2':>3} {'faq':>3}")
for r in rows:
    print(f"{r[0]:16} {r[1]:>5} {r[2]:>5} {r[3]:>4} {r[4]:>3} {r[5]:>3}")
if link_errors:
    fail(f"깨진 내부 링크 {link_errors}")
else:
    print("내부 링크: 모두 존재")

# ---------------------------------------------------------------- 2. 중복 문장 (11페이지 상호 + 잠실 11페이지)
def core_sentences(s):
    main = re.search(r'<main id="main">(.*?)</main>', s, re.S).group(1)
    main = re.sub(r'<p class="r-note">.*?</p>', "", main, flags=re.S)   # 출처 고지는 공통 문구
    main = re.sub(r'<section class="tuition".*?</section>', "", main, flags=re.S)
    main = re.sub(r'<section class="r-section"><div class="r-wrap"><h2>(관련 지역·학년별 수업 안내|우리 아이에게 맞는 수업 찾기)</h2>.*?</section>', "", main, flags=re.S)
    return set(sentences(strip_tags(main)))

sent = {k: core_sentences(v) for k, v in pages.items()}
jamsil_dir = ROOT / "area/서울-송파구/잠실동"
for p in sorted(jamsil_dir.rglob("index.html")):
    key = "jamsil:" + (p.parent.name if p.parent != jamsil_dir else "hub")
    sent[key] = core_sentences(p.read_text(encoding="utf-8"))
worst = []
for a, b in combinations(sent, 2):
    if a.startswith("jamsil:") and b.startswith("jamsil:"):
        continue
    shared = sent[a] & sent[b]
    ratio = len(shared) / max(1, min(len(sent[a]), len(sent[b])))
    worst.append((ratio, len(shared), a, b, sorted(shared, key=len)[-3:]))
worst.sort(reverse=True)
print("중복 상위 5쌍 (공유 문장 비율, 개수):")
for ratio, k, a, b, ex in worst[:5]:
    print(f"  {ratio:5.1%} {k:3} {a} ↔ {b}")
    for x in ex:
        print("      ·", x[:70])
if worst and worst[0][0] > 0.12:
    fail(f"중복 비율 초과 {worst[0][:4]}")

# ---------------------------------------------------------------- 3. 대상 외 변경 (git)
allowed_prefix = ("area/서울-송파구/마천동/", )
allowed_exact = {"area/서울-송파구/index.html", "sitemap.xml", "rss.xml", ".lastmod.json",
                 "build.py", "css/v10-region.css", "data/geo_songpa.py", "data/geo_v12_macheon.py",
                 "tools_geo_v12_check.py"}
allowed_src_prefix = ("data/v12_content/", "data/geo_v12_drafts/")
changed = set(git("diff", "--name-only", BASE).splitlines()) | set(git("ls-files", "--others", "--exclude-standard").splitlines())
bad = [f for f in changed if not (f.startswith(allowed_prefix) or f.startswith(allowed_src_prefix) or f in allowed_exact)]
if bad:
    fail(f"대상 외 파일 변경 {sorted(bad)[:20]}")
else:
    print(f"대상 외 변경 없음 (변경 {len(changed)}개 모두 허용 범위)")
# 송파 허브: 삭제된 줄이 마천동 안내 문구 외에 없는지
hub_diff = git("diff", BASE, "--", "area/서울-송파구/index.html")
removed = [l for l in hub_diff.splitlines() if l.startswith("-") and not l.startswith("---")]
print(f"송파구 허브 변경: -{len(removed)} 줄 / +{sum(1 for l in hub_diff.splitlines() if l.startswith('+') and not l.startswith('+++'))} 줄")

# ---------------------------------------------------------------- 4. 사이트맵 보존
def smap(text):
    return {u.find("{*}loc").text for u in ET.fromstring(text).findall("{*}url")}
old = smap(git("show", f"{BASE}:sitemap.xml"))
new = smap((ROOT / "sitemap.xml").read_text(encoding="utf-8"))
expected_new = {"https://edumegong.co.kr" + M.enc(M.url_of(s)) for s in M.ORDER}
if old - new:
    fail(f"사이트맵에서 사라진 URL {sorted(old - new)[:5]}")
if new - old != expected_new:
    fail(f"사이트맵 신규 URL 불일치 {sorted((new - old) ^ expected_new)[:5]}")
print(f"사이트맵: 기존 {len(old)} → {len(new)} (신규 {len(new - old)})")

# ---------------------------------------------------------------- 5. 잠실 V10 페이지 변동 없음
jd = git("diff", "--stat", BASE, "--", "area/서울-송파구/잠실동", "area/서울-송파구/신천동", "index.html", "cost/index.html")
if jd.strip():
    fail(f"V10 페이지 변동 {jd}")
else:
    print("V10(홈·잠실·신천·수업료) 페이지 변동 없음")

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)})")
sys.exit(1 if fails else 0)
