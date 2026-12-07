"""Refresh and check NEIS schedules used by the V13 production school pages."""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import time

from . import collect, config, registry


def korea_today():
    return datetime.now(timezone(timedelta(hours=9))).date()


def academic_window(today):
    year = today.year - (today.month < 3)
    start = date(year, 3, 1)
    end = date(year + 1, 3, 1) - timedelta(days=1)
    return start.strftime("%Y%m%d"), end.strftime("%Y%m%d")


def is_current(record, today, fallback=""):
    if not record:
        return False
    if (record.get("from"), record.get("to")) != academic_window(today):
        return False
    try:
        age = (today - date.fromisoformat(record.get("fetched") or fallback)).days
    except ValueError:
        return False
    return 0 <= age <= 14


def target_codes(snapshot):
    from . import release

    live, _ = release.live_ids()
    return sorted(set(snapshot["schools"]) | {
        registry.parse_id(page)["code"] for page in live if page.startswith("school/")
    })


def validate(snapshot, codes, today):
    invalid = [code for code in codes if not is_current(snapshot["schools"].get(code), today)]
    if invalid:
        raise SystemExit("오래되었거나 누락된 학교 학사일정: " + ", ".join(invalid))


def refresh(snapshot, codes, today):
    collect.key()
    frm, to = academic_window(today)
    updated = dict(snapshot["schools"])
    for code in codes:
        school = registry.school(code)
        try:
            record = collect.fetch_schedule(school, frm, to)
        except Exception as exc:
            raise SystemExit(f"{code} 학사일정 수집 실패 ({type(exc).__name__}). 기존 파일을 보존했습니다.") from None
        previous = updated.get(code, {})
        if previous.get("registered") and previous.get("from") == frm and not record["registered"]:
            raise SystemExit(f"{code}의 기존 학사일정 전체가 조회되지 않습니다. 기존 파일을 보존했습니다.")
        updated[code] = dict(record, fetched=today.isoformat())
        time.sleep(0.15)
    return dict(snapshot, schools=updated)


def save(snapshot, destination):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=destination.parent, delete=False) as temp:
        path = Path(temp.name)
        try:
            json.dump(snapshot, temp, ensure_ascii=False, indent=1)
            temp.write("\n")
            temp.close()
            path.replace(destination)
        finally:
            path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="저장된 일정의 학년도와 조회일만 검사")
    args = parser.parse_args()
    today = korea_today()
    snapshot = registry.schedule()
    codes = target_codes(snapshot)
    if not codes:
        raise SystemExit("학사일정을 검사할 학교가 없습니다.")
    if not args.check:
        snapshot = refresh(snapshot, codes, today)
    validate(snapshot, codes, today)
    if not args.check:
        save(snapshot, config.SCHEDULE_JSON)
    print(f"나이스 학사일정 {len(codes)}개 학교 검사 통과 ({today})")


if __name__ == "__main__":
    main()
