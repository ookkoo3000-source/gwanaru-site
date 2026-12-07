# -*- coding: utf-8 -*-
"""V13 원고 파일 단위 검사(상태 파일을 건드리지 않음). 원고 작성 중 반복 확인용.
  python -X utf8 tools_v13_lint.py v13_content/서울-송파구/school-7130165.py [...]
각 페이지를 임시 폴더에 렌더링해 check_page + 중복 문장(검증 출력·운영 V12/V13 페이지 대조) + 제목·설명 중복을 검사한다."""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v13 import content as CT, check as CK, config as C  # noqa: E402
from v13 import engine as E  # noqa: E402
from v13.__main__ import build_api  # noqa: E402


def main(files):
    files = [Path(f).resolve() for f in files]
    ids = []
    for f in files:
        mod = CT._import(f)
        for pid, spec in mod.PAGES.items():
            CT.validate(pid, spec)
            ids.append(pid)
    contents = CT.load()
    out = Path(tempfile.mkdtemp(prefix="v13lint_"))
    api, _ = build_api(out)
    E.write_pages(ids, contents, api, available=set(contents))
    results, _ = CK.run(ids, out, contents)
    bad = 0
    for pid in ids:
        r = results[pid]
        flag = "통과" if not r["issues"] else "보완필요"
        bad += bool(r["issues"])
        print(f"{flag:4} {r['core']:>5}자  {pid}")
        for x in r["issues"]:
            print("      -", x)
    print(f"\n{len(ids)}페이지 중 통과 {len(ids) - bad} / 보완필요 {bad}  (임시 출력 {out})")
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
