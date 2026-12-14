"""커넥터 실행의 원천별 성공·실패·행 수 요약(Codex 제안 묶음 A1, 2026-12-07).

일부 원천이 실패해도 커넥터는 '완료'를 출력하고 정상 종료한다. 이 모듈은 그 '조용한 부분 실패'를
드러내기만 한다 — 원천별 결과를 로그 한 줄과 실행 요약 파일(reports/ops/connector_status_YYYY-MM-DD.json)에
남기고, **종료 코드와 예외 흐름은 바꾸지 않는다**(종료 코드 전환은 별도 승인 항목).

사용:
    @report_sources("economic")
    def run() -> None:
        frame = track("FRED FEDFUNDS", fetch(...))      # 행 수 기록(0행 = 행 없음)
        record("BOK ECOS", error="HTTP 500")            # 잡은 예외는 실패로 기록
"""
from __future__ import annotations

import functools
import json
import os
from contextvars import ContextVar
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
STATUS_DIR_ENV = "NEXUS_RUN_STATUS_DIR"           # 테스트·다른 저장 위치용 재지정
DEFAULT_STATUS_DIR = ROOT / "reports" / "ops"
ERROR_CHARS = 200                                 # 요약 파일에 남기는 오류 문구 길이 상한

_records: ContextVar[list[dict[str, Any]] | None] = ContextVar("nexus_source_records", default=None)
F = TypeVar("F", bound=Callable[..., Any])


def record(label: str, rows: int = 0, error: str | None = None, optional: bool = False,
           confirmed: bool = False) -> None:
    """원천 1건의 결과를 기록 — report_sources 밖에서 부르면 아무것도 하지 않음.

    optional=True: 키 미등록·비활성으로 비는 것이 정상인 보조 원천 — 0행이면 '건너뜀'(경고 아님).
    """
    sink = _records.get()
    if sink is None:
        return
    # confirmed: 원천이 정상 응답했고 '사건 0건'이 실제 관측인 경우(예: USGS 반경 내 지진 없음) — 성공으로 센다(2026-12-11)
    status = "failed" if error else ("ok" if rows > 0 or confirmed else ("skipped" if optional else "empty"))
    sink.append({"source": label, "status": status, "rows": int(rows),
                 "error": (str(error)[:ERROR_CHARS] if error else None)})


def track(label: str, frame: pd.DataFrame, optional: bool = False) -> pd.DataFrame:
    """수집 결과 프레임의 행 수를 기록하고 프레임을 그대로 돌려준다."""
    record(label, rows=0 if frame is None else len(frame), optional=optional,
           confirmed=bool(frame is not None and frame.attrs.get("confirmed")))
    return frame


def summarize(connector: str, records: list[dict[str, Any]],
              run_error: str | None = None) -> dict[str, Any]:
    """원천 기록 → 요약 dict(집계·원천 목록·실행 오류)."""
    count = {k: sum(r["status"] == k for r in records)
             for k in ("ok", "empty", "failed", "skipped")}
    # C9(2026-12-09 승인): 전량 실패 = 성공 원천 0 + (실패·행 없음 ≥1 또는 실행 중단). 건너뜀만 있으면 아님.
    #   종료 코드는 바꾸지 않는다(후속 단계 무영향) — 상태 파일·작업 결과·메일에서만 드러낸다.
    total_failure = count["ok"] == 0 and (count["failed"] + count["empty"] > 0 or bool(run_error))
    return {"connector": connector,
            "total_failure": total_failure,
            "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sources_ok": count["ok"], "sources_empty": count["empty"],
            "sources_failed": count["failed"], "sources_skipped": count["skipped"],
            "rows_total": sum(r["rows"] for r in records),
            "run_error": run_error, "sources": records}


def format_line(summary: dict[str, Any]) -> str:
    """로그 한 줄 — 행 없음(조용한 실패)·실행 중단이 있으면 [경고], 아니면 [정보].

    잡힌 실패는 각 커넥터가 이미 [경고]를 출력하므로 목록에만 싣고 등급은 올리지 않음
    (요약 메일의 [경고] 칸이 같은 원인의 중복 줄로 차지 않게).
    """
    empty = [r["source"] for r in summary["sources"] if r["status"] == "empty"]
    failed = [r["source"] for r in summary["sources"] if r["status"] == "failed"]
    bad = bool(empty or summary["run_error"])
    level = "오류" if summary.get("total_failure") else ("경고" if bad else "정보")
    head = "전량 실패(후속 단계는 계속) — " if summary.get("total_failure") else ""
    line = (f"[{level}] {summary['connector']} 원천 요약: {head}성공 {summary['sources_ok']} · "
            f"행 없음 {summary['sources_empty']} · 실패 {summary['sources_failed']} · "
            f"건너뜀 {summary['sources_skipped']} · 총 {summary['rows_total']:,}행")
    if empty:
        line += f" — 행 없음: {', '.join(empty)}"
    if failed:
        line += f" — 실패: {', '.join(failed)}"
    if summary["run_error"]:
        line += f" — 실행 중단: {summary['run_error']}"
    return line


def write_summary(summary: dict[str, Any], status_dir: Path | None = None) -> Path:
    """당일 요약 파일에 커넥터 항목을 병합 저장(같은 커넥터는 최신 실행으로 교체)."""
    base = status_dir or Path(os.environ.get(STATUS_DIR_ENV) or DEFAULT_STATUS_DIR)
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"connector_status_{date.today():%Y-%m-%d}.json"
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}                                    # 손상 파일은 새로 씀(요약 전용)
    data[summary["connector"]] = summary
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def report_sources(connector: str) -> Callable[[F], F]:
    """run()을 감싸 원천 기록을 모으고, 끝(정상·조기 반환·예외 모두)에 로그·요약 파일을 남긴다.

    예외(SystemExit 포함)는 기록만 하고 그대로 다시 던진다 — 종료 코드 불변.
    """
    def deco(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            records: list[dict[str, Any]] = []
            token = _records.set(records)
            run_error: str | None = None
            try:
                return fn(*args, **kwargs)
            except BaseException as e:                   # noqa: BLE001 — 기록 후 그대로 전파
                run_error = f"{type(e).__name__}: {e}"[:ERROR_CHARS]
                raise
            finally:
                _records.reset(token)
                summary = summarize(connector, records, run_error)
                print(format_line(summary))
                try:
                    write_summary(summary)
                except OSError as e:
                    print(f"[경고] {connector} 원천 요약 파일 저장 실패(비치명): {e}")
        return wrapper  # type: ignore[return-value]
    return deco


def keep_failed_from_same_day(df: pd.DataFrame, out: Path, failed_codes, key: str = "indicator_code") -> pd.DataFrame:
    """같은 날 다시 수집했는데 일부 원천이 실패했으면, 실패한 원천의 지표만 오늘 앞선 스냅샷의 행을 유지한다.

    부분 성공이 같은 날의 완전한 스냅샷을 덮어써 원천 하나가 사라지는 것을 막는다(Codex 12-13 검토 13번).
    failed_codes는 이번 실행에서 '실패'한 원천의 지표코드 — 정상 실행이 0건을 돌려준 지표는 복구하지 않는다
    (빈 결과도 사실이므로 묵은 값으로 되살리지 않음, 12-13 4차 검토 10번). 파일을 못 읽으면 새 값만 쓴다.
    """
    if not failed_codes or not Path(out).is_file() or key not in df.columns:
        return df
    try:
        prev = pd.read_parquet(out)
    except Exception as e:  # noqa: BLE001 — 깨진 앞선 파일은 무시하고 새 값으로 교체
        print(f"[경고] 오늘 앞선 스냅샷 판독 실패({type(e).__name__}) — 새 수집분만 저장")
        return df
    if key not in prev.columns:
        return df
    failed = {str(c) for c in failed_codes or ()}
    kept = prev[prev[key].astype(str).isin(failed) & ~prev[key].isin(set(df[key]))]
    if kept.empty:
        return df
    print(f"[정보] 이번 실행에 없는 지표 {kept[key].nunique()}개는 오늘 앞선 스냅샷 값을 유지: "
          + ", ".join(sorted(map(str, kept[key].unique()))[:6]))
    # 열은 합집합으로 — 원천별 전용 열(effective_on·chain_check 등)이 복구 행에서 빠지지 않게(12-13 3차 검토 11번)
    return pd.concat([df, kept], ignore_index=True, sort=False)


def prune_same_day_on_empty(out: Path, failed_codes, key: str = "indicator_code") -> None:
    """이번 실행이 0건인데 성공한 원천이 있으면, 오늘 앞선 스냅샷에서 실패한 원천의 행만 남긴다.

    성공한 원천의 0건도 사실이므로 그 원천의 묵은 행을 되살리지 않는다(12-13 5차 검토 11번).
    남길 행이 없으면 스냅샷을 지운다. 파일을 못 읽으면 그대로 둔다(판단 근거 없음).
    """
    out = Path(out)
    if not out.is_file():
        return
    try:
        prev = pd.read_parquet(out)
    except Exception as e:  # noqa: BLE001
        print(f"[경고] 오늘 앞선 스냅샷 판독 실패({type(e).__name__}) — 그대로 둠")
        return
    failed = {str(c) for c in failed_codes or ()}
    kept = prev[prev[key].astype(str).isin(failed)] if key in prev.columns else prev.iloc[0:0]
    if kept.empty:
        out.unlink()
        print(f"[정보] 성공한 원천이 0건 — 오늘 앞선 스냅샷 삭제: {out.name}")
    else:
        kept.to_parquet(out, index=False)
        print(f"[정보] 성공한 원천이 0건 — 실패한 원천의 앞선 행 {len(kept)}개만 유지")
