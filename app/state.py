"""Phân loại trạng thái vận hành xưởng theo tải CO₂ và tốc độ thay đổi tải.

Các trạng thái:
- Dừng        : CO₂ dưới ngưỡng dừng (mặc định < 5.000 Nm³/h)
- Khởi động   : CO₂ từ ngưỡng dừng đến ngưỡng chạy (5.000 – 20.000 Nm³/h)
- Chuyển tiếp : đang chạy nhưng tốc độ thay đổi CO₂ vượt ngưỡng (|dCO₂/dt| > ramp_rate_per_h)
- Giảm tải    : đang chạy, ổn định về tốc độ, nhưng tải thấp hơn tỷ lệ tham chiếu (mặc định < 85% P90)
- Ổn định     : đang chạy, tải đạt ngưỡng và tốc độ thay đổi nhỏ

LƯU Ý: Các ngưỡng mặc định là tạm thời, cần kỹ sư công nghệ xác nhận trong CAN_XAC_NHAN.md.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

STATE_STOP = "Dừng"
STATE_STARTUP = "Khởi động"
STATE_TRANSITION = "Chuyển tiếp"
STATE_LOW_LOAD = "Giảm tải"
STATE_STEADY = "Ổn định"


def classify_states(
    df: pd.DataFrame,
    co2_tag: str = "06FIC1006",
    running_thr: float = 20000.0,
    stop_thr: float = 5000.0,
    ramp_rate_per_h: float = 1500.0,
    low_load_ratio: float = 0.85,
    ref_co2: float | None = None,
) -> pd.Series:
    """Phân loại trạng thái vận hành cho từng mốc thời gian trong DataFrame."""
    if df is None or df.empty or co2_tag not in df.columns:
        return pd.Series(dtype=object)

    co2 = df[co2_tag].astype(float)
    co2_filled = co2.fillna(0.0)

    # Tính bước thời gian theo giờ giữa các điểm liên tiếp
    if isinstance(df.index, pd.DatetimeIndex) and len(df.index) > 1:
        dt_h = df.index.to_series().diff().dt.total_seconds() / 3600.0
        dt_h = dt_h.replace(0, np.nan).bfill().fillna(1.0)
    else:
        dt_h = pd.Series(1.0, index=df.index)

    rate = co2_filled.diff().abs() / dt_h
    rate = rate.fillna(0.0)

    running = co2_filled >= running_thr
    if ref_co2 is None:
        if running.any():
            ref_co2 = float(co2_filled[running].quantile(0.90))
        else:
            ref_co2 = running_thr

    low_load_thr = max(running_thr, low_load_ratio * ref_co2)

    states = pd.Series(STATE_STEADY, index=df.index, dtype=object)
    states[co2_filled < stop_thr] = STATE_STOP
    states[(co2_filled >= stop_thr) & (co2_filled < running_thr)] = STATE_STARTUP
    states[running & (co2_filled < low_load_thr)] = STATE_LOW_LOAD
    states[running & (rate > ramp_rate_per_h)] = STATE_TRANSITION
    return states


def steady_mask(
    df: pd.DataFrame,
    co2_tag: str = "06FIC1006",
    running_thr: float = 20000.0,
    stop_thr: float = 5000.0,
    ramp_rate_per_h: float = 1500.0,
    low_load_ratio: float = 0.85,
    ref_co2: float | None = None,
) -> pd.Series:
    """Mặt nạ boolean: True tại các mốc thời gian xưởng vận hành Ổn định."""
    states = classify_states(
        df,
        co2_tag=co2_tag,
        running_thr=running_thr,
        stop_thr=stop_thr,
        ramp_rate_per_h=ramp_rate_per_h,
        low_load_ratio=low_load_ratio,
        ref_co2=ref_co2,
    )
    return states == STATE_STEADY


def state_summary(states: pd.Series) -> dict[str, int]:
    """Đếm số mốc thời gian theo từng trạng thái vận hành."""
    base = {
        STATE_STEADY: 0,
        STATE_LOW_LOAD: 0,
        STATE_TRANSITION: 0,
        STATE_STARTUP: 0,
        STATE_STOP: 0,
    }
    if states is None or states.empty:
        return base
    vc = states.value_counts().to_dict()
    for k, v in vc.items():
        base[str(k)] = int(v)
    return base
