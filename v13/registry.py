# -*- coding: utf-8 -*-
"""지역·법정동·학교 레지스트리. 기존 data/schools.json(나이스 코드)을 재사용하고 학교는 코드로 중복 제거한다.

페이지 id = 사이트 루트 기준 경로(끝에 '/').
  area/서울-송파구/                      구 대표
  area/서울-송파구/middle-math/          구 단위 학년·과목
  area/서울-송파구/마천동/               법정동 대표
  area/서울-송파구/마천동/middle/        법정동 학년 대표
  area/서울-송파구/마천동/high-science/  법정동 학년·과목
  school/거원중학교-7130170/             학교 대표
  school/거원중학교-7130170/math/        학교 과목(config.SCHOOL_SUBJECTS: 수학·영어·국어·과학·사회)

지역 페이지 과목(TAIL_RE·config.SUBJECTS)은 4과목 그대로이고, 사회는 학교 과목 페이지에만 있다.
"""
import json
import re
import urllib.parse
from functools import lru_cache

from . import config as C

CODE_RE = re.compile(r"^[A-Z0-9]{7}$")
TAIL_RE = re.compile(r"^(middle|high)(?:-(math|english|korean|science))?$")


def _load(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def schools_data():
    return json.loads(C.SCHOOLS_JSON.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def regions():
    return {r["slug"]: r for r in schools_data()["regions"]}


def region(slug):
    r = regions().get(slug)
    if not r:
        raise KeyError(f"없는 지역 slug: {slug}")
    return r


def dongs(slug):
    """법정동 목록. 서울은 행안부 법정동 코드 자료, 그 외는 학교 주소에서 뽑은 동 목록."""
    r = region(slug)
    if r["sido_short"] == "서울":
        d = _load(C.SEOUL_DONGS_JSON, {})
        names = d.get("districts", {}).get(r["sgg"])
        if names:
            return list(names)
    return list(r.get("dongs", []))


@lru_cache(maxsize=1)
def schools_by_code():
    """코드 기준 중복 제거. 코드가 없거나 형식이 다른 학교는 학교 페이지 대상에서 제외(목록만 보고)."""
    out, skipped, conflicts = {}, [], []
    for r in schools_data()["regions"]:
        for s in r["schools"]:
            code = (s.get("code") or "").strip()
            if not CODE_RE.match(code):
                skipped.append((r["slug"], s["name"], code))
                continue
            rec = dict(s, code=code, region=r["slug"], sido_short=r["sido_short"], sgg=r["sgg"])
            if code in out:
                if out[code]["name"] != s["name"]:
                    conflicts.append((code, out[code]["name"], s["name"]))
                continue
            out[code] = rec
    schools_by_code.skipped = skipped
    schools_by_code.conflicts = conflicts
    return out


def school(code):
    s = schools_by_code().get(str(code))
    if not s:
        raise KeyError(f"없는 학교 코드: {code}")
    if not s.get("dong"):
        d = school_detail(code)
        m = re.match(r"^\(([^,)]+?(?:동|읍|면|가))[,)]", (d or {}).get("address_detail", ""))
        if m:
            s["dong"] = m.group(1)
            s["dong_from"] = "나이스 학교기본정보 주소 참고란"
    return s


def region_schools(slug):
    return [s for s in schools_by_code().values() if s["region"] == slug]


def school_slug(s):
    return f"{s['name']}-{s['code']}"


def school_path(code, sub=""):
    s = school(code)
    return f"school/{school_slug(s)}/" + (sub + "/" if sub else "")


def area_path(slug, dong="", tail=""):
    return f"area/{slug}/" + (dong + "/" if dong else "") + (tail + "/" if tail else "")


def enc(path):
    return urllib.parse.quote(path, safe="/-_.#")


def url(page_id):
    return "/" + page_id


def parse_id(page_id):
    """id → dict(kind, slug, dong, grade, subject, code, tail)."""
    parts = page_id.strip("/").split("/")
    if parts[0] == "school":
        m = re.match(r"^(.*)-(\d{7})$", parts[1])
        if not m:
            raise ValueError(f"학교 id 형식 오류: {page_id}")
        sub = parts[2] if len(parts) > 2 else ""
        if sub and sub not in C.SCHOOL_SUBJECTS:
            raise ValueError(f"학교 과목 형식 오류: {page_id}")
        s = school(m.group(2))
        if s["name"] != m.group(1):
            raise ValueError(f"학교명·코드 불일치: {page_id}")
        return {"kind": "school", "code": s["code"], "school": s, "slug": s["region"], "dong": s.get("dong", ""),
                "grade": "middle" if s["level"] == "중학교" else "high", "subject": sub, "tail": sub}
    if parts[0] != "area" or len(parts) < 2:
        raise ValueError(f"id 형식 오류: {page_id}")
    slug = parts[1]
    region(slug)
    dong, tail = "", ""
    rest = parts[2:]
    if rest and TAIL_RE.match(rest[-1]):
        tail = rest.pop()
    if rest:
        dong = rest.pop()
    if rest:
        raise ValueError(f"id 형식 오류: {page_id}")
    m = TAIL_RE.match(tail) if tail else None
    return {"kind": "area", "slug": slug, "dong": dong, "tail": tail,
            "grade": m.group(1) if m else "", "subject": (m.group(2) or "") if m else ""}


def candidates(slug):
    """지역 하나의 페이지 후보 전체(구 대표 + 법정동×11 + 학교×6). 구 단위 학년·과목 페이지는 후보에 넣지 않는다(기존 URL 체계 유지).
    법정동 과목은 config.SUBJECTS(4과목), 학교 과목은 config.SCHOOL_SUBJECTS(사회 포함 5과목)."""
    ids = [area_path(slug)]
    tails = [""] + [g for g in C.GRADES] + [f"{g}-{s}" for g in C.GRADES for s in C.SUBJECTS]
    for d in dongs(slug):
        ids += [area_path(slug, d, t) for t in tails]
    for s in sorted(region_schools(slug), key=lambda x: (x["level"], x["name"])):
        ids += [school_path(s["code"], sub) for sub in [""] + list(C.SCHOOL_SUBJECTS)]
    return ids


def details():
    return _load(C.DETAILS_JSON, {"fetched": {}, "schools": {}})


def schedule():
    return _load(C.SCHEDULE_JSON, {"fetched": {}, "schools": {}})


def school_detail(code):
    return details()["schools"].get(str(code))


def school_schedule(code):
    return schedule()["schools"].get(str(code))
