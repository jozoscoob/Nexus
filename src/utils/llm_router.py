"""
LLM 라우터 — 작업 유형에 따라 최적 LLM으로 자동 라우팅.
에이전트는 직접 특정 LLM을 호출하는 대신 이 모듈을 통해 쿼리를 전달한다.

구독 기준 (2025-04 기준):
  (Gemini: C-012로 전면 배제 — LARGE_DOCUMENT는 OpenAI로 라우팅)
  OpenAI Business → GPT-4o (GPT4O_MODEL) / GPT-4o-mini (GPT4O_MINI_MODEL)
  Claude Pro      → Claude Code 세션 직접 처리 (CLAUDE_NATIVE passthrough)

라우팅 기준:
  REAL_TIME_RESEARCH   → OpenAI gpt-6.2-sol/4o (2026-12-12 기본값 교체)  (2026-12-11 Perplexity 제거 — 웹 검색 없음, 최신 시황은 RSS 다이제스트·Codex 보고서 참조)
  DEEP_RESEARCH        → OpenAI GPT-4o  (2026-12-11 Perplexity 제거 — 심층 조사도 OpenAI로 라우팅)
  LARGE_DOCUMENT       → Gemini 2.5 Pro  (문서 > 50 페이지, 멀티모달)
  STRUCTURED_EXTRACT   → OpenAI gpt-6.2-sol/4o (2026-12-12 기본값 교체)  (JSON/표 추출, 산술 검증)
  CLAUDE_NATIVE        → passthrough  (코드 생성, 복잡한 추론 — Claude가 직접 처리)
"""

from __future__ import annotations

from enum import Enum
from typing import Optional



def count_tokens(text: str) -> int:
    """토큰 수 — Gemini 계수기는 실제로 쓸 때만 불러옴(OpenAI 전용 작업은 Gemini 모듈을 로드하지 않음)."""
    try:                                            # C-012: Gemini 라우팅 배제 — 토큰 계수 유틸만 유지
        from src.utils.gemini_client import count_tokens as _gemini_count
    except ImportError:                             # 서버 이미지에 Gemini SDK 없음 — 근사(4자 ≈ 1토큰)
        return len(text or "") // 4
    return _gemini_count(text)


from src.utils.openai_client import query_openai, GPT4O_MODEL, GPT4O_MINI_MODEL

# 문서를 Gemini로 보내는 최소 토큰 기준 (~50 페이지 분량)
LARGE_DOCUMENT_TOKEN_THRESHOLD = 30_000


class TaskType(Enum):
    """에이전트가 쿼리 시 지정하는 작업 유형."""
    REAL_TIME_RESEARCH = "real_time_research"   # OpenAI GPT-4o-mini/4o (2026-12-11 Perplexity 제거)
    DEEP_RESEARCH = "deep_research"             # OpenAI GPT-4o (2026-12-11 Perplexity 제거)
    LARGE_DOCUMENT = "large_document"           # Gemini 2.5 Pro: WASDE, EPA RFS 원문, 보고서
    STRUCTURED_EXTRACT = "structured_extract"   # OpenAI GPT-4o: JSON/표 출력, 산술 검증
    CLAUDE_NATIVE = "claude_native"             # Claude passthrough: 코드, 심층 추론


# 에이전트 ID → 기본 작업 유형 매핑 (INDEX.md 기준)
AGENT_DEFAULT_TASK: dict[str, TaskType] = {
    "C-02": TaskType.REAL_TIME_RESEARCH,    # Market Research
    "C-06": TaskType.LARGE_DOCUMENT,        # EDA (대용량 데이터)
    "P1-01": TaskType.REAL_TIME_RESEARCH,   # Commodity Analyst
    "P1-02": TaskType.REAL_TIME_RESEARCH,   # Geopolitical Analyst
    "P1-03": TaskType.REAL_TIME_RESEARCH,   # Climate Specialist
    "P1-04": TaskType.REAL_TIME_RESEARCH,   # Supply Chain Analyst
    "P2-04": TaskType.LARGE_DOCUMENT,       # NLP/Sentiment Analyst
}


class LLMRouter:
    """
    멀티-LLM 라우터.

    사용 예시:
        router = LLMRouter()

        # 시장 조사 질의 (OpenAI — 2026-12-11 Perplexity 제거)
        result = router.query(
            TaskType.REAL_TIME_RESEARCH,
            "2026년 4월 기준 대두유 선물가격 동향 및 주요 변동 요인",
            agent_id="C-02"
        )

        # 대용량 문서 분석 (Gemini)
        result = router.query(
            TaskType.LARGE_DOCUMENT,
            "이 WASDE 보고서에서 대두 수급 전망을 요약하세요",
            document_text=wasde_full_text
        )

        # 구조화된 표 추출 (OpenAI)
        result = router.query(
            TaskType.STRUCTURED_EXTRACT,
            "공급업체별 CIF 단가를 마크다운 표로 추출하세요",
            raw_text=offer_sheet_text
        )
    """

    def query(
        self,
        task_type: TaskType,
        prompt: str,
        document_text: Optional[str] = None,
        system_prompt: Optional[str] = None,
        agent_id: Optional[str] = None,
        use_powerful_model: bool = False,
    ) -> str:
        """
        작업 유형에 따라 최적 LLM으로 라우팅하여 응답 반환.

        Args:
            task_type: 작업 유형 (TaskType enum)
            prompt: 질문 또는 지시사항
            document_text: 분석 대상 문서 (LARGE_DOCUMENT 작업에 사용)
            system_prompt: 시스템 역할 재정의 (기본값 사용 권장)
            agent_id: 호출 에이전트 ID (로깅용, 예: "C-02")
            use_powerful_model: True이면 각 LLM의 대용량/고성능 모델 사용

        Returns:
            LLM 응답 텍스트
        """
        if task_type == TaskType.REAL_TIME_RESEARCH:
            # 2026-12-11 Perplexity 제거 — OpenAI로 재라우팅 (웹 검색 없음)
            model = GPT4O_MODEL if use_powerful_model else GPT4O_MINI_MODEL
            return query_openai(prompt, system_prompt=system_prompt, model=model)

        elif task_type == TaskType.DEEP_RESEARCH:
            # 2026-12-11 Perplexity 제거 — 심층 조사도 OpenAI 상위 모델로 재라우팅
            return query_openai(prompt, system_prompt=system_prompt, model=GPT4O_MODEL)

        elif task_type == TaskType.LARGE_DOCUMENT:
            # C-012(2026-08-11): Gemini 전면 배제 — OpenAI로 재라우팅.
            #   대형 문서 본문은 프롬프트에 병합해 전달(소형은 mini로 비용 절감).
            merged = prompt if not document_text else f"{prompt}\n\n[문서 본문]\n{document_text}"
            model = GPT4O_MODEL
            if document_text and not use_powerful_model:
                if count_tokens(document_text) < LARGE_DOCUMENT_TOKEN_THRESHOLD:
                    model = GPT4O_MINI_MODEL
            return query_openai(merged, system_prompt=system_prompt, model=model)

        elif task_type == TaskType.STRUCTURED_EXTRACT:
            model = GPT4O_MODEL if use_powerful_model else GPT4O_MINI_MODEL
            return query_openai(prompt, system_prompt=system_prompt, model=model)

        elif task_type == TaskType.CLAUDE_NATIVE:
            # Claude Code가 직접 처리 — 프롬프트를 그대로 반환
            # (에이전트가 Claude에 직접 제출하는 용도)
            return prompt

        else:
            raise ValueError(
                f"[오류] 알 수 없는 작업 유형: {task_type}. "
                f"TaskType enum 값을 확인하세요."
            )

    @staticmethod
    def auto_route(prompt: str, agent_id: Optional[str] = None) -> TaskType:
        """
        에이전트 ID 기반 기본 라우팅 추천.
        명시적 TaskType 지정이 불가능한 경우의 fallback.
        """
        if agent_id and agent_id in AGENT_DEFAULT_TASK:
            return AGENT_DEFAULT_TASK[agent_id]

        # 키워드 기반 휴리스틱 라우팅
        lower = prompt.lower()
        if any(kw in lower for kw in ["현재", "최신", "오늘", "지금", "실시간", "today", "latest"]):
            return TaskType.REAL_TIME_RESEARCH
        if any(kw in lower for kw in ["보고서", "문서", "report", "document", "전문"]):
            return TaskType.LARGE_DOCUMENT
        if any(kw in lower for kw in ["표", "테이블", "추출", "table", "extract", "json"]):
            return TaskType.STRUCTURED_EXTRACT
        return TaskType.CLAUDE_NATIVE

