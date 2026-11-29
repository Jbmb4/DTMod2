#!/usr/bin/env python3
"""Safely diagnose CDN synchronization for the newest APK in panel downloads.

Prints only boolean checks, HTTP statuses, and CDN counts. Never prints the
embedded user ID, registration key, CDN URLs, API response body, or panel URL.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

ANDROID_USER_AGENT = "Dalvik/2.1.0 (Linux; U; Android 13; DTunnelMod)"


def read_env(panel_dir: Path) -> dict[str, str]:
    env_file = panel_dir / ".env"
    values: dict[str, str] = {}
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def read_database_path(panel_dir: Path, values: dict[str, str]) -> Path:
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


def response_metadata(body: bytes) -> tuple[int | None, bool, bool]:
    """Return CDN count, access-expired marker, and whether body is JSON."""
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, False, False
    if isinstance(payload, dict):
        count = len(payload["data"]) if isinstance(payload.get("data"), list) else None
        expired = payload.get("message") == "Acesso do usuário expirado."
        return count, expired, True
    if isinstance(payload, list):
        return len(payload), False, True
    return None, False, True


def query_endpoint(endpoint: str, user_id: str) -> tuple[int | None, int | None, bool, bool]:
    parsed = urlsplit(endpoint)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        return None, None, False, False
    request = Request(
        endpoint,
        headers={
            "Authorization": f"Bearer {user_id}",
            "Accept": "application/json",
            # The public edge blocks Python-urllib's default agent. Match Android
            # so this diagnostic tests the same public route as the generated APK.
            "User-Agent": ANDROID_USER_AGENT,
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=12) as response:
            count, expired, is_json = response_metadata(response.read())
            return response.status, count, expired, is_json
    except HTTPError as error:
        count, expired, is_json = response_metadata(error.read())
        return error.code, count, expired, is_json
    except (URLError, TimeoutError, OSError):
        return None, None, False, False


def query_public_panel(panel_url: str, user_id: str) -> tuple[int | None, int | None, bool, bool]:
    parsed = urlsplit(panel_url)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        return None, None, False, False
    endpoint = f"{parsed.scheme}://{parsed.netloc}/api/dtunnelmod/update?update=cdn"
    return query_endpoint(endpoint, user_id)


def query_local_panel(port: int, user_id: str) -> tuple[int | None, int | None, bool, bool]:
    endpoint = f"http://127.0.0.1:{port}/api/dtunnelmod/update?update=cdn"
    return query_endpoint(endpoint, user_id)


def print_api_result(label: str, result: tuple[int | None, int | None, bool, bool]) -> None:
    status, count, expired, is_json = result
    if status is None:
        print(f"{label}: SEM RESPOSTA (serviço, DNS, TLS ou rede)")
        return
    details = []
    if count is not None:
        details.append(f"CDNs retornadas: {count}")
    elif expired:
        details.append("API informou acesso expirado/inativo")
    elif not is_json:
        details.append("resposta não JSON")
    else:
        details.append("resposta JSON sem lista de CDNs")
    print(f"{label}: HTTP {status}; " + "; ".join(details))


def main() -> int:
    panel_dir = Path(__file__).resolve().parent.parent
    download_dir = panel_dir / "frontend" / "public" / "downloads"
    apks = [path for path in download_dir.glob("*.apk") if path.is_file()]
    if not apks:
        print("APK em frontend/public/downloads: NÃO ENCONTRADA")
        return 0

    apk_path = max(apks, key=lambda path: path.stat().st_mtime)
    print("APK mais recente em frontend/public/downloads: ENCONTRADA")
    age_minutes = max(0, int(time.time() - apk_path.stat().st_mtime)) // 60
    print(f"Idade aproximada da APK: {age_minutes} minuto(s)")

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
    provider_name = "PanelCdnInitProvider"
    provider_registered = any(
        provider_name.encode(encoding) in manifest_data
        for encoding in ("utf-8", "utf-16le", "utf-16be")
    )
    print("Provider REST CDN no manifesto:", "SIM" if provider_registered else "NÃO")
    fcm_present = b"/api/fcm/register" in dex_data or b"PanelFcmTokenRegistrar" in dex_data
    print("Registro FCM na APK:", "SIM" if fcm_present else "NÃO")

    try:
        settings = read_env(panel_dir)
        db_path = read_database_path(panel_dir, settings)
        local_count = active_cdn_count(db_path, user_id) if user_id else 0
        print(f"CDNs ativas para a conta gravada na APK: {local_count}")
        try:
            port = int(settings.get("PORT", "3000"))
            if not 1 <= port <= 65535:
                port = 3000
        except ValueError:
            port = 3000
    except (OSError, RuntimeError, sqlite3.Error):
        settings = {}
        port = 3000
        print("Consulta ao banco local: INDISPONÍVEL")

    if user_id and panel_url:
        print_api_result("API pública HTTPS", query_public_panel(panel_url, user_id))
        print_api_result("API local da VPS", query_local_panel(port, user_id))
    else:
        print("APIs pública/local: NÃO CONSULTADAS (asset ausente)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
