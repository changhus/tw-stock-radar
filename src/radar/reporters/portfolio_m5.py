from __future__ import annotations


def render_m5_portfolio_pro_controls() -> str:
    """M5：隱私安全狀態＋一鍵金額模糊＋區間／台美市場／幣別切換＋台美資產占比雙卡。"""
    return """
    <div class="m5-privacy-banner no-print">
      <div class="small">
        🔐 <b>隱私本地模式</b>：您的個人持股僅存於本機瀏覽器 <code>localStorage</code>，<b>絕不上傳公開 GitHub</b>。可用上方按鈕隨時匯入／匯出本機 <code>holdings.yaml</code>。
      </div>
      <div style="display:flex;gap:7px;flex-wrap:wrap;align-items:center;">
        <button type="button" class="btn" id="pf-privacy-btn">👁️ 隱私模糊金額</button>
      </div>
    </div>

    <div class="m5-ctrl-row no-print">
      <div class="filter-group" id="pf-range-tabs">
        <span class="small dim" style="font-weight:600;">期間：</span>
        <button type="button" class="btn" data-pf-range="1w">一週</button>
        <button type="button" class="btn" data-pf-range="1m">一月</button>
        <button type="button" class="btn primary" data-pf-range="3m">一季</button>
        <button type="button" class="btn" data-pf-range="ytd">年初至今</button>
        <button type="button" class="btn" data-pf-range="1y">一年</button>
        <button type="button" class="btn" data-pf-range="all">全部</button>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
        <div class="filter-group" id="pf-market-tabs">
          <button type="button" class="btn primary" data-pf-mkt="all">全部</button>
          <button type="button" class="btn" data-pf-mkt="TW">台股</button>
          <button type="button" class="btn" data-pf-mkt="US">美股</button>
        </div>
        <div class="filter-group" id="pf-currency-tabs">
          <button type="button" class="btn primary" data-pf-ccy="TWD">台幣 NT$</button>
          <button type="button" class="btn" data-pf-ccy="USD">美元 US$</button>
        </div>
      </div>
    </div>

    <div class="sub-panel" id="pf-tw-us-panel" style="margin-bottom:12px;">
      <div class="m5-summary-top" id="pf-m5-hero"></div>
      <div class="m5-alloc-wrap">
        <div class="small mono" id="pf-alloc-labels" style="display:flex;justify-content:space-between;margin-bottom:4px;"></div>
        <div class="m5-alloc-track" id="pf-alloc-bar"></div>
      </div>
      <div class="grid two-col" id="pf-tw-us-cards" style="margin-top:10px;"></div>
    </div>
    """


def render_m5_pnl_calendar_box() -> str:
    """M5：紅綠報酬日曆區塊（每日／每週損益月曆，台股紅賺綠賠）。"""
    return """
    <div class="sub-panel" id="pf-pnl-calendar" style="margin-bottom:14px;">
      <div class="sec-head" style="margin-bottom:10px;">
        <div>
          <h4 class="subhead" style="margin:0;">📅 紅綠報酬日曆（每日與每週資產損益變化 · 紅賺綠賠）</h4>
          <div class="small dim" id="cal-month-summary">載入持股歷史報價計算中...</div>
        </div>
        <div class="filter-group no-print">
          <button type="button" class="btn" id="cal-prev-btn">◀ 上個月</button>
          <span class="mono" id="cal-month-label" style="font-weight:700;min-width:110px;text-align:center;"></span>
          <button type="button" class="btn" id="cal-next-btn">下個月 ▶</button>
        </div>
      </div>
      <div class="cal-grid-head mono small dim">
        <div>週一</div><div>週二</div><div>週三</div><div>週四</div><div>週五</div><div>週合計</div>
      </div>
      <div class="cal-grid" id="cal-grid-body"></div>
      <div class="small dim" style="margin-top:8px;">※ 依您持股庫存之實際購入日起算每日收盤價變動（含同日已實現賣出與除息股利），未列入自選股之冷門標的若無 1 年日歷史則僅計入最新市價損益。</div>
    </div>
    """


PORTFOLIO_M5_CSS = r"""
/* === M5 隱私庫存分析 ＋ 紅綠報酬日曆 === */
.m5-privacy-banner { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; padding: 9px 14px; border-radius: 9px; background: var(--accent-soft); border: 1px solid rgba(59,130,246,0.28); margin-bottom: 10px; }
.m5-ctrl-row { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; padding: 8px 12px; background: var(--sub); border: 1px solid var(--border); border-radius: 10px; }
.m5-ctrl-row .btn { padding: 4px 10px; font-size: 14.5px; }
.m5-summary-top { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }
@media (max-width: 860px) { .m5-summary-top { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.m5-hero-cell { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }
.m5-hero-val { font-size: 21px; font-weight: 700; margin-top: 2px; }
.m5-alloc-track { display: flex; height: 9px; border-radius: 999px; overflow: hidden; background: var(--chip); }
.m5-alloc-tw { background: #3b82f6; }
.m5-alloc-us { background: #f59e0b; }
.m5-mkt-card { background: var(--surface); border: 1px solid var(--border); border-radius: 9px; padding: 11px 14px; }
.pf-privacy-on .pf-amt { filter: blur(8px); user-select: none; transition: filter 0.15s; }
.cal-grid-head { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 6px; text-align: center; margin-bottom: 6px; font-weight: 600; }
.cal-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 6px; }
.cal-cell { min-height: 66px; border-radius: 8px; padding: 6px 8px; border: 1px solid var(--border); background: var(--surface); display: flex; flex-direction: column; justify-content: space-between; }
.cal-cell.empty { opacity: 0.25; }
.cal-cell.pos { background: var(--up-soft); border-color: rgba(248,113,113,0.34); }
.cal-cell.neg { background: var(--down-soft); border-color: rgba(52,211,153,0.34); }
.cal-cell.wk-sum { background: var(--sub); border-style: dashed; }
.cal-cell.wk-sum.pos { background: var(--up-soft); border-style: solid; }
.cal-cell.wk-sum.neg { background: var(--down-soft); border-style: solid; }
.cal-day-num { font-size: 12.5px; color: var(--muted); display: flex; justify-content: space-between; }
.cal-pnl-val { font-size: 14.5px; font-weight: 700; text-align: right; }
.cal-pnl-pct { font-size: 12px; text-align: right; opacity: 0.88; }
"""


PORTFOLIO_M5_JS = r"""
  // ======================== M5：隱私庫存分析 ＋ 台美切換 ＋ 紅綠報酬日曆 ========================
  var LS_PF_PRIVACY_KEY = "tw_stock_radar_pf_privacy_v1";
  var pfRange = "3m";
  var pfMktFilter = "all";
  var pfCurrency = "TWD";
  var pfPrivacyOn = false;
  try { pfPrivacyOn = localStorage.getItem(LS_PF_PRIVACY_KEY) === "1"; } catch (e) {}

  var calYear = parseInt(String(TRADE_DATE || "").slice(0, 4), 10) || new Date().getFullYear();
  var calMonth = (parseInt(String(TRADE_DATE || "").slice(5, 7), 10) || (new Date().getMonth() + 1)) - 1;

  function fxRate() {
    return (typeof USD_TWD_RATE === "number" && USD_TWD_RATE > 20) ? USD_TWD_RATE : 32.5;
  }

  function isUsLot(lot) {
    return String(lot.market || "TW").toUpperCase() === "US";
  }

  function lotPriceSeries(code, market) {
    var c = String(code || "").trim().toUpperCase();
    var m = String(market || "TW").toUpperCase();
    if (m === "US") {
      if (typeof US_SERIES_1Y === "object" && US_SERIES_1Y && US_SERIES_1Y[c]) {
        return { dates: US_SERIES_1Y[c].dates || [], closes: US_SERIES_1Y[c].closes || [] };
      }
      return { dates: [], closes: [] };
    }
    if (typeof STOCK_SERIES === "object" && STOCK_SERIES && STOCK_SERIES[c] && STOCK_SERIES[c].dates && STOCK_SERIES[c].ohlc) {
      return {
        dates: STOCK_SERIES[c].dates,
        closes: STOCK_SERIES[c].ohlc.map(function(b) { return Number(b[3]); })
      };
    }
    return { dates: [], closes: [] };
  }

  function lotCurrentPrice(lot) {
    var c = String(lot.code || "").trim().toUpperCase();
    if (isUsLot(lot)) {
      if (typeof US_SERIES_1Y === "object" && US_SERIES_1Y && US_SERIES_1Y[c] && US_SERIES_1Y[c].close) {
        return Number(US_SERIES_1Y[c].close);
      }
      if (KNOWN_PRICES[c]) return Number(KNOWN_PRICES[c]);
      return null;
    }
    return KNOWN_PRICES[c] ? Number(KNOWN_PRICES[c]) : null;
  }

  function evalLotM5(lot) {
    var us = isUsLot(lot);
    var rate = fxRate();
    var shares = Number(lot.shares) || 0;
    var bp = Number(lot.buy_price) || 0;
    var curP = lotCurrentPrice(lot);
    var series = lotPriceSeries(lot.code, lot.market);
    var prevClose = (series.closes.length >= 2) ? series.closes[series.closes.length - 2] : curP;

    var costNative = bp * shares;
    var buyFeeNative = 0;
    var mvNative = (curP !== null) ? (curP * shares) : null;
    var exitCostNative = 0;
    if (!us) {
      var evTw = evalLotJs(lot);
      costNative = evTw.totalCost;
      buyFeeNative = evTw.buyFee;
      mvNative = evTw.mv;
      exitCostNative = ((evTw.sellFee || 0) + (evTw.sellTax || 0));
    } else {
      buyFeeNative = (lot.buy_fee !== null && lot.buy_fee !== undefined && lot.buy_fee !== "") ? Number(lot.buy_fee) : 0;
      costNative = bp * shares + buyFeeNative;
    }
    var unrNative = (mvNative !== null) ? (mvNative - exitCostNative - costNative) : 0;
    var dayPnlNative = (curP !== null && prevClose !== null) ? ((curP - prevClose) * shares) : 0;
    var toTwd = us ? rate : 1;
    return {
      isUs: us,
      costTwd: costNative * toTwd,
      mvTwd: (mvNative !== null ? mvNative * toTwd : costNative * toTwd),
      unrTwd: unrNative * toTwd,
      dayPnlTwd: dayPnlNative * toTwd,
      hasPrice: curP !== null
    };
  }

  function fmtMoneyM5(valTwd, signed) {
    var rate = fxRate();
    var v = (pfCurrency === "USD") ? (valTwd / rate) : valTwd;
    var prefix = (pfCurrency === "USD") ? "US$" : "NT$";
    var absTxt = (pfCurrency === "USD") ? Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : Math.round(Math.abs(v)).toLocaleString();
    var cls = signed ? (v > 0.01 ? "up" : (v < -0.01 ? "down" : "")) : "";
    var sgn = signed ? (v > 0.01 ? "+" : (v < -0.01 ? "-" : "")) : (v < 0 ? "-" : "");
    return '<span class="pf-amt ' + cls + '">' + sgn + prefix + ' ' + absTxt + '</span>';
  }

  function rangeCutoffDate(rangeKey) {
    var ref = TRADE_DATE ? new Date(TRADE_DATE + "T00:00:00") : new Date();
    if (isNaN(ref.getTime())) ref = new Date();
    var d = new Date(ref.getTime());
    if (rangeKey === "1w") d.setDate(d.getDate() - 7);
    else if (rangeKey === "1m") d.setMonth(d.getMonth() - 1);
    else if (rangeKey === "3m") d.setMonth(d.getMonth() - 3);
    else if (rangeKey === "ytd") return ref.getFullYear() + "-01-01";
    else if (rangeKey === "1y") d.setFullYear(d.getFullYear() - 1);
    else return "1900-01-01";
    return d.toISOString().slice(0, 10);
  }

  function buildDailyPnlMap(filteredLots, filteredRealized, filteredDivs) {
    var dailyMap = {}; // date -> { pnlTwd, mvStartTwd }
    function addDay(dt, pnl, mvBase) {
      if (!dt) return;
      if (!dailyMap[dt]) dailyMap[dt] = { pnl: 0, base: 0 };
      dailyMap[dt].pnl += pnl;
      dailyMap[dt].base += mvBase;
    }
    var rate = fxRate();
    filteredLots.forEach(function(lot) {
      var ser = lotPriceSeries(lot.code, lot.market);
      if (!ser.dates.length) return;
      var mult = isUsLot(lot) ? rate : 1;
      var sh = Number(lot.shares) || 0;
      var buyD = String(lot.buy_date || "1900-01-01").slice(0, 10);
      for (var i = 0; i < ser.dates.length; i++) {
        var dt = ser.dates[i];
        if (dt < buyD) continue;
        var cNow = ser.closes[i];
        var cPrev = (i > 0 && ser.dates[i - 1] >= buyD) ? ser.closes[i - 1] : Number(lot.buy_price || cNow);
        var dPnl = (cNow - cPrev) * sh * mult;
        var baseMv = cPrev * sh * mult;
        addDay(dt, dPnl, baseMv);
      }
    });
    filteredRealized.forEach(function(t) {
      var sd = String(t.sell_date || "").slice(0, 10);
      if (!sd) return;
      var mult = (String(t.market || "TW").toUpperCase() === "US") ? rate : 1;
      var ev = evalRealizedJs(t);
      addDay(sd, ev.pnl * mult, ev.totalCost * mult);
    });
    filteredDivs.forEach(function(d) {
      var ed = String(d.ex_date || "").slice(0, 10);
      if (!ed) return;
      addDay(ed, Number(d.total_cash || 0), 0);
    });
    return dailyMap;
  }

  function applyPrivacyState() {
    var pfSec = document.getElementById("portfolio");
    var btn = document.getElementById("pf-privacy-btn");
    if (pfSec) pfSec.classList.toggle("pf-privacy-on", pfPrivacyOn);
    if (btn) {
      btn.classList.toggle("primary", pfPrivacyOn);
      btn.textContent = pfPrivacyOn ? "🙈 金額已模糊（點擊顯示）" : "👁️ 隱私模糊金額";
    }
  }

  function renderM5AnalyticsAndCalendar() {
    var heroEl = document.getElementById("pf-m5-hero");
    var allocLbl = document.getElementById("pf-alloc-labels");
    var allocBar = document.getElementById("pf-alloc-bar");
    var cardsEl = document.getElementById("pf-tw-us-cards");
    if (!heroEl) return;

    var ownerMatch = function(o) { return activePfOwner === "all" || (o || "自選股1") === activePfOwner; };
    var allOwnerLots = holdings.filter(function(l) { return ownerMatch(l.owner); });
    var allOwnerRz = realizedTrades.filter(function(t) { return ownerMatch(t.owner); });
    var allOwnerDiv = cashDividends.filter(function(d) { return ownerMatch(d.owner); });

    // 分別統計台股與美股資產
    var tw = { mv: 0, cost: 0, unr: 0, day: 0, cnt: 0 };
    var us = { mv: 0, cost: 0, unr: 0, day: 0, cnt: 0 };
    allOwnerLots.forEach(function(l) {
      var ev = evalLotM5(l);
      var box = ev.isUs ? us : tw;
      box.mv += ev.mvTwd; box.cost += ev.costTwd; box.unr += ev.unrTwd; box.day += ev.dayPnlTwd; box.cnt++;
    });

    var filteredLots = allOwnerLots.filter(function(l) {
      if (pfMktFilter === "TW") return !isUsLot(l);
      if (pfMktFilter === "US") return isUsLot(l);
      return true;
    });
    var cutoff = rangeCutoffDate(pfRange);
    var filteredRz = allOwnerRz.filter(function(t) {
      var mOk = pfMktFilter === "all" || (pfMktFilter === "US" ? String(t.market || "").toUpperCase() === "US" : String(t.market || "TW").toUpperCase() !== "US");
      return mOk && String(t.sell_date || "") >= cutoff;
    });
    var filteredDiv = allOwnerDiv.filter(function(d) {
      return (pfMktFilter !== "US") && String(d.ex_date || "") >= cutoff;
    });

    var dailyMap = buildDailyPnlMap(filteredLots, filteredRz, filteredDiv);
    var periodPnl = 0;
    Object.keys(dailyMap).forEach(function(dt) {
      if (dt >= cutoff) periodPnl += dailyMap[dt].pnl;
    });

    var selMv = pfMktFilter === "TW" ? tw.mv : (pfMktFilter === "US" ? us.mv : (tw.mv + us.mv));
    var selCost = pfMktFilter === "TW" ? tw.cost : (pfMktFilter === "US" ? us.cost : (tw.cost + us.cost));
    var selUnr = pfMktFilter === "TW" ? tw.unr : (pfMktFilter === "US" ? us.unr : (tw.unr + us.unr));
    var selDay = pfMktFilter === "TW" ? tw.day : (pfMktFilter === "US" ? us.day : (tw.day + us.day));
    var selRoi = selCost > 0 ? (selUnr / selCost * 100) : null;
    var rangeNames = { "1w": "近一週", "1m": "近一月", "3m": "近一季", "ytd": "年初至今", "1y": "近一年", "all": "全部期間" };

    heroEl.innerHTML =
      '<div class="m5-hero-cell"><div class="small dim">總資產（' + (pfMktFilter === "all" ? "台股+美股" : (pfMktFilter === "TW" ? "台股" : "美股")) + '）</div><div class="m5-hero-val mono">' + fmtMoneyM5(selMv, false) + '</div><div class="small dim mono">投入成本 ' + fmtMoneyM5(selCost, false) + '</div></div>' +
      '<div class="m5-hero-cell"><div class="small dim">今日損益（最新交易日）</div><div class="m5-hero-val mono">' + fmtMoneyM5(selDay, true) + '</div><div class="small dim mono">匯率 USD/TWD ' + fxRate().toFixed(2) + '</div></div>' +
      '<div class="m5-hero-cell"><div class="small dim">未實現淨損益</div><div class="m5-hero-val mono">' + fmtMoneyM5(selUnr, true) + '</div><div class="small mono">' + (selRoi !== null ? fmtSignedHtml(selRoi, true) : '<span class="dim">–</span>') + '</div></div>' +
      '<div class="m5-hero-cell"><div class="small dim">' + escHtml(rangeNames[pfRange] || "") + ' 累計波動損益</div><div class="m5-hero-val mono">' + fmtMoneyM5(periodPnl, true) + '</div><div class="small dim mono">含該區間已實現與配息</div></div>';

    var totMvAll = tw.mv + us.mv;
    var twPct = totMvAll > 0 ? (tw.mv / totMvAll * 100) : 100;
    var usPct = totMvAll > 0 ? (100 - twPct) : 0;
    if (allocLbl) allocLbl.innerHTML = '<span>🇹🇼 台股占比 ' + twPct.toFixed(1) + '% (' + tw.cnt + '筆)</span><span>🇺🇸 美股占比 ' + usPct.toFixed(1) + '% (' + us.cnt + '筆)</span>';
    if (allocBar) allocBar.innerHTML = '<div class="m5-alloc-tw" style="width:' + twPct.toFixed(1) + '%"></div><div class="m5-alloc-us" style="width:' + usPct.toFixed(1) + '%"></div>';

    if (cardsEl) {
      cardsEl.innerHTML =
        '<div class="m5-mkt-card"><div style="display:flex;justify-content:space-between;align-items:baseline;"><b>🇹🇼 台股資產</b><span class="mono" style="font-size:18px;font-weight:700;">' + fmtMoneyM5(tw.mv, false) + '</span></div>' +
        '<div class="small mono" style="margin-top:6px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;"><span>今日 ' + fmtMoneyM5(tw.day, true) + '</span><span>未實現 ' + fmtMoneyM5(tw.unr, true) + '</span><span>成本 ' + fmtMoneyM5(tw.cost, false) + '</span></div></div>' +
        '<div class="m5-mkt-card"><div style="display:flex;justify-content:space-between;align-items:baseline;"><b>🇺🇸 美股資產</b><span class="mono" style="font-size:18px;font-weight:700;">' + (us.cnt ? fmtMoneyM5(us.mv, false) : '<span class="dim small">尚無美股庫存（管理持股選「美股 US」即可新增）</span>') + '</span></div>' +
        (us.cnt ? ('<div class="small mono" style="margin-top:6px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;"><span>今日 ' + fmtMoneyM5(us.day, true) + '</span><span>未實現 ' + fmtMoneyM5(us.unr, true) + '</span><span>成本 ' + fmtMoneyM5(us.cost, false) + '</span></div>') : '') + '</div>';
    }

    // 渲染紅綠報酬日曆（週一～週五 ＋ 週合計）
    var calBody = document.getElementById("cal-grid-body");
    var calLbl = document.getElementById("cal-month-label");
    var calSum = document.getElementById("cal-month-summary");
    if (!calBody) return;
    if (calLbl) calLbl.textContent = calYear + " 年 " + String(calMonth + 1).padStart(2, "0") + " 月";

    var firstDay = new Date(calYear, calMonth, 1);
    var daysInMonth = new Date(calYear, calMonth + 1, 0).getDate();
    var weeks = [];
    var curWeek = [null, null, null, null, null];
    for (var d = 1; d <= daysInMonth; d++) {
      var dtObj = new Date(calYear, calMonth, d);
      var wd = dtObj.getDay(); // 0=Sun..6=Sat
      if (wd === 0 || wd === 6) continue;
      var slot = wd - 1;
      if (slot === 0 && curWeek.some(Boolean)) {
        weeks.push(curWeek);
        curWeek = [null, null, null, null, null];
      }
      var iso = calYear + "-" + String(calMonth + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0");
      curWeek[slot] = { day: d, iso: iso, info: dailyMap[iso] || null };
    }
    if (curWeek.some(Boolean)) weeks.push(curWeek);

    var mTotal = 0, winDays = 0, lossDays = 0;
    var cellsHtml = [];
    weeks.forEach(function(wk) {
      var wkPnl = 0, wkHas = false;
      wk.forEach(function(item) {
        if (!item) {
          cellsHtml.push('<div class="cal-cell empty"></div>');
          return;
        }
        var info = item.info;
        if (!info) {
          cellsHtml.push('<div class="cal-cell"><div class="cal-day-num mono"><span>' + item.day + '</span></div><div class="cal-pnl-val dim small">–</div></div>');
          return;
        }
        var pnl = info.pnl;
        var pct = info.base > 0 ? (pnl / info.base * 100) : null;
        wkPnl += pnl; wkHas = true;
        mTotal += pnl;
        if (pnl > 0.5) winDays++;
        else if (pnl < -0.5) lossDays++;
        var tone = pnl > 0.5 ? "pos" : (pnl < -0.5 ? "neg" : "");
        cellsHtml.push(
          '<div class="cal-cell ' + tone + '">' +
          '<div class="cal-day-num mono"><span>' + item.day + '</span></div>' +
          '<div class="cal-pnl-val mono">' + fmtMoneyM5(pnl, true) + '</div>' +
          '<div class="cal-pnl-pct mono">' + (pct !== null ? fmtSignedHtml(pct, true) : "") + '</div>' +
          '</div>'
        );
      });
      var wkTone = wkHas ? (wkPnl > 0.5 ? "pos" : (wkPnl < -0.5 ? "neg" : "")) : "";
      cellsHtml.push(
        '<div class="cal-cell wk-sum ' + wkTone + '">' +
        '<div class="cal-day-num"><span>週合計</span></div>' +
        '<div class="cal-pnl-val mono">' + (wkHas ? fmtMoneyM5(wkPnl, true) : '<span class="dim">–</span>') + '</div>' +
        '</div>'
      );
    });
    calBody.innerHTML = cellsHtml.join("");
    var activeDays = winDays + lossDays;
    var winRate = activeDays > 0 ? (winDays / activeDays * 100).toFixed(1) + "%" : "–";
    if (calSum) {
      calSum.innerHTML = allOwnerLots.length
        ? ('本月累計損益 ' + fmtMoneyM5(mTotal, true) + ' ｜ 賺 ' + winDays + ' 天 / 賠 ' + lossDays + ' 天 ｜ 勝率 <b>' + winRate + '</b>')
        : '尚無本機持股紀錄，請點右上角「💼 管理持股紀錄」新增或匯入 holdings.yaml 即可立即生成紅綠報酬日曆。';
    }
    applyPrivacyState();
  }

  // 事件綁定（隱私模糊、期間、市場、幣別、月份翻頁）
  var privBtn = document.getElementById("pf-privacy-btn");
  if (privBtn) {
    privBtn.addEventListener("click", function() {
      pfPrivacyOn = !pfPrivacyOn;
      try { localStorage.setItem(LS_PF_PRIVACY_KEY, pfPrivacyOn ? "1" : "0"); } catch (e) {}
      applyPrivacyState();
    });
  }
  var rangeEl = document.getElementById("pf-range-tabs");
  if (rangeEl) {
    rangeEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-pf-range]");
      if (!b) return;
      pfRange = b.getAttribute("data-pf-range");
      rangeEl.querySelectorAll("button[data-pf-range]").forEach(function(x) { x.classList.toggle("primary", x === b); });
      renderM5AnalyticsAndCalendar();
    });
  }
  var mktEl = document.getElementById("pf-market-tabs");
  if (mktEl) {
    mktEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-pf-mkt]");
      if (!b) return;
      pfMktFilter = b.getAttribute("data-pf-mkt");
      mktEl.querySelectorAll("button[data-pf-mkt]").forEach(function(x) { x.classList.toggle("primary", x === b); });
      renderM5AnalyticsAndCalendar();
    });
  }
  var ccyEl = document.getElementById("pf-currency-tabs");
  if (ccyEl) {
    ccyEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-pf-ccy]");
      if (!b) return;
      pfCurrency = b.getAttribute("data-pf-ccy");
      ccyEl.querySelectorAll("button[data-pf-ccy]").forEach(function(x) { x.classList.toggle("primary", x === b); });
      renderM5AnalyticsAndCalendar();
    });
  }
  var calPrev = document.getElementById("cal-prev-btn");
  var calNext = document.getElementById("cal-next-btn");
  if (calPrev) calPrev.addEventListener("click", function() {
    calMonth--; if (calMonth < 0) { calMonth = 11; calYear--; }
    renderM5AnalyticsAndCalendar();
  });
  if (calNext) calNext.addEventListener("click", function() {
    calMonth++; if (calMonth > 11) { calMonth = 0; calYear++; }
    renderM5AnalyticsAndCalendar();
  });

  // 包裝 renderPortfolioBook，讓每次增刪持股或切換購買者都同步刷新 M5 與日曆
  var _origRenderPortfolioBook = (typeof renderPortfolioBook === "function") ? renderPortfolioBook : null;
  if (_origRenderPortfolioBook) {
    renderPortfolioBook = function() {
      _origRenderPortfolioBook();
      renderM5AnalyticsAndCalendar();
    };
  }
"""
