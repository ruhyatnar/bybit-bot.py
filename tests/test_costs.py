"""Biaya bolak-balik dan impas: satu rumus dengan `buy_cost` / `sell_proceeds`."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bot_core.config import parse_config
from bot_core.costs import (
    break_even_return,
    buy_cost,
    freqtrade_fee,
    round_trip_cost,
    sell_proceeds,
)
from bot_engine import cli
from helpers import EXAMPLE, make_project, random_walk

CFG = parse_config(EXAMPLE)


def with_costs(fee: float, tax: float):
    return replace(CFG.risk, fee_rate=fee, sell_tax_rate=tax)


def test_example_costs_are_the_planning_values():
    assert (CFG.risk.fee_rate, CFG.risk.sell_tax_rate) == (0.001, 0.01)


@pytest.mark.parametrize(
    ("tax", "cost", "break_even"),
    [
        (0.01, 0.012, 0.012133),  # pajak perencanaan (CLAUDE.md no. 8)
        (0.0021, 0.0041, 0.004113),  # hanya sensitivitas
    ],
)
def test_round_trip_and_break_even_for_the_two_tax_rates(tax, cost, break_even):
    risk = with_costs(0.001, tax)
    assert round_trip_cost(risk) == pytest.approx(0.002 + tax, abs=1e-12)
    assert round_trip_cost(risk) == pytest.approx(cost, abs=1e-12)
    assert break_even_return(risk) == pytest.approx(break_even, abs=1e-6)


def test_break_even_is_the_price_rise_where_the_trade_nets_zero():
    for fee, tax in [(0.001, 0.01), (0.001, 0.0021), (0.0, 0.01), (0.001, 0.0), (0.0, 0.0)]:
        risk = with_costs(fee, tax)
        rise = break_even_return(risk)
        assert sell_proceeds(1 + rise, risk) == pytest.approx(buy_cost(1.0, risk), rel=1e-12)
        if rise == 0:
            continue  # tanpa biaya, tidak ada sisi "sedikit di bawah" yang rugi
        # Sedikit di bawah impas: rugi; sedikit di atasnya: untung.
        assert sell_proceeds(1 + rise * 0.99, risk) < buy_cost(1.0, risk)
        assert sell_proceeds(1 + rise * 1.01 + 1e-9, risk) > buy_cost(1.0, risk)


def test_round_trip_cost_scales_with_the_value_bought():
    risk = with_costs(0.001, 0.01)
    loss = buy_cost(250.0, risk) - sell_proceeds(250.0, risk)
    assert loss == pytest.approx(250.0 * round_trip_cost(risk), rel=1e-12)


def test_break_even_matches_the_freqtrade_fee_formula():
    # Freqtrade memakai satu angka f per sisi: impas = (1 + f) / (1 - f) - 1 = 2f / (1 - f).
    for tax in (0.01, 0.0021, 0.0):
        risk = with_costs(0.001, tax)
        f = freqtrade_fee(risk)
        assert break_even_return(risk) == pytest.approx(2 * f / (1 - f), rel=1e-12)


@pytest.mark.parametrize(
    ("fee", "tax", "cost", "break_even"),
    [
        (0.0, 0.0, 0.0, 0.0),
        (0.001, 0.0, 0.002, 0.002 / 0.999),
        (0.0, 0.01, 0.01, 0.01 / 0.99),
    ],
)
def test_edge_cases_zero_fee_and_zero_tax(fee, tax, cost, break_even):
    risk = with_costs(fee, tax)
    assert round_trip_cost(risk) == pytest.approx(cost, abs=1e-15)
    assert break_even_return(risk) == pytest.approx(break_even, abs=1e-15)


def test_compare_prints_round_trip_cost_and_break_even_for_both_taxes(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("BOT_ROOT", str(make_project(tmp_path / "p", EXAMPLE, "")))
    csv = tmp_path / "x.csv"
    random_walk(2000).to_csv(csv, index=False)
    assert cli.main(["compare", str(csv)]) == 0
    assert "pajak 1.00% 1.20% / 1.21%; pajak 0.21% 0.41% / 0.41%" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("fee", "tax"),
    [(0.5, 0.5), (0.6, 0.5), (0.0, 1.0), (float("nan"), 0.01), (0.001, float("nan"))],
)
def test_break_even_rejects_costs_that_eat_the_whole_sale(fee, tax):
    with pytest.raises(ValueError, match="seluruh nilai jual"):
        break_even_return(with_costs(fee, tax))
