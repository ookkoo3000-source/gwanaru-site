"""Validate the real V13 build before GitHub Pages can publish it."""
import argparse
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

from . import check, config as C, content, registry, release
from data.content import SITE_URL


def locations(xml):
    return {node.text for node in ET.fromstring(xml).findall(".//{*}loc")}


def verify(previous):
    contents = content.load()
    submitted = {page: path for page, (_, path) in contents.items() if path.endswith(".json")}
    live, _ = release.live_ids(contents)
    missing = set(submitted) - set(live)
    if missing:
        raise ValueError("JSON 원고의 운영 출력 누락 또는 기존 페이지 충돌: " + ", ".join(sorted(missing)))
    sitemap = locations((C.ROOT / "sitemap.xml").read_text(encoding="utf-8"))
    protected = locations(check.git("show", "HEAD:sitemap.xml"))
    if previous:
        protected |= locations(check.git("show", f"{previous}:sitemap.xml"))
        for path in check.git("ls-tree", "-r", "--name-only", "-z", previous, "--", "v13_content").split("\0"):
            if path.endswith(".json"):
                pages = json.loads(check.git("show", f"{previous}:{path}"))
                protected.update(SITE_URL + registry.enc("/" + i) for i in pages)
    if protected - sitemap:
        raise ValueError("기존 운영 URL 누락: " + ", ".join(sorted(protected - sitemap)))
    if submitted:
        results, _ = check.run(live, C.ROOT, contents, prod=True)
        failures = {page: record["issues"] for page, record in results.items() if record["issues"]}
        if failures:
            raise ValueError("\n".join(f"{page}: {'; '.join(issues)}" for page, issues in failures.items()))
    report = [f"JSON 원고 {len(submitted)}개 통과 · 사이트맵 {len(sitemap)}개"]
    report.extend(f"- [{page}]({SITE_URL}{registry.enc('/' + page)}) — `{path}`" for page, path in sorted(submitted.items()))
    return "\n".join(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", default="", help="직전 성공한 운영 배포 커밋")
    args = parser.parse_args()
    try:
        report = verify(args.previous)
    except (ValueError, TypeError, KeyError) as exc:
        raise SystemExit(str(exc)) from exc
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write("## V13 원고 검사\n\n" + report + "\n")


if __name__ == "__main__":
    main()
