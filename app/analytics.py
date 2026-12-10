"""Tính toán KPI, cân bằng vật chất, phát hiện sự kiện và cảnh báo."""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

def _vn(v):
    from .docbuilder import fmt
    return fmt(v)


M_UREA, M_NH3, M_CO2, M_H2O, NM3_KMOL = 60.06, 17.03, 44.01, 18.015, 22.414


# ---------------------------------------------------------------- tải dữ liệu
@dataclass
class Dataset:
    start: dt.datetime
    end: dt.datetime
    proc: pd.DataFrame                    # trung bình giờ các tag quá trình
    motors: pd.DataFrame                  # trạng thái động cơ (trung bình giờ, 2 = chạy cả giờ)
    lab: dict[str, pd.Series] = field(default_factory=dict)


def load(pi, cfg_tags: dict, start: dt.datetime, end: dt.datetime, interval="1h") -> Dataset:
    tags = [t["tag"] for t in cfg_tags["tags"]]
    start = start.replace(minute=0, second=0, microsecond=0)
    proc = pi.summary(tags, start, end, interval)
    motors = pi.summary([m["tag"] for m in cfg_tags["motors"]], start, end, interval)
    lab = {}
    for grp in ("reactor_out", "carbamate", "melt", "product"):
        for k, tag in cfg_tags["lab"][grp].items():
            lab[f"{grp}.{k}"] = pi.recorded(tag, start - dt.timedelta(days=14), end)
    return Dataset(start, end, proc, motors, lab)


# ---------------------------------------------------------------- KPI dẫn xuất
def derived(df: pd.DataFrame) -> pd.DataFrame:
    """Các chỉ số tính từ tag quá trình, theo từng dòng thời gian."""
    co2 = df.get("06FIC1006")
    out = pd.DataFrame(index=df.index)
    if co2 is not None:
        co2_kmol = co2 / NM3_KMOL
        out["Urê lý thuyết từ CO₂ (t/h)"] = co2_kmol * M_UREA / 1000
        if "07WI2631" in df:
            out["Hiệu suất CO₂ → sản phẩm (%)"] = 100 * df["07WI2631"] / out["Urê lý thuyết từ CO₂ (t/h)"]
        if "06FI1013" in df:
            out["Hơi stripper / CO₂ (kg/Nm³)"] = df["06FI1013"] / co2
        out["Tải CO₂ (Nm³/h)"] = co2
    if {"07FI2601", "06FI1057"} <= set(df):
        out["07FI2601 / 06FI1057 (%)"] = 100 * df["07FI2601"] / df["06FI1057"]
    if {"07WI2631", "06FI1057"} <= set(df):
        out["Sản phẩm / dịch urê (%)"] = 100 * df["07WI2631"] * 1000 / df["06FI1057"]
    return out.replace([np.inf, -np.inf], np.nan)


def reactor_from_lab(urea, nh3, co2, h2o) -> dict:
    """N/C, H/C (mol, tính về nguyên liệu ban đầu) và độ chuyển hóa CO₂ từ % khối lượng dòng ra reactor."""
    u, a, c, w = urea / M_UREA, nh3 / M_NH3, co2 / M_CO2, h2o / M_H2O
    ct = c + u
    return {"N/C": (a + 2 * u) / ct, "H/C": (w - u) / ct, "Chuyển hóa CO₂ (%)": 100 * u / ct}


def lab_table(lab: dict[str, pd.Series]) -> pd.DataFrame:
    """Bảng mẫu ra reactor kèm N/C, H/C, chuyển hóa."""
    keys = ["reactor_out.urea", "reactor_out.nh3", "reactor_out.co2", "reactor_out.h2o"]
    if not all(k in lab and len(lab[k]) for k in keys):
        return pd.DataFrame()
    df = pd.concat([lab[k].rename(k.split(".")[1]) for k in keys], axis=1).dropna()
    rows = []
    for ts, r in df.iterrows():
        x = reactor_from_lab(r.urea, r.nh3, r.co2, r.h2o)
        rows.append({"Thời điểm": ts, "Urê %": r.urea, "NH₃ %": r.nh3, "CO₂ %": r.co2, "H₂O %": r.h2o, **x})
    return pd.DataFrame(rows)


def carbamate_table(lab) -> pd.DataFrame:
    keys = ["carbamate.nh3", "carbamate.co2", "carbamate.h2o"]
    if not all(k in lab and len(lab[k]) for k in keys):
        return pd.DataFrame()
    df = pd.concat([lab[k].rename(k.split(".")[1]) for k in keys], axis=1).dropna()
    return pd.DataFrame([{"Thời điểm": ts, "NH₃ %": r.nh3, "CO₂ %": r.co2, "H₂O %": r.h2o,
                          "N/C": (r.nh3 / M_NH3) / (r.co2 / M_CO2), "H/C": (r.h2o / M_H2O) / (r.co2 / M_CO2)}
                         for ts, r in df.iterrows()])


# ---------------------------------------------------------------- vận hành / sự kiện
def running_mask(df: pd.DataFrame, threshold: float) -> pd.Series:
    return df.get("06FIC1006", pd.Series(index=df.index, dtype=float)).fillna(0) > threshold


@dataclass
class Event:
    time: dt.datetime
    kind: str
    text: str
    value: str = ""


def detect_events(pi, start, end, threshold=20000) -> list[Event]:
    """Mất CO₂ / CO₂ vào lại / có sản phẩm, đọc nội suy 2 phút."""
    df = pi.interpolated(["06FIC1006", "07WI2631"], start, end, "2m")
    ev: list[Event] = []
    if df.empty:
        return ev
    co2 = df["06FIC1006"].fillna(0)
    run = co2 > threshold
    low = co2 < 1000
    state = bool(run.iloc[0])
    for t in df.index[1:]:
        if state and low.loc[t]:
            prev = co2.loc[:t].iloc[-2]
            ev.append(Event(t, "trip", "Mất CO₂ vào R06101", f"06FIC1006 {prev:,.0f} → {co2.loc[t]:,.0f} Nm³/h"))
            state = False
        elif not state and co2.loc[t] > 1000 and not low.loc[t]:
            ev.append(Event(t, "restart", "CO₂ vào lại R06101", f"06FIC1006 → {co2.loc[t]:,.0f} Nm³/h"))
            state = True
    prod = df["07WI2631"].fillna(0)
    on = prod > 20
    for i in range(1, len(on)):
        if on.iloc[i] and not on.iloc[i - 1]:
            ev.append(Event(on.index[i], "product", "Có sản phẩm trên cân", f"07WI2631 → {prod.iloc[i]:,.0f} t/h"))
        if not on.iloc[i] and on.iloc[i - 1]:
            ev.append(Event(on.index[i], "product_stop", "Mất sản phẩm trên cân", f"07WI2631 → {prod.iloc[i]:,.0f} t/h"))
    return sorted(ev, key=lambda e: e.time)


def motor_changes(pi, tags: list[str], start, end) -> pd.DataFrame:
    """Các lần đổi trạng thái động cơ (2 = chạy, 0 = dừng) trong khoảng thời gian."""
    rows = []
    for t in tags:
        s = pi.recorded(t, start - dt.timedelta(hours=1), end)
        if s.empty:
            continue
        s = s.round()
        before = s[s.index < start]
        prev = before.iloc[-1] if len(before) else None
        for ts, v in s[s.index >= start].items():
            if prev is not None and v != prev:
                rows.append({"Thời điểm": ts, "Tag": t, "Từ": prev, "Sang": v,
                             "Diễn biến": "dừng" if v == 0 else ("chạy" if v == 2 else f"trạng thái {v:g}")})
            prev = v
    return pd.DataFrame(rows).sort_values("Thời điểm") if rows else pd.DataFrame(
        columns=["Thời điểm", "Tag", "Từ", "Sang", "Diễn biến"])


# ---------------------------------------------------------------- so sánh giai đoạn
def compare(df: pd.DataFrame, base_mask, periods: dict[str, pd.Series], meta: dict) -> pd.DataFrame:
    """Bảng so sánh trung bình: mốc so với các giai đoạn."""
    rows = []
    for tag in df.columns:
        b = df.loc[base_mask, tag].mean()
        r = {"Tag": tag, "Thông số": meta.get(tag, {}).get("desc", tag),
             "Đơn vị": meta.get(tag, {}).get("unit", ""), "Mốc": b}
        last = None
        for name, m in periods.items():
            last = df.loc[m, tag].mean()
            r[name] = last
        r["Thay đổi"] = _delta(b, last, meta.get(tag, {}).get("unit", ""))
        rows.append(r)
    return pd.DataFrame(rows)


def _delta(b, x, unit):
    if b is None or x is None or any(map(lambda v: v is None or (isinstance(v, float) and math.isnan(v)), [b, x])):
        return ""
    if unit in ("°C", "%"):
        return f"{x - b:+.1f} {'°C' if unit == '°C' else 'điểm'}"
    if b == 0:
        return ""
    return f"{100 * (x - b) / abs(b):+.1f} %"


# ---------------------------------------------------------------- cảnh báo
@dataclass
class Alarm:
    level: str        # "Khẩn", "Cao", "Theo dõi"
    area: str
    text: str
    since: dt.datetime | None = None


def alarms(pi, cfg_tags: dict, end: dt.datetime) -> list[Alarm]:
    """Quét bất thường cho 24 giờ gần nhất so với 7 ngày ổn định trước đó."""
    rules = cfg_tags["rules"]
    meta = {t["tag"]: t for t in cfg_tags["tags"]}
    gname = cfg_tags.get("groups", {})
    start = end - dt.timedelta(days=8)
    ds = load(pi, cfg_tags, start, end)
    df, motors = ds.proc, ds.motors
    run = running_mask(df, rules["running_co2_nm3h"])
    recent = df.index >= end - dt.timedelta(hours=24)
    last = df.index >= end - dt.timedelta(hours=2)
    out: list[Alarm] = []
    if not run[last].any():
        out.append(Alarm("Khẩn", "Tổng hợp", "Xưởng không chạy: CO₂ vào R06101 dưới ngưỡng trong 2 giờ gần nhất"))
        return out

    # 1. Cặp bơm cùng dừng
    for p in rules["pump_pairs"]:
        a, b = p["a"], p["b"]
        if a in motors and b in motors:
            both_off = (motors[a].fillna(0) < 0.5) & (motors[b].fillna(0) < 0.5) & run
            if both_off[last].all():
                since = _since(pi, [a, b], end)
                out.append(Alarm("Khẩn", "Thiết bị", f"{p['desc']}: cả hai bơm đang dừng khi xưởng chạy", since))

    # 2. Giới hạn vận hành
    for tag, m in meta.items():
        if tag not in df:
            continue
        v = df.loc[last & run, tag].mean()
        if math.isnan(v):
            continue
        if "lo" in m and v < m["lo"]:
            out.append(Alarm("Cao", gname.get(m["group"], m["group"]), f"{tag} {m['desc']} = {_vn(v)} {m['unit']}, dưới giới hạn {_vn(m['lo'])}"))
        if "hi" in m and v > m["hi"]:
            out.append(Alarm("Cao", gname.get(m["group"], m["group"]), f"{tag} {m['desc']} = {_vn(v)} {m['unit']}, trên giới hạn {_vn(m['hi'])}"))

    # 3. Cặp đồng hồ lệch
    for p in rules["meter_pairs"]:
        a, b = p["a"], p["b"]
        if a in df and b in df:
            r = (df.loc[recent & run, a] / df.loc[recent & run, b]).mean()
            if not math.isnan(r) and abs(r - p["ref"]) > p["tol"]:
                out.append(Alarm("Cao", "Đo lường", f"{p['desc']}: tỷ lệ {r:.0%} so với mốc {p['ref']:.0%} – kiểm tra đồng hồ"))

    # 4. Thay đổi bất thường so với 7 ngày trước (|z| > 4 và lệch > 3 %)
    base = (~recent) & run
    for tag in df.columns:
        if base.sum() < 24:
            break
        mu, sd = df.loc[base, tag].mean(), df.loc[base, tag].std()
        v = df.loc[recent & run, tag].mean()
        if any(map(math.isnan, [mu, sd, v])) or sd == 0 or mu == 0:
            continue
        z = (v - mu) / sd
        if abs(z) > 4 and abs(v - mu) / abs(mu) > 0.03:
            m = meta.get(tag, {})
            out.append(Alarm("Theo dõi", gname.get(m.get("group", ""), ""),
                             f"{tag} {m.get('desc', '')}: 24 giờ qua {_vn(v)} so với {_vn(mu)} {m.get('unit', '')} (7 ngày trước)"))

    # 5. Chất lượng
    lim = cfg_tags["lab"]["limits"]
    chk = [("product.moisture", "moisture_max", ">", "Ẩm sản phẩm", "%"),
           ("product.nitrogen", "nitrogen_min", "<", "N tổng sản phẩm", "%"),
           ("product.biuret", "biuret_max", ">", "Biuret sản phẩm", "%"),
           ("product.size_2_4_5", "size_2_4_5_min", "<", "Cỡ hạt 2–4,5 mm", "%"),
           ("melt.urea", "melt_urea_min", "<", "Urê trong dịch sang tạo hạt", "%")]
    for key, lk, op, name, u in chk:
        s = ds.lab.get(key)
        if s is None or s.empty or lk not in lim:
            continue
        v, ts = s.iloc[-1], s.index[-1]
        if (op == ">" and v > lim[lk]) or (op == "<" and v < lim[lk]):
            out.append(Alarm("Cao", "Chất lượng", f"{name} {v:g} {u} (mẫu {ts:%d/%m %H:%M}), giới hạn {lim[lk]:g}"))
    order = {"Khẩn": 0, "Cao": 1, "Theo dõi": 2}
    return sorted(out, key=lambda a: order[a.level])


def _since(pi, tags, end):
    t0 = None
    for t in tags:
        s = pi.recorded(t, end - dt.timedelta(days=7), end)
        if len(s):
            on = s[s > 0.5]
            last_on = on.index[-1] if len(on) else None
            if last_on is not None:
                after = s[s.index > last_on]
                tt = after.index[0] if len(after) else None
                if tt and (t0 is None or tt > t0):
                    t0 = tt
    return t0


# ---------------------------------------------------------------- cân bằng vật chất
def mass_balance(df: pd.DataFrame, melt_urea_pct: float | None) -> pd.DataFrame:
    """Đối chiếu CO₂ → urê lý thuyết, dịch urê (06FI1057 × nồng độ), cân sản phẩm."""
    rows = []
    co2 = df["06FIC1006"].mean()
    theo = co2 / NM3_KMOL * M_UREA / 1000
    rows.append(("Urê lý thuyết từ CO₂ 06FIC1006", theo, 100.0))
    if "06FI1057" in df:
        melt = df["06FI1057"].mean() / 1000
        rows.append(("Dịch urê sang tạo hạt 06FI1057 (t/h dịch)", melt, None))
        if melt_urea_pct:
            rows.append((f"  → urê trong dịch (× {melt_urea_pct:.2f} %)", melt * melt_urea_pct / 100,
                         100 * melt * melt_urea_pct / 100 / theo))
    if "07FI2601" in df:
        rows.append(("Dịch urê vào G07601 07FI2601 (t/h dịch)", df["07FI2601"].mean() / 1000, None))
    if "07WI2631" in df:
        p = df["07WI2631"].mean()
        rows.append(("Sản phẩm 07WI2631", p, 100 * p / theo))
    return pd.DataFrame(rows, columns=["Dòng", "t/h", "% so với lý thuyết"])


# ---------------------------------------------------------------- gợi ý điểm đặt (tham khảo)
def suggestions(lab_df: pd.DataFrame, comp: pd.DataFrame | None = None) -> list[str]:
    """Gợi ý dạng quy tắc, chỉ để tham khảo – kỹ sư công nghệ quyết định."""
    out = []
    if not lab_df.empty:
        last = lab_df.iloc[-1]
        if last["N/C"] < 3.0:
            out.append(f"N/C ra reactor {last['N/C']:.2f} (mẫu {last['Thời điểm']:%d/%m}) thấp hơn 3,0: xem xét nâng 06FFI1006 "
                       "thêm 0,02 – 0,03 và lấy mẫu xác nhận sau 4 giờ.")
        if last["H/C"] > 0.75:
            out.append(f"H/C ra reactor {last['H/C']:.2f} cao: kiểm tra lượng nước hồi lưu carbamate từ cụm trung áp.")
        if len(lab_df) >= 2 and lab_df["Chuyển hóa CO₂ (%)"].iloc[-1] < lab_df["Chuyển hóa CO₂ (%)"].iloc[:-1].mean() - 1:
            out.append("Độ chuyển hóa CO₂ giảm hơn 1 điểm so với các mẫu trước: lấy thêm mẫu 06-AP-0004 và 06-AP-0007.")
    return out
