# -*- coding: utf-8 -*-
"""공식 데이터 수집(나이스 교육정보 개방포털, 무료 공공데이터).

- 학교기본정보(schoolInfo): 주소·우편번호·홈페이지·설립·공학·고교 유형·개교일
- 학사일정(SchoolSchedule): 시험(고사·지필평가)·방학·개학·입학·졸업·종업 날짜
수집하지 못한 항목은 None/미등록으로 남기고 추측하지 않는다. 인증키는 환경변수 NEIS_KEY 또는 .neis_key(.gitignore).
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from . import config as C
from . import registry as R

KEEP = re.compile(r"고사|지필|평가|방학|개학|입학|졸업|종업")
DROP = re.compile(r"수행|동아리|평가회|평가원|자기평가|학교평가|교원평가|만족도|진단평가|성취도평가|기초학력|수능|수학능력|원안|통지표|성적|자습|교육활동|연수|발송|채점|이의|검토|모의|영어듣기|듣기평가|학력평가|고사장|감독|봉사|자율|시간표|학력신장|교육과정평가|자체평가|형성평가|예술제|축제|체육대회|설명회")
EXAM = re.compile(r"고사|지필")


def key():
    k = os.environ.get(C.NEIS_ENV, "").strip()
    if not k and C.NEIS_KEY_FILE.exists():
        k = C.NEIS_KEY_FILE.read_text(encoding="utf-8").strip()
    if not k:
        raise SystemExit(f"나이스 인증키가 없습니다. 환경변수 {C.NEIS_ENV} 또는 {C.NEIS_KEY_FILE.name} 파일이 필요합니다.")
    return k


def _get(endpoint, **params):
    q = urllib.parse.urlencode({"KEY": key(), "Type": "json", "pIndex": 1, "pSize": 500, **params})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"https://open.neis.go.kr/hub/{endpoint}?{q}", timeout=60) as r:
                return json.load(r)
        except Exception as e:  # 네트워크 일시 오류 재시도
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def fetch_detail(s):
    d = _get("schoolInfo", ATPT_OFCDC_SC_CODE=s["office_code"], SD_SCHUL_CODE=s["code"])
    rows = d.get("schoolInfo", [None, {"row": []}])[1]["row"] if "schoolInfo" in d else []
    if not rows:
        return None
    r = rows[0]
    road = (r.get("ORG_RDNMA") or "").strip()
    extra = (r.get("ORG_RDNDA") or "").strip()
    return {
        "name": r.get("SCHUL_NM"), "code": s["code"], "office_code": s["office_code"],
        "level": r.get("SCHUL_KND_SC_NM"), "type": r.get("FOND_SC_NM"), "coedu": r.get("COEDU_SC_NM"),
        "hs_type": r.get("HS_SC_NM") or "", "hs_track": r.get("HS_GNRL_BUSNS_SC_NM") or "",
        "special_purpose": r.get("SPCLY_PURPS_HS_ORD_NM") or "",
        "address": road, "address_detail": extra, "zip": (r.get("ORG_RDNZC") or "").strip(),
        "homepage": (r.get("HMPG_ADRES") or "").strip(), "phone": (r.get("ORG_TELNO") or "").strip(),
        "office": r.get("JU_ORG_NM"), "founded": r.get("FOND_YMD"), "day_night": r.get("DGHT_SC_NM"),
        "source": "나이스 교육정보 개방포털 학교기본정보", "neis_updated": r.get("LOAD_DTM"),
    }


def _group(events):
    """같은 이벤트명의 연속 날짜(3일 이내 간격)를 기간으로 묶는다."""
    by = {}
    for ymd, name, grade_flag in sorted(events):
        d0 = datetime.date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
        g = by.setdefault(name, [])
        if g and (d0 - g[-1]["end"]).days <= 1:
            g[-1]["end"] = d0
        else:
            g.append({"name": name, "start": d0, "end": d0, "kind": "exam" if EXAM.search(name) else "calendar"})
    out = sorted((x for g in by.values() for x in g), key=lambda x: (x["start"], x["name"]))
    return [{"name": x["name"], "kind": x["kind"], "start": x["start"].isoformat(), "end": x["end"].isoformat()} for x in out]


def fetch_schedule(s, frm, to):
    d = _get("SchoolSchedule", ATPT_OFCDC_SC_CODE=s["office_code"], SD_SCHUL_CODE=s["code"], AA_FROM_YMD=frm, AA_TO_YMD=to)
    if d.get("RESULT", {}).get("CODE") == "INFO-200":
        return {"registered": False, "from": frm, "to": to, "events": []}
    header, body = d["SchoolSchedule"]
    metadata = {k: v for item in header["head"] for k, v in item.items()}
    rows = list(body["row"])
    page = 1
    while metadata["RESULT"]["CODE"] == "INFO-000" and rows and len(rows) < metadata["list_total_count"] and page < 20:
        page += 1   # 한 해 일정이 500줄을 넘는 학교(예: 학년별 행사가 많은 고교)는 다음 페이지를 이어 받는다
        more = _get("SchoolSchedule", ATPT_OFCDC_SC_CODE=s["office_code"], SD_SCHUL_CODE=s["code"], AA_FROM_YMD=frm, AA_TO_YMD=to, pIndex=page)
        if "SchoolSchedule" not in more:
            break
        rows.extend(more["SchoolSchedule"][1]["row"])
    if (metadata["RESULT"]["CODE"] != "INFO-000" or not rows
            or len(rows) != metadata["list_total_count"]):
        raise ValueError("나이스 학사일정 응답의 전체 행을 확인하지 못했습니다.")
    ev = []
    for row in rows:
        ymd = row["AA_YMD"]
        if (row["SD_SCHUL_CODE"] != s["code"] or row["ATPT_OFCDC_SC_CODE"] != s["office_code"]
                or not re.fullmatch(r"[0-9]{8}", ymd) or not frm <= ymd <= to):
            raise ValueError("나이스 학사일정 응답의 학교 또는 날짜가 일치하지 않습니다.")
        name = (row["EVENT_NM"] or "").strip()
        if KEEP.search(name) and not DROP.search(name):
            ev.append((ymd, name, row.get("ONE_GRADE_EVENT_YN") or ""))
    return {"registered": True, "from": frm, "to": to, "total_events": len(rows), "events": _group(ev)}


def collect_region(slug, frm=None, to=None, sleep=0.15, force=False):
    from .schedules import academic_window, korea_today

    now = korea_today()
    if frm is None and to is None:
        frm, to = academic_window(now)
    sys.stdout.reconfigure(encoding="utf-8")
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    det = R.details()
    sch = R.schedule()
    today = now.isoformat()
    schools = R.region_schools(slug)
    n_det = n_sch = n_exam = n_unreg = 0
    for s in schools:
        code = s["code"]
        if force or code not in det["schools"]:
            r = fetch_detail(s)
            if r:
                det["schools"][code] = r
                n_det += 1
            time.sleep(sleep)
        if force or code not in sch["schools"] or (sch["schools"][code].get("from"), sch["schools"][code].get("to")) != (frm, to):
            sch["schools"][code] = dict(fetch_schedule(s, frm, to), fetched=today)
            n_sch += 1
            time.sleep(sleep)
        rec = sch["schools"].get(code, {})
        if not rec.get("registered"):
            n_unreg += 1
        elif any(e["kind"] == "exam" for e in rec["events"]):
            n_exam += 1
    det["fetched"][slug] = today
    sch["fetched"][slug] = today
    C.DETAILS_JSON.write_text(json.dumps(det, ensure_ascii=False, indent=1), encoding="utf-8")
    C.SCHEDULE_JSON.write_text(json.dumps(sch, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{slug}] 학교 {len(schools)}곳: 기본정보 신규 {n_det}, 학사일정 조회 {n_sch}, 시험 일정 등록 {n_exam}, 학사일정 미등록 {n_unreg}")
    return {"schools": len(schools), "details_new": n_det, "schedule_fetched": n_sch, "exam_registered": n_exam, "unregistered": n_unreg}
