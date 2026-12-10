"""G4 – Cấu hình ghi log xoay vòng theo ngày (logs/app.log)."""
from __future__ import annotations

import logging
import os
from logging.handlers import TimedRotatingFileHandler


def setup_logging(root_dir: str) -> logging.Logger:
    log_dir = os.path.join(root_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "app.log")

    logger = logging.getLogger("xuong_ure")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = TimedRotatingFileHandler(log_path, when="midnight", backupCount=14, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    return logger
