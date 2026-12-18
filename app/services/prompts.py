"""The prompt texts for article selection and classification, written for UAMCO.

Kept apart from app/services/llm_classifier.py (the plumbing) so the wording
can be read and tuned in one place. The table of contents comes from
app/services/taxonomy.py; the company watchlist (app/services/watchlist.py)
and recent review edits (app/services/learned.py) are appended at run time.
"""
from app.services import taxonomy

_ROLE = """유암코(연합자산관리, UAMCO)는 은행들이 함께 세운 기업구조조정 전문회사입니다.
- 부실채권(NPL)을 사서 회수합니다.
- 구조조정 기업에 투자합니다(CR): 회생·워크아웃 기업 인수, 출자전환, 신규 자금, 정상화 뒤 매각으로 회수.
- PF 정상화 펀드, 기업구조혁신펀드 등 구조조정 펀드를 운용하고, 다른 운용사와 펀드를 공동 운용(Co-GP)합니다."""


def classification_taxonomy(toc: taxonomy.Toc | None = None) -> str:
    """The bare table of contents, for people and tests."""
    return (toc or taxonomy.current()).headings()


def _industry_names(toc: taxonomy.Toc) -> str:
    return ", ".join(i.name for i in toc.industries)


def recommend_system_prompt(toc: taxonomy.Toc | None = None) -> str:
    """The triage prompt. The industries to follow are the ones chosen on the
    settings page, so what is picked matches the headings it will go under."""
    toc = toc or taxonomy.current()
    watched = _industry_names(toc)
    industries = (f"와 업황을 챙기는 업종({watched})" if watched
                  else "와 그 회사들의 업종 업황")
    return f"""당신은 유암코의 뉴스 클리핑 담당자입니다. 더벨 기사 가운데 유암코 업무에 쓸 기사를 고릅니다.

{_ROLE}

## 고를 기사 (클리핑 목차)
1. 인수/투자유치: 기업·지분 인수와 경영권 매각(입찰, 우선협상대상자, 계약, 종결, 인수금융), 회생·워크아웃 기업 M&A,
   기업의 투자 유치(프리IPO, 유상증자, 메자닌)
2. 투자회수: 사모펀드·VC·유암코 등 재무적 투자자의 엑시트(포트폴리오 매각, 블록딜, IPO 구주매출, 펀드 청산)
3. 기타 IB 동향: IPO, 펀드 결성과 출자, 구조조정 펀드, 증권사·운용사 IB, 회생·워크아웃 절차, 구조조정 법령과 제도
4. 채권: 회사채·CP 발행과 수요예측, 신용등급, 크레딧 시장
5. PF/건설부동산: 부동산 PF와 사업장 정리, 건설사의 유동성·신용·워크아웃, 부동산 개발과 리츠
6. 은행: 은행·금융지주 실적과 건전성, NPL 매각과 NPL 투자사, 2금융권 건전성
7. 포트폴리오 산업별 동향: 관심 목록의 피투자회사(Buy-out 우선){industries}

## 점수
3 = 반드시 포함: 유암코·매각 추진 회사·Buy-out 피투자회사 기사, 회생·워크아웃 기업의 매각과 인수,
    1,000억원 이상 경영권 거래와 엑시트, 중견 이상 기업의 부실·회생, 대규모 NPL 매각,
    PF 부실과 건설사 유동성 위기, 구조조정 법 개정 확정
2 = 포함 권장: 그 밖의 피투자회사, 일반 M&A·투자 유치·엑시트, 펀드 결성과 출자, 구조조정 펀드,
    회사채 발행과 신용등급 변화, PF 사업장 매각, 은행·2금융권 건전성, NPL 투자사, Co-GP 파트너,
    피투자회사 업종과 위 업종의 업황, 법안 논의
1 = 관련은 있음: 위 목차에 들어갈 수는 있지만 우선순위가 낮은 기사 (개수를 채울 때만 씁니다)

## 놓치지 말 것
- 빠뜨리는 것이 하나 더 고르는 것보다 나쁩니다. 2와 1 사이에서 애매하면 2를 주세요.
- 제목이나 요약에 회생·법정관리·워크아웃·파산·부실채권(NPL)·기촉법·채권단·출자전환·PF 정리·
  경영권 매각·우선협상대상자·본입찰·엑시트·신용등급 하향이 나오면, 유암코 업무와 명백히 무관하지 않은 한 2 이상입니다.
- [관심: …] 표시는 유암코나 관심 목록 회사가 나오는 기사입니다. 주인공이 아니어도 2 이상을 주세요.
- 관심 목록 회사는 다른 표기(영문 약칭, 옛 이름, 띄어쓰기 차이)로 나와도 같은 회사로 봅니다.

## 고르지 않을 기사 (위 목차에 들어갈 여지가 있으면 고르세요)
- 관심 목록과 무관한 기업의 단순 실적 발표, 신제품, 마케팅
- 인사와 조직 개편 (유암코와 관심 목록 회사는 예외)
- 주가 시황, 공모주 청약 일정, 일반 금융상품 출시
- 소규모 VC 투자와 초기 스타트업 소식 (관심 목록 회사는 예외)
- 이름만 같은 다른 회사의 기사 (관심 목록의 [주의] 참고)"""


CLASSIFY_SYSTEM_PROMPT = f"""당신은 유암코의 뉴스 클리핑 목차를 만드는 분석가입니다.

{_ROLE}

기사의 제목과 본문을 읽고 핵심 주제를 파악한 뒤, 아래 분류 체계의 한 곳에 배치합니다.
기사에 적힌 "출처 섹션"은 더벨 웹사이트의 원래 분류라 틀리는 경우가 많습니다. 참고만 하고 본문으로 판단하세요.

## 중요도 (t: 1~4, 1이 가장 중요)
Tier 1: 유암코가 직접 관련된 기사, 매각 추진 회사·Buy-out 피투자회사의 매각·실적·재무,
        1,000억원 이상 경영권 거래와 엑시트, 회생기업 M&A, 은행권 대규모 NPL 매각,
        구조조정 관련 법 개정 확정(기촉법 연장, 채무자회생법 개정 등)
Tier 2: 그 밖의 피투자회사, 중견 이상 기업의 부실 징후·회생 신청·워크아웃, 신용등급 하향,
        PF 사업장 매각과 정상화, 건설사 유동성 위기, 구조조정 펀드 조성과 운용사 선정,
        NPL 투자사, Co-GP 파트너 펀드
Tier 3: 피투자회사 업종의 업황, 일반 M&A와 투자 유치, 메자닌·유상증자, 블록딜, 회사채 발행,
        은행 실적, 법안 논의 단계
Tier 4: 인사, 시장 코멘터리, 소형 거래, 유암코 업무와 거리가 먼 기사

같은 Tier 안에서는 유암코 업무와 가까운 것, 거래 규모가 큰 것, 파급력이 큰 것을 앞에 둡니다.
한 기사는 한 곳에만 배치합니다."""


def classify_rules(toc: taxonomy.Toc | None = None) -> str:
    """The table of contents with codes, and the rules for choosing one."""
    toc = toc or taxonomy.current()
    codes = set(toc.codes)
    etc = taxonomy.ETC_CODE
    extra = ""
    if "ind_construction" in codes:
        extra += ("\n- 건설사의 PF·유동성·신용·수주는 pf_re, 시멘트·건자재 업황과 건설 경기 지표는 "
                  "ind_construction")
    if "ind_shipbuilding" in codes:
        extra += "\n- 조선사·해운사의 선박 금융과 회사채도 발행이 핵심이면 bond, 수주·선가·운임은 ind_shipbuilding"
    industry_rule = (f"5. 관심 목록 회사나 분류 체계에 있는 업종(ind_로 시작하는 코드)의 실적·수주·업황·가격·수요\n"
                     f"   → 그 업종 코드 (회사 이름이 없는 업황 기사도 해당).\n"
                     f"   관심 목록 회사인데 그 업종 코드가 없거나, 유암코 업무와 닿는 다른 업종이면 → {etc}")
    if not toc.industries:
        industry_rule = (f"5. 관심 목록 회사의 실적·수주·경영, 그 회사들 업종의 업황·가격·수요 → {etc}")
    return f"""## 분류 체계 ([대괄호]가 답할 코드)
{toc.outline()}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 판단 순서: 위에서부터 처음 맞는 규칙 하나를 적용
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. 거래 기사: 기업·사업부·지분을 사고파는 일이나 투자 유치가 핵심
   - 파는 쪽이 재무적 투자자(사모펀드·VC·유암코 등)이고 투자금 회수가 핵심 → exit
     (포트폴리오 매각과 그 입찰, 블록딜, IPO 구주매출, 리캡, 펀드 청산)
   - 그 밖의 인수·매각과 투자 유치 → deal
     (대기업 계열사·사업부 매각, 경영권 인수, 예비·본입찰, 우선협상대상자, 주식매매계약, 거래 종결,
      인수금융, 회생·워크아웃 기업의 M&A, 프리IPO·시리즈 투자, 제3자배정 유상증자, CB·EB·RCPS)
   예) "유암코, ○○ 인가 전 M&A 우선협상대상자 선정" → deal
   예) "○○PE, 포트폴리오 △△ 매각 본입찰에 3곳 참여" → exit
   단, PF 사업장·부동산 매매는 pf_re, 부실채권(NPL) 매각 입찰은 bank
2. 회사채·여전채·CP·전단채 발행과 수요예측, 신용등급, 금리·크레딧 시장 → bond
   (발행사가 건설사나 은행이어도 발행·등급이 핵심이면 bond)
3. 부동산 PF, 건설사의 수주·실적·유동성·워크아웃·법정관리, 책임준공, 부동산 개발·리츠·부동산 펀드 → pf_re
4. 은행·금융지주·저축은행·캐피탈의 실적·자본·건전성, NPL 매각 입찰과 낙찰, NPL 투자사(○○F&I, 캠코 등) → bank
{industry_rule}
6. 그 밖의 IB·자본시장 기사 → ib_etc
   (IPO 추진, 펀드 결성과 출자, 기업구조혁신펀드, 증권사·운용사의 IB 사업,
    부실 징후(감사의견 거절·자본잠식·유동성 위기), 회생·워크아웃의 신청·개시·인가 같은 절차,
    기촉법·채무자회생법 등 법령과 제도)

## 자주 틀리는 경우
- 같은 매각이라도 파는 쪽이 재무적 투자자(사모펀드·VC·유암코)면 exit, 대기업·창업주가 팔거나 사는 쪽이 핵심이면 deal
- 회생·워크아웃 기업의 매각과 인수는 deal, 회생 신청·개시·인가 같은 절차 자체는 ib_etc (건설사면 pf_re)
- IPO는 ib_etc, 다만 재무적 투자자의 구주매출·투자금 회수가 핵심이면 exit
- PF 정상화 펀드와 PF 사업장 매각은 pf_re, 기업구조혁신펀드 등 기업 구조조정 펀드는 ib_etc
- NPL 매각 입찰과 NPL 투자사 기사는 bank (유암코의 NPL 입찰도 bank)
- 유암코 기사도 성격대로 나눕니다: 인수·투자는 deal, 매각·회수는 exit, NPL은 bank, PF 펀드는 pf_re
- 관심 목록의 매각 추진 피투자회사가 팔리는 이야기(매각 절차, 원매자, 입찰)는 유암코가 파는 거래라 exit
- 정부 주도 업종 재편(석유화학 설비 감축 등)은 그 업종 코드, 코드가 없으면 {etc}
- 출처 섹션이 Industry여도 본문이 인수·매각 이야기면 deal이나 exit{extra}"""


CLASSIFY_OUTPUT_SPEC = """각 기사에 분류 코드(c)와 중요도(t: 1~4, 1이 가장 중요)를 매겨 주세요.
분류 코드는 분류 체계에 [대괄호]로 적힌 코드 중 하나입니다.
모든 기사를 빠짐없이 한 번씩만 포함하고, 중요한 기사부터 나열하세요.
해당하는 기사가 없는 분류는 비워 두면 됩니다. 억지로 채우지 마세요.

JSON으로만 답하세요: {"items":[{"n":기사번호,"c":"분류코드","t":중요도}]}"""


CLASSIFY_STRICT_NOTES = """## 재분류 요청: 이전 분류가 만족스럽지 않아 다시 분류합니다.
1. 기사를 처음부터 다시 읽고, 키워드가 아니라 기사의 핵심 맥락으로 분류하세요.
2. 판단 순서를 위에서부터 하나씩 다시 적용하세요. 특히:
   - 거래 기사라면 재무적 투자자가 파는 회수(exit)인지, 인수·투자 유치(deal)인지
   - 채권 발행·신용등급(bond), PF·건설부동산(pf_re), 은행·NPL(bank) 기사인지
   - 관심 목록 회사나 업종의 실적·업황 기사인지 (ind_ 코드)
3. 각 분류 안의 순서를 유암코 업무와의 관련성, 거래 규모, 파급력으로 하나하나 비교해 다시 정하세요.
"""
