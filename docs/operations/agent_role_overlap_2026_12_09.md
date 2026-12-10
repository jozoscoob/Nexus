# 에이전트·스킬·Codex 역할 중복 정리 (2026-12-09)

> 승인자 지시(2026-12-09): 역할 | 위치 | 중복 | 단일 책임 | 병합 여부 | 누락. 안전한 병합만 적용하고, 기능이 사라지거나 산출물이 바뀌는 병합은 최종 결정자에게 올린다.
> 읽기 전용 조사 결과를 바탕으로 정리함. `.env`·`docker/.mcp.json`·Codex 홈 볼륨은 열지 않음.

## 0. 핵심 사실

- **서버에서 Claude를 호출하는 코드는 없음.** 에이전트 파일의 `model:` 줄은 문서이며 바꿔도 실행에 영향이 없음. 유일한 실행 연결은 Codex(GPT)가 시장 보고 단계에서 세 역할 파일(P1-01·P1-05·C-08)의 **본문**을 읽는 경로임(`scripts/codex_prepare.py` → `scripts/codex_verifier.py`).
- **Codex CLI 모델은 저장소 어디에도 고정돼 있지 않음.** `codex exec`가 `-m` 없이 실행되므로 계정 기본값(또는 Codex 홈의 설정)이 쓰임.
- 서버 키·Codex CLI 양쪽에서 `gpt-6-luna`·`gpt-6.2-sol` 존재 확인, 응답 API 시험 호출(effort high) 둘 다 완료됨. Claude 모델은 서버에 Anthropic 키가 없어 서버 시험 불가 — Claude Code 쪽에서 확인함(본 보고 참조).

## 1. 역할 중복 표

| 역할 | 현재 위치 | 겹치는 곳 | 단일 책임(제안) | 병합(적용 여부) | 누락 |
|---|---|---|---|---|---|
| 총괄·PM | c01 에이전트, common/01, INDEX, phase1 가이드, Skills.md | production-hardening 스킬의 조정 기능 | c01 에이전트 | ✅ 스킬·가이드·Skills.md의 모델 반복 기재를 INDEX 포인터로 교체 | — |
| 수시 시장 조사 | c02, common/02, llm_router(Perplexity) | P1-05·P1-01·Codex MARKET | c02(수시)·Codex MARKET(매일) | ✅ 모델 표기만 정리. 운영 방식 통합은 결정 사항 | NotebookLM 잔재(c02) |
| 정량·G1 | c03, common/03, variable_importance_g1.py | P1-01(SHAP 해석은 c03 단독으로 기확정) | c03 | ✅ 가이드의 Sonnet 4.6 충돌 표기 정정 | — |
| 문서 추출 | c04, 수동 파서·GAIN 수집, 요약 템플릿, Codex SUMMARIZE | P1-06(중복 아님 기판정), Codex SUMMARIZE | c04(기계 추출)·Codex SUMMARIZE(서술 요약) | ✅ 없는 설정 경로(c-04_config.json)를 'none'으로 정정 | 전용 스킬 파일 없음 |
| 코드 리뷰 | c05, common/05, nexus-code-review 스킬 | production-hardening의 리뷰 단계 | nexus-code-review 스킬(c05를 체크리스트로 읽음) | ⏸ common/05 축약은 c05와 대조 후 다음 회차 | 서버 미실행 |
| EDA | c06, common/06, 중단된 Actions 잡 | C-08(검증 vs 정제 경계 기확정) | c06 | ✅ skill_file 오경로(06_eda_expert→06_eda_agent) 정정 | — |
| 보고·문서화 | c07(보고·시각화), common/07(문서화 — 다른 역할) | daily_brief.py(실제 코드), UI 스킬 | **결정 필요** | — | c07 스킬 파일 미생성 |
| 데이터 품질 | c08, common/08, c08_dq_validator.py, 서버 quality 잡, Codex DATA+gate | pipeline-verification 스킬, Codex INVESTIGATE | c08(계약)·validator(코드) | ✅ skill_file 오경로(08_dq_validator→08_data_validator) 정정 | validator가 서버 잡에 미연결 |
| 분야 분석 P1-01~04 | p101~p104, phase1/01~04, SUMMARIZE 관점 태그 | P1-02·P1-04 해협 위험 | 4개 유지, 해협 위험은 P1-02 인용 | ✅ 모델 표기 정리 | — |
| 뉴스·감성 | p105, digest 잡, Codex MARKET | C-02, Codex MARKET | p105 | ✅ 없는 스킬 경로를 'none'(에이전트 파일 정본)으로 | Skills.md의 'Pipeline Architect' 낡은 명칭(행렬 폐기로 해소) |
| 시맨틱·온톨로지 | p106, p1-06_config.json, ERD 문서, validate_semantic_layer.py, Codex SEMANTIC | C-04·P1-05(병합 반대 기판정) | p106 + 검증기 | ✅ INDEX에 P1-06 행 신설, 없는 지시 경로 정정 | — |
| 파이프라인 검증 | pipeline-verification 스킬, Codex DATA/INVESTIGATE, codex_bridge.py 구 경로 | C-08 | 스킬(수동)·codex_verifier(정기) | ⏸ codex_bridge의 미호출 verify_data/verify_semantic 삭제는 다음 회차(데모·롤백 경로와 같은 파일) | — |
| GPT 교차검증 정책 | llm_cross_validation.json(읽는 코드 없음) 외 다수 | — | 해당 JSON | 유지(정책 문서) | 실행 코드 없음 |
| LLM 모델 목록 | llm_models.json(모니터 전용), openai/perplexity 클라이언트 상수 | 에이전트 llm_route | 클라이언트 상수(실제 실행) | ✅ Claude 구 ID 갱신, `agent_models` 표 추가 | — |
| 에이전트 목록 | INDEX.md, Skills.md, phase1 가이드 | 서로 | INDEX.md | ✅ Skills.md 모델 행렬을 포인터로 대체(git 이력 보존) | INDEX의 phase2·3 스킬 파일 미존재 |

## 2. 최종 결정자 판단이 필요한 병합 (적용하지 않음)

1. **C-07 정체성** — 에이전트 파일은 '보고·시각화', 스킬·INDEX는 '문서화·지식 관리'. 하나를 고르면 다른 쪽 업무(MEMORY·이해관계자 문서 vs 결정 전달 보고)가 사라짐. 실제 보고 코드(daily_brief.py)는 어느 쪽에도 속하지 않음.
2. **P1-01·P1-05·C-08 파일 수정** — Codex가 매일 시장 보고에서 이 파일 본문을 읽으므로, 내용을 고치면 서버 보고가 바뀜. 이번에는 frontmatter의 모델 줄만 바꿈(본문 무변경).
3. **P1 에이전트·C-04 병합·개명** — GAIN 요약 형식이 `[P1-01 거시·정책]`…`[C-04 문서]` 태그를 고정 사용 — 산출물이 바뀜.
4. **C-08·Codex DATA·pipeline-verification 통합** — 결정론적 규칙과 LLM 검토라는 두 독립 방법이 하나로 줄어듦.
5. **C-02 vs P1-05 vs Codex MARKET** — 수시 대화형과 서버 정기 실행, 공급자(Perplexity/Claude vs GPT 웹 검색)가 다름. 하나로 합치면 한 방식이 없어짐.
6. **codex_bridge.py 구 단계(crawl·verify collect/process/analyze)** — 데모·롤백 워크플로우가 아직 사용. crawl은 유일한 수집기 계약 점검.
7. **C-05(Claude)를 nexus-code-review(GPT)로 흡수** — 리뷰어·공급자가 바뀜. 이번 지시로 C-05 모델 자체가 gpt-6.2-sol이 되어 둘의 공급자는 같아졌으나 실행 경로는 여전히 다름.
8. **llm_route와 model 불일치** — C-04·C-05·C-08·P1-05·P1-06이 `STRUCTURED_EXTRACT`(라우터상 gpt-4o-mini)를 선언. 정리하면 라우터 사용 시 응답 공급자가 바뀜.
9. **Codex CLI 모델 고정** — 지금은 계정 기본값. C-02·C-04를 gpt-6-luna, C-05를 gpt-6.2-sol로 실제 실행하려면 `codex exec -m`(단계별)을 넣어야 하며, 서버 보고 문체·길이·비용이 바뀔 수 있음. 이번 회차는 끄고 시작하는 단계별 환경변수만 넣고 기본값은 그대로 둠(아래 3절).

## 3. 모델 위치와 서버 실행 여부

| 에이전트 | 지정 모델·effort | 서버에서 실행? |
|---|---|---|
| P1-01 | claude-opus-5-5 · high | 본문만 Codex(GPT) 시장 보고가 읽음 |
| P1-02~04 | claude-opus-5-5 · high | 아니오(요약 관점 태그 이름만) |
| P1-05 | claude-sonnet-5-5 · high | 본문만 Codex 시장 보고가 읽음 |
| P1-06 | claude-sonnet-5-5 · high | 아니오(계약은 검증기·Codex SEMANTIC이 집행) |
| C-01 | claude-sonnet-5-5 · high | 아니오 |
| C-02 | gpt-6-luna · high | 아니오(대화형) |
| C-03 | claude-opus-5-5 · high | 역할은 LLM 없는 코드(g1_report)로 실행 |
| C-04 | gpt-6-luna · high | 역할은 코드(파서·GAIN 수집)로 실행, 요약 태그로 등장 |
| C-05 | gpt-6.2-sol · high | 아니오 |
| C-06 | claude-opus-5-5 · medium | 아니오(중단된 Actions 잡만) |
| C-07 | claude-sonnet-5-5 · medium | 아니오(골격 상태) |
| C-08 | claude-opus-5-5 · medium | 본문만 Codex 시장 보고가 읽음 |

정본: `.claude/agents/*.md` frontmatter(`model`·`effort`·`provider`) + `.claude/skills/INDEX.md` + `config/llm_models.json`의 `agent_models`.
