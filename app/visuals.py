"""Chuẩn bị dữ liệu trực quan hóa cho G1: Mimic, Heatmap độ lệch, Cửa sổ vận hành và Sankey."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import analytics as A
from . import state as S

# Ánh xạ minh họa các tag chủ chốt lên 6 khối công nghệ (cần kỹ sư đối chiếu PFD)
MIMIC_UNITS = [
    {
        "id": "r06101",
        "name": "R06101",
        "subtitle": "Tổng hợp cao áp",
        "tags": ["06FIC1006", "06FFI1006", "06PI1018", "06TI1015"],
    },
    {
        "id": "e06101",
        "name": "E06101",
        "subtitle": "Stripper cao áp",
        "tags": ["06TI1017", "06FI1013", "06LIC1011", "06PIC1020"],
    },
    {
        "id": "thu_hoi",
        "name": "Trung áp / Thấp áp",
        "subtitle": "Phân hủy & Thu hồi",
        "tags": ["06PI1024", "06TIC1043", "06AI1103E", "06LIC1015"],
    },
    {
        "id": "co_dac",
        "name": "Cô đặc",
        "subtitle": "Dịch urê & Thủy phân",
        "tags": ["06FI1057", "06TI1061", "06FI1113", "06TI1071"],
    },
    {
        "id": "g07601",
        "name": "G07601",
        "subtitle": "Tạo hạt tầng sôi",
        "tags": ["07FI2601", "07PDI2603", "07TI2605", "07FIC2646"],
    },
    {
        "id": "san_pham",
        "name": "Sàng / Cân SP",
        "subtitle": "Thành phẩm & Phụ trợ",
        "tags": ["07WI2631", "07WI2621A", "07LIC2622", "07PI2504"],
    },
]

HEATMAP_TAGS = [
    "06FIC1006", "06FFI1006", "06PI1018", "06TI1015",
    "06TI1017", "06FI1013", "06LIC1011",
    "06PI1024", "06AI1103E", "06FI1057", "06TI1071",
    "07FI2601", "07PDI2602", "07PDI2603", "07TI2605",
    "07FIC2646", "07LIC2622", "07WI2631",
]


def _safe_float(v):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return float(v)


def _tag_severity(v: float | None, meta: dict, z: float | None = None) -> str:
    """Quy ước màu: normal (xám), watch (vàng), high (cam), critical (đỏ)."""
    if v is None:
        return "normal"
    lo, hi = meta.get("lo"), meta.get("hi")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        return "high"
    if z is not None and abs(z) >= 2.5:
        return "watch"
    return "normal"


def _max_sev(levels: list[str]) -> str:
    rank = {"normal": 0, "watch": 1, "high": 2, "critical": 3}
    best = "normal"
    for lv in levels:
        if rank.get(lv, 0) > rank[best]:
            best = lv
    return best


def build_visuals(ds: A.Dataset, tags_cfg: dict, alarms: list[A.Alarm]) -> dict:
    df = ds.proc
    meta = {t["tag"]: t for t in tags_cfg["tags"]}
    run = A.running_mask(df, tags_cfg["rules"]["running_co2_nm3h"])
    steady = S.steady_mask(df, running_thr=tags_cfg["rules"]["running_co2_nm3h"])
    ref_mask = steady if steady.sum() >= 6 else (run if run.any() else pd.Series(True, index=df.index))

    times = [t.strftime("%d/%m %Hh") for t in df.index]

    # Tính thống kê tham chiếu (trên vùng Ổn định) cho từng tag
    ref_stats: dict[str, tuple[float, float, float, float]] = {}
    for col in df.columns:
        s_ref = df.loc[ref_mask, col].dropna()
        if len(s_ref) >= 2:
            med = float(s_ref.median())
            sd = float(s_ref.std())
            p10 = float(s_ref.quantile(0.10))
            p90 = float(s_ref.quantile(0.90))
            ref_stats[col] = (med, sd, p10, p90)

    # Kiểm tra cảnh báo Khẩn để nâng mức khối thiết bị
    has_stop_critical = any(a.level == "Khẩn" and "Xưởng không chạy" in a.text for a in alarms)
    acid_critical = any(a.level == "Khẩn" and "acid" in a.text.lower() for a in alarms)
    hp_pump_critical = any(a.level == "Khẩn" and ("nh₃" in a.text.lower() or "carbamate" in a.text.lower()) for a in alarms)

    # 1. Mimic
    mimic_units = []
    for u in MIMIC_UNITS:
        tag_items = []
        sevs = []
        for t in u["tags"]:
            if t not in df.columns:
                continue
            m = meta.get(t, {})
            v = _safe_float(df[t].iloc[-1]) if len(df) else None
            z = None
            if v is not None and t in ref_stats:
                med, sd, _, _ = ref_stats[t]
                if sd > 1e-9:
                    z = (v - med) / sd
            sv = _tag_severity(v, m, z)
            sevs.append(sv)
            tag_items.append({
                "tag": t,
                "desc": m.get("desc", t),
                "unit": m.get("unit", ""),
                "v": v,
                "lo": m.get("lo"),
                "hi": m.get("hi"),
                "severity": sv,
                "series": [_safe_float(x) for x in df[t].tolist()],
            })
        unit_sev = _max_sev(sevs)
        if has_stop_critical and u["id"] == "r06101":
            unit_sev = "critical"
        if hp_pump_critical and u["id"] == "r06101":
            unit_sev = "critical"
        if acid_critical and u["id"] == "g07601":
            unit_sev = "critical"
        mimic_units.append({
            "id": u["id"],
            "name": u["name"],
            "subtitle": u["subtitle"],
            "severity": unit_sev,
            "tags": tag_items,
        })

    # 2. Heatmap độ lệch chuẩn hóa
    hm_tags = [t for t in HEATMAP_TAGS if t in df.columns]
    hm_labels = [f"{t} {meta.get(t, {}).get('desc', '')}" for t in hm_tags]
    hm_data = []  # [x_idx, y_idx, z_clamped]
    for yi, t in enumerate(hm_tags):
        med, sd, _, _ = ref_stats.get(t, (float("nan"), 0.0, float("nan"), float("nan")))
        vals = df[t].tolist()
        for xi, v in enumerate(vals):
            vf = _safe_float(v)
            if vf is None or math.isnan(med) or sd <= 1e-9:
                hm_data.append([xi, yi, None])
            else:
                z = max(-4.0, min(4.0, (vf - med) / sd))
                hm_data.append([xi, yi, round(z, 2)])

    # 3. Cửa sổ vận hành (cho tất cả tag có lo hoặc hi)
    windows = []
    for t_cfg in tags_cfg["tags"]:
        t = t_cfg["tag"]
        if t not in df.columns or ("lo" not in t_cfg and "hi" not in t_cfg):
            continue
        v = _safe_float(df[t].iloc[-1]) if len(df) else None
        med, sd, p10, p90 = ref_stats.get(t, (None, None, None, None))
        z = (v - med) / sd if (v is not None and med is not None and sd and sd > 1e-9) else None
        windows.append({
            "tag": t,
            "desc": t_cfg["desc"],
            "unit": t_cfg["unit"],
            "v": v,
            "lo": t_cfg.get("lo"),
            "hi": t_cfg.get("hi"),
            "p10": _safe_float(p10),
            "p90": _safe_float(p90),
            "severity": _tag_severity(v, t_cfg, z),
        })

    # 4. Sankey cân bằng vật chất
    melt = ds.lab.get("melt.urea")
    mu = float(melt.iloc[-1]) if melt is not None and len(melt) else 96.0
    sankey = {"nodes": [], "links": [], "melt_urea_pct": mu}
    if run.any() and "06FIC1006" in df.columns:
        co2 = float(df.loc[run, "06FIC1006"].mean())
        theo = co2 / A.NM3_KMOL * A.M_UREA / 1000.0
        melt_tph = float(df.loc[run, "06FI1057"].mean()) / 1000.0 if "06FI1057" in df.columns else theo
        urea_in_melt = melt_tph * mu / 100.0
        prod = float(df.loc[run, "07WI2631"].mean()) if "07WI2631" in df.columns else urea_in_melt

        loss_synth = max(0.0, theo - urea_in_melt)
        loss_gran = max(0.0, urea_in_melt - prod)

        nodes = [
            {"name": "Urê lý thuyết (CO₂)"},
            {"name": "Urê trong dịch (06FI1057)"},
            {"name": "Sản phẩm (07WI2631)"},
        ]
        links = [
            {"source": "Urê lý thuyết (CO₂)", "target": "Urê trong dịch (06FI1057)", "value": round(min(theo, urea_in_melt), 2)},
            {"source": "Urê trong dịch (06FI1057)", "target": "Sản phẩm (07WI2631)", "value": round(min(urea_in_melt, prod), 2)},
        ]
        if loss_synth > 0.1:
            nodes.append({"name": "Chênh lệch tổng hợp/cô đặc"})
            links.append({"source": "Urê lý thuyết (CO₂)", "target": "Chênh lệch tổng hợp/cô đặc", "value": round(loss_synth, 2)})
        if loss_gran > 0.1:
            nodes.append({"name": "Tổn thất/chênh lệch tạo hạt"})
            links.append({"source": "Urê trong dịch (06FI1057)", "target": "Tổn thất/chênh lệch tạo hạt", "value": round(loss_gran, 2)})
        sankey = {"nodes": nodes, "links": links, "melt_urea_pct": round(mu, 2)}

    return {
        "times": times,
        "mimic": mimic_units,
        "heatmap": {"tags": hm_labels, "times": times, "data": hm_data},
        "windows": windows,
        "sankey": sankey,
    }
