"""Đọc dữ liệu PI qua PI Web API (chỉ đọc).

Giao diện chung cho PIClient (dữ liệu thật) và MockPIClient (giả lập):
    summary(tags, start, end, interval="1h", kind="Average") -> DataFrame (index giờ VN, cột = tag)
    interpolated(tags, start, end, interval="10m")           -> DataFrame
    recorded(tag, start, end)                                -> Series
    current(tags)                                            -> dict tag -> giá trị
    search(pattern, max_count)                               -> list tên tag
Mọi thời gian vào/ra là giờ Việt Nam (naive datetime).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
import os
from typing import Iterable

import numpy as np
import pandas as pd
import requests

TZ_OFFSET = 7


def _iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S") + f"+{TZ_OFFSET:02d}:00"


def _to_local(ts: str) -> dt.datetime:
    t = pd.Timestamp(ts)
    if t.tzinfo is not None:
        t = t.tz_convert("UTC").tz_localize(None) + pd.Timedelta(hours=TZ_OFFSET)
    return t.to_pydatetime()


def _num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, dict) and "Value" in v:          # digital state
        if v.get("IsSystem") or str(v.get("Name", "")).lower() in (
                "bad", "i/o timeout", "comm fail", "no data", "shutdown", "scan off", "pt created", "calc failed"):
            return float("nan")                         # trạng thái lỗi hệ thống PI
        return _num(v["Value"])
    return float("nan")


class PIClient:
    def __init__(self, base_url: str, data_server: str, auth: str = "negotiate",
                 verify_ssl: bool = True, timeout_s: int = 60, tz_offset_h: int = 7):
        global TZ_OFFSET
        TZ_OFFSET = tz_offset_h
        self.base = base_url.rstrip("/")
        self.server = data_server
        self.timeout = timeout_s
        try:                     # dùng kho chứng chỉ của Windows (chứng chỉ nội bộ PVCFC)
            import truststore
            truststore.inject_into_ssl()
        except ImportError:
            pass
        self.s = requests.Session()
        self.s.verify = verify_ssl
        self.s.headers["X-Requested-With"] = "XMLHttpRequest"
        if auth == "negotiate":
            try:
                from requests_negotiate_sspi import HttpNegotiateAuth   # Windows
                self.s.auth = HttpNegotiateAuth()
            except ImportError:
                try:
                    from requests_kerberos import HTTPKerberosAuth, OPTIONAL
                    self.s.auth = HTTPKerberosAuth(mutual_authentication=OPTIONAL)
                except ImportError as e:
                    raise RuntimeError("Thiếu thư viện requests-negotiate-sspi (Windows).") from e
        elif auth == "ntlm":
            from requests_ntlm import HttpNtlmAuth
            self.s.auth = HttpNtlmAuth(os.environ["PI_USER"], os.environ["PI_PASSWORD"])
        self._webids: dict[str, str] = {}

    # ---------------- cơ sở ----------------
    def _get(self, endpoint: str, **params):
        url = endpoint if endpoint.startswith("http") else f"{self.base}/{endpoint.lstrip('/')}"
        r = self.s.get(url, params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def ping(self) -> bool:
        self._get(self.base + "/")
        return True

    def webid(self, tag: str) -> str | None:
        if tag not in self._webids:
            try:
                j = self._get("points", path=f"\\\\{self.server}\\{tag}", selectedFields="WebId")
                self._webids[tag] = j["WebId"]
            except requests.HTTPError:
                self._webids[tag] = None
        return self._webids[tag]

    def search(self, pattern: str, max_count: int = 5000) -> list[str]:
        ds = self._get("dataservers", selectedFields="Items.Name;Items.WebId")
        wid = next(i["WebId"] for i in ds["Items"] if i["Name"].upper() == self.server.upper())
        j = self._get(f"dataservers/{wid}/points", nameFilter=pattern, maxCount=max_count,
                      selectedFields="Items.Name")
        return [i["Name"] for i in j.get("Items", [])]

    # ---------------- dữ liệu ----------------
    def _streamset(self, endpoint: str, tags: Iterable[str], **params) -> dict[str, list]:
        tags = list(tags)
        ids = {t: self.webid(t) for t in tags}
        out: dict[str, list] = {t: [] for t in tags}
        valid = [t for t in tags if ids[t]]
        for i in range(0, len(valid), 20):
            chunk = valid[i:i + 20]
            q = "&".join(f"webId={ids[t]}" for t in chunk)
            url = f"{self.base}/streamsets/{endpoint}?{q}"
            j = self._get(url, **params)
            by_id = {ids[t]: t for t in chunk}
            for k, it in enumerate(j.get("Items", [])):
                t = by_id.get(it.get("WebId"), chunk[k])
                out[t] = it.get("Items", [])
        return out

    def summary(self, tags, start, end, interval="1h", kind="Average") -> pd.DataFrame:
        raw = self._streamset("summary", tags, startTime=_iso(start), endTime=_iso(end),
                              summaryType=kind, summaryDuration=interval,
                              calculationBasis="TimeWeighted",
                              selectedFields="Items.WebId;Items.Items.Value.Timestamp;Items.Items.Value.Value")
        cols = {}
        for t, items in raw.items():
            cols[t] = pd.Series({_to_local(x["Value"]["Timestamp"]): _num(x["Value"]["Value"]) for x in items},
                                dtype=float)
        return pd.DataFrame(cols).sort_index()

    def interpolated(self, tags, start, end, interval="10m") -> pd.DataFrame:
        raw = self._streamset("interpolated", tags, startTime=_iso(start), endTime=_iso(end),
                              interval=interval, selectedFields="Items.WebId;Items.Items.Timestamp;Items.Items.Value")
        cols = {t: pd.Series({_to_local(x["Timestamp"]): _num(x["Value"]) for x in items}, dtype=float)
                for t, items in raw.items()}
        return pd.DataFrame(cols).sort_index()

    def recorded(self, tag, start, end, max_count=10000) -> pd.Series:
        wid = self.webid(tag)
        if not wid:
            return pd.Series(dtype=float)
        j = self._get(f"streams/{wid}/recorded", startTime=_iso(start), endTime=_iso(end),
                      maxCount=max_count, selectedFields="Items.Timestamp;Items.Value")
        s = pd.Series({_to_local(x["Timestamp"]): _num(x["Value"]) for x in j.get("Items", [])}, dtype=float)
        return s.dropna().sort_index()

    def current(self, tags) -> dict[str, float]:
        raw = {}
        for t in tags:
            wid = self.webid(t)
            if not wid:
                raw[t] = float("nan")
                continue
            j = self._get(f"streams/{wid}/value", selectedFields="Timestamp;Value")
            raw[t] = _num(j.get("Value"))
        return raw


# ======================================================================
#  GIẢ LẬP – để chạy thử khi không ở trong mạng nhà máy.
#  Mô phỏng sự cố 27/11/2026 07:13 – chạy lại 28/11 03:13, 07FI2601 đo lệch sau khởi động,
#  bơm acid P07607B dừng 01/12 08:35. Số liệu nền lấy theo mức vận hành thực tế 22–27/11/2026.
# ======================================================================
_BASE = {  # tag: (trước sự cố, độ dao động, sau khởi động)
    "06FIC1006": (46180, 140, 45070), "06FFI1006": (2.785, 0.015, 2.80), "06FIC1003": (168.3, 1.1, 163.8),
    "06PI1018": (15.59, 0.01, 15.60), "06PDI1018": (1.068, 0.01, 1.083), "06TI1014": (147.3, 0.36, 147.6),
    "06TI1015": (189.6, 0.05, 189.8), "06TI1017": (202.4, 0.14, 202.5), "06TI1018": (190.8, 0.05, 190.6),
    "06FI1013": (75216, 376, 70714), "06PIC1020": (2.112, 0.008, 2.12), "06PIC1021": (14.51, 0.008, 14.51),
    "06TI1020": (96.7, 0.4, 100.1), "06LIC1011": (76.5, 0.2, 76.5), "06PI1024": (1.818, 0.01, 1.815),
    "06LIC1015": (31.0, 0.05, 45.0), "06FIC1010": (11.9, 0.11, 12.6), "06AI1103E": (4.9, 1.4, 2.5),
    "06TIC1043": (151.5, 0.15, 151.1), "06TIC1048": (37.1, 0.35, 37.0), "06TI1046": (114.3, 0.23, 113.8),
    "06TI1099": (121.1, 0.25, 120.5), "06TI1061": (78.3, 2.0, 80.5), "06FI1057": (124724, 680, 121700),
    "06FI1113": (8106, 420, 8350), "06TI1071": (227.9, 1.0, 232.9), "06FIC1016": (2828, 26, 2702),
    "07FI2601": (119031, 4900, 88560), "07WI2631": (119.9, 2.1, 116.6), "07FI2602": (99933, 800, 98730),
    "07PDI2602": (4.545, 0.05, 4.19), "07PDI2603": (4.718, 0.045, 4.31), "07PDI2604": (4.791, 0.024, 4.35),
    "07PDI2605": (4.822, 0.03, 4.50), "07TI2605": (118.3, 0.38, 114.6), "07TI2608": (96.1, 0.9, 92.4),
    "07LIC2622": (15.8, 3.1, 23.2), "07WI2621A": (99.5, 1.6, 105.5), "07FIC2646": (72.0, 4.0, 39.0),
    "07AI2642": (1184, 7.5, 1148), "07PI2504": (0.260, 0.002, 0.250),
}
_TRIP = dt.datetime(2026, 11, 27, 7, 13)
_RESTART = dt.datetime(2026, 11, 28, 3, 13)
_ACID_STOP = dt.datetime(2026, 12, 1, 8, 35)
_LAB = {
    "Ure.06-AP-0004": [(dt.datetime(2026, 11, 23, 13), dict(Urea=32.32, NH3=29.46, CO2=17.03, H2O=21.19)),
                       (dt.datetime(2026, 11, 25, 15), dict(Urea=31.73, NH3=29.68, CO2=17.20, H2O=21.39)),
                       (dt.datetime(2026, 11, 30, 14), dict(Urea=32.31, NH3=28.92, CO2=18.13, H2O=20.64))],
    "Ure.06-AP-0007": [(dt.datetime(2026, 11, 23, 13), dict(NH3=43.65, CO2=23.30, H2O=33.05)),
                       (dt.datetime(2026, 11, 30, 14), dict(NH3=42.74, CO2=24.72, H2O=32.54))],
    "Ure.06-AP-0020": [(dt.datetime(2026, 11, 23, 13), dict(Urea=96.92, H2O=1.78, Biuret=0.73)),
                       (dt.datetime(2026, 11, 30, 14), dict(Urea=94.90, H2O=3.74, Biuret=0.77))],
}


class MockPIClient:
    """Sinh dữ liệu giả lập có cùng giao diện với PIClient.

    Hỗ trợ mở rộng để kiểm thử:
    - drift: dict[tag, độ trôi mỗi giờ]
    - freeze: dict[tag, (start, end)] đóng băng giá trị trong khoảng thời gian
    - noise_scale: hệ số nhân độ nhiễu (mặc định 1.0)
    """

    def __init__(self, *a, drift: dict[str, float] | None = None,
                 freeze: dict[str, tuple[dt.datetime, dt.datetime]] | None = None,
                 noise_scale: float = 1.0, **k):
        self.drift = drift or {}
        self.freeze = freeze or {}
        self.noise_scale = float(noise_scale)

    def ping(self):
        return True

    def search(self, pattern, max_count=5000):
        import fnmatch
        names = list(_BASE) + ["06P06101A", "06P06101B", "06P06102A", "06P06102B", "07P07607A", "07P07607B",
                               "07P07201A", "07P07201B", "07B07601", "07B07602", "07B07603", "04P04301B"]
        return [n for n in names if fnmatch.fnmatch(n, pattern)][:max_count]

    @staticmethod
    def _rng(tag):
        return np.random.default_rng(int(hashlib.md5(tag.encode()).hexdigest()[:8], 16))

    def _value(self, tag: str, t: pd.DatetimeIndex) -> np.ndarray:
        tt = t.to_pydatetime()
        if tag in _BASE:
            b, sd, a = _BASE[tag]
            rng = self._rng(tag)
            noise = rng.normal(0, sd, len(t)) * 0.6 * self.noise_scale
            hrs = np.array([(x - _TRIP).total_seconds() / 3600 for x in tt])
            after = np.array([x >= _RESTART for x in tt])
            down = np.array([_TRIP <= x < _RESTART for x in tt])
            ramp = np.clip((hrs - 20) / 60, 0, 1)        # tăng tải ~60 giờ
            v = np.where(after, b + (a - b) * np.minimum(1, 0.3 + ramp), b) + noise
            if tag in ("06FIC1006", "06FIC1003", "06FI1057", "07FI2601", "07WI2631", "06FI1013", "07WI2621A"):
                load = np.where(after, 0.70 + 0.30 * ramp, 1.0)
                v = np.where(after, a * load, b) + noise
                v = np.where(down, 0.0, v)
            if tag == "06PI1018":
                v = np.where(down, 10.0, v)
            if tag == "07FIC2646":
                v = np.where(np.array([x >= _ACID_STOP for x in tt]), 0.2, v)
                v = np.where(down, 0.0, v)
            if tag in self.drift and len(t):
                t0_h = np.array([(x - tt[0]).total_seconds() / 3600 for x in tt])
                v = v + self.drift[tag] * t0_h
            if tag in self.freeze and len(t):
                f_start, f_end = self.freeze[tag]
                mask = np.array([f_start <= x <= f_end for x in tt])
                if mask.any():
                    first_idx = int(np.argmax(mask))
                    v = np.where(mask, v[first_idx], v)
            return v
        if tag.endswith(("P07607A", "06P06101A", "06P06102A", "07P07201B")):
            return np.zeros(len(t))
        if tag.endswith("P07607B"):
            return np.array([0 if (_TRIP <= x < _RESTART + dt.timedelta(hours=2) or x >= _ACID_STOP) else 2 for x in tt],
                            dtype=float)
        if len(tag) >= 3 and tag[2] in "PBMV":
            return np.array([0 if _TRIP <= x < _RESTART else 2 for x in tt], dtype=float)
        if tag.startswith("Ure."):
            return np.full(len(t), np.nan)
        return np.full(len(t), np.nan)

    def _grid(self, start, end, interval):
        return pd.date_range(start, end, freq=interval.replace("m", "min"), inclusive="left")

    def summary(self, tags, start, end, interval="1h", kind="Average"):
        idx = self._grid(start, end, interval)
        fine = pd.date_range(start, end, freq="5min", inclusive="left")
        out = {}
        for tag in tags:
            s = pd.Series(self._value(tag, fine), index=fine)
            out[tag] = s.resample(interval.replace("m", "min"), origin=start).mean().reindex(idx)
        return pd.DataFrame(out)

    def interpolated(self, tags, start, end, interval="10m"):
        idx = self._grid(start, end, interval)
        return pd.DataFrame({t: self._value(t, idx) for t in tags}, index=idx)

    def recorded(self, tag, start, end, max_count=10000):
        if tag.startswith("Ure."):
            pt, comp = tag[4:].rsplit(".", 1)
            rows = {ts: d.get(comp) for ts, d in _LAB.get("Ure." + pt, []) if start <= ts <= end and comp in d}
            return pd.Series(rows, dtype=float)
        idx = pd.date_range(start, end, freq="1min")
        s = pd.Series(self._value(tag, idx), index=idx)
        return s[s.diff().fillna(1) != 0]

    def current(self, tags):
        now = pd.DatetimeIndex([dt.datetime.now().replace(second=0, microsecond=0)])
        return {t: float(self._value(t, now)[0]) for t in tags}


class DetPIClient:
    """Client đọc PI qua EPMS REST API nội bộ (https://det.pvcfc.com.vn/pi).

    Đặc điểm API nội bộ (theo tài liệu PI_API.pdf):
    - Chỉ đọc (GET), không cần đăng nhập trong mạng nội bộ.
    - Tối đa 50 tag/lần gọi -> tự động chia lô 50 tag.
    - Thời gian truyền và nhận đều theo giờ Việt Nam (UTC+7), định dạng YYYY-MM-DD_HH:MM.
    - Endpoint /range trả dữ liệu ghi nhận (recorded), không nội suy -> tự resample trong Python.
    """

    def __init__(self, base_url: str = "https://det.pvcfc.com.vn/pi",
                 verify_ssl: bool = False, timeout_s: int = 60):
        self.base = base_url.rstrip("/")
        self.timeout = timeout_s
        self.s = requests.Session()
        self.s.verify = verify_ssl
        if not verify_ssl:
            requests.packages.urllib3.disable_warnings()

    @staticmethod
    def _fmt_dt(t: dt.datetime) -> str:
        return t.strftime("%Y-%m-%d_%H:%M")

    @staticmethod
    def _parse_val(item: dict) -> float:
        if not item.get("good", True):
            return np.nan
        v = item.get("value")
        if v is None:
            return np.nan
        try:
            return float(v)
        except (TypeError, ValueError):
            return np.nan

    def _get_json(self, path: str, params: dict | None = None) -> dict:
        r = self.s.get(f"{self.base}{path}", params=params or {}, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def ping(self) -> bool:
        try:
            j = self._get_json("/current/06FI1057")
            return bool(j.get("success", False))
        except Exception:
            return False

    def search(self, pattern: str, max_count: int = 5000) -> list[str]:
        return []

    def current(self, tags: list[str]) -> dict[str, float]:
        out: dict[str, float] = {t: np.nan for t in tags}
        for i in range(0, len(tags), 50):
            chunk = tags[i:i + 50]
            j = self._get_json("/current/" + ",".join(chunk))
            for item in j.get("data", []):
                tag = item.get("tag")
                if tag in out:
                    out[tag] = self._parse_val(item) if item.get("success", True) else np.nan
        return out

    def _fetch_range_raw(self, tags: list[str], start: dt.datetime, end: dt.datetime,
                         max_count: int = 150000) -> dict[str, pd.Series]:
        t_from, t_to = self._fmt_dt(start), self._fmt_dt(end)
        out: dict[str, pd.Series] = {}
        mc = min(int(max_count), 150000)
        for i in range(0, len(tags), 50):
            chunk = tags[i:i + 50]
            j = self._get_json(f"/range/{','.join(chunk)}/{t_from}/{t_to}", {"maxcount": mc})
            for entry in j.get("data", []):
                tag = entry.get("tag")
                if not tag:
                    continue
                items = entry.get("items") or entry.get("values") or []
                rows = {}
                for it in items:
                    ts = it.get("timestamp")
                    if not ts:
                        continue
                    try:
                        t_dt = pd.to_datetime(ts).tz_localize(None) if pd.to_datetime(ts).tzinfo else pd.to_datetime(ts)
                    except Exception:
                        continue
                    rows[t_dt] = self._parse_val(it)
                out[tag] = pd.Series(rows, dtype=float).sort_index() if rows else pd.Series(dtype=float)
        for t in tags:
            out.setdefault(t, pd.Series(dtype=float))
        return out

    def recorded(self, tag: str, start: dt.datetime, end: dt.datetime, max_count: int = 10000) -> pd.Series:
        return self._fetch_range_raw([tag], start, end, max_count=max_count).get(tag, pd.Series(dtype=float))

    def summary(self, tags: list[str], start: dt.datetime, end: dt.datetime,
                interval: str = "1h", kind: str = "Average") -> pd.DataFrame:
        freq = interval.replace("m", "min")
        idx = pd.date_range(start, end, freq=freq, inclusive="left")
        raw = self._fetch_range_raw(tags, start, end)
        out = {}
        for t in tags:
            s = raw.get(t, pd.Series(dtype=float))
            if s.empty:
                out[t] = pd.Series(np.nan, index=idx)
            else:
                res = s.resample(freq, origin=start)
                agg = res.min() if kind.lower() == "minimum" else (res.max() if kind.lower() == "maximum" else res.mean())
                out[t] = agg.reindex(idx)
        return pd.DataFrame(out, index=idx)

    def interpolated(self, tags: list[str], start: dt.datetime, end: dt.datetime,
                     interval: str = "10m") -> pd.DataFrame:
        freq = interval.replace("m", "min")
        idx = pd.date_range(start, end, freq=freq, inclusive="left")
        raw = self._fetch_range_raw(tags, start, end)
        out = {}
        for t in tags:
            s = raw.get(t, pd.Series(dtype=float))
            if s.empty:
                out[t] = pd.Series(np.nan, index=idx)
            else:
                combined = s.reindex(s.index.union(idx)).sort_index().interpolate(method="time", limit_direction="both")
                out[t] = combined.reindex(idx)
        return pd.DataFrame(out, index=idx)


def make_client(cfg: dict):
    p = cfg["pi"]
    if p.get("auth") == "mock" or os.environ.get("PI_MOCK") == "1":
        return MockPIClient()
    if p.get("auth") == "det":
        return DetPIClient(p.get("det_base_url", "https://det.pvcfc.com.vn/pi"),
                           p.get("verify_ssl", False), p.get("timeout_s", 60))
    return PIClient(p["base_url"], p["data_server"], p.get("auth", "negotiate"),
                    p.get("verify_ssl", True), p.get("timeout_s", 60), p.get("timezone_offset_h", 7))
