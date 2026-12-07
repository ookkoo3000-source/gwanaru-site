# -*- coding: utf-8 -*-
"""원고 로더. v13_content/<지역 slug>/*.py 의 PAGES = {page_id: spec} 를 모은다.

spec 키(V12 마천동과 동일):
  title, description, h1, hero, facts[3], grade(계산기 0~3), tuition_title, tuition_after(섹션 index),
  sections[{h2, alt, lead, prose[], cards[], example{title,p[]}, table{head,rows}, after[], note}], faq[[q,a]], end
선택 키:
  checks[[식, 기대값], ...]   수학·과학 예제 수치 검증(안전한 산술식만)
  sources[{name, url, date}]  출처(검사에서 날짜·링크 확인)
  school_info_after(int|None) 학교 페이지에 자동 삽입되는 '학교 공식 정보' 섹션 위치(None이면 삽입 안 함)
"""
import importlib.util
import sys

from . import config as C
from . import registry as R

REQUIRED = ("title", "description", "h1", "hero", "facts", "grade", "tuition_title", "sections", "faq", "end")


def _import(path):
    name = "v13c_" + path.stem.replace("-", "_") + "_" + str(abs(hash(str(path))))[:6]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def validate(page_id, spec):
    missing = [k for k in REQUIRED if k not in spec]
    if missing:
        raise ValueError(f"{page_id}: 원고 필수 항목 누락 {missing}")
    if len(spec["facts"]) != 3:
        raise ValueError(f"{page_id}: facts는 3개")
    if not (0 <= int(spec["grade"]) <= 3):
        raise ValueError(f"{page_id}: grade 0~3")
    for i, sec in enumerate(spec["sections"]):
        if "h2" not in sec:
            raise ValueError(f"{page_id}: {i}번째 섹션 h2 없음")
    if len(spec["faq"]) < 3:
        raise ValueError(f"{page_id}: FAQ 3개 이상")
    R.parse_id(page_id)   # id 형식·학교 코드 검증


def load(prefixes=None):
    """prefixes: ['area/서울-송파구/', 'school/'] 처럼 id 접두사로 제한. 반환 {id: (spec, 원고 파일 상대경로)}."""
    out = {}
    if not C.CONTENT_DIR.exists():
        return out
    for path in sorted(C.CONTENT_DIR.rglob("*.py")):
        if path.name.startswith("_"):
            continue
        mod = _import(path)
        pages = getattr(mod, "PAGES", None)
        if not isinstance(pages, dict):
            continue
        rel = path.relative_to(C.ROOT).as_posix()
        for page_id, spec in pages.items():
            if prefixes and not any(page_id.startswith(p) for p in prefixes):
                continue
            if page_id in out:
                raise ValueError(f"원고 중복: {page_id} ({out[page_id][1]} / {rel})")
            validate(page_id, spec)
            out[page_id] = (spec, rel)
    from . import submissions

    json_paths = sorted(C.CONTENT_DIR.rglob("*.json"))
    if not json_paths:
        return out
    library = submissions.read(C.DATA_DIR / "shared_content.json")
    seen = set()
    for path in json_paths:
        rel = path.relative_to(C.ROOT).as_posix()
        pages = submissions.read(path)
        if not isinstance(pages, dict) or not pages:
            raise ValueError(f"{rel}: 페이지 ID를 키로 하는 JSON 객체가 필요합니다.")
        for page_id, spec in pages.items():
            if prefixes and not any(page_id.startswith(p) for p in prefixes):
                continue
            if page_id in seen:
                raise ValueError(f"{rel}: JSON 원고에 중복 등록된 페이지 {page_id}")
            seen.add(page_id)
            try:
                validate(page_id, spec)
                out[page_id] = (submissions.materialize(page_id, spec, library), rel)
            except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                raise ValueError(f"{rel} / {page_id}: {exc}") from exc
    return out


def for_region(slug):
    return load([f"area/{slug}/"] + [R.school_path(s["code"]) for s in R.region_schools(slug)])
