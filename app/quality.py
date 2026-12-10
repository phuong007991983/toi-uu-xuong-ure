"""Kiểm tra chất lượng số liệu trước khi tính toán KPI và phân tích.

Các kiểm tra chính:
1. Mất số liệu (NaN / cờ Bad hoặc Questionable đã chuyển thành NaN từ PI).
2. Tag bị đóng băng (giá trị không đổi liên tục vượt ngưỡng giờ).
3. Giá trị ngoài dải đo vật lý hợp lý (ví dụ lưu lượng âm hoặc ngoài min_valid/max_valid).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

_NON_NEGATIVE_UNITS = {"Nm³/h", "m³/h", "kg/h", "t/h", "kPa", "MPa", "MPa(G)", "%", "%vol", "kg/m³"}


@dataclass
class TagQuality:
    tag: str
    score: float                 # 0..100
    level: str                   # "Tốt" | "Khá" | "Thấp"
    missing_pct: float           # % điểm NaN
    frozen_hours: float          # số giờ đóng băng dài nhất (hoặc ở cuối chuỗi)
    out_of_range: int            # số điểm ngoài dải vật lý
    issues: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "tag": self.tag,
            "score": round(self.score, 1),
            "level": self.level,
            "missing_pct": round(self.missing_pct, 1),
            "frozen_hours": round(self.frozen_hours, 2),
            "out_of_range": int(self.out_of_range),
            "issues": list(self.issues),
        }


def _step_hours(index: pd.Index) -> float:
    if isinstance(index, pd.DatetimeIndex) and len(index) > 1:
        diffs = index.to_series().diff().dropna().dt.total_seconds() / 3600.0
        if len(diffs):
            med = float(diffs.median())
            if med > 0:
                return med
    return 1.0


def _max_frozen_run(s: pd.Series, eps: float = 1e-9) -> int:
    """Đếm số khoảng liên tiếp dài nhất mà giá trị hợp lệ không đổi."""
    valid = s.dropna().to_numpy(dtype=float)
    if len(valid) < 2:
        return 0
    same = np.abs(np.diff(valid)) <= eps
    best = 0
    cur = 0
    for flag in same:
        if flag:
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 0
    return best


def assess_series(
    tag: str,
    s: pd.Series,
    meta: dict | None = None,
    freeze_hours: float = 4.0,
    eps: float = 1e-9,
) -> TagQuality:
    """Đánh giá chất lượng một chuỗi thời gian của tag."""
    meta = meta or {}
    n = len(s)
    if n == 0:
        return TagQuality(tag, 0.0, "Thấp", 100.0, 0.0, 0, ["Không có dữ liệu"])

    missing_cnt = int(s.isna().sum())
    missing_pct = 100.0 * missing_cnt / n

    step_h = _step_hours(s.index)
    frozen_steps = _max_frozen_run(s, eps=eps)
    frozen_h = frozen_steps * step_h

    # Kiểm tra ngoài dải vật lý
    valid = s.dropna().astype(float)
    oor = 0
    min_v = meta.get("min_valid")
    max_v = meta.get("max_valid")
    if min_v is None and meta.get("unit") in _NON_NEGATIVE_UNITS:
        min_v = -1e-6
    if min_v is not None and len(valid):
        oor += int((valid < min_v).sum())
    if max_v is not None and len(valid):
        oor += int((valid > max_v).sum())

    issues: list[str] = []
    score = 100.0

    if missing_pct > 0:
        score -= min(60.0, missing_pct * 1.2)
        if missing_pct >= 5.0:
            issues.append(f"Thiếu {missing_pct:.1f}% số liệu")

    if frozen_h >= freeze_hours:
        score -= min(50.0, 20.0 + (frozen_h - freeze_hours) * 4.0)
        issues.append(f"Đóng băng {frozen_h:.1f} giờ")

    if oor > 0:
        oor_pct = 100.0 * oor / n
        score -= min(30.0, 10.0 + oor_pct)
        issues.append(f"{oor} điểm ngoài dải đo")

    score = max(0.0, min(100.0, score))
    level = "Tốt" if score >= 90.0 else ("Khá" if score >= 70.0 else "Thấp")
    return TagQuality(tag, score, level, missing_pct, frozen_h, oor, issues)


def assess_dataframe(
    df: pd.DataFrame,
    meta_by_tag: dict[str, dict] | None = None,
    freeze_hours: float = 4.0,
) -> dict[str, TagQuality]:
    """Đánh giá chất lượng toàn bộ các cột trong DataFrame."""
    meta_by_tag = meta_by_tag or {}
    out: dict[str, TagQuality] = {}
    if df is None or df.empty:
        return out
    for col in df.columns:
        out[col] = assess_series(col, df[col], meta_by_tag.get(col), freeze_hours=freeze_hours)
    return out


def kpi_reliability(qualities: dict[str, TagQuality], tags: list[str]) -> dict:
    """Tính độ tin cậy tổng hợp cho một KPI dựa trên các tag đầu vào."""
    present = [qualities[t] for t in tags if t in qualities]
    if not present:
        return {"score": 0.0, "level": "Thấp", "issues": ["Thiếu tag đầu vào"]}
    min_score = min(q.score for q in present)
    level = "Tốt" if min_score >= 90.0 else ("Khá" if min_score >= 70.0 else "Thấp")
    issues = []
    for q in present:
        for iss in q.issues:
            issues.append(f"{q.tag}: {iss}")
    return {"score": round(min_score, 1), "level": level, "issues": issues}
