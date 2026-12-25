"""/cost/ 수업료 페이지 보강(2026-12). V10 cost.html 본문에 산식 기반 월 비용 표·비교 기준·FAQ를 덧붙인다.
금액은 전부 data/tuition.json 시간당 단가에서 계산한다(임의 금액 금지). 계산은 두 가지 방식으로 검산한다."""
import re, html
from fractions import Fraction

BASIS = '2026년 12월 기준'
TITLE = '과외비·수업료 안내 2026 | 학년별 시간당·월 비용'
DESC = ('2026년 12월 기준 과외나루 학년별 시간당 수업료와 월 4주 과외비 표입니다. 초등·중등·고등 방문·화상·프리미엄 화상 단가로 '
        '주 1~3회, 60·90분 월 비용을 산식과 함께 정리하고 비교할 때 확인할 점을 안내합니다.')
# (주당 횟수, 회당 분)
PLANS = [(1, 60), (2, 60), (2, 90), (3, 90)]
RELATED = [
    ('2026-10-24-elementary-math-tutoring-cost', '초등 수학 과외 비용, 저학년과 고학년이 달라지는 이유'),
    ('2026-10-23-middle-math-tutoring-cost', '중학생 수학 과외 비용, 무엇으로 정해지나'),
    ('2026-10-24-high-math-tutoring-cost', '고등 수학 과외 비용, 고1·2와 고3은 왜 다른가'),
    ('2026-10-27-tutoring-fee-rules', '과외비 선불·후불·환불, 시작 전에 정해야 할 것'),
]
e = html.escape


def won(n):
    return f'{int(n):,}원'


def monthly(rate, freq, minutes, weeks):
    """월액 = 시간당 단가 × 주당 횟수 × 회당 시간 × 주 수. 정수 분 계산과 분수 계산을 서로 검산한다."""
    total_min = rate * freq * minutes * weeks
    assert total_min % 60 == 0, ('원 단위로 나누어 떨어지지 않음', rate, freq, minutes)
    a = total_min // 60
    b = Fraction(rate) * freq * Fraction(minutes, 60) * weeks
    assert b.denominator == 1 and int(b) == a, ('검산 불일치', rate, freq, minutes)
    return a


def plan_label(freq, minutes):
    return f'주 {freq}회 {minutes}분'


def build(cfg):
    weeks = cfg['weeks']
    grades, modes = cfg['grades'], cfg['modes']
    assert weeks == 4 and len(modes) == 3
    # 기존 가격표(주 2회·90분)와 같은 값인지 확인
    for g in grades:
        for r in g['rates']:
            assert monthly(r, 2, 90, weeks) == r * 12
    rate = lambda gi, mi: grades[gi]['rates'][mi]
    m = lambda gi, mi, f, mn: monthly(rate(gi, mi), f, mn, weeks)

    # 1. 학년별 상세 월 비용 표
    head = ''.join(f'<th scope="col">{e(plan_label(f, mn))}<br><small>월 {f * weeks}회 · {f * mn * weeks / 60:g}시간</small></th>' for f, mn in PLANS)
    rows = ''
    for gi, g in enumerate(grades):
        for mi, md in enumerate(modes):
            cells = ''.join(f'<td>{won(m(gi, mi, f, mn))}</td>' for f, mn in PLANS)
            rows += f'<tr><th scope="row">{e(g["label"])} · {e(md)}</th><td>{won(rate(gi, mi))}</td>{cells}</tr>'
    ex1 = f'{e(grades[1]["label"])} {e(modes[1])} 주 2회 90분: {won(rate(1, 1))} × 2회 × 1.5시간 × 4주 = {won(m(1, 1, 2, 90))}'
    ex2 = f'{e(grades[0]["label"])} {e(modes[0])} 주 1회 60분: {won(rate(0, 0))} × 1회 × 1시간 × 4주 = {won(m(0, 0, 1, 60))}'
    ex3 = f'{e(grades[3]["label"])} {e(modes[2])} 주 3회 90분: {won(rate(3, 2))} × 3회 × 1.5시간 × 4주 = {won(m(3, 2, 3, 90))}'
    table = (
        '<section class="r-section" id="monthly-table"><div class="r-wrap">'
        '<h2>학년별 월 과외비 표 (4주 기준)</h2>'
        f'<p class="r-lead">{BASIS} 과외나루 시간당 단가로 계산한 월 수업료입니다. 모든 칸은 같은 산식 '
        '<strong>시간당 단가 × 주당 수업 횟수 × 회당 수업 시간 × 4주</strong>로 계산했고, 교재비는 넣지 않았습니다. '
        '위 계산기에서 같은 조건을 고르면 같은 금액이 나옵니다.</p>'
        '<div class="r-table"><table><thead><tr><th scope="col">학년 · 수업 방식</th><th scope="col">시간당 단가</th>'
        f'{head}</tr></thead><tbody>{rows}</tbody></table></div>'
        '<div class="r-prose"><h3>계산 예시</h3><ul>'
        f'<li>{ex1}</li><li>{ex2}</li><li>{ex3}</li></ul>'
        '<p>표의 월 금액은 4주를 한 달로 본 값입니다. 달력상 5주가 되는 달이나 공휴일·시험 기간으로 수업 일정이 바뀌는 달의 계산 방식, '
        '실제 수업 가능 요일과 시간은 상담에서 확인합니다. 표에 없는 조합(주 4~5회, 회당 2~3시간)은 위 계산기에서 확인할 수 있습니다.</p>'
        '</div></div></section>'
    )

    # 2. 비교할 때 맞춰 볼 3가지
    c60, c90 = m(1, 1, 2, 60), m(1, 1, 2, 90)
    hours_example = 2 * 1.5 * weeks
    compare = (
        '<section class="r-section alt" id="compare"><div class="r-wrap">'
        '<h2>월 금액을 비교할 때 맞춰 볼 3가지</h2>'
        '<p class="r-lead">"월 ○○만 원"이라는 숫자만으로는 수업료를 비교하기 어렵습니다. 아래 세 가지 조건이 같아야 같은 기준의 금액입니다.</p>'
        '<div class="r-grid">'
        '<article class="r-card"><h3>1. 회당 수업 시간</h3>'
        f'<p>같은 "주 2회"라도 60분과 90분은 월 금액이 1.5배 차이 납니다. 예를 들어 {e(grades[1]["label"])} {e(modes[1])} 주 2회는 '
        f'60분이면 {won(c60)}, 90분이면 {won(c90)}입니다. 회당 시간이 적혀 있지 않거나 "1~2시간"처럼 범위로만 적혀 있다면 먼저 시간을 확인하세요.</p></article>'
        '<article class="r-card"><h3>2. 주당 횟수와 월 총 수업 시간</h3>'
        f'<p>주당 횟수와 회당 시간을 곱하면 월 총 수업 시간이 나옵니다. 주 2회 90분이면 4주에 8회, {hours_example:g}시간입니다. '
        '월 금액을 월 총 수업 시간으로 나누면 시간당 단가가 되므로, 조건이 다른 두 금액도 시간당으로 바꿔 비교할 수 있습니다.</p></article>'
        '<article class="r-card"><h3>3. 기간이 4주 기준인지</h3>'
        '<p>과외나루의 표와 계산기는 4주를 한 달로 계산합니다. 달력상 한 달 단위나 회차(예: 8회) 단위로 받는 곳도 있어서 같은 "월 금액"이라도 '
        '실제 수업 횟수가 다를 수 있습니다. 몇 주, 몇 회 기준인지 함께 확인하세요.</p></article>'
        '</div>'
        '<div class="r-prose"><p><strong>함께 확인할 것:</strong> 이 페이지의 금액은 수업료만 계산한 것입니다. 교재비가 포함되는지, '
        '결석했을 때 보강을 어떻게 하는지, 중간에 그만둘 때 환불을 어떻게 계산하는지는 상담에서 확인합니다. '
        '시작 전에 결제 시기와 결석·보강 규칙을 정해 두면 나중에 생길 수 있는 오해를 줄일 수 있습니다.</p>'
        '<p>시간당 단가로 바꾸는 식: <strong>월 금액 ÷ (주당 횟수 × 회당 시간 × 4주)</strong></p></div>'
        '</div></section>'
    )

    # 3. 비용이 달라지는 요소
    lo, hi = grades[0], grades[-1]
    diffs = [g['rates'][0] - g['rates'][1] for g in grades]
    assert all(x > 0 for x in diffs)
    prem = [g['rates'][2] - g['rates'][1] for g in grades]
    ratio = Fraction(3 * 90, 1 * 60)
    factors = (
        '<section class="r-section" id="factors"><div class="r-wrap">'
        '<h2>과외비가 달라지는 요소</h2>'
        '<p class="r-lead">과외나루 수업료는 아래 네 가지 조건을 조합해 정해집니다. 같은 학년이라도 방식과 시간에 따라 월 금액이 크게 달라질 수 있습니다.</p>'
        '<div class="r-grid">'
        '<article class="r-card"><h3>학년</h3>'
        f'<p>단가는 {", ".join(e(g["label"]) for g in grades)} 네 구간으로 나뉩니다. 학년이 올라갈수록 시간당 단가가 높아지며, '
        f'방문과외 기준 {e(lo["label"])} {won(lo["rates"][0])}에서 {e(hi["label"])} {won(hi["rates"][0])}까지입니다.</p></article>'
        '<article class="r-card"><h3>수업 방식</h3>'
        f'<p>방문과외와 화상과외는 단가를 따로 정해 두었습니다. 같은 학년에서 화상과외가 방문과외보다 시간당 {won(min(diffs))}~{won(max(diffs))} 낮습니다. '
        f'프리미엄 화상은 화상으로만 진행하는 별도 단가로, 일반 화상보다 시간당 {won(min(prem))}~{won(max(prem))} 높습니다.</p></article>'
        '<article class="r-card"><h3>주당 횟수와 회당 시간</h3>'
        f'<p>월 금액은 수업 시간에 비례합니다. 주 1회 60분(월 4시간)과 주 3회 90분(월 18시간)은 수업 시간이 {float(ratio):g}배이고, 월 금액도 {float(ratio):g}배입니다. '
        '횟수는 진도와 숙제 점검 간격을, 회당 시간은 아이의 집중 시간을 함께 고려해 정하는 것이 좋습니다.</p></article>'
        '<article class="r-card"><h3>과목 수</h3>'
        '<p>과목을 늘리면 보통 주당 수업 시간이 늘어나므로 같은 산식에 따라 월 금액도 커집니다. 두 과목을 한 수업 시간 안에서 나눌지, '
        '과목별로 시간을 따로 잡을지는 학습 목표와 일정을 보고 상담에서 정합니다.</p></article>'
        '</div></div></section>'
    )

    # 4. FAQ
    once, twice = m(1, 1, 1, 60), m(1, 1, 2, 60)
    faq = [
        ('주 1회와 주 2회는 비용이 얼마나 차이 나나요?',
         f'회당 시간이 같으면 월 금액은 정확히 두 배입니다. 예를 들어 {grades[1]["label"]} {modes[1]} 60분 수업은 주 1회 {won(once)}, 주 2회 {won(twice)}입니다(4주 기준). '
         '주 1회는 비용 부담이 적지만 수업 사이 간격이 길어 숙제 점검과 복습 관리가 중요합니다.'),
        ('화상과외가 방문과외보다 저렴한가요?',
         f'과외나루 단가표에서는 같은 학년이라면 화상과외가 방문과외보다 시간당 {won(min(diffs))}~{won(max(diffs))} 낮습니다. '
         '방문 가능 여부는 지역과 시간대에 따라 달라서, 방문 배정이 어려우면 화상 수업도 함께 비교해 볼 수 있습니다.'),
        ('프리미엄 화상은 무엇인가요?',
         '화상으로만 진행하는 별도 단가 구분입니다. 해당 선생님의 지도 범위와 배정 조건은 상담에서 따로 안내하며, 계산기에서 고를 수 있다고 해서 바로 배정된다는 뜻은 아닙니다.'),
        ('교재비는 수업료에 포함되나요?',
         '이 페이지의 표와 계산기는 수업료만 계산한 금액이고 교재비는 넣지 않았습니다. 어떤 교재를 쓰는지, 교재비가 따로 드는지는 상담에서 확인합니다.'),
        ('첫 달 결제 전에 체험 수업을 받아 볼 수 있나요?',
         '상담과 무료 체험 수업에는 비용이 없습니다. 학년, 과목, 현재 고민과 희망 시간을 알려 주시면 체험 가능한 조건을 안내해 드립니다.'),
        ('결석했을 때 보강이나 중도 환불은 어떻게 되나요?',
         '보강 방법과 환불 계산 방식은 상담에서 확인합니다. 수업을 시작하기 전에 결제 시기, 결석·당일 취소, 보강, 중도 중단 규칙을 미리 정해 두시길 권합니다.'),
        ('예상 수업료와 실제 비용은 같은가요?',
         '계산기와 표는 4주 기준 예상 금액입니다. 적용 상품, 수업 일정, 교재비 및 결제·보강 조건은 상담에서 확인합니다.'),
        ('방문과외가 바로 가능한가요?',
         '거주지, 과목, 희망 시간과 선생님 이동 가능 여부를 확인한 뒤 안내합니다. 방문 배정이 어렵다면 화상 수업도 비교할 수 있습니다.'),
    ]
    faq_html = ('<section class="r-section alt" id="faq"><div class="r-wrap"><h2>과외비·수업료 자주 묻는 질문</h2><div class="r-faq">'
                + ''.join(f'<details><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faq)
                + '</div></div></section>')

    # 6. 관련 글 + 기준일
    rel = ''.join(f'<article class="r-card"><h3>{e(t)}</h3><a href="/blog/{s}/">글 읽기 →</a></article>' for s, t in RELATED)
    related = ('<section class="r-section" id="related"><div class="r-wrap"><h2>과외비 관련 글</h2>'
               f'<div class="r-grid">{rel}</div>'
               f'<div class="r-prose"><p>이 페이지의 단가와 월 금액은 {BASIS}입니다. 단가가 바뀌면 이 페이지와 계산기를 함께 고칩니다. '
               '실제 수업 조건은 <a href="/contact/">상담 신청</a>에서 확인하실 수 있습니다.</p></div></div></section>')
    return table + compare + factors + faq_html + related, faq


def patch(d, cfg):
    """cost.html.json 데이터(d)에 보강 섹션을 넣고 title·description·FAQ를 바꾼다."""
    body = d['body']
    extra, faq = build(cfg)
    old_faq = re.search(r'<section class="r-section"><div class="r-wrap"><h2>수업료 FAQ</h2>.*?</section>', body, re.S)
    assert old_faq, 'cost: 기존 FAQ 섹션을 찾지 못함'
    body = body[:old_faq.start()] + extra + body[old_faq.end():]
    assert body.count('<h1>수업료 안내</h1>') == 1
    body = body.replace('<h1>수업료 안내</h1>', '<h1>과외비·수업료 안내 2026</h1>', 1)
    old_p = '<p>학년과 수업 방식별 시간당 단가 및 월 예상 수업료를 한눈에 확인하세요.</p>'
    assert body.count(old_p) == 1
    body = body.replace(old_p, f'<p>학년과 수업 방식별 시간당 단가와 월 4주 기준 예상 수업료를 산식과 함께 정리했습니다. {BASIS} 과외나루 단가입니다.</p>', 1)
    out = dict(d, title=TITLE, description=DESC, body=body, faq=[list(x) for x in faq])
    assert len(TITLE + ' | 과외나루') <= 70 and len(DESC) <= 160
    return out
