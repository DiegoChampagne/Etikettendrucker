#!/usr/bin/env python3
"""Gesundheitspruefung fuer den Container: antwortet das Programm auf dem
Port des ersten Raums? (Ports werden aus /data/config.json gelesen.)"""
import json
import os
import sys
import urllib.request
from pathlib import Path

data_dir = Path(os.environ.get("ETIKETTEN_DATA_DIR", "/data"))
cfg_path = data_dir / "config.json"
if not cfg_path.exists():
    cfg_path = Path(os.environ.get("ETIKETTEN_CONFIG_SEED", "/app/config.docker.json"))
try:
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    port = (cfg.get("stations") or [{"port": cfg.get("port", 5000)}])[0]["port"]
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception as e:  # noqa: BLE001
    print(e)
    sys.exit(1)
