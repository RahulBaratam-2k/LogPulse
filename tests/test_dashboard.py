"""The dashboard builds from pipeline outputs and embeds them as JSON."""

from __future__ import annotations

import json

from logpulse.dashboard import build_payload, render
from logpulse.early_warning.__main__ import run
from logpulse.io import write_jsonl

from test_early_warning import dataset  # same folder; pytest puts tests/ on sys.path


def test_dashboard_embeds_alerts_and_spawns(tmp_path):
    write_jsonl(tmp_path / "parsed_logs.jsonl", dataset())
    run(tmp_path / "parsed_logs.jsonl", tmp_path, ["normal1.log"], labels_path=tmp_path / "none.txt")
    findings = tmp_path / "findings.md"
    findings.write_text("# x\n\n## Headline\n- **One** thing\n- Two\n\n## Top risks\n", encoding="utf-8")

    payload = build_payload(tmp_path, findings)
    assert payload["headline"] == ["One thing", "Two"]
    assert {f["name"] for f in payload["files"]} == {"normal1.log", "normal2.log", "abnormal.log"}
    abnormal = next(f for f in payload["files"] if f["name"] == "abnormal.log")
    assert [v[2] for v in abnormal["vms"] if v[3]] == ["slow-vm"]

    html = render(payload)
    assert "/*__DATA__*/" not in html and "slow-vm" in html
    start = html.index("const D = ") + len("const D = ")
    end = html.index(";\nconst NS")
    assert json.loads(html[start:end])["window_s"] == 300
