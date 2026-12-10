"""Các loại báo cáo – mỗi hàm trả về danh sách file đã tạo (docx, pdf)."""
from __future__ import annotations

import datetime as dt
import math
import os
import re

import matplotlib.pyplot as plt
import pandas as pd

from . import analytics as A
from .docbuilder import ACCENT, MUTED, Report, fmt, trend_chart


def _meta(tags_cfg):
    return {t["tag"]: t for t in tags_cfg["tags"]}


def _fname(cfg, prefix, start, end):
    import unicodedata
    prefix = unicodedata.normalize("NFKD", prefix).encode("ascii", "ignore").decode()
    d = cfg["report"]["output_dir"]
    return os.path.join(d, f"{prefix}_{start:%Y%m%d-%H%M}_{end:%Y%m%d-%H%M}.docx")


def _info(rep, cfg, start, end, extra=None):
    lines = [f"Ngày lập: {dt.datetime.now():%d/%m/%Y %H:%M}",
             f"Số liệu: PI {cfg['pi']['data_server']} (chỉ đọc), {start:%d/%m/%Y %H:%M} – {end:%d/%m/%Y %H:%M}",
             "Báo cáo tạo tự động; các nhận định ghi \"(suy luận)\" cần kỹ sư xác nhận."]
    rep.info(lines + (extra or []))


def _group_table(rep, df, meta, group, gname, base_mask=None, periods=None, run=None):
    tags = [t for t, m in meta.items() if m["group"] == group and t in df]
    if periods:
        tab = A.compare(df[tags], base_mask, periods, meta)
        tab = tab.drop(columns=["Tag"]).rename(columns={"Mốc": "Trước"})
        tab.insert(0, "Tag", tags)
    else:
        d = df.loc[run, tags] if run is not None else df[tags]
        tab = pd.DataFrame({"Tag": tags, "Thông số": [meta[t]["desc"] for t in tags],
                            "Đơn vị": [meta[t]["unit"] for t in tags], "TB": d.mean().values,
                            "Min": d.min().values, "Max": d.max().values,
                            "Giới hạn": [_lim(meta[t]) for t in tags]})

    def hl(i, col, v):
        m = meta[tags[i]]
        if col in ("TB",) and isinstance(v, float) and not math.isnan(v):
            return ("lo" in m and v < m["lo"]) or ("hi" in m and v > m["hi"])
        return False
    rep.table(tab, gname, highlight=hl if not periods else None)


def _lim(m):
    lo, hi = m.get("lo"), m.get("hi")
    if lo is not None and hi is not None:
        return f"{fmt(lo)} – {fmt(hi)}"
    if lo is not None:
        return f"≥ {fmt(lo)}"
    if hi is not None:
        return f"≤ {fmt(hi)}"
    return ""


def _lab_section(rep, ds, start, end, tags_cfg):
    lt = A.lab_table(ds.lab)
    if not lt.empty:
        lt = lt[lt["Thời điểm"] >= start - dt.timedelta(days=7)]
    rep.table(lt, "Mẫu ra reactor 06-AP-0004 và N/C, H/C, độ chuyển hóa CO₂ tính được (7 ngày gần nhất)",
              number_cols={"N/C": 2, "H/C": 2, "Chuyển hóa CO₂ (%)": 1})
    rows = []
    names = {"product.moisture": "Ẩm sản phẩm (%)", "product.nitrogen": "N tổng (%)", "product.biuret": "Biuret (%)",
             "product.size_2_4_5": "Cỡ hạt 2–4,5 mm (%)", "product.hcho": "HCHO (%)",
             "melt.urea": "Urê dịch sang tạo hạt (%)", "melt.h2o": "H₂O dịch sang tạo hạt (%)"}
    for k, n in names.items():
        s = ds.lab.get(k)
        if s is None or s.empty:
            continue
        s_in = s[(s.index >= start) & (s.index <= end)]
        last = s.iloc[-1]
        rows.append({"Chỉ tiêu": n, "Số mẫu trong kỳ": len(s_in),
                     "TB trong kỳ": s_in.mean() if len(s_in) else float("nan"),
                     "Mẫu gần nhất": last, "Thời điểm": s.index[-1]})
    rep.table(pd.DataFrame(rows), "Chất lượng dịch urê và sản phẩm")
    return lt


# ====================================================================== 1. CA / NGÀY
def report_shift_day(pi, cfg, tags_cfg, start: dt.datetime, end: dt.datetime, kind="ngày"):
    meta = _meta(tags_cfg)
    ds = A.load(pi, tags_cfg, start, end)
    df, run = ds.proc, A.running_mask(ds.proc, tags_cfg["rules"]["running_co2_nm3h"])
    der = A.derived(df)
    title = f"Báo cáo vận hành {kind} – Xưởng Urê"
    rep = Report(cfg, title, f"{start:%H:%M %d/%m/%Y} – {end:%H:%M %d/%m/%Y}")
    _info(rep, cfg, start, end)
    hours = (end - start).total_seconds() / 3600
    prod = df["07WI2631"].sum()
    rep.h1("1. Tóm tắt")
    rep.kpis([(fmt(df["06FIC1006"].mean()), "CO₂ TB (Nm³/h)", f"chạy {run.sum():.0f}/{hours:.0f} giờ"),
              (fmt(prod, 0), "Sản phẩm (t)", f"TB {fmt(df['07WI2631'].mean(), 1)} t/h"),
              (fmt(der["Hơi stripper / CO₂ (kg/Nm³)"][run].mean(), 3), "Hơi stripper/CO₂", "kg/Nm³"),
              (fmt(der["Hiệu suất CO₂ → sản phẩm (%)"][run].mean(), 1) + " %", "CO₂ → sản phẩm", "so với lý thuyết")])
    al = A.alarms(pi, tags_cfg, end)
    if al:
        rep.para("Cảnh báo tại thời điểm cuối kỳ:", bold_lead="")
        rep.bullets([f"[{a.level}] {a.text}" + (f" (từ {a.since:%d/%m %H:%M})" if a.since else "") for a in al])
    else:
        rep.para("Không có cảnh báo tại thời điểm cuối kỳ.")
    ev = A.detect_events(pi, start, end, tags_cfg["rules"]["running_co2_nm3h"])
    mc = A.motor_changes(pi, [m["tag"] for m in tags_cfg["motors"]], start, end)
    rep.h1("2. Sự kiện trong kỳ")
    rows = [{"Thời điểm": e.time, "Sự kiện": e.text, "Số đo PI": e.value} for e in ev]
    dsc = {m["tag"]: m["desc"] for m in tags_cfg["motors"]}
    rows += [{"Thời điểm": r["Thời điểm"], "Sự kiện": f"{dsc.get(r['Tag'], r['Tag'])} {r['Diễn biến']}",
              "Số đo PI": f"{r['Tag']} {r['Từ']:g} → {r['Sang']:g}"} for _, r in mc.iterrows()]
    rep.table(pd.DataFrame(rows).sort_values("Thời điểm") if rows else pd.DataFrame(), "Sự kiện thiết bị và quá trình")
    if kind == "ngày":
        rep.h1("3. Theo ca")
        sh = []
        for s in cfg["shifts"]:
            pass
        starts = sorted(x["start"] for x in cfg["shifts"])
        for i, s in enumerate(cfg["shifts"]):
            a = start.replace(hour=s["start"], minute=0)
            if a < start:
                a += dt.timedelta(days=1)
            b = a + dt.timedelta(hours=8)
            m = (df.index >= a) & (df.index < b)
            if not m.any():
                continue
            sh.append({"Ca": s["name"], "Từ": a, "Đến": b, "CO₂ TB (Nm³/h)": df.loc[m, "06FIC1006"].mean(),
                       "NH₃/CO₂": df.loc[m, "06FFI1006"].mean(), "Sản phẩm (t)": df.loc[m, "07WI2631"].sum(),
                       "Hơi stripper/CO₂": der.loc[m, "Hơi stripper / CO₂ (kg/Nm³)"].mean()})
        rep.table(pd.DataFrame(sh), "Thông số chính theo ca", number_cols={"NH₃/CO₂": 3, "Hơi stripper/CO₂": 3})
    rep.h1("4. Thông số vận hành")
    for g, gname in tags_cfg["groups"].items():
        _group_table(rep, df, meta, g, gname, run=run)
    rep.figure(trend_chart({"CO₂ 06FIC1006 (nghìn Nm³/h)": df["06FIC1006"] / 1000,
                            "Sản phẩm 07WI2631 (t/h ÷ 2,6)": df["07WI2631"] / 2.6},
                           "Tải CO₂ và sản phẩm", "", accent="CO₂ 06FIC1006 (nghìn Nm³/h)"),
               "Tải CO₂ và sản phẩm theo giờ (sản phẩm chia 2,6 để cùng thang)")
    rep.h1("5. Phòng thí nghiệm")
    _lab_section(rep, ds, start, end, tags_cfg)
    rep.para("Ô tô đỏ: giá trị trung bình ngoài giới hạn trong config/tags.yaml.", italic=True, size=8.5)
    return rep.save(_fname(cfg, "BC_van_hanh_" + ("ca" if kind == "ca" else "ngay"), start, end), cfg["report"]["pdf"])


# ====================================================================== 2. ĐÁNH GIÁ CÔNG NGHỆ NGÀY / TUẦN / THÁNG
def report_technology(pi, cfg, tags_cfg, start, end, label="tuần"):
    meta = _meta(tags_cfg)
    span = end - start
    pstart = start - span
    ds = A.load(pi, tags_cfg, pstart, end)
    df = ds.proc
    run = A.running_mask(df, tags_cfg["rules"]["running_co2_nm3h"])
    der = A.derived(df)
    cur = (df.index >= start) & run
    prev = (df.index < start) & run
    rep = Report(cfg, f"Đánh giá công nghệ {label} – Xưởng Urê – Tạo hạt",
                 f"{start:%d/%m/%Y} – {end:%d/%m/%Y} (so với {pstart:%d/%m} – {start:%d/%m/%Y})")
    _info(rep, cfg, start, end, [f"Kỳ so sánh: {pstart:%d/%m/%Y %H:%M} – {start:%d/%m/%Y %H:%M}"])
    lt = A.lab_table(ds.lab)
    rep.h1("1. Tóm tắt")
    k = lambda m, c: der.loc[m, c].mean()
    rep.kpis([(fmt(df.loc[cur, "06FIC1006"].mean()), "CO₂ TB (Nm³/h)",
               f"kỳ trước {fmt(df.loc[prev, '06FIC1006'].mean())}"),
              (fmt(df.loc[df.index >= start, "07WI2631"].sum(), 0), "Sản phẩm (t)",
               f"kỳ trước {fmt(df.loc[df.index < start, '07WI2631'].sum(), 0)}"),
              (fmt(k(cur, "Hơi stripper / CO₂ (kg/Nm³)"), 3), "Hơi stripper/CO₂",
               f"kỳ trước {fmt(k(prev, 'Hơi stripper / CO₂ (kg/Nm³)'), 3)}"),
              (fmt(k(cur, "Hiệu suất CO₂ → sản phẩm (%)"), 1) + " %", "CO₂ → sản phẩm",
               f"kỳ trước {fmt(k(prev, 'Hiệu suất CO₂ → sản phẩm (%)'), 1)} %")])
    al = A.alarms(pi, tags_cfg, end)
    if al:
        rep.bullets([f"[{a.level}] {a.text}" for a in al])
    rep.h1("2. Chỉ số công nghệ")
    dk = pd.DataFrame({"Chỉ số": der.columns,
                       "Kỳ trước": [der.loc[prev, c].mean() for c in der.columns],
                       "Kỳ này": [der.loc[cur, c].mean() for c in der.columns]})
    dk["Thay đổi"] = [A._delta(a, b, "") for a, b in zip(dk["Kỳ trước"], dk["Kỳ này"])]
    rep.table(dk, "Chỉ số tính từ PI (chỉ giờ xưởng chạy)")
    daily = der[run].resample("1D").mean()
    if len(daily) > 1:
        fig, axs = plt.subplots(1, 2, figsize=(10, 3))
        axs[0].plot(daily.index, daily["Hơi stripper / CO₂ (kg/Nm³)"], color=ACCENT, marker="o")
        axs[0].set_title("Hơi stripper / CO₂ (kg/Nm³)", fontsize=10, loc="left")
        axs[1].plot(daily.index, daily["Hiệu suất CO₂ → sản phẩm (%)"], color=ACCENT, marker="o")
        axs[1].set_title("CO₂ → sản phẩm (%)", fontsize=10, loc="left")
        for ax in axs:
            ax.axvline(start, color=MUTED, ls="--", lw=0.8)
            ax.grid(axis="y", alpha=0.3)
            ax.tick_params(labelsize=7.5)
        fig.autofmt_xdate()
        rep.figure(fig, "Chỉ số theo ngày (đường đứt: đầu kỳ đánh giá)")
    rep.h1("3. So sánh thông số")
    for g, gname in tags_cfg["groups"].items():
        _group_table(rep, df, meta, g, gname, base_mask=prev, periods={"Kỳ này": cur})
    rep.h1("4. Cân bằng vật chất")
    melt = ds.lab.get("melt.urea")
    mu = float(melt.iloc[-1]) if melt is not None and len(melt) else None
    rep.table(A.mass_balance(df[cur], mu), "Đối chiếu CO₂ – dịch urê – sản phẩm (kỳ này)", number_cols={"t/h": 1, "% so với lý thuyết": 1})
    rep.para("Urê lý thuyết = CO₂ (Nm³/h) ÷ 22,414 × 60,06 ÷ 1000. Chênh lệch giữa hai đồng hồ cùng dòng (06FI1057, 07FI2601) "
             "hoặc hiệu suất CO₂ → sản phẩm bất thường là dấu hiệu cần kiểm tra đồng hồ.", size=9)
    rep.h1("5. Phòng thí nghiệm")
    _lab_section(rep, ds, start, end, tags_cfg)
    rep.table(A.carbamate_table(ds.lab), "Carbamate hồi lưu 06-AP-0007 (N/C, H/C theo mol)", number_cols={"N/C": 2, "H/C": 2})
    rep.h1("6. Đối chuẩn vùng vận hành tốt nhất (P10 – P90)")
    try:
        from . import benchmark as B
        from . import state as S
        st = S.classify_states(df, running_thr=thr)
        bm = B.find_best_operating_window(df, tags_cfg, steady_mask=S.steady_mask(st), top_pct=0.10)
        if bm.get("params"):
            bm_df = pd.DataFrame([{
                "Tag": p["tag"],
                "Mô tả": p["desc"],
                "Hiện tại": p["current"],
                "P10–P90 tốt nhất": f"{fmt(p['p10'], 2)} – {fmt(p['p90'], 2)} {p['unit']}",
                "Đánh giá": p["direction"],
            } for p in bm["params"]])
            rep.table(bm_df, f"So sánh với top 10% giờ tiêu hao hơi stripper thấp nhất ({bm['n_best']} giờ ổn định)",
                      number_cols={"Hiện tại": 2})
        else:
            rep.para("Chưa đủ giờ vận hành ổn định trong kỳ để đối chuẩn.")
    except Exception:
        rep.para("Không tính được bảng đối chuẩn trong kỳ này.")

    rep.h1("7. Gợi ý vận hành (tham khảo – Kỹ sư công nghệ quyết định)")
    sg = A.suggestions(lt)
    rep.bullets(sg) if sg else rep.para("Chưa có gợi ý.")
    rep.para("Gợi ý chỉ mang tính tham khảo; Kỹ sư công nghệ quyết định điểm đặt.", italic=True, size=8.5)
    rep.para("Kết luận của Kỹ sư công nghệ: ....................................................................................", size=9.5)
    return rep.save(_fname(cfg, f"DG_cong_nghe_{label.replace(' ', '_')}", start, end), cfg["report"]["pdf"])


# ====================================================================== 2B. BÁO CÁO VẬN HÀNH NGÀY (MẪU E-REPORT)
def report_daily_ereport(pi, cfg, tags_cfg, start: dt.datetime, end: dt.datetime,
                         backlog_items: list[dict] | None = None):
    """G5 – Báo cáo vận hành ngày theo đúng bố cục mẫu E-report Xưởng Urê (Đạm Cà Mau)."""
    thr = tags_cfg["rules"]["running_co2_nm3h"]
    # Tải 7 ngày kết thúc tại `end` để tính TB 7 ngày, Cao nhất 7 ngày và biểu đồ 7 ngày
    start_7d = end - dt.timedelta(days=7)
    ds = A.load(pi, tags_cfg, start_7d, end)
    df = ds.proc
    run = A.running_mask(df, thr)

    # Sản lượng theo ngày (tấn/ngày)
    daily_prod = df["07WI2631"].fillna(0).resample("1D").sum()
    today_prod = float(df.loc[(df.index >= start) & (df.index < end), "07WI2631"].fillna(0).sum())
    prev_prod = float(df.loc[(df.index >= start - dt.timedelta(days=1)) & (df.index < start), "07WI2631"].fillna(0).sum())
    avg_7d = float(daily_prod.mean()) if len(daily_prod) else 0.0
    max_7d = float(daily_prod.max()) if len(daily_prod) else 0.0
    diff_prev = today_prod - prev_prod
    # Công suất thiết kế mẫu Đạm Cà Mau: 2385 t/ngày (~99.4 t/h)
    design_day = float(cfg.get("design_product_tpd", 2385.0))
    cap_pct = (today_prod / design_day * 100.0) if design_day > 0 else 0.0

    # Định mức chuẩn theo sheet MAIN của mẫu E-report
    cur_df = df.loc[(df.index >= start) & (df.index < end) & run]
    prod_h = float(cur_df["07WI2631"].mean()) if len(cur_df) and cur_df["07WI2631"].mean() > 1 else float("nan")
    co2_t_t = (float(cur_df["06FIC1006"].mean()) / A.NM3_KMOL * A.M_CO2 / 1000.0 / prod_h) if (len(cur_df) and prod_h > 1) else float("nan")
    stm_t_t = (float(cur_df["06FI1013"].mean()) / 1000.0 / prod_h) if (len(cur_df) and prod_h > 1) else float("nan")
    stm_gj_t = stm_t_t * 2.75 if pd.notna(stm_t_t) else float("nan")  # quy đổi ước tính hơi -> GJ/t

    rep = Report(cfg, "BÁO CÁO VẬN HÀNH NGÀY – XƯỞNG URÊ (MẪU E-REPORT)",
                 f"Ngày báo cáo: {start:%d/%m/%Y} · Ca: CẢ NGÀY ({start:%d/%m %H:%M} → {end:%d/%m %H:%M})")
    _info(rep, cfg, start, end)

    rep.h1("I. TỔNG QUAN NGÀY & SẢN LƯỢNG")
    rep.kpis([
        (fmt(today_prod, 1) + " t", "Sản lượng ngày", f"So hôm trước: {'+' if diff_prev >= 0 else ''}{fmt(diff_prev, 0)} t"),
        (fmt(cap_pct, 1) + " %", "Công suất vận hành", f"So thiết kế {fmt(design_day, 0)} t/ngày"),
        (fmt(avg_7d, 0) + " t", "Trung bình 7 ngày", f"Cao nhất 7 ngày: {fmt(max_7d, 0)} t"),
        (fmt(co2_t_t, 3) + " t/t", "Tiêu hao CO₂", "Định mức: 0,750 t/t"),
    ])

    rep.h1("II. TIÊU HAO / TẤN URÊ (THỰC TẾ SO VỚI ĐỊNH MỨC)")
    cons_df = pd.DataFrame([
        {"Hạng mục": "CO₂ (t/t urê)", "Thực tế": co2_t_t, "Định mức E-report": 0.750, "Ghi chú": "Tính từ 06FIC1006 / 07WI2631"},
        {"Hạng mục": "Hơi Stripper MP (t/t urê)", "Thực tế": stm_t_t, "Định mức E-report": None, "Ghi chú": "Tính từ 06FI1013 / 07WI2631"},
        {"Hạng mục": "Hơi quy đổi ước tính (GJ/t)", "Thực tế": stm_gj_t, "Định mức E-report": 3.181, "Ghi chú": "Ước tính; cần tag hơi HP tổng 06FI1033"},
        {"Hạng mục": "NH₃ (t/t urê)", "Thực tế": None, "Định mức E-report": 0.568, "Ghi chú": "Cần bật tag NH3_Consumption_for_Ure"},
        {"Hạng mục": "Điện năng (GJ/t)", "Thực tế": None, "Định mức E-report": 0.567, "Ghi chú": "Cần bật tag Elec._Cons._Urea"},
        {"Hạng mục": "Tiêu hao phụ trợ (GJ/t)", "Thực tế": None, "Định mức E-report": 0.299, "Ghi chú": "Theo định mức E-report"},
        {"Hạng mục": "Tổng tiêu hao năng lượng (GJ/t)", "Thực tế": None, "Định mức E-report": 4.046, "Ghi chú": "Hơi HP + Điện + Phụ trợ"},
    ])
    rep.table(cons_df, "Đối chiếu tiêu hao thực tế với định mức mẫu E-report",
              number_cols={"Thực tế": 3, "Định mức E-report": 3})

    if len(daily_prod) > 1:
        fig, ax = plt.subplots(figsize=(9, 2.8))
        labels = [d.strftime("%d/%m") for d in daily_prod.index]
        ax.bar(labels, daily_prod.values, color=ACCENT, width=0.55)
        ax.axhline(avg_7d, color=MUTED, ls="--", lw=1.0, label=f"TB 7 ngày ({fmt(avg_7d, 0)} t)")
        ax.set_title("Sản lượng 7 ngày gần nhất (tấn urê/ngày)", fontsize=10, loc="left")
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)
        rep.figure(fig, "Biểu đồ sản lượng 7 ngày")

    rep.h1("III. CẢNH BÁO PI & BACKLOG / TỒN ĐỌNG ĐANG MỞ")
    al = A.alarms(pi, tags_cfg, end)
    if al:
        rep.bullets([f"[{a.level}] {a.area}: {a.text}" for a in al])
    else:
        rep.para("Không có cảnh báo bất thường từ PI.")

    bl = backlog_items or []
    if bl:
        p1 = sum(1 for x in bl if x.get("priority") == "P1")
        p2 = sum(1 for x in bl if x.get("priority") == "P2")
        p3 = sum(1 for x in bl if x.get("priority") == "P3")
        rep.para(f"Tổng Backlog đang mở: {len(bl)} (P1: {p1} · P2: {p2} · P3: {p3}).", size=9.5)
        bl_df = pd.DataFrame([{
            "ƯT": x.get("priority", ""),
            "Thiết bị": x.get("equipment", ""),
            "Khu vực": x.get("area", ""),
            "Hiện tượng / Nội dung": x.get("description", ""),
            "Xưởng BD": x.get("workshop", ""),
            "Loại CV": x.get("work_type", ""),
            "Số WR": x.get("wr_no", ""),
            "Ngày PS": x.get("created_date", ""),
            "Ngày tồn": x.get("age_days", 0),
        } for x in bl])
        rep.table(bl_df, "Danh sách Backlog / Tồn đọng đang mở (nhập từ Web App)")
    else:
        rep.para("Hiện chưa có hạng mục Backlog / Tồn đọng nào đang mở.")

    rep.h1("IV. NHÂN SỰ ĐI CA (KHUNG MẪU E-REPORT)")
    ns_df = pd.DataFrame([
        {"STT": 1, "Cương vị DCS": "Trưởng ca", "Nhân sự DCS": "", "Cương vị Field": "Trưởng Field", "Nhân sự Field": ""},
        {"STT": 2, "Cương vị DCS": "Cao áp - Máy nén", "Nhân sự DCS": "", "Cương vị Field": "Máy nén", "Nhân sự Field": ""},
        {"STT": 3, "Cương vị DCS": "Trung áp", "Nhân sự DCS": "", "Cương vị Field": "THTH", "Nhân sự Field": ""},
        {"STT": 4, "Cương vị DCS": "Thấp áp - XLN", "Nhân sự DCS": "", "Cương vị Field": "Chân không - XLN", "Nhân sự Field": ""},
        {"STT": 5, "Cương vị DCS": "Chân không - Tạo hạt", "Nhân sự DCS": "", "Cương vị Field": "Tạo hạt", "Nhân sự Field": ""},
    ])
    rep.table(ns_df, "Bảng phân công nhân sự đi ca (Trưởng ca xác nhận)")

    rep.h1("V. GHI CHÚ & KẾT LUẬN CỦA TRƯỞNG CA / KỸ SƯ CÔNG NGHỆ")
    rep.para("Ghi chú vận hành / Tồn đọng bàn giao ca: ...........................................................................", size=9.5)
    return rep.save(_fname(cfg, "BC_van_hanh_ngay_Ereport", start, end), cfg["report"]["pdf"])


# ====================================================================== 3. ĐÁNH GIÁ SAU SỰ CỐ
def report_post_incident(pi, cfg, tags_cfg, end, trip: dt.datetime | None = None, lookback_days=10):
    meta = _meta(tags_cfg)
    thr = tags_cfg["rules"]["running_co2_nm3h"]
    ev = A.detect_events(pi, end - dt.timedelta(days=lookback_days), end, thr)
    trips = [e for e in ev if e.kind == "trip"]
    if trip is None:
        if not trips:
            raise ValueError("Không tìm thấy lần mất CO₂ nào trong khoảng thời gian đã chọn.")
        trip = trips[-1].time
    restarts = [e for e in ev if e.kind == "restart" and e.time > trip]
    restart = restarts[0].time if restarts else None
    bstart = trip - dt.timedelta(days=5)
    ds = A.load(pi, tags_cfg, bstart, end)
    df = ds.proc
    run = A.running_mask(df, thr)
    der = A.derived(df)
    base = (df.index < trip - dt.timedelta(hours=1)) & run
    periods = {}
    if restart:
        d0 = (restart + dt.timedelta(hours=21)).replace(hour=0, minute=0)
        d = d0
        while d < end:
            m = (df.index >= d) & (df.index < d + dt.timedelta(days=1)) & run
            if m.any():
                periods[f"{d:%d/%m}"] = m
            d += dt.timedelta(days=1)
    rep = Report(cfg, "Đánh giá vận hành sau khởi động lại – Xưởng Urê",
                 f"Sự cố {trip:%H:%M %d/%m/%Y}" + (f" · chạy lại {restart:%H:%M %d/%m/%Y}" if restart else " · chưa chạy lại"))
    _info(rep, cfg, bstart, end, [f"Mốc so sánh: {bstart:%d/%m %H:%M} – {trip:%d/%m %H:%M} (giờ xưởng chạy)"])

    # sản lượng hụt
    ref = cfg.get("reference_product_tph") or df.loc[base, "07WI2631"].mean()
    after = df.index >= trip.replace(minute=0)
    short = (ref - df.loc[after, "07WI2631"].fillna(0)).clip(lower=None)
    rep.h1("1. Tóm tắt")
    last_day = list(periods.values())[-1] if periods else None
    load = df.loc[last_day, "06FIC1006"].mean() / df.loc[base, "06FIC1006"].mean() * 100 if last_day is not None else float("nan")
    rep.kpis([(fmt((restart - trip).total_seconds() / 3600, 1) + " h" if restart else "–", "Thời gian dừng",
               "mất CO₂ → CO₂ vào lại"),
              (fmt(load, 1) + " %", "Tải CO₂ ngày cuối", "so với trước sự cố"),
              (fmt(short.sum(), 0) + " t", "Sản phẩm hụt", f"so với {fmt(ref, 1)} t/h"),
              (str(len(A.alarms(pi, tags_cfg, end))), "Cảnh báo hiện tại", "xem mục 4")])
    rep.h1("2. Diễn biến dừng và khởi động lại")
    mc = A.motor_changes(pi, [m["tag"] for m in tags_cfg["motors"]], trip - dt.timedelta(minutes=10), end)
    dsc = {m["tag"]: m["desc"] for m in tags_cfg["motors"]}
    rows = [{"Thời điểm": e.time, "Diễn biến": e.text, "Số đo PI": e.value} for e in ev if e.time >= trip - dt.timedelta(minutes=10)]
    rows += [{"Thời điểm": r["Thời điểm"], "Diễn biến": f"{dsc.get(r['Tag'], r['Tag'])} {r['Diễn biến']}",
              "Số đo PI": f"{r['Tag']} {r['Từ']:g} → {r['Sang']:g}"} for _, r in mc.iterrows()]
    if restart:
        co2 = df["06FIC1006"]
        bl = df.loc[base, "06FIC1006"].mean()
        for pct in (90, 95):
            hit = co2[(co2.index > restart) & (co2 >= bl * pct / 100)]
            if len(hit):
                rows.append({"Thời điểm": hit.index[0], "Diễn biến": f"Tải CO₂ đạt {pct} % (TB giờ)",
                             "Số đo PI": f"06FIC1006 {fmt(hit.iloc[0])} Nm³/h"})
    rep.table(pd.DataFrame(rows).sort_values("Thời điểm") if rows else pd.DataFrame(), "Diễn biến theo PI")
    rep.figure(trend_chart({"07FI2601 / 06FI1057 (%)": der["07FI2601 / 06FI1057 (%)"].where(run),
                            "Sản phẩm / dịch urê (%)": der["Sản phẩm / dịch urê (%)"].where(run)},
                           "Đối chiếu đồng hồ dịch urê sang tạo hạt", "%", accent="07FI2601 / 06FI1057 (%)",
                           events=[(trip, "sự cố")] + ([(restart, "chạy lại")] if restart else [])),
               "Tỷ lệ 07FI2601 và cân sản phẩm so với 06FI1057 (trung bình giờ)")
    rep.h1("3. So sánh thông số trước / sau")
    if periods:
        for g, gname in tags_cfg["groups"].items():
            _group_table(rep, df, meta, g, gname, base_mask=base, periods=periods)
        dk = A.compare(der, base, periods, {})
        rep.table(dk.drop(columns=["Tag", "Đơn vị"]), "Chỉ số tính từ PI")
    else:
        rep.para("Xưởng chưa chạy lại đủ một ngày để so sánh.")
    _lab_section(rep, ds, trip, end, tags_cfg)
    rep.table(A.carbamate_table(ds.lab), "Carbamate hồi lưu 06-AP-0007", number_cols={"N/C": 2, "H/C": 2})
    rep.h1("4. Cảnh báo và bất thường hiện tại")
    al = A.alarms(pi, tags_cfg, end)
    rep.table(pd.DataFrame([{"Mức": a.level, "Khu vực": a.area, "Nội dung": a.text,
                             "Từ": a.since if a.since else ""} for a in al]), "Cảnh báo tự động", widths=[1.8, 2.6, 10.5, 2.4])
    rep.h1("5. Hậu quả")
    sd = short.resample("1D").agg(["count", "sum"])
    act = df.loc[after, "07WI2631"].fillna(0).resample("1D").sum()
    t5 = pd.DataFrame({"Ngày": [d.strftime("%d/%m") for d in sd.index], "Số giờ": sd["count"].values,
                       "Sản phẩm (t)": act.values, "Theo mốc (t)": sd["count"].values * ref, "Hụt (t)": sd["sum"].values})
    tot = pd.DataFrame([{"Ngày": "Tổng", "Số giờ": t5["Số giờ"].sum(), "Sản phẩm (t)": t5["Sản phẩm (t)"].sum(),
                         "Theo mốc (t)": t5["Theo mốc (t)"].sum(), "Hụt (t)": t5["Hụt (t)"].sum()}])
    rep.table(pd.concat([t5, tot]), "Sản lượng theo ngày (cân 07WI2631)",
              number_cols={"Số giờ": 0, "Sản phẩm (t)": 0, "Theo mốc (t)": 0, "Hụt (t)": 0})
    rep.h1("6. Kiến nghị")
    recs = [f"[{a.level}] {a.text}" for a in al if a.level in ("Khẩn", "Cao")]
    recs += A.suggestions(A.lab_table(ds.lab))
    rep.bullets(recs or ["Không có kiến nghị tự động. Kỹ sư bổ sung."])
    rep.para("Kỹ sư bổ sung kiến nghị, đơn vị thực hiện và nhận định nguyên nhân.", italic=True, size=8.5)
    return rep.save(_fname(cfg, "DG_sau_su_co", trip, end), cfg["report"]["pdf"])


# ====================================================================== 4. ĐIỀU TRA SỰ CỐ
def report_investigation(pi, cfg, tags_cfg, t0: dt.datetime | None = None, end: dt.datetime | None = None,
                         before_min=5, after_min=60):
    end = end or dt.datetime.now()
    thr = tags_cfg["rules"]["running_co2_nm3h"]
    if t0 is None:
        ev = A.detect_events(pi, end - dt.timedelta(days=7), end, thr)
        trips = [e for e in ev if e.kind == "trip"]
        if not trips:
            raise ValueError("Không tìm thấy lần mất CO₂ nào trong 7 ngày. Chọn thời điểm sự kiện ở mục tùy chọn.")
        t0 = trips[-1].time
    a, b = t0 - dt.timedelta(minutes=before_min), t0 + dt.timedelta(minutes=after_min)
    # quét trạng thái động cơ toàn nhà máy
    names = []
    for pat in tags_cfg["motor_scan_patterns"]:
        try:
            names += [n for n in pi.search(pat, 3000) if re.fullmatch(r"\d\d[PBMVKSF]\d{5}[A-Z]{0,2}", n)]
        except Exception:
            pass
    names = sorted(set(names))
    mc = A.motor_changes(pi, names, a, b)
    stops = mc[mc["Sang"] == 0] if not mc.empty else mc
    first = stops["Thời điểm"].min() if not stops.empty else t0
    rep = Report(cfg, "Báo cáo điều tra sự cố – Xưởng Urê",
                 f"Sự kiện {t0:%H:%M:%S %d/%m/%Y} · khung {a:%H:%M} – {b:%H:%M}")
    _info(rep, cfg, a, b, [f"Quét {len(names)} tag trạng thái động cơ theo mẫu {', '.join(tags_cfg['motor_scan_patterns'])}",
                           "Chưa có sổ sự kiện DCS / ESD / ECS: tín hiệu kích hoạt liên động cần đối chiếu first-out."])
    rep.h1("1. Tóm tắt")
    first_txt = first.strftime("%H:%M:%S") if hasattr(first, "strftime") else str(first)
    rep.kpis([(str(len(stops)), "Động cơ dừng", f"từ {first_txt}"),
              (t0.strftime("%H:%M:%S"), "Mất CO₂ vào R06101", "06FIC1006"),
              (str(len(mc[mc["Sang"] == 2]) if not mc.empty else 0), "Động cơ chạy lại / tự chạy", "trong khung")])
    rep.para("Nhận định ban đầu (kỹ sư bổ sung): ……", italic=True)
    rep.h1("2. Diễn biến")
    tl = mc.copy()
    if not tl.empty:
        tl["Xưởng"] = tl["Tag"].str[:2].map({"04": "Amoniac", "06": "Urê", "07": "Urê", "20": "Phụ trợ", "29": "Phụ trợ"}).fillna("")
        tl["Số đo PI"] = tl["Tag"] + " " + tl["Từ"].map(lambda v: f"{v:g}") + " → " + tl["Sang"].map(lambda v: f"{v:g}")
        tl = tl[["Thời điểm", "Xưởng", "Tag", "Diễn biến", "Số đo PI"]]
        tl["Thời điểm"] = tl["Thời điểm"].map(lambda t: t.strftime("%H:%M:%S"))
    rep.table(tl, "Thay đổi trạng thái động cơ (2 = chạy, 0 = dừng)")
    key = ["06FIC1006", "06PI1018", "07WI2631", "07FI2601", "07PI2504"]
    fine = pi.interpolated(key, a, b, "10s")
    fig, axs = plt.subplots(len(key), 1, figsize=(10, 1.6 * len(key)), sharex=True)
    meta = _meta(tags_cfg)
    for ax, t in zip(axs, key):
        ax.plot(fine.index, fine[t], color=ACCENT, lw=1.4)
        ax.set_ylabel(f"{t}\n{meta.get(t, {}).get('unit', '')}", fontsize=7.5)
        ax.axvline(t0, color="#c0392b", lw=0.8)
        ax.grid(axis="y", alpha=0.3)
        ax.tick_params(labelsize=7)
    fig.suptitle("Diễn biến các tag chính quanh thời điểm sự cố", x=0.02, ha="left", fontsize=11, fontweight="bold")
    rep.figure(fig, f"Nội suy 10 giây {a:%H:%M} – {b:%H:%M}; vạch đỏ: mất CO₂")
    rep.h1("3. Thiết bị dừng")
    if not stops.empty:
        dsc = {m["tag"]: m["desc"] for m in tags_cfg["motors"]}
        st = stops.copy()
        st["Chức năng"] = st["Tag"].map(lambda t: dsc.get(t, ""))
        st["Sau đó"] = [("chạy lại " + mc[(mc["Tag"] == r.Tag) & (mc["Sang"] == 2) & (mc["Thời điểm"] > r._1)]["Thời điểm"].min().strftime("%H:%M:%S"))
                        if not mc[(mc["Tag"] == r.Tag) & (mc["Sang"] == 2) & (mc["Thời điểm"] > r._1)].empty else "chưa chạy lại trong khung"
                        for r in st.itertuples()]
        st["Dừng lúc"] = st["Thời điểm"].map(lambda t: t.strftime("%H:%M:%S"))
        rep.table(st[["Tag", "Chức năng", "Dừng lúc", "Sau đó"]], "Động cơ dừng (chức năng, thanh cái: kỹ sư bổ sung)")
    rep.h1("4. Phân tích nguyên nhân")
    rep.para("Kỹ sư bổ sung: sự kiện ban đầu, liên động, đối chiếu sổ sự kiện ECS / first-out.", italic=True)
    rep.h1("5. Hậu quả")
    hp = pi.summary(["07WI2631", "06FIC1006"], t0.replace(minute=0) - dt.timedelta(hours=3), min(end, b + dt.timedelta(hours=4)), "1h")
    rep.table(hp.reset_index().rename(columns={"index": "Giờ", "07WI2631": "Sản phẩm (t/h)", "06FIC1006": "CO₂ (Nm³/h)"}),
              "Sản lượng và tải theo giờ")
    rep.h1("6. Kết luận và kiến nghị")
    rep.para("Kỹ sư bổ sung.", italic=True)
    return rep.save(_fname(cfg, "DT_su_co", a, b), cfg["report"]["pdf"])
