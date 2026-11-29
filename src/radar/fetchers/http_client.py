from __future__ import annotations
import ssl
import requests
from requests.adapters import HTTPAdapter


class LegacyCertAdapter(HTTPAdapter):
    """參考 twstock/proxy.py：僅放寬 Python 3.13+ VERIFY_X509_STRICT，解決 TWSE/TPEx 憑證相容問題而不關閉 SSL 驗證。"""

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        if hasattr(ssl, "VERIFY_X509_STRICT"):
            ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def create_tw_session() -> requests.Session:
    session = requests.Session()
    adapter = LegacyCertAdapter()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "Mozilla/5.0 TWStockRadar/5.0"})
    return session
