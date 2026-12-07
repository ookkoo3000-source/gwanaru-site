# -*- coding: utf-8 -*-
"""마천동 11페이지 — 운영 중인 V12 원고(data/v12_content)를 그대로 V13 id로 연결한다. 본문은 재작성하지 않는다.

- v13_mark=False: 운영 페이지와 바이트 동일 출력을 유지하기 위해 V13 표식을 붙이지 않는다(배포는 V12 경로가 계속 담당).
- checks: 각 페이지 예제의 수치를 자동 검증한다(검사 전용, 출력에 영향 없음).
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "area/서울-송파구/마천동/"


def _load(name):
    spec = importlib.util.spec_from_file_location("v12_" + name, ROOT / "data" / "v12_content" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.PAGES


CHECKS = {
    "middle-math": [["2*2000+1000", 5000], ["2000+2*1000", 4000], ["(7-1)/3", 2], ["2*2+1", 5], ["2**2-5*2+6", 0], ["3**2-5*3+6", 0], ["(7+5)/3", 4]],
    "middle-science": [["54/20", 2.7], ["150/30", 5]],
    "high-math": [["3**2-4*3+1", -2], ["2**2-4*2+1", -3], ["0**2-4*0+1", 1], ["(-1)**3-3*(-1)", 2], ["1**3-3*1", -2], ["6/36", 1/6], ["1-(5/6)**2", 11/36]],
    "high-science": [["16/6", 2.6666666667], ["120/2.5", 48], ["2*5", 10], ["0.5*2*25", 25], ["0.5*5*10", 25], ["25+10*3", 55], ["10/100*100", 10], ["36/18", 2], ["10/200*100", 5]],
}

PAGES = {}
for _name in ("macheon_hub", "macheon_middle", "macheon_high"):
    for _slug, _spec in _load(_name).items():
        _d = dict(_spec)
        _d["v13_mark"] = False
        if _slug in CHECKS:
            _d["checks"] = CHECKS[_slug]
        PAGES[BASE + (_slug + "/" if _slug else "")] = _d
