#!/usr/bin/env python3
"""C6(2026-12-09 승인) 소급 — 기존 AIS 수신기 일별 파일에서 위치 메시지 0건 해협의 선박 수를 결측으로.

대상: data/raw/ais_strait_risk_YYYYMMDD.parquet (ais_listener 산출, source_name=AISSTREAM).
바꾸는 것: 같은 날·같은 해협의 AIS_{해협}_POSITION_MSGS 값이 0인 경우
  AIS_{해협}_TANKERS_UNIQUE · _UNKNOWN_TYPE · _VESSELS_ALL 값을 NaN으로, note를 '관측 없음'으로.
바꾸지 않는 것: 메시지 수 자체, 메시지가 있는 해협, 다른 원천 행, as-of 열.
원본은 data/raw/_backup_ais_c6_YYYYMMDD/ 에 복사해 둔다. --dry-run 이면 건수만 출력.
"""
from __future__ import annotations

import argparse
import re
import shutil
from datetime import date
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")
COUNT_SUFFIXES = ("_TANKERS_UNIQUE", "_UNKNOWN_TYPE", "_VESSELS_ALL")
NOTE = "위치 메시지 0건 — 관측 없음(선박 수 결측)"


def fix_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    if not {"indicator_code", "value", "price_date"} <= set(df.columns):
        return df, 0
    df = df.copy()
    code = df["indicator_code"].astype(str)
    is_msg = code.str.match(r"^AIS_.+_POSITION_MSGS$")
    zero = df[is_msg & (pd.to_numeric(df["value"], errors="coerce") == 0)]
    keys = {(d, c[len("AIS_"):-len("_POSITION_MSGS")]) for d, c in zip(zero["price_date"], zero["indicator_code"])}
    if not keys:
        return df, 0
    n = 0
    for i in df.index:
        c = str(df.at[i, "indicator_code"])
        m = re.match(r"^AIS_(.+?)(_TANKERS_UNIQUE|_UNKNOWN_TYPE|_VESSELS_ALL)$", c)
        if m and (df.at[i, "price_date"], m.group(1)) in keys and pd.notna(df.at[i, "value"]):
            df.at[i, "value"] = float("nan")
            if "note" in df.columns:
                df.at[i, "note"] = NOTE
            n += 1
    return df, n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    files = sorted(RAW.glob("ais_strait_risk_*.parquet"))
    backup = RAW / f"_backup_ais_c6_{date.today():%Y%m%d}"
    total = changed_files = 0
    for f in files:
        df = pd.read_parquet(f)
        if "source_name" in df.columns and not df["source_name"].astype(str).eq("AISSTREAM").any():
            continue
        new, n = fix_frame(df)
        if not n:
            continue
        total += n
        changed_files += 1
        if a.dry_run:
            continue
        backup.mkdir(parents=True, exist_ok=True)
        if not (backup / f.name).exists():
            shutil.copy2(f, backup / f.name)
        assert list(new.columns) == list(df.columns) and len(new) == len(df)
        new.to_parquet(f, index=False)
    mode = "점검(미기록)" if a.dry_run else f"반영(원본 백업 {backup.as_posix()})"
    print(f"[완료] AIS 관측 없음 소급 {mode}: 파일 {changed_files}/{len(files)}개 · 선박 수 {total}행 → 결측")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
