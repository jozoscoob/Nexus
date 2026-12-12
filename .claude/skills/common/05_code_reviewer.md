# C-05: Automated Code Reviewer (QA/QC Gatekeeper) — 실행 경로 일원화 안내
> **실행 경로 하나로 통합(승인자 지시 2026-12-10, 역할 중복 의견 6 — 2026-12-11 적용)**
> 코드 리뷰는 **`nexus-code-review` 스킬 한 곳에서만 실행**한다.
> - 정본 절차: `.agents/skills/nexus-code-review/SKILL.md`(+ `references/review-focus.md`)
> - Claude Code 진입점: `.claude/skills/nexus-code-review/SKILL.md`(정본을 가리킴)
> - Codex 진입점: `$nexus-code-review` · 모델 gpt-6.2-sol · high(정본 `.claude/agents/c05-code-reviewer.md` frontmatter)
> - 점검표(심각도·Red Flag·as-of·누수 기준): `.claude/agents/c05-code-reviewer.md` — 스킬이 읽는 **체크리스트**로만 쓴다.
>
> 이 파일에 있던 별도 리뷰 절차(점수 표·보고 양식)는 스킬과 중복되어 삭제했다. 이전 내용은 git 이력에 있다.
