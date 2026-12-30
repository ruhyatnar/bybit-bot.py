import hashlib
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import forward_test as f
from bot_core.backtest import simulate
from bot_core.config import parse_config
from helpers import EXAMPLE

CFG = parse_config(EXAMPLE)
PREREG = Path(__file__).resolve().parent.parent / "research" / "prereg" / "fase3-uji-maju.json"
H4 = 14_400_000
START = int(datetime(2026, 12, 31, tzinfo=UTC).timestamp() * 1000)
END = int(datetime(2027, 3, 31, 23, 59, tzinfo=UTC).timestamp() * 1000)
AFTER = datetime(2027, 4, 2, tzinfo=UTC)


def candles(first: int, last: int, step: int = H4, period: int = 120) -> pd.DataFrame:
    """Gelombang tren supaya ada banyak sinyal masuk dan keluar, sebelum dan sesudah eval_start."""
    ts = np.arange(first, last + 1, step)
    close = 100 * np.exp(0.4 * np.sin(np.arange(len(ts)) * 2 * np.pi / period))
    open_ = np.concatenate([[close[0]], close[:-1]])
    return pd.DataFrame(
        {
            "ts": ts,
            "open": open_,
            "high": np.maximum(open_, close) * 1.001,
            "low": np.minimum(open_, close) * 0.999,
            "close": close,
            "volume": 5.0,
        }
    )


def setup(tmp_path: Path, last: int = END, spec: dict | None = None):
    prereg = tmp_path / "prereg.json"
    if spec is None:
        shutil.copy(PREREG, prereg)
    else:
        prereg.write_text(json.dumps(spec), encoding="utf-8")
    digest = hashlib.sha256(prereg.read_bytes()).hexdigest()
    riset = tmp_path / "RISET.md"
    riset.write_text(f"# x\n\n## {f.SECTION}\n\n| H1 | `{digest}` |\n\n## Lain\n", encoding="utf-8")
    csv = tmp_path / "4h.csv"
    candles(START - 400 * H4, last).to_csv(csv, index=False)
    day = tmp_path / "1d.csv"
    candles(START - 100 * 86_400_000, last, 86_400_000, 40).to_csv(day, index=False)
    return prereg, [csv, day], riset, tmp_path / "data" / "forward_log.jsonl"


def test_hash_matches_registered(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path)
    row = f.run(prereg, csvs, riset, log, CFG, now=AFTER)
    assert row["prereg_sha256"] == hashlib.sha256(prereg.read_bytes()).hexdigest()


def test_hash_mismatch_rejected(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path)
    prereg.write_text(prereg.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        f.run(prereg, csvs, riset, log, CFG, now=AFTER)
    assert not log.exists()


def test_eval_start_before_registration_rejected(tmp_path):
    spec = json.loads(PREREG.read_text(encoding="utf-8"))
    spec["eval_start_utc"] = "2026-12-29T00:00:00Z"
    prereg, csvs, riset, log = setup(tmp_path, spec=spec)
    with pytest.raises(ValueError, match="eval_start_utc"):
        f.run(prereg, csvs, riset, log, CFG, now=AFTER)


def test_entries_before_eval_start_not_counted(tmp_path):
    prereg, csvs, *_ = setup(tmp_path)
    spec = json.loads(prereg.read_text(encoding="utf-8"))
    hyp = {"id": "T", "type": "breakout", "timeframe": "4h", "params": {"entry": 20, "exit": 10}}
    df = pd.read_csv(csvs[0])
    sig = f.with_signals(df, hyp, CFG)
    assert (sig["cross_up"] & (sig["ts"] < START)).any()  # ada sinyal sebelum eval_start
    everything = simulate(sig[sig["ts"] <= END], CFG.risk, CFG.capital_usdt)
    counted, _ = f.evaluate(df, hyp, spec, CFG)
    assert 0 < counted.trades < everything.trades


def test_signal_candle_before_start_is_masked(tmp_path):
    prereg, csvs, *_ = setup(tmp_path)
    spec = json.loads(prereg.read_text(encoding="utf-8"))
    df = pd.read_csv(csvs[0])
    # Henti data tepat sebelum lilin eksekusi pertama: tidak ada entry yang boleh terhitung.
    early = df[df["ts"] < START].reset_index(drop=True)
    with pytest.raises(f.NoCandlesYet, match="belum ada lilin"):
        f.evaluate(early, spec["hypotheses"][0], spec, CFG)


def test_unfinished_data_is_not_final(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path, last=END - 30 * 86_400_000)
    row = f.run(prereg, csvs, riset, log, CFG, now=AFTER)
    assert row["final"] is False and row["status"] == "belum final"
    assert "hasil" not in row and set(row["sementara"]) == {"H1", "H2", "H3"}
    assert not log.exists()


def test_complete_data_is_final_once(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path)
    row = f.run(prereg, csvs, riset, log, CFG, now=AFTER)
    assert row["final"] is True and set(row["hasil"]) == {"H1", "H2", "H3"}
    with pytest.raises(ValueError, match="sekali"):
        f.run(prereg, csvs, riset, log, CFG, now=AFTER)


def test_too_early_to_assess_is_not_final(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path)
    row = f.run(prereg, csvs, riset, log, CFG, now=datetime(2027, 3, 31, tzinfo=UTC))
    assert row["final"] is False
    assert not log.exists()


def test_log_is_appended_not_overwritten(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path)
    log.parent.mkdir()
    log.write_text('{"lama": 1}\n', encoding="utf-8")
    f.run(prereg, csvs, riset, log, CFG, now=AFTER)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == {"lama": 1}
    assert json.loads(lines[1])["final"] is True


def test_costs_must_match_registration(tmp_path):
    from dataclasses import replace

    prereg, csvs, riset, log = setup(tmp_path)
    cfg = replace(CFG, risk=replace(CFG.risk, sell_tax_rate=0.0))
    with pytest.raises(ValueError, match="sell_tax_rate"):
        f.run(prereg, csvs, riset, log, cfg, now=AFTER)


def test_no_candle_after_start_yet_is_not_final(tmp_path):
    prereg, csvs, riset, log = setup(tmp_path, last=START - H4)
    row = f.run(prereg, csvs, riset, log, CFG, now=AFTER)
    assert row["final"] is False
    assert row["sementara"]["H1"] == {"status": "belum ada data"}
    assert not log.exists()


def test_preliminary_run_does_not_add_log_line_and_prints_belum_final(
    tmp_path, monkeypatch, capsys
):
    prereg, csvs, riset, log = setup(tmp_path, last=END - 30 * 86_400_000)
    log.parent.mkdir()
    log.write_text('{"lama": 1}\n', encoding="utf-8")
    monkeypatch.setattr(f, "DEFAULT_LOG", log)
    monkeypatch.setattr(f, "project_root", lambda: tmp_path)
    monkeypatch.setattr(f, "load_config", lambda _: CFG)
    monkeypatch.setattr(f, "_utcnow", lambda: AFTER)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "forward_test.py",
            "--prereg",
            str(prereg),
            "--csv",
            str(csvs[0]),
            str(csvs[1]),
            "--riset",
            str(riset),
        ],
    )

    assert f.main() == 0
    out = capsys.readouterr().out
    assert "BELUM FINAL" in out
    assert log.read_text(encoding="utf-8").splitlines() == ['{"lama": 1}']


def test_partial_hypotheses_final_does_not_write_log(tmp_path, capsys):
    prereg, csvs, riset, log = setup(tmp_path)
    # Hanya kirim CSV 4h yang sudah lengkap (H1 dan H3 final), tanpa CSV 1d (H2 belum final).
    row = f.run(prereg, [csvs[0]], riset, log, CFG, now=AFTER)
    f.show(row)
    out = capsys.readouterr().out
    assert row["final"] is False
    assert "BELUM FINAL" in out
    assert not log.exists()


def test_final_run_adds_exactly_one_log_line(tmp_path, monkeypatch, capsys):
    prereg, csvs, riset, log = setup(tmp_path)
    monkeypatch.setattr(f, "DEFAULT_LOG", log)
    monkeypatch.setattr(f, "project_root", lambda: tmp_path)
    monkeypatch.setattr(f, "load_config", lambda _: CFG)
    monkeypatch.setattr(f, "_utcnow", lambda: AFTER)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "forward_test.py",
            "--prereg",
            str(prereg),
            "--csv",
            str(csvs[0]),
            str(csvs[1]),
            "--riset",
            str(riset),
        ],
    )

    assert f.main() == 0
    out = capsys.readouterr().out
    assert "BELUM FINAL" not in out
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    saved = json.loads(lines[0])
    assert saved["final"] is True
    assert saved["status"] == "final"
    assert set(saved["hasil"]) == {"H1", "H2", "H3"}
    assert "sementara" not in saved
