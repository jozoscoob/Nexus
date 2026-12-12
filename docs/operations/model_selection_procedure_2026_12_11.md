# 에이전트·스킬 모델 선정 절차와 적용 결과 (2026-12-11)

> 승인자 지시(2026-12-10, 역할 중복 의견 7): 지정한 모델 목록(Opus 5.5 · Sonnet 5.5 · gpt-6.2-sol · gpt-6-luna)을 적용하되, 에이전트·스킬별로 SWE 등 벤치마크 점수로 고른다.
> 자동 교체는 하지 않는다. 매월 점검이 후보만 보고하고, 교체는 최종 결정자 승인 후 한 번에 바꾼다.

## 0. 1차 기준 — 승인자 지정 리더보드 4곳 (2026-12-11 지시, 12-12 반영)

| 리더보드 | 주소 | 2026-12-12 판독 |
|---|---|---|
| Open LLM Leaderboard | https://huggingface.co/spaces/open-llm-leaderboard/open_llm_leaderboard | 2024년 공개 가중치 모델 보관 상태 — 지정 모델 없음 |
| LiveBench | https://livebench.ai/ | 표를 스크립트로 그려 본문 판독 불가 |
| Aider polyglot | https://aider.chat/docs/leaderboards/ | 최신 기록 2025-08 — 지정 모델 없음 |
| BigCode Models | https://huggingface.co/spaces/bigcode/bigcode-models-leaderboard | 공개 가중치 코드 모델 위주 — 지정 모델 없음 |

4곳 모두 현재 지정 모델을 싣지 않는다. 이 경우 아래 2차 벤치마크와 **고정 과제 시험**(`docs/operations/model_eval_2026_12/`)으로 판단한다.
1차 시험(2026-12-12)에서는 Opus 5.5·Sonnet 5.5·gpt-6.2-sol이 모두 39/39로 구분되지 않았다. 그래서 교체 근거가 없고, 현행 배정을 유지한다(`results_round1.md`).
매월 점검은 4곳을 1차, 아래 2곳을 2차로 읽는다.

## 1. 2차(보조) 기준 벤치마크와 오늘 점수

| 벤치마크 | 주소 | 무엇을 재나 | 판독 |
|---|---|---|---|
| Terminal-Bench 4.1 | https://www.tbench.ai/leaderboard | 에이전트가 터미널에서 코드·데이터 작업을 끝까지 해내는 비율(Codex·Claude Code 실행 방식과 가장 가까움) | 서버에서 판독 가능 |
| SWE-bench Verified(집계) | https://benchlm.ai/benchmarks/swe-bench-verified | 실제 저장소 버그 수정 | 판독 가능하나 지정 모델 4종이 아직 실리지 않음 |
| SWE-bench Verified(공식) | https://www.swebench.com/ | 같음 | 표를 스크립트로 그려 본문 판독 불가 — 수동 확인용 |

2026-12-11 서버 점검(`scripts/model_benchmark_check.py`) 결과, Terminal-Bench 4.1 해결률(95% 신뢰구간):

| 모델 | 점수 | 순위 |
|---|---|---|
| Opus 5.5 (max) | 65.8% ± 3.1 | 2위(공동) |
| Sonnet 5.5 (max) | 63.9% ± 3.0 | 5위 |
| gpt-6.2-sol (max) | 61.5% ± 2.8 | 7위 |
| **gpt-6-luna (max)** | **15.2% ± 2.7** | **44위** |

참고: 같은 표의 GPT-6.2 Astra 62.1% ± 2.3은 gpt-6.2-sol보다 근소하게 높지만 신뢰구간이 겹치고 지정 목록 밖이라 후보로만 둔다.

## 2. 선정 규칙

1. 실제로 실행되는 곳부터 정한다. 서버에서 모델이 실제로 도는 곳은 **Codex 검증 5단계뿐**(시장·시맨틱·요약·데이터·조사). Claude 에이전트 파일의 `model:`은 이 저장소에서 대화형으로 일할 때의 기준이다.
2. 지정 목록 안에서, 그 일과 가장 가까운 벤치마크의 최고점 모델을 쓴다. 신뢰구간이 겹치면 비용이 낮은 쪽.
3. 신뢰구간 밖으로 크게 떨어지는 모델(gpt-6-luna)은 판단·코드 작업에 쓰지 않는다.
4. effort는 매일 실행 단계 `high`, 대화형 검토는 기존 표기 유지.

## 3. 적용 결과

| 대상 | 이전 | 적용 | 근거 |
|---|---|---|---|
| Codex 검증 5단계(서버) | 계정 기본값(고정 없음) | **gpt-6.2-sol · high** 고정(`docker/compose.yml` 검증 컨테이너 환경변수, `docker/.env`로 덮어쓰기 가능) | 지정 목록의 OpenAI 모델 중 최고점. 고정 전에는 계정 기본값이 바뀌면 보고 품질이 말없이 달라질 수 있었음. 검증 컨테이너에서 이 조합 호출 확인 |
| C-04 문서 추출 | gpt-6-luna · high | **claude-sonnet-5-5 · high** | luna 15.2%로 부적합 → 1차 gpt-6.2-sol 제안 후 승인자 지시(2026-12-11)로 Sonnet 5.5 · high 적용 |
| C-02 수시 시장 조사 | gpt-6-luna · high | P1-05로 통합(의견 4) — 통합본 Sonnet 5.5 · high | 같은 이유 + 통합 결정 |
| Opus 5.5 지정 에이전트(P1-01~04·C-03·C-06·C-08) | Opus 5.5 | 유지 | 지정 목록 최고점 |
| Sonnet 5.5 지정 에이전트(P1-05·P1-06·C-01·C-07) | Sonnet 5.5 | 유지 | Opus와 신뢰구간 겹침 — 비용 우위 |
| C-05 코드 리뷰 | gpt-6.2-sol | 유지(실행 경로는 nexus-code-review로 일원화 — 의견 6) | 코드 리뷰는 Codex 실행 경로 |

정본 위치: `.claude/agents/*.md` frontmatter · `.claude/skills/INDEX.md` · `config/llm_models.json`의 `agent_models` · 서버 실행분은 `docker/compose.yml`.

## 4. 매월 점검(서버, 자동 교체 없음)

- 작업: runner `model_check` → `scripts/model_benchmark_check.py`. 주간 정비(일 09:00)에 붙어 돌고, 이번 달 보고가 이미 있으면 건너뛰므로 **매월 첫 일요일 한 번** 실행된다.
- 출력: `reports/ops/model_benchmark_{YYYY-MM}.json` — 페이지별 지정 모델 점수, 상위 모델, 후보(같은 회사 지정 모델 최고점보다 높은 모델, 신뢰구간 비교 결과 포함).
- 메일: 점검 후 첫 아침 메일 4부에 한 줄(점수·후보 수). 후보가 있어도 설정은 바뀌지 않는다.
- 교체 절차: 최종 결정자 승인 → 위 정본 위치 네 곳을 같은 커밋에서 수정 → 변경 기록(`config/change_log.yaml`, category models) → 다음 날 메일 6부에 표시.
- 한계: 페이지 본문 문자열 판독이라 표 구조가 바뀌면 점수를 못 읽을 수 있음 — 그때는 '미게재'로 남고 오류로 멈추지 않는다.
