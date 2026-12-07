# -*- coding: utf-8 -*-
"""지역·학교별 진행 상태 저장(data/v13/status.json). 중단되어도 마지막 상태부터 이어서 작업한다.

항목: state(미작업/정보수집완료/원고작성완료/품질검사완료/배포완료/보완필요), url, updated, commit, content(원고 파일),
      issues(최근 검사에서 남은 문제), seo_checks(검색 노출 검사 기록 [{date, engine, query, result}]), note
"""
import datetime
import json

from . import config as C


def load():
    if C.STATUS_JSON.exists():
        return json.loads(C.STATUS_JSON.read_text(encoding="utf-8"))
    return {"pages": {}}


def save(st):
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    C.STATUS_JSON.write_text(json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def today():
    return datetime.date.today().isoformat()


def ensure(st, ids):
    added = 0
    for i in ids:
        if i not in st["pages"]:
            st["pages"][i] = {"state": "미작업", "url": "https://edumegong.co.kr/" + i, "updated": today(),
                              "commit": "", "content": "", "issues": [], "seo_checks": [], "note": ""}
            added += 1
    return added


def set_state(st, page_id, state, **fields):
    assert state in C.STATES, state
    rec = st["pages"].setdefault(page_id, {"state": "미작업", "url": "https://edumegong.co.kr/" + page_id, "commit": "",
                                           "content": "", "issues": [], "seo_checks": [], "note": ""})
    rec["state"] = state
    rec["updated"] = today()
    rec.update(fields)
    return rec


def advance(st, page_id, state, **fields):
    """뒤로 가지 않는 전진(배포완료는 유지). 보완필요는 언제든 설정 가능."""
    order = {s: i for i, s in enumerate(C.STATES[:5])}
    cur = st["pages"].get(page_id, {}).get("state", "미작업")
    if state == "보완필요" or cur == "보완필요" or order.get(state, -1) >= order.get(cur, -1):
        return set_state(st, page_id, state, **fields)
    return st["pages"][page_id]


def add_seo_check(st, page_id, engine, query, result):
    rec = st["pages"][page_id]
    rec.setdefault("seo_checks", []).append({"date": today(), "engine": engine, "query": query, "result": result})
    rec["updated"] = today()


def summary(st, prefix=None):
    counts = {s: 0 for s in C.STATES}
    for i, r in st["pages"].items():
        if prefix and not (i.startswith(prefix[0]) or (len(prefix) > 1 and any(i.startswith(p) for p in prefix))):
            continue
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    return counts


def select(st, prefixes=None, state=None):
    out = []
    for i, r in sorted(st["pages"].items()):
        if prefixes and not any(i.startswith(p) for p in prefixes):
            continue
        if state and r["state"] != state:
            continue
        out.append((i, r))
    return out
