# GitHub Actions 실패(startup_failure) 원인과 정리 — 2026-12-11

> 대상: 저장소 `jozoscoob/Nexus`의 GitHub Actions 전 워크플로우(origin/main `cb96536` 기준 19개 파일).
> 계기: "PR run failed at startup: Pull Request Quality Gate (c8e9902)", "Run failed at startup: GPT Cross-Verify (cb96536)" 알림 메일.
> 조사 방법: GitHub 공개 REST API(runs·jobs·check-suites·workflows), 공개 실행 페이지의 Annotations 영역, 서버 runner 컨테이너에서 워크플로우 YAML 구문 검사.

## 1. 원인

**실패 사유는 결제·계정 문제가 아니라 저장소의 Actions 권한 정책임.** 실행 페이지 Annotations 원문은 다음과 같음.

> "The actions actions/checkout@v4, actions/setup-python@v5, and actions/upload-artifact@v4 are not allowed in jozoscoob/Nexus because all actions must be from a repository owned by jozoscoob."

- 근거 1(GPT Cross-Verify, main `cb96536`, 2026-12-10): https://github.com/jozoscoob/Nexus/actions/runs/48475354280
- 근거 2(가장 이른 startup_failure, LLM & Data API Health Check, 2026-10-25): https://github.com/jozoscoob/Nexus/actions/runs/40197802307 — 같은 문구(`actions/checkout@v4`, `actions/setup-python@v5` 불허)
- 해석: 저장소 Settings → Actions → General → "Actions permissions"가 **jozoscoob 소유 저장소의 action만 허용**하는 상태임. 모든 워크플로우가 GitHub 공식 action(`actions/checkout` 등)을 쓰므로 job이 하나도 시작되지 못하고 실행 전체가 `startup_failure`로 끝남.
- PR 실행(Quality Gate, `c8e9902`, run 48475319326)은 공개 페이지에 Annotations가 표시되지 않음. 다만 같은 워크플로우가 `actions/checkout@v4`·`actions/setup-python@v5`를 쓰고, 같은 시기 다른 실행이 모두 같은 문구로 실패하므로 원인이 같다고 판단함(추정).

### 배제한 후보

| 후보 | 배제 근거 |
|---|---|
| 워크플로우 YAML 오류("Invalid workflow file") | 19개 파일 모두 서버 runner 컨테이너의 PyYAML로 정상 파싱됨. Annotations에도 YAML 오류 없음 |
| 결제·지출 한도·계정 잠금 | Annotations 문구가 권한 정책을 지목함. 실행 페이지에 billing·spending limit·locked 문구 없음 |
| 코드·스크립트 오류 | jobs 수 0(`/actions/runs/{id}/jobs` total_count 0), check-runs 0 — 스크립트가 실행되기 전 단계에서 실패함 |

### 시점 정리

| 시점 | 상태 |
|---|---|
| 2026-09-29 | 마지막 정상 성공(Data Integration 정기 실행 등) |
| 2026-09-30 | TE xlsx 갱신이 일반 실패(exit code 1) — 이후 약 3주간 실행 기록 없음 |
| 2026-10-22 | Quality Gate 수동 실행 1건이 `queued` 상태로 멈춤 |
| 2026-10-25~ | 모든 실행이 `startup_failure`(10-25 이후 89건 중 85건, 성공 4건은 GitHub 자체 Dependency Graph) |

권한 정책이 바뀐 시점은 09-30~10-25 사이로 추정되나, 변경 이력은 설정 화면 접근 권한이 없어 확인하지 못함.

**같은 장애의 선례가 있음**: 2026-04-29 기록(`docs/memory_archive/2026-04.md`, 권한 오류 해결 항목)에 "Allow [username] actions" 선택 시 `actions/checkout` 등 GitHub 공식 action이 차단되고, "Allow all actions and reusable workflows"로 바꿔 해결했다고 남아 있음. 설정이 당시 상태로 되돌아간 것으로 보임.

## 2. 실패해도 계속 생기는 이유

- GitHub는 트리거 조건(push·pull_request·issues 등)에 맞는 **이벤트가 발생할 때마다 실행(run)을 새로 만듦.** 이전 실행의 성패와 무관함.
- `startup_failure`는 실행은 만들어졌으나 job이 하나도 시작되지 못한 상태임. 그래서 이벤트마다 "실패한 실행 1건 + 알림 메일 1통"이 생김.
- 2026-11-19에 schedule·우회용 push 트리거를 주석 처리해 건수는 크게 줄었음. 남은 자동 트리거 4종이 이벤트마다 계속 발화함.
  - `quality_gate.yml`: PR이 `.github/workflows/**`, `scripts/**`, `src/**`, `tests/**`를 바꿀 때마다(PR 브랜치에 push할 때마다 재발화)
  - `cross_verify.yml`: main에 `src/forecasting/**` 등 지정 경로가 병합될 때마다
  - `publish_wiki.yml`: main의 `docs/wiki/**` 변경 시
  - `projects_sync.yml`: 이슈 생성·라벨 부착 시, main의 자기 파일·`scripts/github_projects_sync.py` 변경 시

### 최근 30일 실패 건수(2026-11-11~12-10, 전부 startup_failure)

| 워크플로우 | 이벤트 | 건수 | 11-20 이후 |
|---|---|---:|---:|
| Pull Request Quality Gate | pull_request | 19 | 5 |
| GPT Cross-Verify | push(main) | 7 | 3 |
| Trading Economics xlsx Update | schedule | 7 | 0 |
| Data Integration & Reporting Pipeline | schedule | 7 | 0 |
| LLM & Data API Health Check | schedule | 4 | 0 |
| Publish Wiki Mirror | push(main) | 1 | 0 |
| LLM Model Update Monitor | schedule | 1 | 0 |
| Weekly WBS Report | schedule | 1 | 0 |
| **합계** | | **47** | **8** |

11-20 이후에는 Quality Gate와 Cross-Verify만 실패 알림을 만들고 있음. 정기 실행 워크플로우는 11-19 정리 이후 발화하지 않음.

## 3. 워크플로우 전수 표

GitHub 상태는 API(`/actions/workflows`) 기준이며 19개 모두 `active`임. "트리거"는 주석이 아닌 실제 트리거만 적음.

| 파일 | 트리거 | 상태 | 서버 대응 작업(docker/jobs.py · n8n) | 판정 |
|---|---|---|---|---|
| cross_verify.yml | push(main, 지정 경로) · 수동 | active | codex_verify_*(Codex 교차검증, 별도 모델) — GPT 교차검증은 없음 | 고유 · 유지 |
| decode_incoming_b64.yml | 수동 | active | 없음 | 일회성 유틸 · 유지 |
| external_data_refresh.yml | 수동 | active | collect_free · digest · manual_parsers · mart · g1_report · pipeline_summary(nexus_pipeline) | 부분 중복 · 유지 — 관세청 API 월 증분, 서명 스탬프, GPR–SBO 상관, AI 품질 검증, C-08 DQ 검증, 실패 이슈 자동 생성은 서버에 없음 |
| fetch_reference_docs.yml | 수동 | active | 없음 | 일회성 유틸 · 유지 |
| fx_volume_proxy.yml | 수동 | active | manual_parsers가 ingest_fx_brl_usd_xlsx만 수행, fill_fx_volume_proxy 없음 | 일회성 유틸 · 유지 |
| historical_backfill.yml | 수동 | active | manual_parsers · mart 일부 | 고유 · 유지(FAO AMIS PDF, 관세청 xlsx, 2010~ 백필) |
| llm_health_check.yml | 수동 | active | 없음 | 고유 · 유지(Perplexity 점검 단계는 12-11 Perplexity 제거로 무의미) |
| llm_model_monitor.yml | 수동 | active | model_check(벤치마크 점수 — 기능 다름) | 고유 · 유지 |
| market_structure_verify.yml | 수동 | active | 없음(Perplexity 경로 제거됨) | 일회성 유틸 · 유지(정리 후보) |
| probe_customs_pairs.yml | 수동 | active | 없음 | 일회성 유틸 · 유지 |
| projects_sync.yml | issues · push(main, 자기 경로) · 수동 | active | 없음(이슈 웹훅은 GitHub 안에서만 수신) | 고유 · 유지 |
| publish_wiki.yml | push(main, docs/wiki) · 수동 | active | 없음 | 고유 · 유지 |
| quality_gate.yml | pull_request · 수동 | active | quality · tests(로컬 사전 검사 — PR 상태 표시는 불가) | 고유 · 유지 |
| reference_pdf_to_md.yml | 수동 | active | jobs.py에 없음(서버 PDF 파서 컨테이너는 별도 수동 경로) | 일회성 유틸 · 유지 |
| run_data_integration_now.yml | 수동 | active | 없음 — external_data_refresh를 발사만 하는 래퍼 | 일회성 유틸 · 유지(정리 후보) |
| run_historical_now.yml | 수동 | active | 없음 — historical_backfill 발사 래퍼 | 일회성 유틸 · 유지(정리 후보) |
| **te_xlsx_update.yml** | 수동 | active | **te_update(nexus_01_collect) · te_repair(nexus_weekly)** | **중복 · 삭제** |
| unstructured_analysis.yml | 수동 | active | gain_monthly 일부(ingest_gain_pdf · build_unstructured_timeseries) | 부분 중복 · 유지(summarize_pdfs, FAO 대상은 서버에 없음) |
| weekly_wbs.yml | 수동 | active | weekly_summary(산출물 다름) | 고유 · 유지 |

참고: 목록의 "Dependency Graph"(dynamic)는 GitHub가 관리하는 기능이며 정상 성공 중임. 파일이 없으므로 표에서 제외함.

**실행 기준으로는 현재 겹침이 없음.** 서버와 같은 일을 하는 워크플로우는 모두 schedule이 해제돼 수동 실행만 남았고, 그마저 정책 때문에 시작되지 않음. 겹치는 것은 정의(파일)뿐임.

## 4. 삭제한 것과 남긴 것

**삭제: `te_xlsx_update.yml` 1개**
- 서버 `te_update` 작업이 같은 두 단계(`update_te_xlsx_from_api.py --mode snapshot` → `ingest_te_xlsx.py`)를 n8n 수집 단계에서 실행함. `historical` 모드는 `te_repair`(주간 정비)가 대신함.
- `docker/jobs.py` 주석에도 "Actions te_xlsx_update.yml 대체"로 명시돼 있음.
- 다른 워크플로우가 이 파일을 호출하지 않음(`git grep` 확인). 코드 안의 언급은 `scripts/update_te_xlsx_from_api.py` docstring과 `src/pipeline/connectors/shipping_connector.py` 주석 2곳뿐이며 동작에는 영향 없음(문구 갱신은 후속 과제).
- 브랜치: `claude/remove-duplicate-actions-workflows`, 커밋 `2e1a5ce`(부모 origin/main `cb96536`, 변경은 위 파일 삭제 1건, 77줄)
- 비교 화면: https://github.com/jozoscoob/Nexus/compare/main...claude/remove-duplicate-actions-workflows

**남김: 나머지 18개**
- 고유 기능이 있거나(GitHub 이벤트 반응, 서버에 없는 단계 포함), 서버와 일부만 겹치는 파일은 남김. 판정이 애매하면 남긴다는 기준을 적용함.
- 2026-11-19 결정(`docs/operations/actions_scope.md` §3)대로 "로컬 장애 때 수동으로 돌릴 수 있는 예비 경로" 역할도 유지됨.
- 정리 후보(별도 결정 필요): `run_data_integration_now.yml`, `run_historical_now.yml`(대상 워크플로우를 직접 수동 실행하면 되는 래퍼), `market_structure_verify.yml`(Perplexity 제거로 실행 불가).

**주의**: 이 브랜치로 PR을 열면 `.github/workflows/**` 변경이므로 `quality_gate`가 발화하고, 정책이 그대로면 그 실행도 `startup_failure`로 끝남(알림 메일 1통 추가). 머지 판단에는 영향 없음.

## 5. 비활성화로 충분한가

| 방법 | 효과 | 한계 |
|---|---|---|
| 워크플로우별 "Disable workflow"(Actions → 워크플로우 선택 → ··· → Disable workflow) | 해당 워크플로우의 실행·알림이 즉시 멈춤. 코드 변경 없고 되돌리기 쉬움 | 소유자 로그인 필요(토큰 없어 대행 불가). 파일이 남아 무엇이 쓰이는지 혼동 가능 |
| 저장소 전체 "Disable actions"(Settings → Actions → General) | 모든 실패 알림이 즉시 멈춤 | 꼭 필요한 4종(PR 검사·이슈 동기화·wiki·GPT 교차검증)도 같이 멈춤 |
| 파일 삭제(이번 브랜치) | 정의 자체가 사라져 중복 관리 부담이 없어짐 | 실패 알림을 만드는 것은 삭제 대상이 아닌 `quality_gate`·`cross_verify`이므로 **알림은 줄지 않음** |

**권고**: 알림을 멈추는 근본 해결은 삭제가 아니라 권한 정책 수정임. 삭제는 중복 정리 목적으로만 의미가 있음. Actions를 계속 쓰지 않기로 한다면 워크플로우별 비활성화가 저장소 전체 비활성화보다 나음.

## 6. 제안 해결책(우선순위)

1. **Actions 권한 정책 수정(근본 해결, 5분)** — https://github.com/jozoscoob/Nexus/settings/actions → "Actions permissions"에서 "Allow all actions and reusable workflows"로 바꾸거나, "Allow jozoscoob, and select non-jozoscoob, actions and reusable workflows"를 고르고 **"Allow actions created by GitHub"를 체크**함. 이후 남은 4종이 정상 실행됨. 서버와 겹치는 워크플로우는 schedule이 없으므로 이중 실행은 생기지 않음.
2. **정책 수정 후 1회 확인** — Quality Gate를 수동 실행(Run workflow)해 job이 시작되는지 확인함. `cross_verify`는 저장소 Secret `OPENAI_API_KEY`가 유효해야 성공함.
3. **정책을 유지하려는 경우(외부 action 금지가 의도라면)** — 꼭 필요한 4종을 워크플로우별 Disable 하거나, `actions/checkout` 등을 쓰지 않도록 고쳐야 함(체크아웃을 `git clone` 셸 명령으로 대체 등). 비용 대비 1번이 훨씬 간단함.
4. **중복 정리 PR 병합** — 위 비교 화면에서 PR을 만들고 병합함.
5. **후속 정리(선택)** — 래퍼 2종·`market_structure_verify` 삭제 여부 결정, `external_data_refresh`의 서버 미이관 단계(관세청 API 월 증분 등) 이관 후 삭제 검토, 코드 주석의 `te_xlsx_update.yml` 언급 갱신.
6. **알림 소음 줄이기(선택)** — GitHub Settings → Notifications → Actions에서 "Only notify for failed workflows" 유지 또는 끄기. 1번을 하면 대부분 불필요함.

## 7. 최종 결정자가 할 일

- [ ] https://github.com/jozoscoob/Nexus/settings/actions 에서 Actions permissions 확인·수정(6-1). 화면에 결제 경고가 보이면 https://github.com/settings/billing 에서 Actions 지출 한도도 함께 확인(현재 근거로는 결제 문제 아님)
- [ ] 정책 수정 후 Quality Gate 수동 실행으로 정상 시작 확인
- [ ] https://github.com/jozoscoob/Nexus/compare/main...claude/remove-duplicate-actions-workflows 에서 PR 생성·병합(`te_xlsx_update.yml` 삭제 1건)
- [ ] 정리 후보 3종(래퍼 2종, market_structure_verify) 삭제 여부 결정
