# JSON 원고 등록

V13 원고는 `v13_content/<지역 slug>/*.json`에 등록한다. 파일 하나에 페이지 하나 또는 여러 페이지를 담을 수 있다. 정상 파일 예시는 [잠실여자고등학교 원고](../v13_content/서울-송파구/school-7010232.json)다.

- 최상위는 기존 URL 경로를 키로 쓰는 객체다. 경로는 첫 슬래시를 빼고 끝 슬래시를 붙인다. 학교 URL에는 기존 나이스 학교 코드를 포함한다.
- 값은 V13 spec이다. `title`, `description`, `h1`, `hero`, `facts` 3개, `grade` 0~3, `tuition_title`, `sections`, `faq` 3개 이상, `end`, `sources`를 채운다. `tuition_after`는 계산기 앞에 놓을 섹션의 0부터 시작하는 번호다. `checks`는 예제 검산용 산술식과 답의 쌍이다.
- `sections`에 해당 지역·학교의 고유 본문을 작성한다. `shared`로 [공통 교육 콘텐츠](../data/v13/shared_content.json)의 개별 항목을 최대 두 개 불러올 수 있다. 공통 항목은 고유 본문 분량과 중복 문장 검사에서 제외한다. 고유 본문은 기존 V13 검사를 적용한다.
- 출처는 확인일과 공식 자료의 HTTPS URL을 적는다. 시험·방학 날짜는 원고에 쓰지 않고 학교 공식 정보의 자동 나이스 표를 안내한다. JSON 필드는 일반 텍스트로 작성하며 HTML을 넣지 않는다. 카드 링크는 사이트 내부 경로를 사용한다.
- 기존 V13 페이지와 경로가 같은 JSON은 해당 Python 원고보다 우선한다. V10/V12 페이지를 교체할 때는 기존 배포 목록의 명시적인 교체 승인이 필요하다.
- `main`에 원고 파일을 커밋하면 GitHub Actions가 기존 Python 빌드와 SEO 검사에 더해 V13 품질과 기존 URL 보존 여부를 검사한다. 한 묶음이라도 검사에 실패하면 Pages 배포가 실행되지 않는다. GitHub Actions 실행 기록에서 검사 결과, 커밋, 배포 상태와 페이지 링크를 확인한다.
- 로컬 검증은 `python -X utf8 build.py`, `python -X utf8 tools_seo_check.py`, `python -X utf8 -m v13.publish_check` 순서다. JSON 원고를 등록할 때 상태 파일이나 배포 목록을 수정할 필요는 없다.
