# -*- coding: utf-8 -*-
"""V13 CLI.  항상 `python -X utf8 -m v13 <명령>` 으로 실행(저장소 루트에서).

  plan <지역slug>                 후보 페이지 생성·상태 초기화(미작업)
  collect <지역slug> [from to]    나이스 학교기본정보·학사일정 수집 → 상태 '정보수집완료'
  build <지역slug> [--out DIR]    원고가 있는 페이지를 검증 폴더(build_v13)에 렌더링(운영 트리 변경 없음)
  check <지역slug> [--out DIR]    자동 품질 검사 → 통과 '품질검사완료', 미통과 '보완필요'
  compare-v12                     마천동 V12 운영 페이지와 엔진 출력 동일성 확인
  status [지역slug] [--state S]   진행 상태 요약·목록
  release add <id|지역slug|학교코드> ...   운영 배포 대상 등록(구 단위 승인)
  release list
  record <commit>                 배포된 페이지를 '배포완료'로 기록
  seo <id> <engine> <query> <result>   검색 노출 검사 기록
"""
import json
import shutil
import sys
from pathlib import Path

from . import config as C
from . import registry as R
from . import status as ST

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(C.ROOT))


def build_api(out_dir):
    """build.py를 모듈로 불러 운영과 같은 head/foot/write를 쓰되 OUT만 바꾼다."""
    import build  # noqa: WPS433  (운영 빌드 모듈; __main__ 가드 때문에 빌드는 실행되지 않음)
    build.OUT = Path(out_dir)
    api = {k: getattr(build, k) for k in ("esc", "D", "crumbs", "faq_html", "faq_ld", "write", "head", "foot", "lastmod_for")}
    api["pages"] = []
    api["LASTMOD"] = dict(build.LASTMOD)
    return api, build


def cmd_plan(slug):
    st = ST.load()
    ids = R.candidates(slug)
    added = ST.ensure(st, ids)
    ST.save(st)
    n_area = sum(1 for i in ids if i.startswith("area/"))
    print(f"[{slug}] 후보 {len(ids)}개(지역 {n_area} · 학교 {len(ids) - n_area}), 신규 등록 {added}")
    for sk in R.schools_by_code.skipped:
        if sk[0] == slug:
            print("  코드 없음(학교 페이지 제외):", sk[1])


def cmd_collect(slug, frm="20260301", to="20270228"):
    from . import collect
    r = collect.collect_region(slug, frm, to)
    st = ST.load()
    ST.ensure(st, R.candidates(slug))
    det = R.details()["schools"]
    n = 0
    for i, rec in ST.select(st, [f"area/{slug}/"]):
        if rec["state"] == "미작업":
            ST.advance(st, i, "정보수집완료")
            n += 1
    for s in R.region_schools(slug):
        if s["code"] in det:
            for sub in [""] + list(C.SUBJECTS):
                i = R.school_path(s["code"], sub)
                if st["pages"].get(i, {}).get("state", "미작업") == "미작업":
                    ST.advance(st, i, "정보수집완료")
                    n += 1
    ST.save(st)
    print(f"상태 갱신: 정보수집완료 {n}개")
    return r


def cmd_build(slug, out=None, ids=None):
    from . import content as CT, engine as E
    out = Path(out or C.STAGING_DIR)
    contents = CT.for_region(slug)
    targets = sorted(i for i in contents if not ids or i in ids)
    if not targets:
        print("원고가 있는 페이지가 없습니다:", slug)
        return []
    api, _ = build_api(out)
    done = E.write_pages(targets, contents, api, available=set(contents))
    st = ST.load()
    ST.ensure(st, R.candidates(slug))
    for i, n in done:
        if st["pages"][i]["state"] in ("미작업", "정보수집완료"):
            ST.advance(st, i, "원고작성완료", content=contents[i][1])
        else:
            st["pages"][i]["content"] = contents[i][1]
    ST.save(st)
    (out / "_v13_pages.json").write_text(json.dumps([{"id": i, "lastmod": m, "priority": p} for i, m, p in api["pages"]], ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"검증 출력 {out}: {len(done)}개")
    for i, n in done:
        print(f"  {n:>5}자  {i}")
    return done


def cmd_check(slug, out=None, base=None, prod=False):
    from . import content as CT, check as CK
    out = Path(out or (C.ROOT if prod else C.STAGING_DIR))
    contents = CT.for_region(slug)
    ids = sorted(contents)
    results, glob = CK.run(ids, out, contents, base=base, prod=prod)
    st = ST.load()
    ST.ensure(st, R.candidates(slug))
    ok = 0
    print(f"{'page':48} {'core':>5} 결과")
    for i in ids:
        r = results[i]
        if r["issues"]:
            ST.advance(st, i, "보완필요", issues=r["issues"])
            print(f"{i:48} {r['core']:>5} 보완필요: {'; '.join(r['issues'])[:160]}")
        else:
            ok += 1
            cur = st["pages"][i]["state"]
            if cur != "배포완료":
                ST.advance(st, i, "품질검사완료", issues=[])
            else:
                st["pages"][i]["issues"] = []
            print(f"{i:48} {r['core']:>5} 통과")
    ST.save(st)
    print(f"통과 {ok}/{len(ids)}")
    if glob.get("dup_top"):
        print("중복 상위:", glob["dup_top"][:3])
    for k in ("non_target_changes", "sitemap_removed", "url_missing"):
        if glob.get(k):
            print(f"!! {k}: {glob[k][:10]}")
    if prod and "sitemap_added" in glob:
        print("sitemap 신규:", len(glob["sitemap_added"]))
    print("별도 검토 필요(자동 불가): 학교 정보 사실관계 최신성, 예제의 교육과정 적합성, 문장 품질·지역 고유성")
    return results, glob


def cmd_compare_v12():
    """마천동 11페이지: V12 운영 파일 vs 엔진 출력(검증 폴더)."""
    import difflib
    import re
    from . import content as CT, engine as E
    out = C.STAGING_DIR / "_compare_v12"
    if out.exists():
        shutil.rmtree(out)
    contents = CT.load(["area/서울-송파구/마천동/"])
    api, build = build_api(out)
    E.write_pages(sorted(contents), contents, api, available=set(contents))
    same = diff = 0
    for i in sorted(contents):
        a = (C.ROOT / i / "index.html").read_text(encoding="utf-8")
        b = (out / i / "index.html").read_text(encoding="utf-8")
        norm = lambda s: re.sub(r' data-v13="1"', "", s)
        if norm(a) == norm(b):
            same += 1
        else:
            diff += 1
            d = [l for l in difflib.unified_diff(norm(a).splitlines(), norm(b).splitlines(), lineterm="", n=0) if l.startswith(("+", "-")) and not l.startswith(("+++", "---"))]
            print(f"다름: {i}  ({len(d)}줄)")
            for l in d[:6]:
                print("   ", l[:200])
    print(f"마천동 V12 비교: 동일 {same} / 다름 {diff}")
    return diff == 0


def cmd_status(slug=None, state=None):
    st = ST.load()
    prefixes = None
    if slug:
        prefixes = [f"area/{slug}/"] + [R.school_path(s["code"]) for s in R.region_schools(slug)]
    rows = ST.select(st, prefixes, state)
    counts = {s: 0 for s in C.STATES}
    for i, r in rows:
        counts[r["state"]] += 1
    print(" · ".join(f"{k} {v}" for k, v in counts.items()), f"(합계 {len(rows)})")
    if state or (slug and len(rows) <= 60):
        for i, r in rows:
            print(f"  {r['state']:6} {i}  {r.get('commit', '')} {('; '.join(r.get('issues', []))[:80])}")


def cmd_release(action, *args):
    rel = json.loads(C.RELEASE_JSON.read_text(encoding="utf-8")) if C.RELEASE_JSON.exists() else {"ids": [], "regions": [], "schools": [], "replace": []}
    if action == "list":
        print(json.dumps(rel, ensure_ascii=False, indent=1))
        return
    if action == "add":
        for a in args:
            if a in R.regions():
                rel["regions"].append(a)
            elif a in R.schools_by_code():
                rel["schools"].append(a)
            else:
                R.parse_id(a)
                rel["ids"].append(a)
    elif action == "remove":
        for a in args:
            for k in ("ids", "regions", "schools", "replace"):
                rel[k] = [x for x in rel[k] if x != a]
    elif action == "replace":
        rel["replace"] += list(args)
    for k in rel:
        rel[k] = sorted(set(rel[k]))
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    C.RELEASE_JSON.write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rel, ensure_ascii=False, indent=1))


def cmd_record(commit):
    from . import content as CT, release as RL
    rel = RL.load_release()
    contents = CT.load()
    st = ST.load()
    n = 0
    for i in RL.target_ids(rel, contents):
        if (C.ROOT / i / "index.html").exists() and st["pages"].get(i, {}).get("state") in ("품질검사완료", "배포완료"):
            ST.set_state(st, i, "배포완료", commit=commit)
            n += 1
    ST.save(st)
    print(f"배포완료 기록 {n}개 (commit {commit})")


def cmd_seo(page_id, engine, query, result):
    st = ST.load()
    ST.add_seo_check(st, page_id, engine, query, result)
    ST.save(st)
    print("기록됨")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    opts = {}
    pos = []
    k = 0
    while k < len(args):
        if args[k].startswith("--"):
            opts[args[k][2:]] = args[k + 1] if k + 1 < len(args) and not args[k + 1].startswith("--") else True
            k += 2 if not isinstance(opts[args[k][2:]], bool) else 1
        else:
            pos.append(args[k])
            k += 1
    if cmd == "plan":
        cmd_plan(pos[0])
    elif cmd == "collect":
        cmd_collect(*pos)
    elif cmd == "build":
        cmd_build(pos[0], opts.get("out"), set(pos[1:]) or None)
    elif cmd == "check":
        _, glob = cmd_check(pos[0], opts.get("out"), opts.get("base"), prod=bool(opts.get("prod")))
        return 0
    elif cmd == "compare-v12":
        return 0 if cmd_compare_v12() else 1
    elif cmd == "status":
        cmd_status(pos[0] if pos else None, opts.get("state"))
    elif cmd == "release":
        cmd_release(pos[0], *pos[1:])
    elif cmd == "record":
        cmd_record(pos[0])
    elif cmd == "seo":
        cmd_seo(*pos)
    else:
        print("알 수 없는 명령:", cmd)
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
