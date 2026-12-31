# -*- coding: utf-8 -*-
"""V13 전국 GEO 자동화 공통 설정. 경로·URL 규칙·상태값·검사 기준을 한 곳에 둔다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "v13"                 # 수집 데이터·상태·배포 목록
CONTENT_DIR = ROOT / "v13_content"               # 원고(지역 slug 폴더 아래 .py)
STAGING_DIR = ROOT / "build_v13"                 # 검증용 출력(운영 트리와 분리, git 제외)

SCHOOLS_JSON = ROOT / "data" / "schools.json"            # 기존 나이스 학교 목록(코드 포함)
SEOUL_DONGS_JSON = ROOT / "data" / "seoul_dongs.json"    # 서울 법정동 목록(행안부 코드)
DETAILS_JSON = DATA_DIR / "school_details.json"          # 학교기본정보(주소·홈페이지·유형)
SCHEDULE_JSON = DATA_DIR / "school_schedule.json"        # 학사일정(시험·방학·입학·졸업)
STATUS_JSON = DATA_DIR / "status.json"                   # 진행 상태
RELEASE_JSON = DATA_DIR / "release.json"                 # 운영 배포 대상 목록(구 단위 승인)

GRADES = {"middle": "중학생", "high": "고등학생"}
GRADE_SHORT = {"middle": "중등", "high": "고등"}
SUBJECTS = {"math": "수학", "english": "영어", "korean": "국어", "science": "과학"}   # 지역(area) 페이지 과목 체계
# 학교 과목 페이지(school/<학교>/<과목>/) 전용. 사회는 학교 페이지에만 있고 area/.../middle-social/ 같은 지역 페이지는 만들지 않는다.
SCHOOL_SUBJECTS = {**SUBJECTS, "social": "사회"}
TUITION_GRADE = {"middle": 1, "high": 2}        # 수업료 계산기 기본 선택(초등0·중등1·고1·2=2·고3=3)

STATES = ("미작업", "정보수집완료", "원고작성완료", "품질검사완료", "배포완료", "보완필요")

MIN_CORE, MAX_CORE = 3000, 5000                  # 핵심 본문 글자 수(히어로·계산기·FAQ·링크 제외)
MAX_TITLE, MAX_DESC = 60, 170
DUP_RATIO_MAX = 0.12                             # 페이지 쌍 사이 공유 문장 비율 상한

# 운영 페이지에 남으면 안 되는 내부 관리 문구·검수 흔적
FORBIDDEN = ("검수 상태", "배포 금지", "초안, 배포", "V12", "v12", "TODO", "미리보기", "noindex",
             "검토용", "시범 시안", "데이터 관리", "manifest", "lorem", "status.json", "release.json")
# 허위 후기·보장·미확인 출제 경향 주장
CLAIM_FORBIDDEN = ("후기", "성적이 올랐", "등급 상승 보장", "100% ", "합격 보장", "출제 경향을 파악하고 있", "기출을 보유하고 있",
                   "전담 교사가 있", "합격생", "수강생 평균")
# 공시 원문의 교과 용어(시대 구분 등)는 '후기' 검사에서 뺀다(수강 후기와 무관)
CLAIM_TERM_OK = ("조선 후기", "고려 후기", "신라 후기", "후기 구조주의", "후기 인상주의")
DISCLAIMER = "과외나루는 학교와 관계가 없고 특정 학교의 출제 경향을 안다고 말씀드리지 않습니다"
COST_SENTENCE = "상담과 무료 체험 수업에는 비용이 없고, 수업료는 선생님과 학년·과목·수업 시간에 따라 달라 상담을 통해 안내해 드립니다."

NEIS_ENV = "NEIS_KEY"                             # 인증키: 환경변수 우선, 없으면 ROOT/.neis_key(.gitignore)
NEIS_KEY_FILE = ROOT / ".neis_key"
