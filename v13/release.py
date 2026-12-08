# -*- coding: utf-8 -*-
"""운영 빌드 훅. build.py 끝에서 apply(globals())가 호출된다.

data/v13/release.json 에 적힌 대상만 렌더링한다. 비어 있으면 운영 출력은 바뀌지 않는다.
  {"ids": ["area/서울-송파구/거여동/", ...], "regions": ["서울-송파구"], "schools": ["7130170"], "replace": []}
- ids: 페이지 단위. regions: 그 지역의 원고가 있는 모든 페이지. schools: 그 학교의 원고가 있는 페이지.
- 구 전체 원고 완성은 조건이 아니다. 품질검사완료 페이지 묶음을 골라 등록하면 그 묶음만 배포된다.
- 상태가 품질검사완료/배포완료가 아닌 페이지는 건너뛴다(검사 미통과 페이지는 자동 배포 제외).
- 이미 존재하는 URL은 replace 목록에 있거나 V13이 만든 페이지(data-v13 표식)일 때만 덮어쓴다(기존 URL 보존).
"""
import json
import sys

from . import config as C
from . import content as CT
from . import registry as R
from . import status as ST
from . import engine as E


def load_release():
    if not C.RELEASE_JSON.exists():
        return {"ids": [], "regions": [], "schools": [], "replace": []}
    return json.loads(C.RELEASE_JSON.read_text(encoding="utf-8"))


def target_ids(rel, contents):
    ids = set(rel.get("ids", []))
    for slug in rel.get("regions", []):
        prefixes = [f"area/{slug}/"] + [R.school_path(s["code"]) for s in R.region_schools(slug)]
        ids |= {i for i in contents if any(i.startswith(p) for p in prefixes)}
    for code in rel.get("schools", []):
        ids |= {i for i in contents if i.startswith(R.school_path(code))}
    return sorted(ids)


def live_ids(contents=None, rel=None, st=None):
    """운영 빌드에서 실제로 렌더링될 id 목록과 건너뛴 (id, 이유) 목록. 페이지 묶음 단위 선택 배포(구 전체 완성 조건 없음)."""
    rel = rel or load_release()
    contents = contents if contents is not None else CT.load()
    submissions = {i for i, (_, path) in contents.items() if path.endswith(".json")}
    st = st or ST.load()
    ids, skipped = [], []
    for i in sorted(set(target_ids(rel, contents)) | submissions):
        if i not in contents:
            skipped.append((i, "원고 없음"))
            continue
        state = st["pages"].get(i, {}).get("state", "미작업")
        if i not in submissions and state not in ("품질검사완료", "배포완료"):
            skipped.append((i, f"상태 {state}"))
            continue
        existing = C.ROOT / i / "index.html"
        if existing.exists() and i not in rel.get("replace", []):
            old = existing.read_text(encoding="utf-8")
            if 'data-v13="1"' not in old:
                skipped.append((i, "기존 URL(replace 목록에 없음)"))
                continue
        ids.append(i)
    return ids, skipped


_LIVE_CACHE = {}


def live_id_set():
    """다른 렌더러(예: data/geo_songpa.py)가 학교 페이지 링크를 걸 때 쓰는 집합. 빌드 1회당 한 번만 계산."""
    if "ids" not in _LIVE_CACHE:
        try:
            _LIVE_CACHE["ids"] = set(live_ids()[0])
        except Exception:
            _LIVE_CACHE["ids"] = set()
    return _LIVE_CACHE["ids"]


def apply(api):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    rel = load_release()
    if not any(rel.get(k) for k in ("ids", "regions", "schools")):
        print("V13: 배포 대상 없음(release.json 비어 있음)")
        return []
    contents = CT.load()
    ids, skipped = live_ids(contents, rel)
    prior = json.loads((C.ROOT / ".lastmod.json").read_text(encoding="utf-8")) if (C.ROOT / ".lastmod.json").exists() else {}
    done = E.write_pages(ids, contents, api, lastmod_prior=prior, available=set(ids))   # 링크는 이번 배포분 + 운영 트리에 있는 파일만
    for i, reason in skipped:
        print(f"V13 건너뜀: {i} — {reason}")
    link_gu_subject_pages(api, ids, contents)
    print(f"V13: 운영 페이지 {len(done)}개 생성")
    return done


def link_gu_subject_pages(api, ids, contents):
    """구 단위 학년·과목 페이지(area/<구>/high-math/ 등)가 있으면 그 구 대표 페이지 리드 문단 뒤에 링크 목록을 넣는다.
    해당 페이지가 없는 구의 대표 페이지는 바뀜지 않는다."""
    import html
    order = [f"{g}-{s}" for g in C.GRADES for s in C.SUBJECTS]
    by_slug = {}
    for i in ids:
        p = R.parse_id(i)
        if p["kind"] == "area" and not p["dong"] and p["subject"]:
            by_slug.setdefault(p["slug"], []).append(i)
    for slug, pages in sorted(by_slug.items()):
        hub = R.area_path(slug)
        target = C.ROOT / hub / "index.html"
        if not target.exists():
            continue
        s = target.read_text(encoding="utf-8")
        if 'data-gu-subject="1"' in s:
            continue
        sgg = R.region(slug)["sgg"]
        pages.sort(key=lambda i: order.index(R.parse_id(i)["tail"]))
        items = "".join(f'<li><a href="{R.enc(R.url(i))}">{html.escape(contents[i][0]["h1"])}</a></li>' for i in pages)
        block = (f'<section class="gu-subject-links" data-gu-subject="1"><h2>{html.escape(sgg)} 학년·과목별 과외 안내</h2>'
                 f'<ul class="plain">{items}</ul></section>')
        h1 = s.find("<h1")
        end = s.find("</p>", h1)
        if h1 < 0 or end < 0:
            continue
        end += len("</p>")
        s = s[:end] + block + s[end:]
        # lastmod는 구 대표 본문 기준 값을 그대로 둠(매 빌드 날짜가 바뀌는 것을 막기 위해)
        api["write"](hub + "index.html", s)
        print(f"V13: {hub} 에 구 단위 학년·과목 링크 {len(pages)}개 추가")
