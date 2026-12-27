"""Data-only submissions for the existing V13 renderer."""
import json
import re
from datetime import date

from . import config as C, registry as R

TAG = re.compile(r"<\s*/?\s*[a-z!]", re.I)
DATE = r"(?:20\d{2}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}월\s*(?:\d{1,2}(?:일|\s*[~～–-])|초|중순|말|상순|하순)|(?<!\d)\d{1,2}/\d{1,2}(?!\d))"
EVENT = r"(?:시험|고사|지필|기말|중간|방학|개학|종업|졸업|입학식)"
EVENT_DATE = re.compile(rf"{DATE}[^.!?。]{{0,45}}{EVENT}|{EVENT}[^.!?。]{{0,45}}{DATE}")
LINK = re.compile(r"/(?:[\w-]+/)+")
KEY = re.compile(r"(middle|high)-(math|english|korean|science|social)-[a-z0-9-]+")   # shared 는 선택. 사회 공통 예제가 없어도 참조만 안 하면 된다.


def json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"중복 JSON 키: {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=json_object)


def plain(value, *, dates=True):
    if isinstance(value, str):
        if TAG.search(value) or "<" in value or ">" in value:
            raise ValueError("원고에는 HTML이나 꺾쇠를 쓸 수 없습니다.")
        if dates and EVENT_DATE.search(value):
            raise ValueError("고정 학사일정은 본문과 FAQ에서 빼고 자동 일정표를 안내하세요.")
    elif isinstance(value, list):
        for item in value:
            plain(item, dates=dates)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "href" and (not isinstance(item, str) or not LINK.fullmatch(item)):
                raise ValueError("본문 링크는 사이트 내부 경로만 사용할 수 있습니다.")
            # 수식은 산술 검사에 넘기고, 출처 확인일 자체는 보존한다.
            plain(item, dates=dates and key not in {"checks", "sources"})


def validate_id(page_id):
    p = R.parse_id(page_id)
    if p["kind"] == "school":
        expected = R.school_path(p["code"], p["subject"])
    else:
        if p["dong"] and p["dong"] not in R.dongs(p["slug"]):
            raise ValueError("법정동이 레지스트리에 없습니다.")
        expected = R.area_path(p["slug"], p["dong"], p["tail"])
    if expected != page_id:
        raise ValueError("등록 경로가 레지스트리의 대표 URL과 다릅니다.")
    return p


def materialize(page_id, spec, library):
    p = validate_id(page_id)
    if not isinstance(spec, dict):
        raise ValueError("페이지 원고는 JSON 객체여야 합니다.")
    plain(spec)
    from .engine import core_text, section_html

    unique = core_text("".join(section_html(s) for s in spec["sections"]))
    if len(unique) < C.MIN_CORE:
        raise ValueError(f"페이지 고유 본문 {len(unique)}자 (최소 {C.MIN_CORE}자)")
    sources = spec.get("sources", [])
    if not sources or not any(s["url"].startswith("https://") for s in sources):
        raise ValueError("공식 자료의 HTTPS 출처와 확인일이 필요합니다.")
    for source in sources:
        date.fromisoformat(source["date"])
    refs = spec.get("shared", [])
    if not isinstance(refs, list) or len(refs) > 2 or len(refs) != len(set(refs)):
        raise ValueError("서로 다른 공통 콘텐츠를 최대 두 개 참조할 수 있습니다.")
    sections = []
    for key in refs:
        if not KEY.fullmatch(key) or key not in library:
            raise ValueError(f"공통 콘텐츠를 찾을 수 없습니다: {key}")
        grade, subject, _ = key.split("-", 2)
        if (p["grade"] and p["grade"] != grade) or (p["subject"] and p["subject"] != subject):
            raise ValueError(f"페이지 학년·과목과 다른 공통 콘텐츠: {key}")
        section = library[key]
        plain(section)
        sections.append(section)
    resolved = dict(spec, shared_sections=sections, v13_mark=True)
    if p["kind"] == "school":
        # A manuscript may omit the auto school-info block when its sources are stated in the body.
        info_after = spec.get("school_info_after", 0)
        if info_after is not None and (type(info_after) is not int or not 0 <= info_after < len(spec["sections"])):
            raise ValueError("학교정보 표의 위치는 유효한 본문 섹션 번호 또는 null이어야 합니다.")
        resolved["school_info_after"] = info_after
    return resolved
