from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

import shadow_report as sr
from bot_core.journal import ClosedTrade

T0 = datetime(2026, 12, 31, 3, 0, 5, tzinfo=UTC)
T0_MS = int(T0.timestamp() * 1000)


def trade(pair: str, opened: str, profit: float) -> ClosedTrade:
    return ClosedTrade(
        pair, opened, "2026-12-31 09:00:00", 1.0, 100.0, 101.0, "exit_signal", profit
    )


def row(pair="BTC/USDT", ts_ms=T0_MS, allowed=True, p=0.6) -> dict:
    return {"ts_ms": ts_ms, "pair": pair, "allowed": allowed, "shadow_p_up": p}


def write(path, rows, junk=()):
    lines = [json.dumps(r) for r in rows] + list(junk)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_read_scores_counts_accepted_and_keeps_only_scored(tmp_path):
    path = tmp_path / "signals.demo.jsonl"
    write(
        path,
        [row(), row(p=None), row(allowed=False), row("ETH/USDT", p=0.4)],
        junk=["bukan json", '{"allowed": true}', '{"allowed": true, "shadow_p_up": 0.5}'],
    )
    accepted, scored = sr.read_scores(path)
    assert accepted == 5  # tiga baris rusak yang berstatus diterima ikut dihitung sebelum dilewati
    assert [(s.pair, s.p_up) for s in scored] == [("BTC/USDT", 0.6), ("ETH/USDT", 0.4)]


def test_read_scores_of_missing_file_is_empty(tmp_path):
    assert sr.read_scores(tmp_path / "tidak-ada.jsonl") == (0, [])


def test_match_pairs_signal_with_the_trade_opened_right_after_it():
    scores = [sr.Scored("BTC/USDT", T0_MS, 0.7), sr.Scored("BTC/USDT", T0_MS + 3_600_000, 0.4)]
    trades = [
        trade("BTC/USDT", "2026-12-31 04:00:09", -2.0),
        trade("BTC/USDT", "2026-12-31 03:00:09", 3.0),
        trade("ETH/USDT", "2026-12-31 03:00:09", 9.0),
    ]
    assert sr.match(scores, trades) == [(0.7, True), (0.4, False)]


def test_match_uses_each_trade_once_and_ignores_late_or_earlier_trades():
    scores = [sr.Scored("BTC/USDT", T0_MS, 0.7), sr.Scored("BTC/USDT", T0_MS + 1000, 0.6)]
    assert sr.match(scores, [trade("BTC/USDT", "2026-12-31 03:00:09", 1.0)]) == [(0.7, True)]
    assert sr.match(scores[:1], [trade("BTC/USDT", "2026-12-31 05:00:00", 1.0)]) == []
    assert sr.match(scores[:1], [trade("BTC/USDT", "2026-12-31 02:59:00", 1.0)]) == []


def test_auc_ranks_winners_above_losers():
    assert sr.auc([(0.9, True), (0.8, True), (0.2, False), (0.1, False)]) == 1.0
    assert sr.auc([(0.1, True), (0.9, False)]) == 0.0
    assert sr.auc([(0.5, True), (0.5, False)]) == 0.5
    assert sr.auc([(0.5, True), (0.6, True)]) is None


def test_report_without_pairs_says_to_wait():
    text = sr.format_report(3, 0, [], 0.55)
    assert "Belum ada pasangan" in text and "diterima di jurnal : 3" in text


def test_report_warns_when_sample_is_small_and_splits_by_threshold():
    pairs = [(0.7, True), (0.6, False), (0.3, False)]
    text = sr.format_report(10, 3, pairs, 0.55)
    assert "AUC skor vs untung       : 1.000" in text
    assert "skor >= 0.55   : 50% dari 2" in text and "skor <  0.55   : 0% dari 1" in text
    assert f"di bawah {sr.MIN_SAMPLE}" in text


@pytest.mark.parametrize("meta", ['{"threshold": 0.6}', "bukan json", "{}"])
def test_threshold_of_reads_metadata_or_gives_none(tmp_path, monkeypatch, meta):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "lgbm.json").write_text(meta)
    want = 0.6 if "0.6" in meta else None
    assert sr.threshold_of(tmp_path) == want
