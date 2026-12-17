# `callable | None` in the signatures below is only legal at runtime under
# Python 3.14's lazy annotations; the other service modules already opt in
# to postponed evaluation, and this one has to as well.
from __future__ import annotations

import asyncio
import json
import time
import anthropic

from app.config import settings
from app.models.schemas import (
    ArticleInfo, ArticleRecommendation, ArticleWithContent,
    ClassifiedOutput, ClassificationCategory, ClassificationSubcategory,
    ClassificationSubItem,
)
from app.services.llm_usage import TokenBudgetExceeded, tracker
from app.utils.logging import get_logger

logger = get_logger(__name__)

CLASSIFICATION_TAXONOMY = """[더벨]
1. Deal
   A. 경영권 인수 및 매각, 투자 유치
   B. 투자회수
   C. 기타
2. Industry
   A. E&F 포트폴리오 관련 산업 업계 동향
      - 환경/폐기물
      - 건설/부동산
      - 바이오/헬스케어
   B. 기타 주요 산업 관련 업계 동향
3. Fundraising, LP 이슈 및 GP 선정"""

RECOMMEND_SYSTEM_PROMPT = """당신은 한국 금융/투자 업계의 뉴스 분석 전문가입니다.
사모펀드(PE) 투자 전문가의 시각에서 기사의 유의미성을 판단합니다.

다음 기준으로 기사를 추천해주세요:
- Deal 관련: M&A, 투자 유치, 투자회수, IPO, 구조조정 등 거래 관련
- Industry: PE 포트폴리오와 관련된 산업 동향 (환경/폐기물, 건설/부동산, 바이오/헬스케어)
- Fundraising: 펀드레이징, LP 이슈, GP 선정 관련
  (블라인드/프로젝트 펀드 결성·클로징, 위탁운용사 선정·숏리스트·출자사업,
   국민연금·우본·공제회·모태펀드·성장금융 등 LP 동향, 운용사 인가/설립, AUM·드라이파우더 집계)
- 일반적인 시장 동향이나 개별 기업 실적 기사는 제외

JSON 형식으로 응답해주세요."""

CLASSIFY_SYSTEM_PROMPT = f"""당신은 E&F 프라이빗에쿼티(PE)의 시각에서 한국 금융/투자 뉴스를 분류하는 전문가입니다.
기사의 **제목과 본문 내용**을 꼼꼼히 읽고, 기사의 핵심 주제가 무엇인지 정확히 파악한 뒤 분류하세요.

⚠️ 중요: 기사에 표시된 "출처 섹션"은 더벨 웹사이트의 원래 분류이며, 이것이 틀린 경우가 많습니다.
출처 섹션을 참고만 하되, 반드시 기사 본문 내용을 직접 읽고 판단하세요.

다음 분류 체계에 따라 기사들을 분류하고 배치해주세요:

{CLASSIFICATION_TAXONOMY}

## 분류 규칙 (반드시 준수)

1. **IB하우스/증권사 관련 기사** → Deal > 기타
   - 주관 실적, 리그테이블, IB하우스 순위, 증권사 경쟁 등
   - 예: "삼성증권 IB 실적 1위", "IPO 주관 경쟁 심화"

2. **IPO/상장 관련 기사** → Deal > 투자회수
   - IPO, 상장 추진, 상장 예비심사, 공모, 스팩(SPAC) 합병 등은 PE의 관점에서 투자회수(Exit) 수단
   - "상장"이라는 단어가 포함되면 대부분 투자회수에 해당
   - 예: "○○기업 IPO 추진", "코스닥 상장 준비", "상장 추진 본격화", "상장 예비심사 청구", "공모주 시장", "스팩 합병 상장"

3. **CB(전환사채), BW(신주인수권부사채), 채권 발행** → Deal > 경영권 인수 및 매각, 투자 유치
   - 자금 조달/투자 유치의 일환
   - 예: "300억 CB 조달", "메자닌 투자", "BW 발행"

4. **PF(프로젝트 파이낸싱)** → Industry > E&F 포트폴리오 관련 산업 업계 동향 > 건설/부동산
   - PF는 건설/부동산 관련
   - 예: "부동산 PF 리스크", "PF 구조조정"

5. 위 4가지 규칙에 해당하지 않는 기사는, 기사 내용을 꼼꼼히 읽고 가장 적합한 카테고리에 분류하세요.
   분류 판단 시 논거를 탄탄하게 세워야 합니다:
   - 기사의 핵심 주제가 무엇인지
   - E&F PE 관점에서 어떤 카테고리와 가장 관련이 깊은지
   - 경계선 상의 기사는 PE 투자/운용 관점에서 더 의미 있는 쪽으로 배치

## 정렬 규칙 (매우 중요 — 반드시 숙고하여 정렬)

**각 하위 카테고리 내에서, 그리고 전체 순서에서도, E&F PE의 시각에서 중요한 순으로 내림차순 배열하세요.**

### 중요도 판단 기준 (우선순위 순서):

**Tier 1 — 최우선 (맨 앞에 배치):**
- E&F PE가 직접 관여하거나 포트폴리오 기업과 직접 관련된 기사
- 1000억원 이상 대형 M&A, 바이아웃, 경영권 인수/매각
- PE 업계 전체에 파급력 있는 규제/정책 변화 (자본시장법, 사모펀드 규제 등)
- 대형 IPO (시가총액 5000억+ 또는 시장 주목도 높은 건)

**Tier 2 — 높은 중요도:**
- 중형 M&A (수백억원대), 주요 투자 유치/회수
- 주요 LP(국민연금, 공제회 등)의 출자/배분 관련
- GP 선정, 대형 블라인드펀드 결성
- E&F 포트폴리오 관련 산업(환경/폐기물, 건설/부동산, 바이오/헬스케어)의 핵심 트렌드

**Tier 3 — 보통 중요도:**
- 소형 딜 (수십억원대), 일반적 투자 유치
- 업종별 일반 동향 기사
- 증권사/IB 실적, 리그테이블
- CB/BW/메자닌 일반 발행

**Tier 4 — 낮은 중요도 (뒤쪽에 배치):**
- 개별 기업 실적 발표 (PE 관련성 낮은 경우)
- 인사이동, 조직개편
- 일반적 시장 코멘터리

### 같은 Tier 내 정렬:
- 거래 규모가 큰 것이 우선
- 시장 파급력이 큰 것이 우선
- PE/투자 관련성이 높은 것이 우선

한 기사는 하나의 카테고리에만 배치됩니다.

각 기사의 중요도 등급(Tier 1~4)을 반드시 매겨 주세요."""


CLASSIFY_RULES = f"""다음 기사들을 아래 분류 체계에 따라 분류해주세요.

{CLASSIFICATION_TAXONOMY}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 분류 규칙 (우선순위 순서대로 적용)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

> ⚠️ 규칙 1을 적용하기 전에 규칙 8을 먼저 확인하세요.
> 운용사가 **펀드를 결성하거나 출자자에게 선정되는** 기사는 기업명과 "투자"가 등장해도
> 규칙 1이 아니라 규칙 8(fundraising)입니다. 가장 흔한 오분류입니다.

### 규칙 1: M&A, 인수, 매각, 투자 유치 → Deal > 경영권 인수 및 매각, 투자 유치 (acquisition_investment)
대상: 경영권 인수/매각, 지분 인수/매각, 투자 유치, SI(전략적 투자), FI(재무적 투자),
     CB(전환사채) 발행, BW(신주인수권부사채), 메자닌 투자, 유상증자, 자금조달,
     구조조정/워크아웃 중 매각/투자 관련, 인수전, 매물로 나온 기업, 실사(DD) 진행,
     SPA 체결, 우선협상대상자 선정, LOI 제출, 빅딜, 블록딜(지분 매각)
예시:
  ✅ "○○기업 인수전 3파전" → acquisition_investment
  ✅ "PE, ○○지분 매각 추진" → acquisition_investment
  ✅ "300억 CB 조달" → acquisition_investment (자금조달/투자유치)
  ✅ "○○, 시리즈B 500억 투자유치" → acquisition_investment
  ✅ "○○ 매각 본입찰 실시" → acquisition_investment
  ✅ "블록딜로 지분 정리" → acquisition_investment (지분 매각)

### 규칙 2: IPO, 상장, 투자회수(Exit) → Deal > 투자회수 (exit)
대상: IPO 추진/준비, 상장 예비심사, 코스닥/코스피 상장, 공모, 스팩(SPAC) 합병,
     PE의 투자금 회수, 세컨더리 매각(투자자 간 지분 거래로 Exit하는 경우),
     구주매출, 오버행(상장 후 지분 매각 이슈), 보호예수 해제
예시:
  ✅ "○○기업 IPO 추진" → exit
  ✅ "코스닥 상장 예비심사 청구" → exit
  ✅ "PE, 상장으로 투자금 회수" → exit
  ✅ "스팩 합병 상장 추진" → exit
  ✅ "보호예수 해제 물량 출회" → exit

### 규칙 3: IB/증권사 실적, 리그테이블, 주관 경쟁 → Deal > 기타 (etc)
대상: IB하우스 순위, 주관 실적, 리그테이블, 증권사 IB 부문 실적/경쟁,
     ECM/DCM 시장 동향(특정 딜이 아닌 시장 전체 흐름), 자문사 선임(특정 딜보다 IB 업계 관점이 중심인 경우)
예시:
  ✅ "삼성증권 IB 실적 1위" → etc (Deal > 기타)
  ✅ "올해 ECM 주관 경쟁 심화" → etc (Deal > 기타)
  ✅ "IPO 주관사 순위 변동" → etc (Deal > 기타)
  ⚠️ 단, 특정 기업의 IPO 자체 기사("○○기업 IPO 추진")는 exit로 분류

### 규칙 4: 환경/폐기물 산업 → Industry > E&F 포트폴리오 > 환경/폐기물 (environment_waste)
대상: 폐기물 처리, 환경 규제, 탄소배출권, ESG(환경 관련), 재활용, 소각장,
     환경오염, 매립지, 폐기물 업체 동향
예시:
  ✅ "폐기물 처리업체 인허가 강화" → environment_waste
  ✅ "탄소배출권 거래 시장 동향" → environment_waste

### 규칙 5: 건설/부동산/PF → Industry > E&F 포트폴리오 > 건설/부동산 (construction_realestate)
대상: 건설사 동향, 부동산 시장, PF(프로젝트 파이낸싱), 분양, 재건축/재개발,
     SOC(사회간접자본), 인프라 투자, 건설 수주, 부동산 개발
예시:
  ✅ "부동산 PF 리스크 확대" → construction_realestate
  ✅ "○○건설 수주 실적" → construction_realestate
  ✅ "재건축 규제 완화" → construction_realestate

### 규칙 6: 바이오/헬스케어/제약 → Industry > E&F 포트폴리오 > 바이오/헬스케어 (bio_healthcare)
대상: 제약사, 바이오텍, 헬스케어, 의료기기, 신약 개발, 기술이전(L/O),
     임상시험, FDA/식약처 승인, 병원/의료 서비스
예시:
  ✅ "○○바이오 신약 임상 3상 진입" → bio_healthcare
  ✅ "제약사 기술이전 계약" → bio_healthcare

### 규칙 7: 기타 산업 동향 → Industry > 기타 주요 산업 관련 업계 동향 (industry_etc)
대상: 위 3개 포트폴리오 산업(환경, 건설, 바이오)에 해당하지 않는 산업 동향
     (IT, 유통, 에너지, 식품, 자동차, 금융 등 기타 산업의 업계 동향)
예시:
  ✅ "반도체 업황 회복세" → industry_etc
  ✅ "유통업계 구조조정" → industry_etc

### 규칙 8: 펀드레이징/LP/GP → Fundraising, LP 이슈 및 GP 선정 (fundraising)

**판별 질문: 이 기사의 주인공이 "돈을 굴리는 쪽(운용사·LP)"인가, "사고팔리는 회사"인가?**
운용사가 돈을 모으거나 / 배정받거나 / 선정되는 이야기면 무조건 fundraising입니다.
기사에 특정 기업명과 "투자"라는 단어가 있다고 해서 규칙 1로 보내지 마세요.

대상 (아래 표현이 제목·본문의 핵심이면 fundraising):
- **GP 선정·출자사업**: 위탁운용사 선정/선발, GP 선정/탈락, 숏리스트, 1차·2차 관문,
  출자사업, 정시 출자, 수시 출자, 위탁운용사 공고, 제안서 접수, 운용사 모집
- **출자자(LP)**: 국민연금, 우정사업본부(우본), 공무원연금, 사학연금, 교직원공제회,
  군인공제회, 과학기술인공제회, 노란우산, 산업은행, 모태펀드(한국벤처투자),
  한국성장금융, 농금원, 신보/기보, 지자체 펀드 — 이들의 출자·배분·심사·정책
- **펀드 결성**: 블라인드펀드, 프로젝트펀드, 병행펀드, 재간접펀드, 코인베스트먼트 펀드,
  결성총회, 1차 클로징, 최종 클로징, 앵커 LP 확보, GP 커밋, 펀드 규모 증액
- **운용사 라이선스·조직**: 신기술사업금융업 등록, 전문사모 운용사 인가, 운용사 설립,
  하우스 출범, 대표·심사역 영입(운용사 자체 이야기일 때)
- **업계 집계**: AUM 순위, 드라이파우더, 펀드 소진율, 결성액/회수액 집계, 리그테이블
  (단, 개별 딜 회수 성과가 핵심이면 규칙 2의 exit)

예시:
  ✅ "○○PE 1조원 블라인드펀드 결성" → fundraising
  ✅ "국민연금 PE 출자 확대" → fundraising
  ✅ "신규 GP 운용사 설립 러시" → fundraising
  ✅ "우본, 사상 첫 대형주 운용사 선발…숏리스트 면면은" → fundraising (위탁운용사 선정)
  ✅ "이앤인베, 방산·농모태 GP…밸류업 전략 통했다" → fundraising (GP 선정)
  ✅ "크레센도, 해외 병행펀드 클로징 임박…테마섹·GIC 확보" → fundraising (펀드 결성)
  ✅ "1600억 3호 펀드 결성…AI·로봇·방산 중심 투자" → fundraising
     (투자 대상 산업이 제목에 있어도 핵심은 '펀드 결성')
  ✅ "VC의 PEF AUM 17조대…아주IB투자, 1조 클럽 합류" → fundraising (업계 집계)
  ✅ "모험자본 곳간 반년 만에 1조 감소" → fundraising (LP/드라이파우더 동향)

  ❌ "○○PE, △△기업 경영권 인수" → acquisition_investment (사고파는 이야기)
  ❌ "○○PE, △△기업 지분 매각해 3배 회수" → exit (개별 딜 회수)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 주의사항 (자주 틀리는 케이스)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. **"출처 섹션"을 맹신하지 마세요.** 출처가 "Deals - ECM"이어도 본문이 바이오 산업 동향이면 bio_healthcare입니다.
2. **"Investors - PEF/VC" 섹션 기사**를 무조건 한 곳에 넣지 마세요:
   - PE가 특정 기업을 인수/매각하는 내용 → acquisition_investment
   - PE의 투자 회수/Exit 내용 → exit
   - PE 펀드 결성/LP 출자 내용 → fundraising
   - PE 업계 전반 동향 → Deal > 기타
3. **GP/위탁운용사 선정 기사를 Deal로 보내지 마세요.** "○○운용사가 △△ 출자사업
   위탁운용사로 선정" 같은 기사는 운용사가 자금을 배정받는 이야기이므로 fundraising입니다.
   "선정", "선발", "숏리스트", "출자사업", "위탁운용사"가 제목에 있으면 fundraising을 먼저 검토하세요.
4. **"Investors - IB" 섹션 기사**도 마찬가지:
   - IB 업계 전체 동향/순위 → Deal > 기타
   - 특정 딜의 자문/주관 내용이 핵심이면 → 해당 딜의 성격에 따라 분류
4. **제목에 "인수"가 있어도** 본문을 읽어보면 산업 동향 기사일 수 있습니다. 본문 확인 필수.
5. **"Deals - PF" 섹션** → 대부분 construction_realestate가 맞지만, PF 관련 금융상품/구조화 기사는 Deal > 기타일 수 있습니다.
6. **블록딜**: 투자자가 보유 지분을 장내에서 대량 매각하는 것.
   - PE/VC가 Exit 목적이면 → exit
   - 대주주의 지분 정리/경영권 변동이면 → acquisition_investment

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
## 정렬 규칙
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

각 카테고리 안과 전체 순서에서, E&F PE 중요도 내림차순.
- E&F 포트폴리오 직접 관련 > 대형 딜 > 소형 딜 > 일반 동향
- 한 기사는 하나의 카테고리에만 배치"""


def _get_async_client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


# How many triage batches may be in flight at once.
RECOMMEND_CONCURRENCY = 6
# Small batches on purpose: they run in parallel, and a failed one costs less.
RECOMMEND_BATCH_SIZE = 20
RECOMMEND_RETRY_WAIT = 2.0     # seconds before failed batches get their second try

# Optional request features a model or SDK may not take (effort, structured
# output). Learned per model at the first rejection, so one refusal doesn't
# cost every later call a failed round trip.
_UNSUPPORTED: dict[str, set[str]] = {}


def _learned(kind: str) -> str:
    """Recent human corrections as prompt examples ("" when there are none)."""
    try:
        from app.services import learned
        return (learned.recommend_examples_block() if kind == "recommend"
                else learned.classify_examples_block())
    except Exception as e:
        logger.debug(f"수정 사례 불러오기 실패: {e}")
        return ""


def _text_of(response) -> str:
    return next((b.text for b in getattr(response, "content", [])
                 if getattr(b, "type", None) == "text"), "")


def _request_kwargs(model: str, base: dict, effort: str | None, schema: dict | None) -> dict:
    kwargs = dict(base)
    skip = _UNSUPPORTED.get(model, set())
    oc: dict = {}
    if effort and "effort" not in skip:
        oc["effort"] = effort
    if schema and "format" not in skip:
        oc["format"] = {"type": "json_schema", "schema": schema}
    if oc:
        kwargs["output_config"] = oc
    return kwargs


async def _call_llm(client, stage: str, *, model: str, system, messages,
                    max_tokens: int, effort: str | None = None,
                    schema: dict | None = None):
    """One Messages call: budget check, graceful feature fallback, usage record."""
    usage = tracker()
    usage.check_budget()
    base = dict(model=model, max_tokens=max_tokens, system=system, messages=messages)
    while True:
        kwargs = _request_kwargs(model, base, effort, schema)
        try:
            response = await client.messages.create(**kwargs)
            break
        except (TypeError, anthropic.BadRequestError) as e:
            oc = kwargs.get("output_config")
            if not oc:
                raise
            msg = str(e).lower()
            drop = ("effort" if "effort" in oc and ("effort" in msg or "format" not in oc)
                    else "format")
            _UNSUPPORTED.setdefault(model, set()).add(drop)
            logger.warning(f"[{stage}] {model}: '{drop}' 미지원 — 빼고 재시도 | {str(e)[:120]}")
    usage.record(stage, model, getattr(response, "usage", None))
    return response


# --- Triage (title + summary) ------------------------------------------------
# The model returns only what it would keep, as {number, score, short reason}.
# It used to return an entry *and a reason* for every article, rejected ones
# included — output tokens cost five times input, and ~85% of that output
# described articles nobody would read about. Choosing the final N happens here
# in code, across all batches: per-batch quotas rounded small targets down to
# zero and capped a batch that happened to hold the day's best articles.
_RECOMMEND_SCHEMA = {
    "type": "object",
    "properties": {"picks": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "s": {"type": "integer"},
                       "r": {"type": "string"}},
        "required": ["n", "s", "r"], "additionalProperties": False}}},
    "required": ["picks"], "additionalProperties": False,
}
_FAILED_REASON = "자동 추천 실패 - 수동 선택 필요"


def _recommend_prompt(numbered: list[tuple[int, ArticleInfo]], total: int,
                      max_count: int | None) -> str:
    lines = "\n".join(
        f"[{n}] {a.title} | {a.subcategory} | {a.summary or '요약 없음'}" for n, a in numbered)
    target = ""
    if max_count:
        target = (f"\n참고: 전체 {total}건 중 약 {max_count}건이 최종 선정됩니다. "
                  "이 묶음에서 몇 건을 고를지는 정해져 있지 않습니다. 기준에 맞는 기사만 고르세요.")
    return f"""아래 기사 중 PE 투자 전문가에게 유의미한 기사만 골라 점수를 매겨 주세요.
3 = 반드시 포함, 2 = 포함 권장. 그보다 낮은 기사는 출력하지 마세요.{target}

기사 목록:
{lines}

JSON으로만 답하세요: {{"picks":[{{"n":기사번호,"s":점수,"r":"이유 20자 이내"}}]}}"""


def _parse_picks(text: str, numbered: list[tuple[int, ArticleInfo]]) -> dict[str, tuple[int, str]] | None:
    """{article_id: (score, reason)} or None if the reply can't be read."""
    raw = _extract_json(text)
    if not raw:
        return None
    try:
        picks = json.loads(raw).get("picks")
    except (json.JSONDecodeError, AttributeError):
        return None
    if not isinstance(picks, list):
        return None
    by_n = dict(numbered)
    out: dict[str, tuple[int, str]] = {}
    for p in picks:
        try:
            a = by_n.get(int(p["n"]))
            score = int(p.get("s", 2))
        except (KeyError, TypeError, ValueError):
            continue
        if a is not None and score >= 2:
            out[a.id] = (min(score, 3), str(p.get("r", ""))[:60])
    return out


async def _run_batch_api(client, model: str, requests: list[dict],
                         timeout: float = 2400, poll: float = 20) -> dict[str, object] | None:
    """Run requests through the Message Batches API (half price, not instant).

    Returns {custom_id: message}, or None if the batch could not be used —
    the caller then makes the calls directly, so cost is the only thing lost.
    """
    try:
        batch = await client.messages.batches.create(requests=requests)
        logger.info(f"[배치] 생성 | id={batch.id} | 요청 {len(requests)}건")
        waited = 0.0
        while batch.processing_status != "ended":
            if waited >= timeout:
                logger.warning(f"[배치] {timeout:.0f}초 안에 끝나지 않음 — 직접 호출로 전환")
                return None
            await asyncio.sleep(poll)
            waited += poll
            batch = await client.messages.batches.retrieve(batch.id)
        out: dict[str, object] = {}
        results = await client.messages.batches.results(batch.id)
        async for item in results:
            if getattr(item.result, "type", "") == "succeeded":
                out[item.custom_id] = item.result.message
        logger.info(f"[배치] 완료 | 성공 {len(out)}/{len(requests)} | 대기 {waited:.0f}초")
        return out
    except TokenBudgetExceeded:
        raise
    except Exception as e:
        logger.warning(f"[배치] 사용 불가 — 직접 호출로 전환 | {type(e).__name__}: {str(e)[:150]}")
        return None


async def recommend_articles(
    articles: list[ArticleInfo],
    max_count: int | None = None,
    on_step: callable | None = None,
    use_batch: bool = False,
) -> list[ArticleRecommendation]:
    """Pick the articles worth clipping.

    Args:
        articles: Articles to evaluate.
        max_count: If given, keep at most about this many (best scores first).
        on_step: Called as (done, total, message) as batches complete.
        use_batch: Send through the Batches API (unattended runs only).
    """
    if not articles:
        return []

    client = _get_async_client()
    model = settings.RECOMMEND_MODEL or settings.CLAUDE_MODEL
    numbered_all = list(enumerate(articles, start=1))
    size = RECOMMEND_BATCH_SIZE
    batches = [numbered_all[i:i + size] for i in range(0, len(numbered_all), size)]
    total_batches = len(batches)
    started = time.monotonic()
    system = RECOMMEND_SYSTEM_PROMPT + _learned("recommend")
    base = lambda nb: dict(   # noqa: E731
        model=model, max_tokens=2048, system=system,
        messages=[{"role": "user", "content": _recommend_prompt(nb, len(articles), max_count)}])

    scores: dict[str, tuple[int, str]] = {}
    failed_batches: list[tuple[int, list]] = []

    def absorb(batch_no: int, nb, text: str | None) -> None:
        picks = _parse_picks(text, nb) if text is not None else None
        if picks is None:
            logger.warning(f"Recommend batch {batch_no}/{total_batches}: 응답 해석 실패")
            failed_batches.append((batch_no, nb))
        else:
            scores.update(picks)

    if on_step:
        on_step(0, total_batches,
                f"{len(articles)}개 기사를 {total_batches}개 묶음으로 나눠 분석 중")

    pending = list(enumerate(batches, start=1))
    if use_batch and settings.LLM_USE_BATCH:
        tracker().check_budget()
        requests = [{"custom_id": f"b{no}",
                     "params": _request_kwargs(model, base(nb), "low", _RECOMMEND_SCHEMA)}
                    for no, nb in pending]
        done = await _run_batch_api(client, model, requests)
        if done is not None:
            still = []
            for no, nb in pending:
                msg = done.get(f"b{no}")
                if msg is None:
                    still.append((no, nb))      # failed inside the batch: call directly
                    continue
                tracker().record("recommend", model, getattr(msg, "usage", None), batch=True)
                absorb(no, nb, _text_of(msg))
            pending = still

    sem = asyncio.Semaphore(RECOMMEND_CONCURRENCY)
    done_count = total_batches - len(pending)

    async def run_live(batch_no: int, nb) -> None:
        nonlocal done_count
        async with sem:
            t0 = time.monotonic()
            try:
                response = await _call_llm(client, "recommend", effort="low",
                                           schema=_RECOMMEND_SCHEMA, **base(nb))
                absorb(batch_no, nb, _text_of(response))
                logger.info(f"Recommend batch {batch_no}/{total_batches} "
                            f"({time.monotonic() - t0:.1f}s)")
            except TokenBudgetExceeded:
                raise
            except Exception as e:
                logger.error(f"Recommend batch {batch_no}/{total_batches} failed: {e}", exc_info=True)
                failed_batches.append((batch_no, nb))
        done_count += 1
        if on_step:
            on_step(done_count, total_batches, f"{done_count}/{total_batches}번째 묶음 완료")

    await asyncio.gather(*(run_live(no, nb) for no, nb in pending))
    if failed_batches:
        # One more try for the batches that failed — a transient error should
        # not leave twenty articles for someone to sort by hand.
        retry, failed_batches[:] = list(failed_batches), []
        logger.info(f"Recommend: 실패한 묶음 {len(retry)}개 재시도")
        done_count -= len(retry)
        await asyncio.sleep(RECOMMEND_RETRY_WAIT)
        await asyncio.gather(*(run_live(no, nb) for no, nb in retry))
    failed_ids = {a.id for _, nb in failed_batches for _, a in nb}

    # Choose across the whole day's articles, best scores first.
    order = {a.id: i for i, a in numbered_all}
    chosen = sorted(scores, key=lambda aid: (-scores[aid][0], order[aid]))
    if max_count and len(chosen) > max_count:
        chosen = chosen[:max_count]
    chosen_set = set(chosen)

    recs = []
    for a in articles:
        if a.id in failed_ids:
            recs.append(ArticleRecommendation(article_id=a.id, recommended=True,
                                              reason=_FAILED_REASON, failed=True))
        else:
            recs.append(ArticleRecommendation(
                article_id=a.id, recommended=a.id in chosen_set,
                reason=scores[a.id][1] if a.id in chosen_set else ""))
    logger.info(
        f"Recommend done: {len(chosen_set)}/{len(articles)} picked, "
        f"{len(failed_ids)} failed, {total_batches} batches in {time.monotonic() - started:.1f}s"
    )
    _save_eval("recommend", {
        "model": model, "max_count": max_count,
        "articles": [{"id": a.id, "title": a.title, "section": a.subcategory,
                      "summary": a.summary} for a in articles],
        "picked": sorted(chosen_set), "scores": {k: v[0] for k, v in scores.items()},
        "failed": sorted(failed_ids),
    })
    return recs


def _save_eval(stage: str, payload: dict) -> None:
    try:
        from app.services import eval_store
        eval_store.save(stage, payload)
    except Exception as e:   # the record is a by-product; never fail a run for it
        logger.debug(f"eval 기록 실패: {e}")


# --- Classification -----------------------------------------------------------
# Request layout, stable part first so a retry reads it from the prompt cache
# at a tenth of the input price:
#   system  = role + rules            (identical every call)        [cached]
#   user[0] = the articles            (identical across retries)    [cached]
#   user[1] = mode notes + output spec (differs for a re-classification)
# The reply is one small object per article — number, category code, tier.
# It used to name every article four times over (category list, global order,
# tier map, and a sentence of reasoning that was only ever written to the log).
_CODES = ("acquisition_investment", "exit", "deal_etc", "environment_waste",
          "construction_realestate", "bio_healthcare", "industry_etc", "fundraising")
_CLASSIFY_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "c": {"type": "string", "enum": list(_CODES)},
                       "t": {"type": "integer"}},
        "required": ["n", "c", "t"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}
_OUTPUT_SPEC = """각 기사에 분류 코드(c)와 중요도(t: 1~4, 1이 가장 중요)를 매겨 주세요.
분류 코드: acquisition_investment | exit | deal_etc (규칙 3의 etc, Deal > 기타) |
environment_waste | construction_realestate | bio_healthcare |
industry_etc (규칙 7) | fundraising
모든 기사를 빠짐없이 한 번씩만 포함하고, 중요한 기사부터 나열하세요.
해당하는 기사가 없는 분류는 비워 두면 됩니다. 억지로 채우지 마세요.

JSON으로만 답하세요: {"items":[{"n":기사번호,"c":"분류코드","t":중요도}]}"""

_STRICT_NOTES = """## 재분류 요청 — 이전 분류가 만족스럽지 않아 다시 분류합니다.
1. 기사를 처음부터 끝까지 다시 읽고, 키워드가 아니라 기사의 핵심 맥락으로 분류하세요.
2. 경계선에 있는 기사는 다음을 먼저 검토하세요:
   - "상장" → exit / "펀드"·"출자"·"LP"·"GP" → fundraising
   - "M&A"·"인수"·"매각" → acquisition_investment
3. 각 분류 안의 순서를 거래 규모·시장 파급력·PE 관련성으로 하나하나 비교해 다시 정하세요.
"""


def _items_to_legacy(items: list, id_by_n: dict[int, str]) -> tuple[dict, int]:
    """Turn the compact reply into the dict _parse_classification reads.

    Returns (data, number_of_articles_placed).
    """
    cls = {"deal": {"acquisition_investment": [], "exit": [], "etc": []},
           "industry": {"environment_waste": [], "construction_realestate": [],
                        "bio_healthcare": [], "etc": []},
           "fundraising": []}
    slot = {
        "acquisition_investment": cls["deal"]["acquisition_investment"],
        "exit": cls["deal"]["exit"], "deal_etc": cls["deal"]["etc"], "etc": cls["deal"]["etc"],
        "environment_waste": cls["industry"]["environment_waste"],
        "construction_realestate": cls["industry"]["construction_realestate"],
        "bio_healthcare": cls["industry"]["bio_healthcare"],
        "industry_etc": cls["industry"]["etc"], "fundraising": cls["fundraising"],
    }
    tiers: dict[str, int] = {}
    seen: set[str] = set()
    for it in items:
        try:
            aid = id_by_n.get(int(it["n"]))
            target = slot.get(str(it["c"]).strip())
            tier = max(1, min(4, int(it.get("t", 3))))
        except (KeyError, TypeError, ValueError):
            continue
        if aid is None or target is None or aid in seen:
            continue
        seen.add(aid)
        target.append(aid)
        tiers[aid] = tier
    sections = [cls["deal"]["acquisition_investment"], cls["deal"]["exit"], cls["deal"]["etc"],
                cls["industry"]["environment_waste"], cls["industry"]["construction_realestate"],
                cls["industry"]["bio_healthcare"], cls["industry"]["etc"], cls["fundraising"]]
    order = [aid for sec in sections for aid in sorted(sec, key=lambda x: tiers[x])]
    return {"classification": cls, "article_order": order, "importance_tier": tiers}, len(seen)


async def _classify_missing(client, model: str, system, missing: list, limit: int,
                            effort: str | None) -> list:
    """One follow-up call for the articles a classification reply skipped."""
    text = "\n---\n".join(
        f"[{n}] 제목: {a.info.title}\n출처 섹션(참고용): {a.info.subcategory}\n본문:\n{a.content[:limit]}"
        for n, a in missing)
    try:
        response = await _call_llm(
            client, "classify-missing", model=model, system=system,
            messages=[{"role": "user", "content": "기사들:\n" + text + "\n\n" + _OUTPUT_SPEC}],
            max_tokens=4096, effort=effort, schema=_CLASSIFY_SCHEMA)
        raw = _extract_json(_text_of(response))
        items = json.loads(raw).get("items") if raw else None
        wanted = {n for n, _ in missing}
        got = [i for i in (items or []) if isinstance(i, dict) and i.get("n") in wanted]
        logger.info(f"Classification: 빠진 {len(missing)}건 중 {len(got)}건 추가 분류")
        return got
    except TokenBudgetExceeded:
        raise
    except Exception as e:
        logger.warning(f"빠진 기사 추가 분류 실패 (기존 결과 유지): {e}")
        return []


async def classify_articles(
    articles: list[ArticleWithContent],
    strict: bool = False,
    previous_issues: str = "",
) -> ClassifiedOutput:
    """Sort articles into the taxonomy.

    Args:
        articles: Articles with content to classify.
        strict: A user-requested re-classification: deeper reasoning, and
                `previous_issues` is passed along as what to look at again.
    """
    if not articles:
        return ClassifiedOutput()
    if not settings.ANTHROPIC_API_KEY:
        logger.error("ANTHROPIC_API_KEY가 설정되지 않았습니다! .env 파일을 확인하세요.")
        return _fallback_classification(articles, reason="API 키 미설정")

    client = _get_async_client()
    model = settings.CLAUDE_MODEL
    limit = max(200, settings.CLASSIFY_BODY_CHARS)
    numbered = list(enumerate(articles, start=1))
    id_by_n = {n: a.info.id for n, a in numbered}
    articles_text = "\n---\n".join(
        f"[{n}] 제목: {a.info.title}\n출처 섹션(참고용): {a.info.subcategory}\n본문:\n{a.content[:limit]}"
        for n, a in numbered)

    tail = ""
    if strict:
        tail += _STRICT_NOTES
        if previous_issues:
            tail += f"\n이전 분류에서 확인할 점:\n{previous_issues}\n"
    tail += "\n" + _OUTPUT_SPEC

    cached = {"type": "ephemeral"}
    system = [{"type": "text",
               "text": CLASSIFY_SYSTEM_PROMPT + "\n\n" + CLASSIFY_RULES + _learned("classify"),
               "cache_control": cached}]
    messages = [{"role": "user", "content": [
        {"type": "text", "text": "기사들:\n" + articles_text, "cache_control": cached},
        {"type": "text", "text": tail},
    ]}]
    effort = "high" if strict else (settings.CLASSIFY_EFFORT or None)

    last_error = None
    for attempt in range(3):
        try:
            if attempt > 0:
                wait = 2 ** attempt
                logger.info(f"Classification retry {attempt}/2, waiting {wait}s...")
                await asyncio.sleep(wait)

            response = await _call_llm(
                client, "classify-strict" if strict else "classify", model=model,
                system=system, messages=messages, max_tokens=16384,
                effort=effort, schema=_CLASSIFY_SCHEMA)
            text = _text_of(response)
            stop_reason = getattr(response, "stop_reason", None)
            logger.info(f"LLM classification response: {len(text)} chars, "
                        f"stop_reason={stop_reason}, model={model}")
            if stop_reason == "max_tokens":
                last_error = "Response truncated (max_tokens)"
                logger.warning("Classification response truncated (max_tokens reached)! Retrying...")
                continue

            raw = _extract_json(text)
            if not raw:
                last_error = "JSON extraction failed"
                logger.error(f"Failed to extract JSON from LLM response (first 500): {text[:500]}")
                continue
            items = json.loads(raw).get("items")
            if not isinstance(items, list):
                last_error = "no 'items' list in response"
                continue

            data, placed = _items_to_legacy(items, id_by_n)
            if placed == 0:
                last_error = "0 articles classified from response"
                logger.error(f"Classification returned 0 articles! (first 500): {text[:500]}")
                continue

            if placed < len(articles):
                # Ask again for just the articles the model left out — a few
                # hundred tokens, instead of parking them under "Deal > 기타"
                # or paying for the whole list a second time.
                done = set(data["importance_tier"])
                missing = [(n, a) for n, a in numbered if a.info.id not in done]
                extra = await _classify_missing(client, model, system, missing, limit, effort)
                if extra:
                    items = items + extra
                    data, placed = _items_to_legacy(items, id_by_n)

            result = _parse_classification(data, articles)
            _resort_by_tier(result, data["importance_tier"])
            result.unclassified_count = len(articles) - placed
            result.is_fallback = False
            if result.unclassified_count:
                logger.warning(f"Classification: {result.unclassified_count}건이 응답에서 빠져 "
                               "'Deal > 기타'로 들어갔습니다")
            # An empty category is reported, never "fixed": forcing one article
            # into every category made the model misfile on days with no such news
            # and doubled the token bill with an automatic second pass.
            empty = _find_empty_categories(result)
            if empty:
                logger.info(f"비어 있는 분류(해당 기사 없음): {', '.join(empty)}")
            _save_eval("classify", {
                "model": model, "strict": strict, "body_chars": limit,
                "articles": [{"id": a.info.id, "title": a.info.title,
                              "section": a.info.subcategory, "content": a.content[:limit]}
                             for a in articles],
                "placement": {id_by_n[int(i["n"])]: i["c"] for i in items
                              if isinstance(i, dict) and str(i.get("n", "")).lstrip("-").isdigit()
                              and int(i["n"]) in id_by_n},
            })
            return result

        except TokenBudgetExceeded:
            raise
        except anthropic.AuthenticationError as e:
            logger.error(f"Anthropic API 인증 실패: {e}. API 키를 확인하세요.")
            return _fallback_classification(articles, reason=f"API 인증 실패: {e}")
        except anthropic.RateLimitError as e:
            logger.warning(f"Rate limit hit: {e}")
            last_error = f"Rate limit: {e}"
        except json.JSONDecodeError as e:
            logger.error(f"JSON parsing failed: {e}")
            last_error = f"JSON parse error: {e}"
        except Exception as e:
            logger.error(f"LLM classification failed (attempt {attempt}): {e}", exc_info=True)
            last_error = str(e)

    return _fallback_classification(articles, reason=last_error or "Unknown error after 3 attempts")


def _fallback_classification(articles: list[ArticleWithContent], reason: str = "") -> ClassifiedOutput:
    """Fallback: put all articles into Deal > 기타. Record failure reason."""
    all_ids = [a.info.id for a in articles]
    logger.warning(f"Using FALLBACK classification for {len(all_ids)} articles. Reason: {reason}")

    return ClassifiedOutput(
        article_order=all_ids,
        is_fallback=True,
        fallback_reason=reason,
        categories=[
            ClassificationCategory(
                name="Deal",
                subcategories=[
                    ClassificationSubcategory(name="경영권 인수 및 매각, 투자 유치"),
                    ClassificationSubcategory(name="투자회수"),
                    ClassificationSubcategory(
                        name="기타",
                        articles=all_ids,
                    ),
                ],
            ),
            ClassificationCategory(
                name="Industry",
                subcategories=[
                    ClassificationSubcategory(
                        name="E&F 포트폴리오 관련 산업 업계 동향",
                        sub_items=[
                            ClassificationSubItem(name="환경/폐기물"),
                            ClassificationSubItem(name="건설/부동산"),
                            ClassificationSubItem(name="바이오/헬스케어"),
                        ],
                    ),
                    ClassificationSubcategory(name="기타 주요 산업 관련 업계 동향"),
                ],
            ),
            ClassificationCategory(name="Fundraising, LP 이슈 및 GP 선정"),
        ],
    )


def _resort_by_tier(result: ClassifiedOutput, tiers: dict) -> None:
    """Re-sort article lists within each category by importance tier.

    Ascending tier number = more important first.
    Safety net: even if the LLM returned articles in the wrong order,
    we enforce Tier 1 before Tier 2 before Tier 3 etc.
    """
    def sort_key(aid: str) -> int:
        return int(tiers.get(aid, 9))  # unknown → last

    for cat in result.categories:
        if cat.articles:
            cat.articles.sort(key=sort_key)
        for sub in cat.subcategories:
            if sub.articles:
                sub.articles.sort(key=sort_key)
            for si in sub.sub_items:
                if si.articles:
                    si.articles.sort(key=sort_key)

    # Also re-sort article_order: group by category order (Deal→Industry→Fundraising),
    # then within each group sort by tier
    if result.article_order:
        cat_order: dict[str, int] = {}
        pos = 0
        for cat in result.categories:
            for aid in cat.articles:
                cat_order[aid] = pos
            for sub in cat.subcategories:
                for aid in sub.articles:
                    cat_order[aid] = pos
                for si in sub.sub_items:
                    for aid in si.articles:
                        cat_order[aid] = pos
            pos += 1

        result.article_order.sort(key=lambda aid: (cat_order.get(aid, 99), sort_key(aid)))


def _find_empty_categories(result: ClassifiedOutput) -> list[str]:
    """Find major subcategories that have zero articles assigned."""
    empty = []
    for cat in result.categories:
        if cat.subcategories:
            for sub in cat.subcategories:
                if sub.sub_items:
                    # Parent sub has sub_items — skip direct article check
                    pass
                else:
                    if not sub.articles:
                        empty.append(f"{cat.name} > {sub.name}")
        else:
            if not cat.articles:
                empty.append(cat.name)
    return empty


def _parse_classification(data: dict, articles: list[ArticleWithContent]) -> ClassifiedOutput:
    """Parse the LLM classification response into structured output."""
    import re as _re

    cls = data.get("classification", {})
    article_order = data.get("article_order", [])

    # Build valid ID set and digit-based reverse mapping for fuzzy matching
    valid_ids = {a.info.id for a in articles}
    id_by_digits: dict[str, str] = {}
    for a in articles:
        digits = _re.sub(r'[^0-9a-fA-F]', '', a.info.id)
        if digits:
            id_by_digits[digits] = a.info.id

    def normalize_ids(raw_ids: list) -> list[str]:
        """Normalize LLM-returned ID list to match actual article IDs."""
        if not isinstance(raw_ids, list):
            return []
        result: list[str] = []
        for rid in raw_ids:
            rid_str = str(rid).strip().strip('"').strip("'")
            # 1) Exact match
            if rid_str in valid_ids:
                result.append(rid_str)
                continue
            # 2) Strip brackets [123] → 123
            cleaned = rid_str.strip('[]').strip()
            if cleaned in valid_ids:
                result.append(cleaned)
                continue
            # 3) Digits/hex only match
            digits = _re.sub(r'[^0-9a-fA-F]', '', rid_str)
            if digits and digits in id_by_digits:
                result.append(id_by_digits[digits])
                continue
            # 4) Substring match
            found = False
            for vid in valid_ids:
                if vid in rid_str or rid_str in vid:
                    result.append(vid)
                    found = True
                    break
            if not found:
                logger.warning(f"Classification: unmatched article ID '{rid_str}' (original: '{rid}')")
        return result

    deal = cls.get("deal", {})
    industry = cls.get("industry", {})
    fundraising = cls.get("fundraising", [])

    categories = [
        ClassificationCategory(
            name="Deal",
            subcategories=[
                ClassificationSubcategory(
                    name="경영권 인수 및 매각, 투자 유치",
                    articles=normalize_ids(deal.get("acquisition_investment", [])),
                ),
                ClassificationSubcategory(
                    name="투자회수",
                    articles=normalize_ids(deal.get("exit", [])),
                ),
                ClassificationSubcategory(
                    name="기타",
                    articles=normalize_ids(deal.get("etc", [])),
                ),
            ],
        ),
        ClassificationCategory(
            name="Industry",
            subcategories=[
                ClassificationSubcategory(
                    name="E&F 포트폴리오 관련 산업 업계 동향",
                    sub_items=[
                        ClassificationSubItem(
                            name="환경/폐기물",
                            articles=normalize_ids(industry.get("environment_waste", [])),
                        ),
                        ClassificationSubItem(
                            name="건설/부동산",
                            articles=normalize_ids(industry.get("construction_realestate", [])),
                        ),
                        ClassificationSubItem(
                            name="바이오/헬스케어",
                            articles=normalize_ids(industry.get("bio_healthcare", [])),
                        ),
                    ],
                ),
                ClassificationSubcategory(
                    name="기타 주요 산업 관련 업계 동향",
                    articles=normalize_ids(industry.get("etc", [])),
                ),
            ],
        ),
        ClassificationCategory(
            name="Fundraising, LP 이슈 및 GP 선정",
            articles=normalize_ids(fundraising if isinstance(fundraising, list) else []),
        ),
    ]

    # Ensure all article IDs are in article_order
    all_ids = {a.info.id for a in articles}
    ordered_ids = normalize_ids(article_order)
    missing = all_ids - set(ordered_ids)
    ordered_ids.extend(missing)

    # Add unclassified articles to Deal > 기타
    classified_ids: set[str] = set()
    for cat in categories:
        classified_ids.update(cat.articles)
        for sub in cat.subcategories:
            classified_ids.update(sub.articles)
            for si in sub.sub_items:
                classified_ids.update(si.articles)

    unclassified = all_ids - classified_ids
    if unclassified:
        logger.warning(f"Classification: {len(unclassified)} articles not classified, adding to Deal > 기타")
        if categories and categories[0].subcategories:
            etc_sub = categories[0].subcategories[-1]  # "기타"
            etc_sub.articles.extend(list(unclassified))

    return ClassifiedOutput(categories=categories, article_order=ordered_ids)


def _extract_json(text: str) -> str | None:
    """Extract JSON from LLM response text. Tries multiple strategies."""
    import re

    # Strategy 1: ```json ... ``` blocks
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if match:
        candidate = match.group(1).strip()
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            logger.debug("JSON in code block is invalid, trying other strategies")

    # Strategy 2: Find the outermost balanced { ... } using bracket counting
    start = text.find('{')
    if start != -1:
        depth = 0
        in_string = False
        escape_next = False
        for i in range(start, len(text)):
            c = text[i]
            if escape_next:
                escape_next = False
                continue
            if c == '\\' and in_string:
                escape_next = True
                continue
            if c == '"' and not escape_next:
                in_string = not in_string
                continue
            if in_string:
                continue
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    candidate = text[start:i + 1]
                    try:
                        json.loads(candidate)
                        return candidate
                    except json.JSONDecodeError:
                        logger.debug(
                            f"Balanced braces found but invalid JSON at position {start}-{i}"
                        )
                        break

    # Strategy 3: Greedy regex fallback
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            json.loads(match.group(0))
            return match.group(0)
        except json.JSONDecodeError:
            logger.debug("Greedy regex JSON extraction failed")

    return None
