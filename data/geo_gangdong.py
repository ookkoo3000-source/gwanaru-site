# -*- coding: utf-8 -*-
"""09그룹 강동구 전용 GEO 콘텐츠. 다른 지역 생성 함수와 분리한다."""
import urllib.parse

LEGAL = (
    "명일동", "고덕동", "상일동", "길동", "둔촌동",
    "암사동", "성내동", "천호동", "강일동",
)
NOTES = {
    "명일동": "명일여자고등학교가 명일동 소재 학교로 기록됩니다. 중학생이 이 지역에 거주해도 중학교가 이 동에 기록되지 않았다는 이유로 제외하지 않으며, 실제 통학 중학교의 교과서·시험 범위를 확인합니다.",
    "고덕동": "고덕중·명일중·배재중과 광문고·배재고·서울컨벤션고가 고덕동에 기록됩니다. 학교 유형과 학생별 이수 과목을 확인하여 중등 내신과 고등 계열별 학습 계획을 구분합니다.",
    "상일동": "상일중·한영중과 강동고·상일미디어고·상일여고·한영고·한영외고가 상일동에 기록됩니다. 일반고·특성화고·외국어고의 교육과정이 동일하다고 가정하지 않고 실제 이수 교과와 시험 범위를 우선 확인합니다.",
    "길동": "신명중학교가 길동 소재 학교로 기록됩니다. 이 동에 거주하는 고등학생은 다른 동에 있는 학교로 통학할 수 있으므로 학년·재학 학교와 방문 희망 주소를 따로 확인합니다.",
    "둔촌동": "동북중·둔촌중·한산중과 동북고·둔촌고가 둔촌동 소재 학교로 기록됩니다. 학생별 내신 범위와 학원 선행 진도를 별개로 확인하여 오답 유형을 먼저 분류합니다.",
    "암사동": "강일중·신암중과 선사고가 암사동에 기록됩니다. 학교명에 '강일'이 들어가더라도 강일동으로 임의 배정하지 않고 학교 데이터의 법정동 기준을 사용합니다.",
    "성내동": "성내중학교가 성내동에 기록됩니다. 고등학생 상담은 실제 재학 학교의 교육과정과 고등 내신·수능 계획을 기준으로 진행하며, 거주 동의 중학교 목록만으로 판단하지 않습니다.",
    "천호동": "동신중·성덕여중·천일중·천호중과 성덕고가 천호동에 기록됩니다. 국어·영어 서술형부터 수학 풀이 과정과 과학 탐구 자료까지 최근 학생의 실제 과제를 확인합니다.",
    "강일동": "강동중·강명중·강빛중과 강일고가 강일동에 기록됩니다. 강일중은 같은 자료에서 암사동 소재로 기재돼 있어 학교 이름과 법정동을 혼동하지 않고 상담합니다.",
}
GRADE = {
    ("middle", "math"): ("정수·문자식과 계산 과정의 누락 확인", "연립방정식·함수 그래프의 식 세우기 연습", "제곱근·이차방정식과 고등 개념 연결"),
    ("middle", "english"): ("기초 어휘와 문장 성분·품사 파악", "학교 지문·문법·서술형 영작 근거 설명", "긴 독해와 듣기에서 반복되는 오류 점검"),
    ("middle", "korean"): ("핵심 주장과 근거를 구분하는 읽기", "문학 표현법·작품 구조·문법 적용", "비문학 자료 비교와 서술형 답안 구성"),
    ("middle", "science"): ("과학 용어와 현상을 자신의 말로 설명", "실험 변인·대조군·표 읽기 연습", "그래프·단위·계산형 문제의 추론 과정 검토"),
    ("high", "math"): ("공통수학 개념·계산 근거와 진도 확인", "실제 이수 과목의 함수·대수·미적분 취약점", "응시 체제에 맞춘 기출·시간 관리"),
    ("high", "english"): ("교과서·지문별 문장 구조 및 어법", "부교재·서술형·수행평가 범위 확인", "모의고사 독해 근거와 풀이 시간 점검"),
    ("high", "korean"): ("공통국어 독서·문학 개념 점검", "학교 이수 과목별 문학·독서 지문 분석", "기출의 선지 근거와 시간 배분 검토"),
    ("high", "science"): ("통합과학 개념·탐구 자료 독해", "선택 이수 과목의 실험·계산 오답 보완", "수능 응시 체제와 탐구 자료 해석 구분"),
}

def render(region, names, source, api):
    """반환값은 구 대표 페이지에 삽입할 HTML. 상세 HTML과 pages는 직접 생성한다."""
    if region["slug"] != "서울-강동구" or set(names) != set(LEGAL) or len(names) != 9:
        raise ValueError("강동구 법정동 코드 또는 호출 대상이 달라 재검토 필요")
    esc, D = api["esc"], api["D"]
    by_dong, unresolved = {}, []
    for s in region["schools"]:
        if s["dong"] in LEGAL:
            by_dong.setdefault(s["dong"], []).append(s)
        else:
            unresolved.append(s)
    missing = set(LEGAL) - set(by_dong)
    if missing:
        raise ValueError("강동구 학교 소재 데이터가 변경됨: " + repr(sorted(missing)))
    if len(region["schools"]) != 33 or unresolved:
        raise ValueError("강동구 학교 수 또는 미배정 학교 자료 변경: 검증 필요")

    def sections(place, depth):
        rel = "../" * depth
        out = []
        for gk, marker in (("middle", "중"), ("high", "고")):
            out.append(f'<h2>{esc(place)} {D.GRADES[gk]["full"]} 수학·영어·국어·과학 과외</h2>')
            for sk in ("math", "english", "korean", "science"):
                topic = D.SUBJECTS[sk]["name"]
                ident = f' id="{gk}-{sk}"' if depth == 3 else ""
                points = "".join(f"<li>{marker}{n}: {esc(item)}</li>" for n, item in enumerate(GRADE[gk, sk], 1))
                out.append(f'<h3{ident}>{esc(place)} {D.GRADES[gk]["name"]} {esc(topic)} 과외</h3>'
                           f'<p>실제 재학 학교의 교과서와 최근 오답을 바탕으로 학년별 보완 순서를 상담합니다.</p>'
                           f'<ul>{points}</ul>'
                           f'<p><a href="{rel}{gk}-{sk}/">{esc(topic)} 수업 자세히 보기</a></p>')
        return "".join(out)

    links = []
    for dong in sorted(by_dong):
        schools = by_dong[dong]
        path = f"area/서울-강동구/{dong}/"
        label = f"서울 강동구 {dong}"
        title = f"{label} 중학생·고등학생 수학·영어·국어·과학 과외 | {D.SITE_NAME}"
        desc = f"{label} 중1~중3 고1~고3 4과목 1:1 학습 상담. 실제 재학 학교 내신·서술형과 고등 수능 준비, 방문·화상, 수업료·무료 체험 조건 확인."
        _li = api.get("school_li") or (lambda s: f'<li>{esc(s["name"])} <small>{esc(s["level"])} · {esc(s["type"])}</small></li>')
        school_list = "".join(_li(s) for s in schools)
        faq = [
            (f"{dong}에 방문과외가 가능한가요?", "학년·과목·방문 주소·요일에 맞는 선생님 가능 여부를 상담에서 확인합니다. 즉시 배정을 보장하지 않고 화상 수업도 비교합니다."),
            ("거주 동과 실제 재학 학교가 달라도 되나요?", "네. 거주지와 학교 소재지는 별개입니다. 실제 교과서·시험 범위·부교재·과제를 재학 학교 기준으로 확인합니다."),
            ("중학생·고등학생 국어와 과학도 상담하나요?", "네. 학생의 학년·실제 이수 과목·취약 단원을 확인한 뒤 지도 가능 과목을 상담합니다."),
            ("어떤 기준으로 선생님을 선택하나요?", "지도 가능한 학년과 과목, 설명 방식, 일정, 과제·오답 점검과 학부모 소통 방법을 확인합니다. 특정 학교 전담 교사를 보장하지 않습니다."),
            ("수업료와 무료 체험 조건은 어떻게 확인하나요?", D.PRICE_NOTE + " 무료 체험의 시간·횟수와 적용 조건은 상담에서 안내합니다."),
        ]
        nav = api["crumbs"](3, ("서울 지역별 과외", "area/서울/"), ("강동구", "area/서울-강동구/"), (dong, None))
        body = (nav + f'<h1>{esc(label)} 중학생·고등학생 수학·영어·국어·과학 과외</h1>'
                + f'<p class="lead">{esc(dong)}에 거주하는 중1~중3·고1~고3 학생의 1:1 학습 상담입니다. 학교 소재지와 거주지를 구별해 수학·영어·국어·과학 및 방문·화상 수업 조건을 확인합니다.</p>'
                + f'<h2>{esc(dong)} 소재 중·고등학교</h2><ul class="schools">{school_list}</ul>'
                + f'<p class="note">자료: {esc(source["name"])} ({esc(source["date"])}). 과외나루와 학교는 제휴 관계가 아니며 학교 전담 교사 보유를 의미하지 않습니다.</p>'
                + f'<p>{esc(NOTES[dong])}</p>' + sections(dong, 3)
                + '<h2>학습 수준별 상담</h2><ul>'
                + '<li>기초: 학생이 직접 푼 최근 문제에서 개념 이해와 계산·독해 실수를 구분합니다.</li>'
                + '<li>학교 내신: 실제 교과서·부교재·수행평가 안내·서술형 범위를 확인합니다.</li>'
                + '<li>심화·수능: 현재 이수 과목과 응시 체제를 확인하고 기출 오답·시간 배분을 검토합니다.</li></ul>'
                + '<h2>선생님 선정·관리 방식 확인</h2><p>상담할 때 학년·과목·취약 단원·가능 시간을 알려 주세요. 선생님의 지도 범위, 과제와 오답 확인 주기, 학부모 소통 방식을 실제 상담에서 확인합니다. 성적 향상이나 특정 교사 배정을 보장하지 않습니다.</p>'
                + '<h2>방문·화상과 비용</h2><p>방문 수업은 실제 이동 가능한 교사와 시간을 확인해야 합니다. 화상 수업은 학생의 집중 환경과 수업 방식을 살펴봅니다. 수업료와 무료 체험 적용 조건은 상담 후 안내합니다.</p>'
                + '<p><a href="../../../visit/">방문과외 안내</a> · <a href="../../../online/">화상과외 안내</a> · <a href="../../../cost/">수업료 안내</a></p>'
                + f'<h2>{esc(dong)} 과외 자주 묻는 질문</h2>{api["faq_html"](faq)}'
                + '<p><a class="btn btn--primary" href="../../../contact/">무료 체험·과외 상담하기</a></p>'
                + '<p><a href="../">강동구 전체 법정동 안내</a></p>')
        ld = {"@context": "https://schema.org", "@type": "WebPage", "name": title,
              "description": desc, "url": D.SITE_URL + "/" + urllib.parse.quote(path, safe="/-_."),
              "inLanguage": "ko", "publisher": {"@type": "Organization", "name": D.SITE_NAME, "url": D.SITE_URL + "/"}}
        api["write"](path + "index.html",
                     api["head"](title, desc, path, depth=3, jsonld=[ld, api["faq_ld"](faq)])
                     + f'<div class="page container"><article class="page__main">{body}</article></div>' + api["foot"](3))
        api["pages"].append((path, api["lastmod_for"](path, body), "0.6"))
        links.append(f'<li><a href="{urllib.parse.quote(dong)}/">{esc(dong)} 학교·과외 안내</a> · 소재 학교 {len(schools)}곳</li>')

    group_faq = [
        ("강동구 거주 동과 재학 학교가 달라도 되나요?", "네. 고덕동·상일동·암사동·강일동 등 실제 거주지와 학교 소재지를 따로 확인합니다. 학교별 교과서와 최근 시험 범위가 상담 기준입니다."),
        ("중1~중3과 고1~고3 국어·과학도 상담하나요?", "네. 4과목 모두 상담 주제입니다. 실제 학생의 이수 과목과 수업 방식에 맞는 선생님 가능 여부는 상담 후 확인합니다."),
        ("선생님 선정, 무료 체험과 비용은 어떻게 확인하나요?", D.PRICE_NOTE + " 선생님 지도 범위, 과제·오답 관리와 무료 체험의 시간·조건도 상담에서 확인합니다."),
    ]
    return ('<h2>강동구 9개 법정동 학교·과외 안내</h2>'
            + '<p>강동구 9개 법정동의 학교 목록과 상담 안내를 볼 수 있습니다. 천호동에서는 중·고등 학년별·과목별 상세 안내도 확인할 수 있고, 강동구 전체에 적용되는 수학·영어·국어·과학 안내는 아래에 있습니다. 방문과외는 거주 동·과목·희망 시간에 맞는 선생님이 있는지 상담에서 확인합니다. 화상과외는 강동구 어디서나 상담할 수 있습니다.</p>'
            + '<ul class="schools">' + "".join(links) + '</ul>'
            + '<h2>강동구 전체 중1~중3·고1~고3 수학·영어·국어·과학 학습 안내</h2>'
            + sections("강동구", 2)
            + '<p>강일중학교는 암사동, 명일중학교는 고덕동 학교로 기록됩니다. 학교 이름만으로 동 소재지를 추정하지 않습니다. 학교 자료는 실제 재학 학교와 별도로 확인하세요.</p>'
            + '<h2>강동구 자주 묻는 질문</h2>' + api["faq_html"](group_faq)
            + '<p><a class="btn btn--primary" href="../../contact/">강동구 학년·과목별 상담 신청</a></p>')
