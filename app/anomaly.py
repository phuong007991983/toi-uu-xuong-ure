"""Phát hiện bất thường khoa học (G2): SPC (Shewhart + EWMA + CUSUM) và đa biến PCA (T², SPE).

Không dùng thêm thư viện ngoài (chỉ dùng numpy/pandas).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def spc_analysis(
    s: pd.Series,
    ref_mask: pd.Series,
    ewma_lambda: float = 0.2,
    cusum_k: float = 0.5,
    cusum_h: float = 5.0,
) -> dict:
    """Biểu đồ kiểm soát SPC (Shewhart ±3σ, EWMA, CUSUM và quy tắc Western Electric)."""
    s = s.astype(float)
    ref = s.loc[ref_mask].dropna() if ref_mask is not None and ref_mask.any() else s.dropna()
    if len(ref) < 3:
        return {"ok": False, "reason": "Không đủ dữ liệu tham chiếu Ổn định"}

    mu = float(ref.mean())
    sd = float(ref.std(ddof=1))
    if sd <= 1e-12 or math.isnan(sd):
        sd = max(abs(mu) * 1e-4, 1e-6)

    ucl = mu + 3.0 * sd
    lcl = mu - 3.0 * sd
    uwl = mu + 2.0 * sd
    lwl = mu - 2.0 * sd

    vals = s.to_numpy(dtype=float)
    n = len(vals)
    ewma = np.full(n, np.nan)
    cusum_pos = np.zeros(n)
    cusum_neg = np.zeros(n)
    ewma_ucl = np.full(n, np.nan)
    ewma_lcl = np.full(n, np.nan)
    violations: list[dict] = []

    z_prev = mu
    c_pos, c_neg = 0.0, 0.0
    consec_above, consec_below = 0, 0
    recent_2s_hi: list[bool] = []
    recent_2s_lo: list[bool] = []

    for i, x in enumerate(vals):
        if math.isnan(x):
            continue
        # EWMA
        z_prev = ewma_lambda * x + (1.0 - ewma_lambda) * z_prev
        ewma[i] = z_prev
        sigma_ewma = sd * math.sqrt((ewma_lambda / (2.0 - ewma_lambda)) * (1.0 - (1.0 - ewma_lambda) ** (2 * (i + 1))))
        ewma_ucl[i] = mu + 3.0 * sigma_ewma
        ewma_lcl[i] = mu - 3.0 * sigma_ewma

        # CUSUM chuẩn hóa
        z_std = (x - mu) / sd
        c_pos = max(0.0, c_pos + z_std - cusum_k)
        c_neg = max(0.0, c_neg - z_std - cusum_k)
        cusum_pos[i] = c_pos
        cusum_neg[i] = c_neg

        rules_hit = []
        # Western Electric Rule 1: vượt ±3σ
        if x > ucl or x < lcl:
            rules_hit.append("WE1 (>3σ)")
        # Western Electric Rule 2: 2/3 điểm vượt ±2σ cùng phía
        recent_2s_hi.append(x > uwl)
        recent_2s_lo.append(x < lwl)
        if len(recent_2s_hi) > 3:
            recent_2s_hi.pop(0)
            recent_2s_lo.pop(0)
        if sum(recent_2s_hi) >= 2 or sum(recent_2s_lo) >= 2:
            rules_hit.append("WE2 (2/3 >2σ)")
        # Western Electric Rule 4: 8 điểm liên tiếp cùng phía đường tâm
        if x > mu:
            consec_above += 1
            consec_below = 0
        elif x < mu:
            consec_below += 1
            consec_above = 0
        if consec_above >= 8 or consec_below >= 8:
            rules_hit.append("WE4 (8 điểm cùng phía)")
        # EWMA hoặc CUSUM bắt trôi chậm
        if z_prev > ewma_ucl[i] or z_prev < ewma_lcl[i]:
            rules_hit.append("EWMA lệch")
        if c_pos > cusum_h or c_neg > cusum_h:
            rules_hit.append("CUSUM trôi")

        if rules_hit:
            ts = s.index[i].strftime("%d/%m %Hh") if hasattr(s.index[i], "strftime") else str(s.index[i])
            violations.append({"idx": i, "time": ts, "value": round(float(x), 4), "rules": rules_hit})

    return {
        "ok": True,
        "times": [t.strftime("%d/%m %Hh") if hasattr(t, "strftime") else str(t) for t in s.index],
        "values": [None if math.isnan(x) else round(float(x), 4) for x in vals],
        "ewma": [None if math.isnan(x) else round(float(x), 4) for x in ewma],
        "cusum_pos": [round(float(x), 3) for x in cusum_pos],
        "cusum_neg": [round(float(x), 3) for x in cusum_neg],
        "mu": round(mu, 4),
        "sd": round(sd, 4),
        "ucl": round(ucl, 4),
        "lcl": round(lcl, 4),
        "uwl": round(uwl, 4),
        "lwl": round(lwl, 4),
        "cusum_h": cusum_h,
        "violations": violations,
    }


def pca_monitor(
    df: pd.DataFrame,
    tags: list[str],
    ref_mask: pd.Series,
    var_explained: float = 0.85,
) -> dict:
    """Giám sát đa biến PCA theo cụm: Hotelling T², SPE (Q) và biểu đồ đóng góp tại thời điểm cuối."""
    cols = [t for t in tags if t in df.columns]
    if len(cols) < 2:
        return {"ok": False, "reason": "Cần ít nhất 2 tag để chạy PCA"}

    sub = df[cols].astype(float)
    ref_df = sub.loc[ref_mask].dropna() if ref_mask is not None and ref_mask.any() else sub.dropna()
    if len(ref_df) < 5:
        ref_df = sub.dropna()
    if len(ref_df) < 5:
        return {"ok": False, "reason": "Không đủ điểm dữ liệu ổn định để huấn luyện PCA"}

    mu = ref_df.mean(axis=0)
    sd = ref_df.std(axis=0, ddof=1).replace(0, np.nan).fillna(1.0)
    # Loại cột hằng số hoàn toàn nếu có
    X_ref = ((ref_df - mu) / sd).to_numpy(dtype=float)
    n_ref, p = X_ref.shape

    _, svals, Vt = np.linalg.svd(X_ref, full_matrices=False)
    eigvals = (svals ** 2) / max(1, n_ref - 1)
    tot_var = float(eigvals.sum()) or 1.0
    cum = np.cumsum(eigvals) / tot_var
    k = int(np.searchsorted(cum, var_explained) + 1)
    k = max(1, min(k, p - 1 if p > 1 else 1))

    P = Vt[:k].T                       # (p, k)
    lam = np.maximum(eigvals[:k], 1e-9)

    # Tính T² và SPE trên tập tham chiếu để lấy ngưỡng P99 (robust, không cần scipy)
    scores_ref = X_ref @ P
    t2_ref = np.sum((scores_ref ** 2) / lam, axis=1)
    recon_ref = scores_ref @ P.T
    spe_ref = np.sum((X_ref - recon_ref) ** 2, axis=1)

    t2_limit = float(np.quantile(t2_ref, 0.99)) * 1.25 if len(t2_ref) else 10.0
    spe_limit = float(np.quantile(spe_ref, 0.99)) * 1.25 if len(spe_ref) else 5.0
    t2_limit = max(t2_limit, float(k * 3.0))
    spe_limit = max(spe_limit, 1.0)

    # Áp dụng lên toàn bộ cửa sổ thời gian
    X_all = ((sub.ffill().bfill() - mu) / sd).to_numpy(dtype=float)
    scores_all = X_all @ P
    t2_all = np.sum((scores_all ** 2) / lam, axis=1)
    err_all = X_all - (scores_all @ P.T)
    spe_all = np.sum(err_all ** 2, axis=1)

    # Biểu đồ đóng góp (Contribution) tại thời điểm cuối cùng
    x_last = X_all[-1]
    e_last = err_all[-1]
    # Đóng góp SPE theo từng tag = e_j^2; đóng góp T² xấp xỉ = (x_j * sum_a(P_ja * score_a / lam_a))
    t2_contrib = np.abs(x_last * (P @ (scores_all[-1] / lam)))
    spe_contrib = e_last ** 2
    total_contrib = t2_contrib + spe_contrib
    contribs = [
        {
            "tag": col,
            "t2": round(float(t2_contrib[j]), 3),
            "spe": round(float(spe_contrib[j]), 3),
            "total": round(float(total_contrib[j]), 3),
        }
        for j, col in enumerate(cols)
    ]
    contribs.sort(key=lambda r: r["total"], reverse=True)

    return {
        "ok": True,
        "tags": cols,
        "n_components": k,
        "times": [t.strftime("%d/%m %Hh") if hasattr(t, "strftime") else str(t) for t in sub.index],
        "t2": [round(float(v), 2) for v in t2_all],
        "spe": [round(float(v), 2) for v in spe_all],
        "t2_limit": round(t2_limit, 2),
        "spe_limit": round(spe_limit, 2),
        "t2_exceeded": bool(t2_all[-1] > t2_limit),
        "spe_exceeded": bool(spe_all[-1] > spe_limit),
        "contributions": contribs,
    }


def load_normalized_ratio(df: pd.DataFrame, tag: str, co2_tag: str = "06FIC1006") -> pd.Series:
    """Chuẩn hóa thông số theo tải CO₂ để tránh báo nhầm khi giảm tải."""
    if tag not in df.columns or co2_tag not in df.columns:
        return pd.Series(dtype=float)
    co2 = df[co2_tag].replace(0, np.nan)
    return (df[tag] / co2).replace([np.inf, -np.inf], np.nan)
