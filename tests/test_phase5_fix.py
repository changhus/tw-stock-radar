import pandas as pd
from radar.backtest import evaluate_signal_on_bars
from radar.fetchers.registry import clean_short_name, parse_registry_payloads
from radar.reporters.html_report import render_html_report


def test_tpex_legal_name_never_overwrites_short_name():
    """防止櫃買公司基本資料的『普萊德科技股份有限公司』『英屬開曼群島商萊德光電(股)公司』覆蓋官方簡稱。"""
    entries = parse_registry_payloads(
        twse_daily=[{"Code": "2412", "Name": "中華電"}],
        twse_companies=[{"公司代號": "2412", "公司名稱": "中華電信股份有限公司", "產業別": "27"}],
        tpex_daily=[
            {"SecuritiesCompanyCode": "6263", "CompanyName": "普萊德"},
            {"SecuritiesCompanyCode": "7717", "CompanyName": "萊德光電-KY"},
        ],
        tpex_companies=[
            {"公司代號": "6263", "公司名稱": "普萊德科技股份有限公司", "產業別": "27"},
            {"公司代號": "7717", "公司名稱": "英屬開曼群島商萊德光電(股)公司", "產業別": "26"},
        ],
    )
    assert entries["2412"].name == "中華電"
    assert entries["6263"].name == "普萊德"
    assert entries["7717"].name == "萊德光電-KY"
    assert clean_short_name("英屬開曼群島商萊德光電(股)公司") == "萊德光電"


def test_backtest_resolves_old_ledger_code_only_names():
    """舊版 signals_ledger.jsonl 裡寫死 name='2412' 時，回測輸出仍應自動轉為官方簡稱『中華電』。"""
    dates = pd.to_datetime(["2026-11-27"])
    df = pd.DataFrame({"Open": [165.0], "High": [166.0], "Low": [164.0], "Close": [165.5], "Volume": [1000000]}, index=dates)
    old_sig = {"trade_date": "2026-11-27", "code": "2412", "name": "2412", "market": "TW", "final_action": "續抱", "close": 165.5}
    ev = evaluate_signal_on_bars(old_sig, df, None, horizon=5, name_map={"2412": "中華電"})
    assert ev.name == "中華電"

    old_verbose = {"trade_date": "2026-11-27", "code": "7717", "name": "英屬開曼群島商萊德光電(股)公司", "market": "TWO", "final_action": "觀望", "close": 50.0}
    ev2 = evaluate_signal_on_bars(old_verbose, df, None, horizon=5, name_map={"7717": "萊德光電-KY"})
    assert ev2.name == "萊德光電-KY"


def test_html_embeds_offline_directory_market_prices_and_yaml_import():
    html_out = render_html_report(
        [],
        "2026-11-29 14:30:00",
        "unsloth-ud-q4_k_xl",
        2.0,
        security_directory={"2308": ["台達電", "TW", "stock"], "2412": ["中華電", "TW", "stock"]},
        market_prices={"2308": 1125.0, "2412": 165.5},
    )
    assert "SECURITY_DIRECTORY" in html_out
    assert '"2308":["台達電","TW","stock"]' in html_out
    assert '"2308":1125.0' in html_out
    assert "parseHoldingsFileText" in html_out
    assert "renderMainPortfolioSection" in html_out
