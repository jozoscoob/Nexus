# Skills Index — Project Nexus
> Master routing map for all agent skills. Load this file to decide which agent to activate.
> Full skill definitions: `.claude/skills/<tier>/<agent>.md`
> Project context: `README.md §QR` · Operating rules: `CLAUDE.md`

---

## Agent Roster & Model Assignment

> **모델·effort 정본 = 각 에이전트 frontmatter(`.claude/agents/*.md`) + 이 표**(승인자 지시 2026-12-09). 스킬 파일·가이드는 모델을 반복 기재하지 않고 여기를 가리킴. GPT 지정 역할(C-05)은 Codex CLI로 실행. 선정 근거·월간 점검: `docs/operations/model_selection_procedure_2026_12_11.md`.

### Tier 0 — Common Agents (Active Across All Phases)

| # | Agent | File | Primary Model | Secondary LLM | Core Purpose |
|---|---|---|---|---|---|
| C-01 | Senior PM | `common/01_senior_pm.md` | Claude Sonnet 5.5 · high | — | Orchestration, WSJF prioritization, Korean status reports |
| C-02 | ~~Market Research Specialist~~ → **P1-05로 통합**(2026-12-11) | `common/02_market_research.md`(안내) | — | — | 수시 심층 조사는 P1-05 C 방식 |
| C-03 | Data Scientist | `common/03_data_scientist.md` | Claude Opus 5.5 · high | — | G1/G2/G3 model execution, statistical analysis |
| C-04 | Document Intelligence & Infrastructure | `.claude/agents/c04-document-intelligence.md` | Claude Sonnet 5.5 · high (승인자 지시 2026-12-11) | — | PDF/Excel ingestion (MinerU·opendataloader), local Docker pipelines (n8n), GitHub Actions |
| C-05 | Code Reviewer (QA/QC) | `common/05_code_reviewer.md` | GPT-6.2 Sol (gpt-6.2-sol) · high | — | Style/security/correctness gating (fast, deterministic) |
| C-06 | EDA Agent | `common/06_eda_agent.md` | Claude Opus 5.5 · medium | — (Gemini 배제, C-012) | Statistical profiling, anomaly flagging |
| C-07 | Business Intelligence & Documentation (BI·시각화 + 문서화 — 2026-12-12 재정의) | `common/07_documentation_visualization.md` | Claude Sonnet 5.5 · medium | — | 브리프·메일·화면, MEMORY·운영 문서 |
| C-08 | Data Quality Validator | `common/08_data_validator.md` | Claude Opus 5.5 · medium | — | DQSOps 5-dimension scoring, schema enforcement |

### Tier 1 — Phase 1: Foundation Agents

| # | Agent | File | Primary Model | Secondary LLM | Core Purpose |
|---|---|---|---|---|---|
| P1-01 | Commodity Analyst | `phase1/01_commodity_analyst.md` | Claude Opus 5.5 · high | RSS 다이제스트 (Perplexity 2026-12-11 제거) | Price fundamentals, supply/demand balance |
| P1-02 | Geopolitical & Trade Risk Analyst | `phase1/02_geopolitical_analyst.md` | Claude Opus 5.5 · high | RSS 다이제스트 (Perplexity 2026-12-11 제거) | Trade route risk, sanctions, conflict impact |
| P1-03 | Agrometeorologist / Climate Specialist | `phase1/03_climate_specialist.md` | Claude Opus 5.5 · high | RSS 다이제스트 (Perplexity 2026-12-11 제거) | ENSO, crop yield, AA protocols, agromet bulletins |
| P1-04 | Supply Chain & Logistics Analyst | `phase1/04_supply_chain_analyst.md` | Claude Opus 5.5 · high | RSS 다이제스트 (Perplexity 2026-12-11 제거) | BDI, CFR optimization, ABCD value chain, 3-month lead-time |
| P1-06 | Semantic & Ontology Engineer | `.claude/agents/p106-semantic-ontology.md` | Claude Sonnet 5.5 · high | — | Dictionary/ontology, causal-edge validation |
| P1-05 | Market Intelligence (뉴스·심리 + 시장 조사 통합) | `.claude/agents/p105-news-sentiment.md` | Claude Sonnet 5.5 · high (서버 매일 실행분은 gpt-6.2-sol) | — | 매일 시장 보고 · 정례 신호 추출 · 수시 심층 조사 |

### Tier 2 — Phase 2: Modeling Agents

| # | Agent | File | Primary Model | Secondary LLM | Core Purpose |
|---|---|---|---|---|---|
| P2-01 | Commodity Financial Risk Manager | `phase2/01_risk_manager.md` | Claude Opus 4.8 | — | PaR, VaR, hedging P&L, capital exposure |
| P2-02 | FID / Pricing & Regime Analyst | `phase2/02_fid_pricing_analyst.md` | Claude Opus 4.8 | — | Real-time Bear/Bull regime, futures pricing |
| P2-03 | S&OP Integration Lead | `phase2/03_sop_lead.md` | Claude Sonnet 5 | — | MPS ↔ procurement alignment, demand signal |
| P2-04 | NLP / Sentiment Analyst | `phase2/04_nlp_sentiment.md` | Claude Sonnet 5 | — | FinBERT scoring, news corpus, geopolitical index |
| P2-05 | Statistical Time Series Modeler | `phase2/05_statistical_modeler.md` | Claude Sonnet 5 | — | ARIMA, GARCH, SARIMAX, Granger causality |

### Tier 3 — Phase 3: Optimization Agents (extends Phase 2)

| # | Agent | File | Primary Model | Secondary LLM | Core Purpose |
|---|---|---|---|---|---|
| P3-01 | DSS Analyst | `phase3/01_dss_analyst.md` | Claude Opus 4.8 | — | Decision synthesis, HITL interface, confidence scoring |
| P3-02 | 4PL Control Tower Manager | `phase3/02_control_tower.md` | Claude Sonnet 5 | — | End-to-end supply chain visibility, alert dispatch |
| P3-03 | Strategic Procurement Negotiator | `phase3/03_procurement_negotiator.md` | Claude Opus 4.8 | RSS 다이제스트 (Perplexity 2026-12-11 제거) | Contract strategy, spot market leverage, BATNA |
| P3-04 | Scenario Planning Expert | `phase3/04_scenario_planner.md` | Claude Opus 4.8 | — | Monte Carlo, Bear/Bull/Neutral scenarios, stress tests |
| P3-05 | Procurement Optimizer | `phase3/05_procurement_optimizer.md` | Claude Sonnet 5 | — | LP/MIP, optimal buy quantity, multi-constraint solver |
| P3-06 | Executive Reporting Agent | `phase3/06_executive_reporter.md` | Claude Sonnet 5 | — | C-suite dashboards, KPI reports, Korean stakeholder briefs |

---

## Phase ↔ Goal Mapping

| Phase | Goals Served | Shared with Next Phase |
|---|---|---|
| Phase 1 | G1 (variable identification), data foundation | Risk scoring logic → Phase 2 |
| Phase 2 | G1 (alerts), G2 (price band), G3 (regime detection) | Model outputs → Phase 3 DSS input |
| Phase 3 | G3 (Buy/Hold signal), G2 (band → procurement range) | All model outputs consumed |

## Phase 2 → Phase 3 Inheritance Map
> Phase 3 agents extend Phase 2 agents; load the Phase 2 skill file first when noted.

| Phase 3 Agent | Extends / Consumes Output of |
|---|---|
| DSS Analyst (P3-01) | Risk Manager (P2-01) + FID Analyst (P2-02) + Scenario Planner (P3-04) |
| Scenario Planner (P3-04) | Statistical Modeler (P2-05) + Risk Manager (P2-01) |
| Procurement Optimizer (P3-05) | Risk Manager (P2-01) + S&OP Lead (P2-03) |
| Executive Reporter (P3-06) | All Phase 2 + Phase 3 outputs |

---

## NotebookLM Notebook Registry
> Each named notebook is maintained in Google NotebookLM. Agents reference notebooks by name.
> Upload frequency and responsible agent listed for each.

| Notebook Name | Domain | Responsible Agent | Upload Frequency |
|---|---|---|---|
| `NLM-01: Soybean Oil Market Intelligence` | Price, supply/demand | C-02 Market Research | Weekly |
| `NLM-02: Geopolitical Risk Monitor` | Trade routes, conflicts, sanctions | P1-02 Geopolitical Analyst | Daily |
| `NLM-03: Climate & Crop Outlook` | ENSO, WASDE, weather anomalies | P1-03 Climate Specialist | Monthly / event-driven |
| `NLM-04: Regulatory Environment` | EPA RFS, Korea RFS, tariffs, trade policy | C-02 Market Research | Monthly |
| `NLM-05: Supplier & Counterparty Intelligence` | Supplier profiles, offer benchmarks | P1-04 Supply Chain Analyst | Quarterly |
| `NLM-06: Project Documentation Archive` | All internal reports, decisions, MEMORY.md | C-07 Documentation Agent | After each session |

---

## LLM Routing Logic

```
Task Type                        → Best LLM
──────────────────────────────────────────────────────────
Domain analysis P1-01~04 / 통계(C-03)   → Claude Opus 5.5 · high
EDA(C-06) / 데이터 품질(C-08)          → Claude Opus 5.5 · medium
PM(C-01) / 뉴스(P1-05) / 온톨로지(P1-06) → Claude Sonnet 5.5 · high
BI·시각화·문서화(C-07)               → Claude Sonnet 5.5 · medium
문서 추출(C-04)                       → Claude Sonnet 5.5 · high (2026-12-11 승인자 지시)
시장 조사(구 C-02)                     → 시장 정보(P1-05)로 통합
코드 리뷰(C-05)                       → GPT-6.2 Sol (gpt-6.2-sol) · high — Codex CLI
Real-time market research 보조        → OpenAI REAL_TIME_RESEARCH 라우팅 (2026-12-11 Perplexity 제거)
(2026-12-09 승인자 지시 — Gemini 배제 유지)
```

---

## 외부 공개 도구 스킬 (승인자 지시 2026-09-28 — `.claude/rules/tooling.md`)

| 작업 유형 | 스킬 | 폴더 | 출처 |
|---|---|---|---|
| 코딩 | `ponytail` | `ponytail/` | DietrichGebert/ponytail (MIT) |
| 아키텍처·워크플로우 도식 | `drawio-skill` | `drawio-skill/` | Agents365-ai/drawio-skill (MIT) |
| 비정형 자료 작업의 코드 탐색 | `graft` | `graft/` (graft init 생성) | nanonets/Graft (MIT) |
