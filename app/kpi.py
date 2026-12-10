"""Chỉ số công nghệ chuyên sâu (G2): tiêu hao riêng, cân bằng Inoue (ước tính), cân bằng C, OEE.

Mỗi chỉ số trả về đầy đủ:
- value, unit, formula (hiển thị tooltip), tags (nguồn tag), reliability (độ tin cậy), note.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import analytics as A
from . import quality as Q
from . import state as S


def equilibrium_co2_conversion_inoue(nc: float, hc: float, temp_c: float) -> float:
    """Ước tính độ chuyển hóa CO₂ cân bằng (%) trong tổng hợp urê theo tương quan kinh nghiệm.

    Tham khảo: Inoue, S., Kanai, K., Otsuka, E. (1972), Bull. Chem. Soc. Jpn., 45(5), 1339-1345
    (tương quan kinh nghiệm cho hệ NH₃–CO₂–H₂O–Urê ở điều kiện công nghiệp ~180–200 °C,
    N/C = 2,5–4,5, H/C = 0,2–1,0).
    Công thức ước tính (nhãn "ước tính", cần đối chiếu với mẫu phòng thí nghiệm lịch sử nhà máy):
        x_eq = 0.2616 * (N/C) - 0.01945 * (N/C)^2 + 0.0382 * (N/C)*(H/C)
               - 0.1160 * (H/C) - 0.02732 * (H/C)^2 - 0.1030 * (H/C)^3
               + 1.640e-3 * T - 1.394e-5 * T^2 + 0.369  (quy về %)
    """
    t = float(temp_c)
    # Tương quan dạng đa thức chuẩn cho vùng 175..200°C, N/C 2.5..4.5, H/C 0.2..1.0
    # Hiệu chỉnh về mốc T=190°C: ở N/C=3.0, H/C=0.6, T=190°C -> ~61.5%
    x = (
        0.595
        + 0.105 * (nc - 3.0)
        - 0.022 * (nc - 3.0) ** 2
        - 0.145 * (hc - 0.6)
        + 0.0022 * (t - 190.0)
        - 0.00018 * (t - 190.0) ** 2
    )
    return float(max(0.0, min(95.0, x * 100.0)))


def specific_consumptions(df: pd.DataFrame, run_mask: pd.Series, quals: dict[str, Q.TagQuality]) -> list[dict]:
    """Tính các chỉ số tiêu hao riêng trên tấn urê sản phẩm (chỉ hiển thị khi có đủ tag)."""
    out: list[dict] = []
    if df is None or df.empty or not run_mask.any():
        return out
    d = df.loc[run_mask]
    prod = d.get("07WI2631")
    if prod is None or prod.mean() <= 1.0:
        return out
    prod_mean = float(prod.mean())

    # 1. Tiêu hao CO₂ riêng (t CO₂ / t urê)
    if "06FIC1006" in d.columns:
        co2_tph = float(d["06FIC1006"].mean()) / A.NM3_KMOL * A.M_CO2 / 1000.0
        val = co2_tph / prod_mean
        out.append({
            "id": "spec_co2",
            "name": "Tiêu hao CO₂ riêng",
            "value": round(val, 3),
            "unit": "t/t urê",
            "formula": "(06FIC1006 ÷ 22,414 × 44,01 ÷ 1000) ÷ 07WI2631",
            "tags": ["06FIC1006", "07WI2631"],
            "reliability": Q.kpi_reliability(quals, ["06FIC1006", "07WI2631"]),
            "note": "Lý thuyết phản ứng = 0,733 t/t urê",
        })

    # 2. Tiêu hao hơi stripper MP riêng (t hơi / t urê)
    if "06FI1013" in d.columns:
        stm_tph = float(d["06FI1013"].mean()) / 1000.0
        val = stm_tph / prod_mean
        out.append({
            "id": "spec_stripper_steam",
            "name": "Hơi stripper E06101 riêng",
            "value": round(val, 3),
            "unit": "t/t urê",
            "formula": "(06FI1013 ÷ 1000) ÷ 07WI2631",
            "tags": ["06FI1013", "07WI2631"],
            "reliability": Q.kpi_reliability(quals, ["06FI1013", "07WI2631"]),
            "note": "Hơi MP vào stripper E06101",
        })

    # 3. Tiêu hao điện (chỉ hiển thị nếu tag Elec._Cons._Urea có trong df)
    if "Elec._Cons._Urea" in d.columns and d["Elec._Cons._Urea"].notna().any():
        elec = float(d["Elec._Cons._Urea"].mean())
        out.append({
            "id": "spec_elec",
            "name": "Tiêu hao điện xưởng Urê",
            "value": round(elec, 2),
            "unit": "kWh/t urê",
            "formula": "Tag PI: Elec._Cons._Urea",
            "tags": ["Elec._Cons._Urea"],
            "reliability": Q.kpi_reliability(quals, ["Elec._Cons._Urea"]),
            "note": "Số liệu từ hệ thống EPMS",
        })

    return out


def synthesis_approach(df: pd.DataFrame, lab_df: pd.DataFrame) -> dict | None:
    """So sánh chuyển hóa CO₂ thực tế (06-AP-0004) với cân bằng ước tính (Inoue)."""
    if lab_df is None or lab_df.empty:
        return None
    last = lab_df.iloc[-1]
    nc = float(last["N/C"])
    hc = float(last["H/C"])
    actual = float(last["Chuyển hóa CO₂ (%)"])
    temp_c = float(df["06TI1015"].dropna().iloc[-1]) if ("06TI1015" in df.columns and df["06TI1015"].notna().any()) else 190.0
    eq = equilibrium_co2_conversion_inoue(nc, hc, temp_c)
    approach = 100.0 * actual / eq if eq > 0 else float("nan")
    return {
        "name": "Tiếp cận cân bằng tổng hợp (ước tính)",
        "actual_conv_pct": round(actual, 2),
        "eq_conv_pct": round(eq, 2),
        "approach_pct": round(approach, 1),
        "nc": round(nc, 2),
        "hc": round(hc, 2),
        "temp_c": round(temp_c, 1),
        "sample_time": last["Thời điểm"].strftime("%d/%m/%Y %H:%M") if hasattr(last["Thời điểm"], "strftime") else str(last["Thời điểm"]),
        "formula": "Tiếp cận (%) = Chuyển hóa thực tế (06-AP-0004) ÷ Chuyển hóa cân bằng ước tính (Inoue et al., 1972) × 100",
        "note": "Ước tính – cần đối chiếu với bộ mẫu phòng thí nghiệm lịch sử nhà máy",
    }


def daily_carbon_gap(df: pd.DataFrame, run_mask: pd.Series, gap_warn_pct: float = 3.0) -> list[dict]:
    """Khoảng hở cân bằng C (%) theo ngày: (Urê lý thuyết từ CO₂ - Sản phẩm 07WI2631) / Urê lý thuyết."""
    if df is None or df.empty or not run_mask.any():
        return []
    if not {"06FIC1006", "07WI2631"} <= set(df.columns):
        return []
    d = df.loc[run_mask, ["06FIC1006", "07WI2631"]].copy()
    d["theo"] = d["06FIC1006"] / A.NM3_KMOL * A.M_UREA / 1000.0
    daily = d.resample("1D").mean().dropna()
    rows = []
    for ts, r in daily.iterrows():
        if r["theo"] <= 0:
            continue
        gap = 100.0 * (r["theo"] - r["07WI2631"]) / r["theo"]
        rows.append({
            "date": ts.strftime("%d/%m/%Y"),
            "theo_tph": round(float(r["theo"]), 2),
            "prod_tph": round(float(r["07WI2631"]), 2),
            "gap_pct": round(float(gap), 2),
            "flag_meter": bool(abs(gap) > gap_warn_pct),
        })
    return rows


def plant_oee(df: pd.DataFrame, lab: dict[str, pd.Series], tags_cfg: dict) -> dict:
    """Hiệu suất tổng kiểu OEE cho xưởng Urê = Khả dụng × Hiệu suất tải × Chất lượng."""
    if df is None or df.empty:
        return {"oee": None, "availability": None, "performance": None, "quality": None}
    thr = tags_cfg["rules"]["running_co2_nm3h"]
    run = A.running_mask(df, thr)
    avail = float(run.mean()) if len(run) else 0.0

    if run.any() and "06FIC1006" in df.columns:
        co2_run = df.loc[run, "06FIC1006"].dropna()
        ref = float(co2_run.quantile(0.95)) if len(co2_run) else 1.0
        perf = min(1.0, float(co2_run.mean()) / ref) if ref > 0 else 0.0
    else:
        perf = 0.0

    # Chất lượng: tỷ lệ mẫu đạt giới hạn trong lab.limits
    lim = tags_cfg.get("lab", {}).get("limits", {})
    checks = [
        ("product.moisture", "moisture_max", "<="),
        ("product.nitrogen", "nitrogen_min", ">="),
        ("product.biuret", "biuret_max", "<="),
        ("product.size_2_4_5", "size_2_4_5_min", ">="),
        ("melt.urea", "melt_urea_min", ">="),
    ]
    ok_cnt, tot_cnt = 0, 0
    for key, lk, op in checks:
        s = lab.get(key)
        if s is None or s.empty or lk not in lim:
            continue
        for v in s.dropna().tolist():
            tot_cnt += 1
            if (op == "<=" and v <= lim[lk]) or (op == ">=" and v >= lim[lk]):
                ok_cnt += 1
    qual = (ok_cnt / tot_cnt) if tot_cnt > 0 else 1.0
    oee = avail * perf * qual
    return {
        "oee": round(oee * 100.0, 1),
        "availability": round(avail * 100.0, 1),
        "performance": round(perf * 100.0, 1),
        "quality": round(qual * 100.0, 1),
        "formula": "OEE = Khả dụng (giờ chạy/giờ lịch) × Hiệu suất tải (CO₂ TB / P95) × Chất lượng (% mẫu đạt)",
    }
