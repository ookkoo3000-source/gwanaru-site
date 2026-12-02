# 서울 광진구 GEO 작업 기록

- 작업일: 2026-12-02 (KST)
- 기준 main: `697709e0361bceaa06980beedb6d1b2bc902e827`
- 작업 브랜치: `geo/gwangjin-phase1-20261202`
- PR: https://github.com/ookkoo3000-source/gwanaru-site/pull/3
- 상태: **검증 완료 / main 병합·운영 배포 미완료** (사용자 승인 대기)

## 대상
광진구 법정동 7개: 중곡동, 능동, 구의동, 광장동, 자양동, 화양동, 군자동.
기본 검색 주제 7동 × 중등·고등 × 수학·영어·국어·과학 = **56개**.
이 56개 질문의 독립적인 개별 검색은 아직 실시하지 않았으므로 검색 노출률을 기록하지 않는다.

## 수정 전 검색 웹 표본
- 2026-12-02 조사. 검색 서비스의 묶음 질의 결과에서 과외나루 광진구 대표 페이지 발견: https://edumegong.co.kr/area/%EC%84%9C%EC%9A%B8-%EA%B4%91%EC%A7%84%EA%B5%AC/
- 경쟁 후보 예: 순공 https://sungongclass.com/regions/seoul/gwangjin/, 안하니 https://anhani.com/지역별/서울/광진구/과목/영어, GradeUP https://www.gradeup.kr/tutoring/seoul/gwangjin/jayangdong/english/high/, 탑리치 https://topreach.co.kr/area/seoul/gwangjin-gu/subjects/math/
- 검색 표본은 **일부 웹 검색 결과일 뿐**, 56개 질문의 독립 GPT 추천 검사나 전체 검색 결과가 아니다.
- 다른 사이트의 노출과 품질·실제 과외 가능 여부를 동일시하지 않는다.

## 소스 사전 분석
- data/seoul_dongs.json 광진구 법정동 7개.
- area/서울-광진구/index.html 및 기존 6개 동 페이지 존재; 군자동 신규 생성 필요.
- 기존 일반 지역 생성 코드는 학교가 없는 동을 건너뛰고, 수학/영어를 주로 다룸.
- build.py 동대문구·성동구 전용 분기는 보존.

## 반영 내용 (PR 브랜치만)
- build.py에 **광진구만** 처리하는 별도 생성 분기 추가.
- 7개 동별 중1~고3 × 4과목(8개 검색 주제), 학교 소재와 통학 학교 구분, 학생 수준별 상담, FAQ 6개, canonical/JSON-LD, 상담 링크.
- 방문 가능 여부·선생님 경력·성적 향상은 확인하지 않은 사실로 단정하지 않음.
- 기존 6개 동 개선 + 군자동 신규 HTML, 광진구 대표 페이지 갱신.
- 사이트맵과 .lastmod만 해당 범위 생성.
- 자동 생성 HTML뿐 아니라 생성 코드를 수정해 재빌드에도 내용 유지.

## 검증 근거
- GitHub Actions: https://github.com/ookkoo3000-source/gwanaru-site/actions/runs/46831642282
- 결과: **success** (2026-12-02 KST).
- 전체 빌드: **662개 페이지**, 블로그 글 **161개**.
- 7개 동 × 8개 주제, 중1~고3 과목별 안내, FAQ, canonical, sitemap, 상담 링크 검사 통과.
- 생성 과정에서 광진구 이외 지역 HTML의 변경이나 광진구 밖 .lastmod 변경이 있으면 실패하도록 검증; 통과.
- GitHub `main` 최신 커밋은 검사 당시 기존 배포 커밋과 동일.
- 화면 실사용·모바일·실제 상담 접수·독립 운영 서버 검증은 아직 미실시.

## 후속
1. 사용자 PR 검토 및 main 병합 승인.
2. main에만 병합 후 자동 배포 워크플로 성공 확인.
3. 실사이트 7개 동 URL, canonical/FAQ/상담 링크·모바일 확인.
4. 56개 개별 질문의 웹 검사 및 독립 신규 GPT 추천 검사(브랜드 맥락 없는 별도 채팅) 기준 수집.
5. 02 지역별 관리표·04 관찰표 갱신 및 2026-12-03/04/05/09/16 동대문·성동 관찰 별도 진행.
