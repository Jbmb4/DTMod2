#!/usr/bin/env python3
"""Safely diagnose CDN synchronization for the newest APK in panel downloads.

Prints only boolean checks, HTTP status, and CDN counts. Never prints the
embedded user ID, registration key, CDN URLs, API response body, or panel URL.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


def read_database_path(panel_dir: Path) -> Path:
    env_file = panel_dir / ".env"
    values: dict[str, str] = {}
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")

    database_url = values.get("DATABASE_URL", "")
    if not database_url.startswith("file:"):
        raise RuntimeError("DATABASE_URL não aponta para um banco SQLite local.")

    raw_path = unquote(database_url[5:].split("?", 1)[0])
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = panel_dir / "prisma" / db_path
    db_path = db_path.resolve()
    if not db_path.is_file():
        raise RuntimeError("Arquivo do banco SQLite não encontrado.")
    return db_path


def active_cdn_count(db_path: Path, user_id: str) -> int:
    db_uri = db_path.as_uri() + "?mode=ro"
    with sqlite3.connect(db_uri, uri=True, timeout=10) as db:
        row = db.execute(
            'SELECT COUNT(*) FROM "cdn" WHERE user_id = ? AND status = ?',
            (user_id, "ACTIVE"),
        ).fetchone()
    return int(row[0]) if row else 0


def response_count(body: bytes) -> int | None:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return len(payload["data"])
    if isinstance(payload, list):
        return len(payload)
    return None


def query_panel(panel_url: str, user_id: str) -> tuple[int | None, int | None]:
    parsed = urlsplit(panel_url)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        return None, None
    endpoint = f"{parsed.scheme}://{parsed.netloc}/api/dtunnelmod/update"
    request = Request(
        endpoint,
        headers={"token": user_id, "update": "cdn", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=12) as response:
            body = response.read()
            return response.status, response_count(body)
    except HTTPError as error:
        # Do not print response body; it could contain server details.
        return error.code, response_count(error.read()) if error.code == 200 else None
    except (URLError, TimeoutError, OSError):
        return None, None


def main() -> int:
    panel_dir = Path(__file__).resolve().parent.parent
    download_dir = panel_dir / "frontend" / "public" / "downloads"
    apks = [path for path in download_dir.glob("*.apk") if path.is_file()]
    if not apks:
        print("APK em frontend/public/downloads: NÃO ENCONTRADA")
        return 0

    apk_path = max(apks, key=lambda path: path.stat().st_mtime)
    print("APK mais recente em frontend/public/downloads: ENCONTRADA")
    print(f"Idade aproximada da APK: {max(0, int(time.time() - apk_path.stat().st_mtime)) // 60} minuto(s)")

    try:
        with zipfile.ZipFile(apk_path) as apk:
            names = set(apk.namelist())
            user_id = apk.read("assets/user_id.txt").decode("utf-8").strip()
            app_config = json.loads(apk.read("assets/dtunnelmod.json").decode("utf-8"))
            panel_url = str(app_config.get("url", ""))
            manifest_data = apk.read("AndroidManifest.xml")
            dex_data = b"".join(
                apk.read(name)
                for name in sorted(names)
                if re.fullmatch(r"classes\d*\.dex", Path(name).name)
            )
    except (OSError, KeyError, UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile):
        print("Leitura do APK: FALHOU (asset ou arquivo inválido)")
        return 0

    print("user_id gravado na APK: SIM" if user_id else "user_id gravado na APK: NÃO")
    required_helpers = ("PanelCdnFetcher", "PanelCdnSync", "PanelCdnInitProvider")
    helper_results = {name: name.encode("ascii") in dex_data for name in required_helpers}
    print("Helpers REST CDN no DEX:", "SIM" if all(helper_results.values()) else "NÃO")
    provider_registered = b"PanelCdnInitProvider" in manifest_data
    print("Provider REST CDN no manifesto:", "SIM" if provider_registered else "NÃO")
    fcm_present = b"/api/fcm/register" in dex_data or b"PanelFcmTokenRegistrar" in dex_data
    print("Registro FCM na APK:", "SIM" if fcm_present else "NÃO")

    try:
        db_path = read_database_path(panel_dir)
        local_count = active_cdn_count(db_path, user_id) if user_id else 0
        print(f"CDNs ativas para a conta gravada na APK: {local_count}")
    except (OSError, RuntimeError, sqlite3.Error):
        local_count = None
        print("Consulta ao banco local: INDISPONÍVEL")

    status, api_count = query_panel(panel_url, user_id) if user_id and panel_url else (None, None)
    if status is None:
        print("Consulta HTTPS da APK à API: SEM RESPOSTA (verifique DNS/TLS/rede)")
    else:
        suffix = f"; CDNs retornadas: {api_count}" if api_count is not None else "; corpo não reconhecido"
        print(f"Consulta HTTPS da APK à API: HTTP {status}{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
