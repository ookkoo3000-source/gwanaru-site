# 과외나루(edumegong.co.kr) 작업 지침

정적 사이트. `python build.py`가 저장소 루트에 HTML을 생성하고 GitHub Actions(`.github/workflows/build.yml`)가 main 푸시마다 다시 빌드·배포한다.
로컬(Python 3.15)은 pyyaml 휠이 없어 `PYTHONPATH`에 yaml 심(shim)을 두고 `python -X utf8 build.py`로 빌드한다.

## 절대 규칙
- `.neis_key`는 커밋 금지. 푸시 전 `git ls-files | grep -c neis` = 0 확인. CI에서는 환경변수 `NEIS_KEY`.
- 가격은 수업료 계산기와 "상담과 무료 체험 수업에는 비용이 없고, 수업료는 선생님과 학년·과목·수업 시간에 따라 달라 상담을 통해 안내해 드립니다." 문장만. 임의 금액 금지.
- 허위 후기·성적 향상 사례·특정 학교 출제 경향·기출 보유 주장 금지. 모든 지역·학교 페이지에 "과외나루는 학교와 관계가 없고 특정 학교의 출제 경향을 안다고 말씀드리지 않습니다" 고지.
- 학교 정보는 나이스(공공데이터)·구청 공식 안내만 쓰고 확인일을 적는다. 수집 안 된 정보는 비워 둔다(추측 금지).
- 다른 세션(ChatGPT 등)이 같은 레포에 푸시한다. 작업 전 `git fetch` 후 origin/main 기준으로 시작, 푸시 거부 시 소스 diff만 패치로 떼어 reset → 재적용 → 재빌드 → 즉시 푸시.
- 기존 URL 보존. 다른 지역 파일을 건드리지 않는다. 지역명만 바꾼 복제 콘텐츠 금지.

## 구조
- `build.py` 본체 + `data/content.py` 사이트 상수. 지역 페이지 렌더러는 build.py 안(구별 함수)과 `data/geo_*.py`.
- V10: `data/geo_v10_release.py` + `data/v10_content/`(홈·수업료·잠실동·신천동). 수업료 계산기 `tuition_block`은 여기 것을 공유.
- V12: `data/geo_v12_macheon.py` + `data/v12_content/`(마천동 11페이지, 운영 중). 검사 `tools_geo_v12_check.py`.
- V13(전국 자동화): `v13/` 패키지 + 원고 `v13_content/<지역slug>/*.py` + 데이터 `data/v13/`. 아래 참고.
- 블로그: `posts/*.md`, 규칙 `posts/KEYWORDS.md`, 검사 `tools_check_post.py`. 겨울방학 일정 글은 `tools_vacation_schedule.py`.

## V13 작업 순서(지역 하나 = 구 단위)
```
python -X utf8 -m v13 plan 서울-송파구          # 후보 389개(동 13×11 + 구 1 + 학교 49×5) → status 미작업
python -X utf8 -m v13 collect 서울-송파구       # 나이스 학교기본정보·학사일정 → data/v13/*.json, 상태 정보수집완료
#   원고 작성: v13_content/서울-송파구/<동>.py 또는 school-<코드>.py 에 PAGES = {id: spec}
python -X utf8 -m v13 build 서울-송파구         # build_v13/ 에 검증용 렌더링(운영 트리 변경 없음), 상태 원고작성완료
python -X utf8 -m v13 check 서울-송파구         # 자동 검사 → 품질검사완료 / 보완필요(issues 기록)
python -X utf8 -m v13 release add school/거원중학교-7130170/ area/서울-송파구/거여동/ ...   # 품질검사완료 페이지 묶음만 선택 배포(구 전체 완성 조건 없음, 2026-12-07 변경)
python -X utf8 build.py && python -X utf8 tools_seo_check.py && python -X utf8 -m v13 check 서울-송파구 --prod --base origin/main
git add ... && git commit && git push                      # 배포 후
python -X utf8 -m v13 record <commit>                      # 상태 배포완료 + 커밋 기록
python -X utf8 -m v13 status 서울-송파구 [--state 보완필요]
```
- 페이지 id = URL 경로. 동: `area/서울-송파구/거여동/middle-math/`, 학교: `school/거원중학교-7130170/math/`(코드로 중복 방지).
- spec 형식은 `v13/content.py` 머리말. 수치 예제는 `checks: [[식, 값]]`로 자동 검증. 학교 페이지는 `school_info_after`로 공식 정보 표 자동 삽입.
- 원고 기준: 핵심 본문 3,000~5,000자, 예제·표·FAQ 3개 이상, 지역·학교 고유 정보 포함. 분량 채우기용 반복 금지. 고유 콘텐츠가 부족한 학교 과목 페이지는 작성 보류(상태 정보수집완료로 둔다).
- `python -X utf8 -m v13 compare-v12`: 엔진 출력이 마천동 운영 페이지와 동일한지(리팩터링 후 필수).
- 원고 작성 중 확인은 `python -X utf8 tools_v13_lint.py v13_content/<slug>/<파일>.py`(상태 파일 변경 없음). 여러 창에서 동시에 `v13 build/check`를 돌리지 않는다(status.json 경합).
- 동 대표·학년 대표 페이지에는 엔진이 그 동 소재 학교 목록(학교 페이지 링크 포함)을, 학교 페이지에는 공식 정보·일정 표를 자동 삽입한다(data-auto). 원고에 학교 목록을 다시 쓰지 않는다.
- 송파구 현황(2026-12-07): 학교 대표 49곳·동 페이지 13개 동 전부 운영 배포. 잠실동 11페이지와 신천동 대표·middle-math, 송파구 대표는 V10 편집 페이지라 V13으로 덮어쓰지 않는다(status에 V10 표기). 마천동은 V12 경로 유지. 학교별 과목 페이지(49×4=196)는 고유 콘텐츠 부족으로 보류.
- 동 원고는 `<동>.py`(대표·middle·high·middle-math·middle-english) + `<동>_subjects.py`(나머지 6)로 나뉜다. 한 파일만 lint하면 엔진 자동 링크(빵부스러기·관련 안내) 때문에 「깨진 내부 링크」가 날 수 있으니 두 파일을 함께 넘긴다.
- 배포 절차 한 번에: release add(+기존 URL은 replace) → build/check(검증) → build.py → tools_seo_check → check --prod → 커밋·푸시 → record. 다른 구에 쓸 때는 scratchpad의 deploy_dong.sh 같은 묶음 스크립트를 레포 밖에 두고 쓴다.
- 완료된 원고는 다시 쓰지 않는다. 같은 자료를 다시 조사하지 말고 `data/v13/`를 먼저 본다. 관련 없는 소스 전체 분석 금지.

## V13 학사일정 갱신

- 한국 시간 월요일 오전 6시 23분에 GitHub Actions가 운영 학교의 나이스 학사일정을 갱신합니다. 수동 실행은 「사이트 빌드와 배포」에서 「나이스 학사일정 갱신」을 선택합니다.
- 로컬 갱신은 `python -X utf8 -m v13.schedules`, 저장된 학년도와 조회일 검사는 `python -X utf8 -m v13.schedules --check`입니다. Actions는 저장소 비밀 `NEIS_KEY`를 사용합니다.
- 학년도 범위는 한국 날짜 기준 3월 1일부터 다음 해 2월 말까지입니다. 조회 후 14일이 지난 일정은 새로 빌드하는 학교 페이지에서 숨깁니다. 갱신이나 검사가 실패하면 기존 일정과 배포본을 유지하며 Actions 실패 기록에서 확인할 수 있습니다.
- 기존 학교 원고에서 날짜를 수정할 때는 학교 공식 정보의 자동 일정표를 안내하고, 본문과 FAQ에는 평가 전후에 할 일을 씁니다. 날짜가 제목에 명시된 기존 블로그 일정 글은 해당 기간 자료로 유지합니다.

전국 GEO 운영 기준과 작업 기록은 [docs/GEO_OPERATIONS.md](docs/GEO_OPERATIONS.md)에서 이어서 관리한다.

JSON 원고 등록·자동 검사는 [docs/V13_JSON_SUBMISSIONS.md](docs/V13_JSON_SUBMISSIONS.md)를 따른다.
