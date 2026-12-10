"""Khởi động web app. Mở trình duyệt tại http://localhost:8501
   Tham số:  --mock   chạy dữ liệu giả lập (không cần mạng nhà máy)
             --host 0.0.0.0  cho máy khác trong mạng truy cập
             --port 8501
"""
import argparse, os, sys, threading, webbrowser

p = argparse.ArgumentParser()
p.add_argument("--mock", action="store_true")
p.add_argument("--host", default="127.0.0.1")
p.add_argument("--port", type=int, default=8501)
p.add_argument("--no-browser", action="store_true")
p.add_argument("--check", action="store_true", help="kiểm tra kết nối PI và danh mục tag rồi thoát")
a = p.parse_args()
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())
if a.mock:
    os.environ["PI_MOCK"] = "1"
    os.environ.setdefault("PI_NOW", "2026-12-01 23:00")   # xem lại sự cố mẫu 27/11
if a.check:
    import yaml
    from app.pi_client import make_client
    cfg = yaml.safe_load(open("config/config.yaml", encoding="utf-8"))
    tags = yaml.safe_load(open("config/tags.yaml", encoding="utf-8"))
    pi = make_client(cfg)
    try:
        pi.ping(); print("Kết nối PI: OK", cfg["pi"]["base_url"])
    except Exception as e:
        print("Kết nối PI: LỖI –", e); sys.exit(1)
    names = [t["tag"] for t in tags["tags"]] + [m["tag"] for m in tags["motors"]]
    names += [v for g in ("reactor_out", "carbamate", "melt", "product") for v in tags["lab"][g].values()]
    miss = [n for n in names if hasattr(pi, "webid") and not pi.webid(n)]
    print(f"Tag tìm thấy: {len(names) - len(miss)}/{len(names)}")
    for n in miss:
        print("  KHÔNG có trên PI:", n)
    sys.exit(0)
import uvicorn, socket

if a.host == "0.0.0.0":
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    print("=" * 64)
    print("  CHẾ ĐỘ CHIA SẺ MẠNG NỘI BỘ (LAN / VPN)")
    print(f"  - Trên máy này      : http://localhost:{a.port}")
    for ip in sorted(ips):
        print(f"  - Gửi cho đồng nghiệp: http://{ip}:{a.port}")
    print("  (Nếu Windows Firewall hỏi, bấm 'Allow access' cho mạng Private/Domain)")
    print("=" * 64)

if not a.no_browser:
    threading.Timer(2, lambda: webbrowser.open(f"http://localhost:{a.port}")).start()
uvicorn.run("app.main:app", host=a.host, port=a.port, log_level="warning")
