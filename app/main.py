"""Web app Tối ưu vận hành Xưởng Urê – Tạo hạt. Chạy: python run.py"""
from __future__ import annotations

import datetime as dt
import math
import os
import threading
import time
import traceback

import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics as A
from . import anomaly as AN
from . import benchmark as B
from . import kpi as K
from . import quality as Q
from . import reports as R
from . import state as S
from . import visuals as V
from .alarm_log import AlarmLogStore
from .auth import AuthStore
from .backlog import BacklogStore
from .logging_cfg import setup_logging
from .pi_client import make_client
from .storage import HistoryStore

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
LOG = setup_logging(ROOT)
CFG = yaml.safe_load(open("config/config.yaml", encoding="utf-8"))
TAGS = yaml.safe_load(open("config/tags.yaml", encoding="utf-8"))
LIMITS_PATH = os.path.join(ROOT, "config", "limits.yaml")
LIMITS = yaml.safe_load(open(LIMITS_PATH, encoding="utf-8")).get("limits", {}) if os.path.exists(LIMITS_PATH) else {}
PI = make_client(CFG)
MODE = "giả lập" if PI.__class__.__name__ == "MockPIClient" else ("EPMS nội bộ (det)" if PI.__class__.__name__ == "DetPIClient" else "PI thật")
OUT = CFG["report"]["output_dir"]
os.makedirs(OUT, exist_ok=True)
DB_PATH = os.path.join(ROOT, "data", "history.sqlite")
STORE = HistoryStore(DB_PATH)
ALARM_LOG = AlarmLogStore(DB_PATH)
BACKLOG = BacklogStore(DB_PATH)
AUTH = AuthStore(DB_PATH)
SESSION_COOKIE = "ure_session"
LOG.info("Khởi động ứng dụng Xưởng Urê – chế độ: %s", MODE)
LOCK = threading.Lock()
_cache: dict = {}

app = FastAPI(title="Tối ưu vận hành Xưởng Urê")


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in ("/api/status", "/api/auth/me", "/api/auth/login", "/api/auth/logout"):
        if os.environ.get("PI_DISABLE_AUTH") != "1":
            user = AUTH.get_user_by_token(request.cookies.get(SESSION_COOKIE))
            if not user:
                return JSONResponse({"detail": "Vui lòng đăng nhập để sử dụng."}, status_code=401)
            request.state.user = user
            if path.startswith("/api/users") and user["role"] != "admin":
                return JSONResponse({"detail": "Chỉ tài khoản Admin mới có quyền quản lý người dùng."}, status_code=403)
            if user["role"] == "viewer" and request.method in ("POST", "PATCH", "DELETE") and path.startswith(("/api/backlog", "/api/alarms/log")):
                return JSONResponse({"detail": "Tài khoản Chỉ xem không có quyền chỉnh sửa."}, status_code=403)
    return await call_next(request)

for _sub in ("css", "js", "vendor"):
    _p = os.path.join(ROOT, "web", _sub)
    if os.path.isdir(_p):
        app.mount(f"/{_sub}", StaticFiles(directory=_p), name=_sub)


def now() -> dt.datetime:
    # Chế độ giả lập: đặt PI_NOW="2026-12-01 23:00" để xem lại sự cố mẫu
    v = os.environ.get("PI_NOW")
    return dt.datetime.fromisoformat(v) if v else dt.datetime.now().replace(second=0, microsecond=0)


def clean(x):
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    if isinstance(x, (pd.Timestamp, dt.datetime)):
        return x.strftime("%Y-%m-%d %H:%M")
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


def cached(key, ttl, fn):
    c = _cache.get(key)
    if c and time.time() - c[0] < ttl:
        return c[1]
    v = fn()
    _cache[key] = (time.time(), v)
    return v


@app.get("/", response_class=HTMLResponse)
def index():
    return open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


@app.get("/api/status")
def status():
    try:
        PI.ping()
        ok, err = True, ""
    except Exception as e:
        ok, err = False, str(e)[:300]
    return {"ok": ok, "mode": MODE, "error": err, "now": now().strftime("%d/%m/%Y %H:%M"),
            "server": CFG["pi"]["base_url"]}


@app.get("/api/overview")
def overview(hours: int = 48, date: str | None = None):
    """date = "YYYY-MM-DD": xem ngày vận hành đó (06h ngày chọn – 06h hôm sau); bỏ trống = hiện tại."""
    s0 = min(s["start"] for s in CFG["shifts"])
    if date:
        start = dt.datetime.fromisoformat(date).replace(hour=s0, minute=0)
        end = min(start + dt.timedelta(days=1), now())
        if end <= start:
            raise HTTPException(400, "Ngày chọn chưa có số liệu.")
        label = f"Ngày vận hành {start:%d/%m/%Y} ({s0:02d}h – {s0:02d}h hôm sau)"
        span = "trong ngày"
    else:
        end = now()
        start = end - dt.timedelta(hours=hours)
        label = f"Hiện tại – {hours} giờ gần nhất"
        span = f"{hours} giờ"

    def build():
        ds = A.load(PI, TAGS, start, end)
        df = ds.proc
        der = A.derived(df)
        run = A.running_mask(df, TAGS["rules"]["running_co2_nm3h"])
        last = df.tail(1)
        meta = {t["tag"]: t for t in TAGS["tags"]}
        lt = A.lab_table(ds.lab)
        lab_last = lt.iloc[-1].to_dict() if not lt.empty else {}
        prod = ds.lab
        q = {}
        for k in ("product.moisture", "product.nitrogen", "product.biuret", "melt.urea"):
            s = prod.get(k)
            if s is not None and len(s):
                q[k] = {"v": float(s.iloc[-1]), "t": s.index[-1]}
        kpi = {
            "co2": float(last["06FIC1006"].iloc[0]),
            "co2_ref": float(df.loc[run, "06FIC1006"].quantile(0.9)) if run.any() else None,
            "nh3co2": float(last["06FFI1006"].iloc[0]),
            "prod": float(last["07WI2631"].iloc[0]),
            "prod_sum24": float(df["07WI2631"].tail(24).sum()),
            "prod_hours": int(min(24, len(df))),
            "steam": float(der["Hơi stripper / CO₂ (kg/Nm³)"].iloc[-1]),
            "eff": float(der["Hiệu suất CO₂ → sản phẩm (%)"].iloc[-1]),
            "meter": float(der["07FI2601 / 06FI1057 (%)"].iloc[-1]),
            "lab": lab_last, "quality": q,
        }
        series = {
            "t": [t.strftime("%d/%m %Hh") for t in df.index],
            "CO₂ 06FIC1006 (Nm³/h)": df["06FIC1006"].tolist(),
            "Sản phẩm 07WI2631 (t/h)": df["07WI2631"].tolist(),
            "NH₃/CO₂ 06FFI1006": df["06FFI1006"].tolist(),
            "Hơi stripper / CO₂ (kg/Nm³)": der["Hơi stripper / CO₂ (kg/Nm³)"].tolist(),
            "07FI2601 / 06FI1057 (%)": der["07FI2601 / 06FI1057 (%)"].tolist(),
            "Chênh áp buồng 2 07PDI2603 (kPa)": df["07PDI2603"].tolist(),
            "Acid 07FIC2646 (kg/h)": df["07FIC2646"].tolist(),
        }
        al = [{"level": a.level, "area": a.area, "text": a.text, "since": a.since} for a in A.alarms(PI, TAGS, end)]
        groups = {}
        for g, name in TAGS["groups"].items():
            rows = []
            for t, m in meta.items():
                if m["group"] != g or t not in df:
                    continue
                v = float(df[t].iloc[-1])
                bad = ("lo" in m and v < m["lo"]) or ("hi" in m and v > m["hi"])
                rows.append({"tag": t, "desc": m["desc"], "unit": m["unit"], "v": v, "avg": float(df.loc[run, t].mean()),
                             "lo": m.get("lo"), "hi": m.get("hi"), "bad": bool(bad)})
            groups[name] = rows
        states = S.classify_states(df, running_thr=TAGS["rules"]["running_co2_nm3h"])
        state_counts = S.state_summary(states)
        cur_state = str(states.iloc[-1]) if len(states) else "Không rõ"
        quals = Q.assess_dataframe(df, meta)
        rel = {
            "co2": Q.kpi_reliability(quals, ["06FIC1006"]),
            "nh3co2": Q.kpi_reliability(quals, ["06FFI1006"]),
            "prod": Q.kpi_reliability(quals, ["07WI2631"]),
            "steam": Q.kpi_reliability(quals, ["06FI1013", "06FIC1006"]),
            "eff": Q.kpi_reliability(quals, ["07WI2631", "06FIC1006"]),
            "meter": Q.kpi_reliability(quals, ["07FI2601", "06FI1057"]),
        }
        return clean({"kpi": kpi, "series": series, "alarms": al, "groups": groups, "label": label, "span": span,
                      "updated": end.strftime("%d/%m/%Y %H:%M"), "suggest": A.suggestions(lt),
                      "state": cur_state, "state_counts": state_counts, "reliability": rel})
    try:
        return cached(f"ov{hours}{date}{end:%Y%m%d%H%M}", 600 if date else 60, build)
    except Exception as e:
        raise HTTPException(500, f"Lỗi đọc PI: {e}")


@app.get("/api/history/stats")
def history_stats():
    return STORE.stats()


@app.post("/api/history/sync")
def history_sync(hours: int = 48):
    with LOCK:
        res = STORE.sync_incremental(PI, TAGS, now(), default_lookback_hours=hours)
    return {"ok": True, **res, "stats": STORE.stats()}


@app.get("/api/visuals")
def visuals(hours: int = 48, date: str | None = None):
    """Dữ liệu trực quan G1: Mimic, Heatmap độ lệch, Cửa sổ vận hành, Sankey."""
    s0 = min(s["start"] for s in CFG["shifts"])
    if date:
        start = dt.datetime.fromisoformat(date).replace(hour=s0, minute=0)
        end = min(start + dt.timedelta(days=1), now())
        if end <= start:
            raise HTTPException(400, "Ngày chọn chưa có số liệu.")
    else:
        hours = max(8, min(168, hours))
        end = now()
        start = end - dt.timedelta(hours=hours)

    def build():
        ds = A.load(PI, TAGS, start, end)
        al = A.alarms(PI, TAGS, end)
        return clean(V.build_visuals(ds, TAGS, al))

    try:
        return cached(f"vis{hours}{date}{end:%Y%m%d%H%M}", 600 if date else 60, build)
    except Exception as e:
        raise HTTPException(500, f"Lỗi tạo dữ liệu trực quan: {e}")


@app.get("/api/deep")
def deep(hours: int = 72, tag: str = "06TI1017", group: str = "tong_hop"):
    """Dữ liệu phân tích chuyên sâu G2: KPI công nghệ, OEE, Carbon gap, SPC, PCA đa biến."""
    hours = max(24, min(336, hours))
    end = now()
    start = end - dt.timedelta(hours=hours)

    def build():
        ds = A.load(PI, TAGS, start, end)
        df = ds.proc
        run = A.running_mask(df, TAGS["rules"]["running_co2_nm3h"])
        states = S.classify_states(df, running_thr=TAGS["rules"]["running_co2_nm3h"])
        steady = S.steady_mask(states)
        ref_mask = steady if steady.sum() >= 12 else run
        meta = {t["tag"]: t for t in TAGS["tags"]}
        quals = Q.assess_dataframe(df, meta)

        spec = K.specific_consumptions(df, ref_mask, quals)
        lt = A.lab_table(ds.lab)
        syn = K.synthesis_approach(df, lt)
        oee = K.plant_oee(df, ds.lab, TAGS)
        cgap = K.daily_carbon_gap(df, run)

        sel_tag = tag if tag in df.columns else ("06TI1017" if "06TI1017" in df.columns else df.columns[0])
        spc = AN.spc_analysis(df[sel_tag], ref_mask=ref_mask)

        grp_tags = [t["tag"] for t in TAGS["tags"] if t["group"] == group and t["tag"] in df.columns]
        if len(grp_tags) < 3:
            grp_tags = [t["tag"] for t in TAGS["tags"] if t["tag"] in df.columns][:8]
        pca = AN.pca_monitor(df, grp_tags, ref_mask=ref_mask)

        avail_tags = [{"tag": t["tag"], "desc": t["desc"], "unit": t.get("unit", "")}
                      for t in TAGS["tags"] if t["tag"] in df.columns]
        avail_groups = [{"key": k, "name": v} for k, v in TAGS["groups"].items()]

        return clean({
            "hours": hours,
            "tag": sel_tag,
            "group": group,
            "available_tags": avail_tags,
            "available_groups": avail_groups,
            "kpis": {"specific": spec, "synthesis": syn, "oee": oee, "carbon_gap": cgap},
            "spc": spc,
            "pca": pca,
            "updated": end.strftime("%d/%m/%Y %H:%M"),
        })

    try:
        return cached(f"deep{hours}{tag}{group}{end:%Y%m%d%H%M}", 120, build)
    except Exception as e:
        raise HTTPException(500, f"Lỗi phân tích chuyên sâu: {e}")


@app.get("/api/optimize")
def optimize(hours: int = 168):
    """G3 – Đối chuẩn vùng vận hành tốt nhất (P10–P90) và gợi ý hướng điều chỉnh."""
    hours = max(48, min(720, hours))
    end = now()
    start = end - dt.timedelta(hours=hours)

    def build():
        ds = A.load(PI, TAGS, start, end)
        df = ds.proc
        states = S.classify_states(df, running_thr=TAGS["rules"]["running_co2_nm3h"])
        steady = S.steady_mask(states)
        res = B.find_best_operating_window(df, TAGS, steady_mask=steady, top_pct=0.10)
        res["hours"] = hours
        res["updated"] = end.strftime("%d/%m/%Y %H:%M")
        return clean(res)

    try:
        return cached(f"opt{hours}{end:%Y%m%d%H%M}", 300, build)
    except Exception as e:
        LOG.exception("Lỗi phân tích tối ưu")
        raise HTTPException(500, f"Lỗi phân tích tối ưu: {e}")


class AlarmAckReq(BaseModel):
    area: str
    level: str = "CẢNH BÁO"
    alarm_text: str
    status: str = "Đã xem"
    cause: str = ""
    action: str = ""
    engineer: str = ""


@app.get("/api/alarms/log")
def get_alarm_logs(limit: int = 50):
    return {"logs": ALARM_LOG.list_logs(limit=limit)}


@app.post("/api/alarms/log")
def post_alarm_log(req: AlarmAckReq):
    row = ALARM_LOG.add_log(
        area=req.area, level=req.level, alarm_text=req.alarm_text,
        status=req.status, cause=req.cause, action=req.action, engineer=req.engineer,
    )
    LOG.info("Kỹ sư xác nhận cảnh báo [%s] %s (%s)", req.area, req.alarm_text, req.engineer)
    return {"ok": True, "entry": row}


class BacklogCreateReq(BaseModel):
    equipment: str
    description: str
    priority: str = "P2"
    area: str = "Tổng hợp – Thu hồi"
    workshop: str = "Cơ khí"
    work_type: str = "Xử lý online"
    wr_no: str = ""
    note: str = ""
    created_date: str | None = None


class BacklogUpdateReq(BaseModel):
    status: str | None = None
    wr_no: str | None = None
    note: str | None = None


@app.get("/api/backlog")
def get_backlog(filter: str = "open"):
    only_open = filter != "all"
    return {
        "filter": "all" if not only_open else "open",
        "summary": BACKLOG.summary(),
        "items": BACKLOG.list_items(only_open=only_open),
    }


@app.post("/api/backlog")
def post_backlog(req: BacklogCreateReq):
    item = BACKLOG.add_item(
        equipment=req.equipment, description=req.description, priority=req.priority,
        area=req.area, workshop=req.workshop, work_type=req.work_type,
        wr_no=req.wr_no, note=req.note, created_date=req.created_date,
    )
    LOG.info("Thêm backlog [%s] %s: %s", item["priority"], item["equipment"], item["description"])
    return {"ok": True, "item": item}


@app.patch("/api/backlog/{item_id}")
def patch_backlog(item_id: int, req: BacklogUpdateReq):
    updated = BACKLOG.update_item(item_id, status=req.status, wr_no=req.wr_no, note=req.note)
    if not updated:
        raise HTTPException(404, "Không tìm thấy hạng mục backlog")
    return {"ok": True, "item": updated}


@app.delete("/api/backlog/{item_id}")
def delete_backlog(item_id: int):
    if not BACKLOG.delete_item(item_id):
        raise HTTPException(404, "Không tìm thấy hạng mục backlog")
    return {"ok": True}


# ------------------------------------------------------------ tài khoản & phân quyền
class LoginReq(BaseModel):
    username: str
    password: str


class ChangePwReq(BaseModel):
    old_password: str
    new_password: str


class UserCreateReq(BaseModel):
    username: str
    password: str
    full_name: str = ""
    role: str = "user"


class UserUpdateReq(BaseModel):
    full_name: str | None = None
    role: str | None = None
    active: bool | None = None
    new_password: str | None = None


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = AUTH.get_user_by_token(request.cookies.get(SESSION_COOKIE))
    return {"authenticated": bool(user), "user": user}


@app.post("/api/auth/login")
def auth_login(req: LoginReq, response: Response):
    res = AUTH.authenticate(req.username, req.password)
    if not res:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu (hoặc tài khoản đã bị khóa).")
    token, user = res
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=7 * 86400)
    LOG.info("Đăng nhập thành công: %s (%s)", user["username"], user["role"])
    return {"ok": True, "user": user}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    AUTH.logout(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.post("/api/auth/change-password")
def auth_change_pw(req: ChangePwReq, request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(401, "Chưa đăng nhập.")
    try:
        AUTH.change_own_password(user["id"], req.old_password, req.new_password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/users")
def list_users():
    return {"users": AUTH.list_users()}


@app.post("/api/users")
def create_user(req: UserCreateReq):
    try:
        u = AUTH.create_user(req.username, req.password, req.full_name, req.role)
    except ValueError as e:
        raise HTTPException(400, str(e))
    LOG.info("Admin tạo tài khoản mới: %s (%s)", u["username"], u["role"])
    return {"ok": True, "user": u}


@app.patch("/api/users/{user_id}")
def update_user(user_id: int, req: UserUpdateReq):
    try:
        u = AUTH.update_user(user_id, full_name=req.full_name, role=req.role,
                             active=req.active, new_password=req.new_password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not u:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    return {"ok": True, "user": u}


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int):
    try:
        ok = AUTH.delete_user(user_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not ok:
        raise HTTPException(404, "Không tìm thấy tài khoản.")
    return {"ok": True}


@app.get("/api/config")
def config_view():
    """Tab Cấu hình (chỉ xem): danh sách tag, giới hạn từ config/limits.yaml + nguồn, trạng thái PI."""
    try:
        ok = bool(PI.ping())
    except Exception:
        ok = False
    gmap = TAGS.get("groups", {})
    rows = []
    for t in TAGS.get("tags", []):
        lim = LIMITS.get(t["tag"], {})
        rows.append({
            "tag": t["tag"],
            "group_name": gmap.get(t.get("group", ""), t.get("group", "")),
            "desc": t.get("desc", ""),
            "unit": t.get("unit", ""),
            "lo": lim.get("lo", t.get("lo")),
            "hi": lim.get("hi", t.get("hi")),
            "nguon": lim.get("nguon", "tạm"),
        })
    server = CFG["pi"].get("det_base_url") if CFG["pi"].get("auth") == "det" else CFG["pi"].get("base_url")
    return {
        "pi": {"ok": ok, "mode": MODE, "server": server},
        "tags": rows,
    }


@app.get("/api/balance")
def balance(hours: int = 24):
    end = now()
    ds = A.load(PI, TAGS, end - dt.timedelta(hours=hours), end)
    run = A.running_mask(ds.proc, TAGS["rules"]["running_co2_nm3h"])
    melt = ds.lab.get("melt.urea")
    mu = float(melt.iloc[-1]) if melt is not None and len(melt) else None
    mb = A.mass_balance(ds.proc[run], mu) if run.any() else pd.DataFrame()
    return clean({"rows": mb.to_dict("records"), "melt_urea": mu, "hours": hours})


# ------------------------------------------------------------ báo cáo 1 click
def preset(kind: str):
    end = now()
    s0 = min(s["start"] for s in CFG["shifts"])
    day_end = end.replace(hour=s0, minute=0)
    if day_end > end:
        day_end -= dt.timedelta(days=1)
    if kind == "ca":
        starts = sorted(s["start"] for s in CFG["shifts"])
        cands = []
        for d in (end.date() - dt.timedelta(days=1), end.date()):
            for h in starts:
                b = dt.datetime.combine(d, dt.time(h)) + dt.timedelta(hours=8)
                if b <= end:
                    cands.append(b)
        b = max(cands)
        return b - dt.timedelta(hours=8), b
    if kind in ("ngay", "ereport_ngay", "cn_ngay"):
        return day_end - dt.timedelta(days=1), day_end
    if kind == "cn_tuan":
        return day_end - dt.timedelta(days=7), day_end
    if kind == "cn_thang":
        first = end.replace(day=1, hour=0, minute=0)
        prev_first = (first - dt.timedelta(days=1)).replace(day=1)
        return prev_first, first
    return None, end


class ReportReq(BaseModel):
    kind: str                    # ca | ngay | cn_ngay | cn_tuan | cn_thang | sau_su_co | dieu_tra
    start: str | None = None     # "YYYY-MM-DDTHH:MM" (để trống = mặc định 1 click)
    end: str | None = None


@app.post("/api/report")
def make_report(req: ReportReq):
    s, e = preset(req.kind)
    if req.start:
        s = dt.datetime.fromisoformat(req.start)
    if req.end:
        e = dt.datetime.fromisoformat(req.end)
    t0 = time.time()
    with LOCK:
        try:
            if req.kind == "ca":
                files = R.report_shift_day(PI, CFG, TAGS, s, e, "ca")
            elif req.kind == "ngay":
                files = R.report_shift_day(PI, CFG, TAGS, s, e, "ngày")
            elif req.kind == "ereport_ngay":
                bl_items = BACKLOG.list_items(only_open=True, ref_date=e.date())
                files = R.report_daily_ereport(PI, CFG, TAGS, s, e, backlog_items=bl_items)
            elif req.kind.startswith("cn_"):
                label = {"cn_ngay": "ngày", "cn_tuan": "tuần", "cn_thang": "tháng"}[req.kind]
                if req.start and req.end and req.kind == "cn_thang":
                    label = "kỳ"
                files = R.report_technology(PI, CFG, TAGS, s, e, label)
            elif req.kind == "sau_su_co":
                files = R.report_post_incident(PI, CFG, TAGS, e, trip=s if req.start else None)
            elif req.kind == "dieu_tra":
                files = R.report_investigation(PI, CFG, TAGS, s if req.start else None, e)
            else:
                raise HTTPException(400, "Loại báo cáo không hợp lệ")
        except HTTPException:
            raise
        except Exception as ex:
            traceback.print_exc()
            raise HTTPException(500, f"Không tạo được báo cáo: {ex}")
    return {"files": [os.path.basename(f) for f in files], "seconds": round(time.time() - t0, 1)}


@app.get("/api/files")
def files():
    fs = sorted((f for f in os.listdir(OUT) if f.endswith((".docx", ".pdf"))),
                key=lambda f: os.path.getmtime(os.path.join(OUT, f)), reverse=True)
    return [{"name": f, "size": os.path.getsize(os.path.join(OUT, f)),
             "time": dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(OUT, f))).strftime("%d/%m %H:%M")}
            for f in fs[:100]]


@app.get("/files/{name}")
def download(name: str):
    p = os.path.join(OUT, os.path.basename(name))
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, filename=os.path.basename(p))
