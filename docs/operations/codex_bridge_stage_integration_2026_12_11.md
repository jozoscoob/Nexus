# Codex 연동 단계 통합 구조 제안 (2026-12-11)

> 승인자 지시(2026-12-10, 역할 중복 의견 5): codex_bridge.py의 단계 통합 구조를 제안.
> **2026-12-11 승인자 결정: A안 채택 — 이행 완료**(입력 준비 codex_prepare.py collect|process|analyze, 실행 codex_verifier.py, runner Codex 호출 제거).

## 1. 지금 구조와 문제

| 경로 | 실행 위치 | Codex 실행 방식 | 매일 파이프라인 | 상태 |
|---|---|---|---|---|
| `codex_verifier.py` data·semantic·summarize·investigate·market | 격리 검증 컨테이너(내부 전용망·OpenAI 프록시만 허용, 읽기 전용 입력·버려도 되는 스테이징) | 컨테이너가 격리를 맡고 Codex 자체 샌드박스는 끔 | **사용 중**(05:07 시장, 06:02 시맨틱·요약, 06:44 데이터) | 정상 — 12-11 데이터 검증은 파일을 열고 회귀를 오프라인 재현까지 함 |
| `codex_bridge.py verify collect·process·analyze` | 일반 runner 컨테이너 | `codex exec --sandbox read-only` | 사용 안 함(데모·롤백 워크플로우 nexus_01~03만) | **판독 불가** — runner에서 Codex 읽기 전용 샌드박스(bwrap)가 사용자 네임스페이스를 못 만들어 파일을 열지도 명령을 돌리지도 못함. 실행하면 프롬프트만 보고 답함 |
| `codex_bridge.py verify`(구 일괄)·`verify_data`·`verify_semantic` | runner | 같음 | 사용 안 함 | 위와 같은 판독 불가. verifier의 data·semantic과 중복 |
| `codex_bridge.py crawl` + `check_contract` | runner | Codex 미사용(외부 크롤러 명령 실행 후 결정론적 계약 검사) | 사용 안 함(`CODEX_CRAWLER_CMD` 미설정 → 건너뜀) | 정상. 유일한 크롤러 산출물 계약(as-of·출처 필드) 검사 |

핵심: **LLM 검토가 두 실행 경로로 나뉘어 있고, 그중 runner 경로는 서버에서 눈을 가린 채 돈다.** 매일 결과에는 영향이 없지만(매일 경로는 verifier), 데모·롤백 워크플로우를 쓰는 날에는 '검증했다'는 기록만 남고 실제로는 파일을 못 본 결과가 나온다.

## 2. 제안 구조 — "LLM 검토는 verifier 한 곳, 결정론 검사는 runner"

```
runner(데이터·키 보유)                         격리 검증 컨테이너(키·원본 없음)
 ├ 수집·가공·분석 단계                          ├ codex_verifier.py <stage>
 ├ codex_prepare.py <stage>  ──입력 사본·요약──▶ │   stage ∈ data, semantic, summarize, investigate, market,
 │   (공개 사본·요약 통계·코드 목록·점검표)        │           + collect, process, analyze  ← codex_bridge에서 이관
 ├ 결정론 검사(계약·as-of·범위)                 └ /work/out/<stage>/report.md · proposals.json
 │   codex_bridge.py crawl / check_contract     
 └ codex_apply(승인분만 적용)  ◀──제안·스테이징 파일──
```

1. **단계 정의 한 곳**: `codex_bridge.STAGES`(collect·process·analyze의 산출물·코드·점검표)를 `codex_verifier`의 단계 표로 옮긴다. 프롬프트는 기존 STAGE_PROMPT를 verifier 공통 머리말(COMMON) 뒤에 붙이는 형태로 재사용.
2. **입력 준비는 runner**: `codex_prepare.py`에 collect·process·analyze 준비를 추가한다 — 오늘 갱신된 산출물 중 공개 데이터는 사본, 제한(라이선스) 원천은 요약 통계만, 코드는 이미 마운트된 `/repo/src·scripts·config`를 경로 목록으로 전달. 지금 data 단계와 같은 규칙이라 새 노출 범위가 생기지 않는다.
3. **실행은 verifier**: n8n 데모·롤백 워크플로우의 `codex_verify_collect|process|analyze` 노드를 `codex_prepare → codex_verify_<stage>`(verifier 호출)로 바꾼다.
4. **runner에 남기는 것**: `crawl`과 `check_contract`(LLM 없음). `codex_bridge.py`는 이 두 기능만 남는 작은 파일이 된다.
5. **runner의 Codex 호출 차단**: `_codex_cmd`를 없애 runner에서 Codex가 판독 불가 상태로 도는 일을 원천 차단한다.
6. **일회성 교차검증**(예: 12-10 ESR 0 채움 검증)은 runner에서 Codex를 직접 부르지 않고 `codex_work/inputs/adhoc/`에 근거 사본을 두고 verifier의 investigate 단계로 돌린다.

## 3. 대안과 비교

| 안 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A(추천)** verifier 일원화 | 위 2절 | 격리 규칙 하나·판독 가능·중복 제거·보안 설정 무변경 | 준비 코드 추가(약 반나절), 데모 워크플로우 재가져오기 |
| B runner 샌드박스 허용 | runner 컨테이너에 사용자 네임스페이스 허용(seccomp·커널 설정 완화) | 코드 변경 최소 | **보안 통제 완화** — 키·원본 데이터가 있는 컨테이너의 격리를 약하게 만듦. 승인 대상이며 추천하지 않음 |
| C runner 경로 폐기 | collect·process·analyze 검토 삭제 | 가장 단순 | 단계별 점검표(누수·값 충돌·화면 수치 대조) 기능이 사라짐 |

## 4. 이행 순서(결정 후)

1. `codex_prepare.py`에 collect·process·analyze 준비 추가 + 단위 테스트(제한 원천은 통계만 나가는지)
2. `codex_verifier.py` 단계 표 이관, 시험 실행 1회(서버 verifier, 메일 없이)
3. n8n 데모·롤백 워크플로우 노드 교체 → 가져오기
4. `codex_bridge.py`에서 verify 계열·`_codex_cmd` 제거(crawl·check_contract 유지), 문서·변경 기록 반영

## 5. 매일 실행 영향

없음. 매일 파이프라인은 이미 verifier 경로만 쓴다. 바뀌는 것은 데모·롤백 워크플로우의 검증 노드뿐이다.
