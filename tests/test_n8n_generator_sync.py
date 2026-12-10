"""n8n 생성기와 배포 워크플로우 JSON의 동기 검사 — 생성기를 다시 돌려도 일정·HTML 메일이 되돌아가지 않아야 함."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _generator():
    spec = importlib.util.spec_from_file_location("build_n8n_workflows", ROOT / "scripts" / "build_n8n_workflows.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_generator_matches_committed_workflows() -> None:
    gen = _generator()
    for name, wf in gen.WORKFLOWS.items():
        committed = json.loads((ROOT / "docker" / "n8n" / name).read_text(encoding="utf-8"))
        assert json.loads(json.dumps(wf, ensure_ascii=False)) == committed, f"[오류] {name}: 생성기와 배포본 불일치"


def test_daily_mail_schedule_and_html() -> None:
    gen = _generator()
    wf = gen.WORKFLOWS["nexus_pipeline.json"]
    cron = [n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.scheduleTrigger"][0]
    assert cron["parameters"]["rule"]["interval"][0]["expression"] == gen.DAILY_CRON
    mail = [n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.emailSend"][0]["parameters"]
    assert mail["emailFormat"] == "both" and "$json.html" in mail["html"]
    assert any(n["name"] == "07:00까지 대기" for n in wf["nodes"])
