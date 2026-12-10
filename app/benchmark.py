"""G3 – Tối ưu vận hành theo đối chuẩn lịch sử (Historical Benchmark).

Nguyên tắc:
- Chỉ lấy các giờ vận hành ổn định (steady_mask).
- Tìm top 10% giờ có suất tiêu hao hơi stripper/tấn urê thấp nhất (kết hợp suất CO2).
- Tính vùng vận hành tốt nhất (P10 – P90) cho các thông số công nghệ chính.
- Đưa ra gợi ý hướng điều chỉnh kèm bằng chứng lịch sử; KHÔNG tự động đặt setpoint.
  Mọi gợi ý đều gắn nhãn "tham khảo – Kỹ sư công nghệ quyết định".
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DISCLAIMER = "Gợi ý chỉ mang tính tham khảo – Kỹ sư công nghệ quyết định. Ứng dụng chỉ đọc PI, không ghi DCS."

BENCHMARK_TAGS = [
    "06FFI1006", "06PI1018", "06TI1017", "06FI1013",
    "06TI1036", "06PI1033", "07TI2623", "07PDI2603", "07LIC2622",
]


def find_best_operating_window(
    df: pd.DataFrame,
    tags_cfg: dict,
    steady_mask: pd.Series | None = None,
    top_pct: float = 0.10,
) -> dict:
    """Tìm vùng vận hành tốt nhất (P10–P90) và gợi ý hướng điều chỉnh."""
    if df.empty or "06FI1013" not in df.columns or "07WI2631" not in df.columns:
        return {
            "disclaimer": DISCLAIMER,
            "n_steady": 0,
            "n_best": 0,
            "best_steam_spec": None,
            "current_steam_spec": None,
            "saving_potential_pct": None,
            "params": [],
            "suggestions": [],
        }

    mask = steady_mask.reindex(df.index).fillna(False).astype(bool) if steady_mask is not None else pd.Series(True, index=df.index)
    valid = mask & (df["07WI2631"] > 20.0) & (df["06FI1013"] > 1.0)
    if "06FIC1006" in df.columns:
        valid = valid & (df["06FIC1006"] > 10000.0)

    sub = df.loc[valid].copy()
    if len(sub) < 6:
        # Nếu chưa đủ giờ ổn định, nới sang toàn bộ giờ có sản lượng > 20 t/h
        valid_fb = (df["07WI2631"] > 20.0) & (df["06FI1013"] > 1.0)
        sub = df.loc[valid_fb].copy()

    if len(sub) < 4:
        return {
            "disclaimer": DISCLAIMER,
            "n_steady": int(len(sub)),
            "n_best": 0,
            "best_steam_spec": None,
            "current_steam_spec": None,
            "saving_potential_pct": None,
            "params": [],
            "suggestions": [],
        }

    sub["_steam_spec"] = sub["06FI1013"] / sub["07WI2631"]
    if "06FIC1006" in sub.columns:
        sub["_co2_spec"] = sub["06FIC1006"] / sub["07WI2631"]
    else:
        sub["_co2_spec"] = np.nan

    n_best = max(4, int(np.ceil(len(sub) * top_pct)))
    best = sub.nsmallest(n_best, "_steam_spec")

    best_steam = float(best["_steam_spec"].mean())
    cur_prod = float(df["07WI2631"].iloc[-1])
    cur_steam = float(df["06FI1013"].iloc[-1])
    cur_steam_spec = (cur_steam / cur_prod) if cur_prod > 20.0 else float(sub["_steam_spec"].iloc[-1])
    saving_pct = max(0.0, (cur_steam_spec - best_steam) / cur_steam_spec * 100.0) if cur_steam_spec > 0 else 0.0

    meta = {t["tag"]: t for t in tags_cfg.get("tags", [])}
    params = []
    suggestions = []

    for tag in BENCHMARK_TAGS:
        if tag not in df.columns:
            continue
        s_best = best[tag].dropna()
        if len(s_best) < 3:
            continue
        p10 = float(s_best.quantile(0.10))
        p50 = float(s_best.quantile(0.50))
        p90 = float(s_best.quantile(0.90))
        cur = float(df[tag].iloc[-1]) if pd.notna(df[tag].iloc[-1]) else np.nan
        m = meta.get(tag, {})
        desc = m.get("desc", tag)
        unit = m.get("unit", "")

        span = max(abs(p90 - p10), 1e-6)
        if np.isnan(cur):
            direction = "Thiếu số liệu"
            dist_pct = None
            status = "unknown"
        elif cur < p10:
            direction = "Tăng nhẹ về vùng đối chuẩn"
            dist_pct = (p10 - cur) / span * 100.0
            status = "low"
        elif cur > p90:
            direction = "Giảm nhẹ về vùng đối chuẩn"
            dist_pct = (cur - p90) / span * 100.0
            status = "high"
        else:
            direction = "Đang trong vùng tốt nhất"
            dist_pct = 0.0
            status = "ok"

        row = {
            "tag": tag,
            "desc": desc,
            "unit": unit,
            "current": cur,
            "p10": p10,
            "p50": p50,
            "p90": p90,
            "status": status,
            "direction": direction,
            "distance_pct": dist_pct,
        }
        params.append(row)

        if status in ("low", "high"):
            suggestions.append({
                "tag": tag,
                "desc": desc,
                "direction": direction,
                "evidence": (
                    f"Hiện tại {cur:.2f} {unit}; trong {n_best} giờ tiêu hao hơi thấp nhất "
                    f"(TB {best_steam:.3f} t/t urê), thông số này nằm ở {p10:.2f} – {p90:.2f} {unit} "
                    f"(trung vị {p50:.2f})."
                ),
                "note": "Tham khảo – Kỹ sư công nghệ quyết định",
            })

    return {
        "disclaimer": DISCLAIMER,
        "n_steady": int(len(sub)),
        "n_best": int(n_best),
        "best_steam_spec": best_steam,
        "current_steam_spec": cur_steam_spec,
        "saving_potential_pct": saving_pct,
        "params": params,
        "suggestions": suggestions,
    }
