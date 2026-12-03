from __future__ import annotations
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse
import yaml
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.price import fetch_latest_close_map
from radar.fetchers.registry import SecurityRegistry
from radar.main import run_daily_radar
from radar.portfolio_store import (
    load_holdings,
    load_portfolio_book,
    normalize_dividend_record,
    normalize_holding_lot,
    normalize_realized_trade,
    save_holdings,
    save_portfolio_book,
)
from radar.watchlist_store import load_watchlist, normalize_watchlist_item, save_watchlist


class _ScanState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.last_error: Optional[str] = None


def _latest_html_report(project_root: Path) -> Optional[Path]:
    reports_dir = project_root / "outputs" / "reports"
    if not reports_dir.exists():
        return None
    files = sorted(reports_dir.glob("StockRadar_*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def start_web_console(project_root: Path, open_browser: bool = True) -> None:
    cfg = yaml.safe_load((project_root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    web_cfg = cfg.get("web_server", {})
    pf_cfg = cfg.get("portfolio", {})
    host = str(web_cfg.get("host", "127.0.0.1"))
    port = int(web_cfg.get("port", 8765))
    default_disc = float(pf_cfg.get("default_fee_discount", 0.6))

    wl_path = project_root / "config" / "watchlist.yaml"
    holdings_path = project_root / "config" / "holdings.yaml"
    cache_dir = cfg.get("paths", {}).get("local_cache_dir", r"D:\strata_cache\tw_stock_radar")
    registry = SecurityRegistry(cache=LocalDiskCache(cache_dir))
    scan_state = _ScanState()

    class RadarHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, obj: Any) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                latest = _latest_html_report(project_root)
                if latest is None:
                    html_bytes = (
                        "<html><meta charset='utf-8'><body style='background:#09090b;color:#f4f4f5;font-family:sans-serif;padding:40px;'>"
                        "<h2>尚未產出任何日報</h2><p>請先執行 <code>run_daily_no_ai.bat</code> 或 <code>run_daily_radar.bat</code>，再重新整理此頁面。</p>"
                        "</body></html>"
                    ).encode("utf-8")
                else:
                    html_bytes = latest.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if path == "/api/lookup":
                qs = parse_qs(parsed.query)
                code = (qs.get("code") or [""])[0]
                info = registry.lookup(code)
                if info is not None:
                    self._send_json(200, {"ok": True, "info": info.model_dump()})
                else:
                    self._send_json(404, {"ok": False, "error": f"主檔查無代號 {code}"})
                return

            if path == "/api/quote":
                qs = parse_qs(parsed.query)
                code = (qs.get("code") or [""])[0].strip().upper().removesuffix(".TWO").removesuffix(".TW")
                info = registry.lookup(code)
                market = info.market if info else ("TWO" if (qs.get("market") or ["TW"])[0].upper() == "TWO" else "TW")
                price_map = fetch_latest_close_map([(code, market)])
                if code in price_map:
                    p, dt = price_map[code]
                    self._send_json(200, {
                        "ok": True,
                        "code": code,
                        "price": p,
                        "date": dt,
                        "name": info.name if info else code,
                        "market": market,
                        "security_type": info.security_type if info else ("etf" if code.startswith("00") else "stock"),
                    })
                else:
                    self._send_json(404, {"ok": False, "error": f"查無 {code}.{market} 最新報價"})
                return

            if path == "/api/watchlist":
                items = load_watchlist(wl_path)
                self._send_json(200, {"ok": True, "watchlist": [i.model_dump() for i in items]})
                return

            if path == "/api/holdings":
                lots, realized, divs = load_portfolio_book(holdings_path, default_fee_discount=default_disc)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "holdings": [l.model_dump() for l in lots],
                        "realized_trades": [t.model_dump() for t in realized],
                        "dividends": [d.model_dump() for d in divs],
                    },
                )
                return

            if path == "/api/scan/status":
                with scan_state.lock:
                    self._send_json(200, {"running": scan_state.running, "last_error": scan_state.last_error})
                return

            if path == "/api/export/dsa-bridge":
                latest_bridge = project_root / "outputs" / "exports" / "radar_screener_latest.json"
                if latest_bridge.exists():
                    try:
                        self._send_json(200, json.loads(latest_bridge.read_text(encoding="utf-8")))
                        return
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": f"讀取最新比對快照失敗: {exc}"})
                        return
                self._send_json(404, {"ok": False, "error": "尚未產出 radar_screener_latest.json，請先執行雷達掃描"})
                return

            self.send_error(404, "Not Found")

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            try:
                body = json.loads(raw)
            except Exception:
                self._send_json(400, {"ok": False, "error": "無效的 JSON 請求"})
                return

            if path == "/api/watchlist/reconcile":
                try:
                    raw_list = body.get("watchlist", [])
                    items = [normalize_watchlist_item(r) for r in raw_list]
                    fixed, notes = registry.reconcile_watchlist(items)
                    self._send_json(200, {"ok": True, "watchlist": [i.model_dump() for i in fixed], "notes": notes})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/watchlist":
                try:
                    raw_list = body.get("watchlist", [])
                    items = [normalize_watchlist_item(r) for r in raw_list]
                    fixed, notes = registry.reconcile_watchlist(items)
                    saved = save_watchlist(wl_path, fixed)
                    self._send_json(200, {"ok": True, "count": len(saved), "watchlist": [i.model_dump() for i in saved], "notes": notes})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/holdings":
                try:
                    raw_lots = body.get("holdings", [])
                    enriched = []
                    for r in raw_lots:
                        if isinstance(r, dict):
                            info = registry.lookup(str(r.get("code") or ""))
                            if info is not None:
                                r = dict(r)
                                r["name"] = info.name
                                r["market"] = info.market
                            enriched.append(r)
                    _, existing_rz, existing_dv = load_portfolio_book(holdings_path, default_fee_discount=default_disc)
                    norm_lots = [normalize_holding_lot(x, default_fee_discount=default_disc) for x in enriched]
                    if "realized_trades" in body and isinstance(body.get("realized_trades"), list):
                        norm_rz = [
                            normalize_realized_trade(x, default_fee_discount=default_disc)
                            for x in body.get("realized_trades", [])
                            if isinstance(x, dict)
                        ]
                    else:
                        norm_rz = existing_rz
                    if "dividends" in body and isinstance(body.get("dividends"), list):
                        norm_dv = [
                            normalize_dividend_record(x)
                            for x in body.get("dividends", [])
                            if isinstance(x, dict)
                        ]
                    else:
                        norm_dv = existing_dv
                    save_portfolio_book(holdings_path, norm_lots, realized_trades=norm_rz, dividends=norm_dv)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "count": len(norm_lots),
                            "holdings": [l.model_dump() for l in norm_lots],
                            "realized_trades": [t.model_dump() for t in norm_rz],
                            "dividends": [d.model_dump() for d in norm_dv],
                        },
                    )
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/scan":
                use_ai = bool(body.get("use_ai", False))
                with scan_state.lock:
                    if scan_state.running:
                        self._send_json(409, {"ok": False, "error": "已有掃描任務正在執行中"})
                        return
                    scan_state.running = True
                    scan_state.last_error = None

                def _worker() -> None:
                    try:
                        run_daily_radar(project_root, use_ai=use_ai, open_browser=False)
                    except Exception as exc:
                        with scan_state.lock:
                            scan_state.last_error = str(exc)
                    finally:
                        with scan_state.lock:
                            scan_state.running = False

                threading.Thread(target=_worker, daemon=True).start()
                self._send_json(200, {"ok": True, "use_ai": use_ai})
                return

            self.send_error(404, "Not Found")

    url = f"http://{host}:{port}/"
    server = ThreadingHTTPServer((host, port), RadarHandler)
    print("=== 台股本地 AI 雷達互動控制台已啟動 ===")
    print(f"瀏覽器網址：{url}")
    print(f"自選股設定：{wl_path}")
    print(f"持股帳本檔：{holdings_path}")
    print("（支援自動查詢台股官方簡稱/現價、全市場績優初篩與持股即時損益試算；按 Ctrl+C 關閉）\n")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已安全關閉台股本地控制台。")
        server.server_close()


if __name__ == "__main__":
    start_web_console(Path(__file__).resolve().parents[2], open_browser=True)
