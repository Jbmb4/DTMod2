"""Apply the SSH_XHTTP profile Checkuser fix without changing VPN routing."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
HELPER_SOURCE = SCRIPT_DIR / "xhttp-smali/XHttpCheckUserConfig.smali"

PROFILE_URL_BLOCK = '''    # SSH_XHTTP supplies a profile-specific URL; other modes keep the account URL.
    iget-object v1, v0, Lq4/m;->v:Ljava/lang/String;

    const-string v2, "SSH_XHTTP"

    invoke-static {v1, v2}, Lpb/j;->a(Ljava/lang/Object;Ljava/lang/Object;)Z

    move-result v1

    if-eqz v1, :cond_xhttp_use_global_url

    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->refreshProfileUrl(Landroid/content/Context;)V

    const-string v1, "xhttp_demo_private"

    const/4 v2, 0x0

    invoke-virtual {p0, v1, v2}, Landroid/content/Context;->getSharedPreferences(Ljava/lang/String;I)Landroid/content/SharedPreferences;

    move-result-object v1

    const-string v2, "xhttpCheckUserUrl"

    const/4 v3, 0x0

    invoke-interface {v1, v2, v3}, Landroid/content/SharedPreferences;->getString(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v1

    if-eqz v1, :cond_xhttp_use_global_url

    invoke-virtual {v1}, Ljava/lang/String;->length()I

    move-result v2

    if-lez v2, :cond_xhttp_use_global_url

    goto :cond_xhttp_url_ready

    :cond_xhttp_use_global_url
    iget-object v1, v0, Lq4/m;->x:Ljava/lang/String;

    :cond_xhttp_url_ready'''


def _required(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Required XHTTP patch target not found: {path}")
    return path.read_text(encoding="utf-8")


def _method(text: str, signature: str) -> tuple[int, int]:
    start = text.find(signature)
    if start < 0:
        raise RuntimeError(f"Method not found: {signature}")
    end = text.find(".end method", start)
    if end < 0:
        raise RuntimeError(f"Method terminator not found: {signature}")
    return start, end + len(".end method")


def _patch_checkuser(checkuser_path: Path) -> None:
    text = _required(checkuser_path)
    start, end = _method(text, ".method public static e(Landroid/content/Context;Z)V")
    method = text[start:end]
    if '"xhttpCheckUserUrl"' not in method:
        marker = "    iget-object v1, v0, Lq4/m;->x:Ljava/lang/String;"
        if method.count(marker) != 1:
            raise RuntimeError("Could not uniquely locate the global Checkuser URL fallback")
        method = method.replace(marker, PROFILE_URL_BLOCK, 1)
    elif '"SSH_XHTTP"' not in method:
        marker = '    const-string v1, "xhttp_demo_private"'
        if method.count(marker) != 1:
            raise RuntimeError("Could not uniquely locate the profile-specific Checkuser URL preference")
        mode_gate = '''    iget-object v1, v0, Lq4/m;->v:Ljava/lang/String;

    const-string v2, "SSH_XHTTP"

    invoke-static {v1, v2}, Lpb/j;->a(Ljava/lang/Object;Ljava/lang/Object;)Z

    move-result v1

    if-eqz v1, :cond_xhttp_use_global_url

    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->refreshProfileUrl(Landroid/content/Context;)V

'''
        method = method.replace(marker, mode_gate + marker, 1)
    refresh = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->refreshProfileUrl(Landroid/content/Context;)V"
    if refresh not in method:
        marker = '    const-string v1, "xhttp_demo_private"'
        if method.count(marker) != 1:
            raise RuntimeError("Could not uniquely locate the SSH_XHTTP Checkuser preference")
        method = method.replace(
            marker,
            "    invoke-static {p0}, " + refresh + "\n\n" + marker,
            1,
        )
    checkuser_path.write_text(text[:start] + method + text[end:], encoding="utf-8")


def _patch_config_update_handler(handler_path: Path) -> None:
    text = _required(handler_path)
    marker = 'const-string v0, "APP_CONFIG_UPDATE"'
    if text.count(marker) != 1:
        raise RuntimeError("Could not uniquely locate the APP_CONFIG_UPDATE handler")
    event_at = text.index(marker)
    method_start = text.rfind(".method", 0, event_at)
    method_end = text.find(".end method", event_at)
    if method_start < 0 or method_end < 0:
        raise RuntimeError("Malformed APP_CONFIG_UPDATE handler method")
    method_end += len(".end method")
    method = text[method_start:method_end]
    refresh_call = "    invoke-static {v12}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->refreshProfileUrl(Landroid/content/Context;)V"
    if refresh_call not in method:
        dispatch = "    sget-object v0, Le4/g;->H:Le4/g;"
        if method.count(dispatch) != 1:
            raise RuntimeError("Could not uniquely locate the APP_CONFIG_UPDATE activity dispatch")
        method = method.replace(dispatch, refresh_call + "\n\n" + dispatch, 1)
    handler_path.write_text(text[:method_start] + method + text[method_end:], encoding="utf-8")


def _patch_manual_update_diagnostics(manual_update_path: Path) -> None:
    text = _required(manual_update_path)
    start, end = _method(text, ".method public final b()Ljava/lang/Object;")
    method = text[start:end]
    block_start = method.find("    :pswitch_b\n")
    block_end = method.find("    :pswitch_data_0", block_start)
    if block_start < 0 or block_end < 0:
        raise RuntimeError("Could not isolate the manual app_config update branch")
    block = method[block_start:block_end]

    def insert_before(anchor: str, addition: str, marker: str) -> None:
        nonlocal block
        if marker in block:
            return
        if block.count(anchor) != 1:
            raise RuntimeError(f"Could not uniquely locate manual update diagnostic point: {marker}")
        block = block.replace(anchor, addition + anchor, 1)

    update_log = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->logManualUpdateIfXHttp(Ljava/lang/String;)V"
    version_log = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->logManualVersionComparisonIfXHttp(II)V"
    result_log = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->logManualConfigResultIfXHttp(Ljava/lang/String;)V"
    exception_log = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->logManualExceptionTypeIfXHttp(Ljava/lang/Exception;)V"

    insert_before(
        "    invoke-virtual {v2, v3}, Lc5/d;->k(Ljava/lang/String;)I",
        '    const-string v9, "SSH_XHTTP update diagnostic: manual refresh started; querying remote version"\n\n'
        f"    invoke-static {{v9}}, {update_log}\n\n",
        update_log,
    )
    insert_before(
        "    if-lt v8, v5, :cond_1f",
        f"    invoke-static {{v8, v5}}, {version_log}\n\n",
        version_log,
    )

    no_update_anchor = (
        "    if-lt v8, v5, :cond_1f\n\n"
        "    .line 1280\n"
        "    goto :goto_1d"
    )
    no_update_marker = "SSH_XHTTP update diagnostic: no newer app_config version"
    if no_update_marker not in block:
        if block.count(no_update_anchor) != 1:
            raise RuntimeError("Could not uniquely locate the no-update branch")
        block = block.replace(
            no_update_anchor,
            "    if-lt v8, v5, :cond_1f\n\n"
            f'    const-string v9, "{no_update_marker}"\n\n'
            f"    invoke-static {{v9}}, {update_log}\n\n"
            "    .line 1280\n"
            "    goto :goto_1d",
            1,
        )

    insert_before(
        "    invoke-virtual {v2, v3}, Lc5/d;->l(Ljava/lang/String;)Ljava/lang/String;",
        '    const-string v9, "SSH_XHTTP update diagnostic: downloading app_config JSON"\n\n'
        f"    invoke-static {{v9}}, {update_log}\n\n",
        "SSH_XHTTP update diagnostic: downloading app_config JSON",
    )

    response_anchor = "    move-result-object v2\n\n    .line 1285"
    response_call = f"    invoke-static {{v2}}, {result_log}"
    if response_call not in block:
        if block.count(response_anchor) != 1:
            raise RuntimeError("Could not uniquely locate the app_config JSON fetch result")
        block = block.replace(
            response_anchor,
            "    move-result-object v2\n\n" + response_call + "\n\n    .line 1285",
            1,
        )

    persist_anchor = "    invoke-virtual {v7, v3, v2}, Lcom/tencent/mmkv/MMKV;->d(Ljava/lang/String;Ljava/lang/String;)V"
    persist_marker = "SSH_XHTTP update diagnostic: app_config stored in MMKV"
    if persist_marker not in block:
        if block.count(persist_anchor) != 1:
            raise RuntimeError("Could not uniquely locate app_config persistence")
        block = block.replace(
            persist_anchor,
            persist_anchor
            + "\n\n    const-string v9, \""
            + persist_marker
            + "\"\n\n"
            + f"    invoke-static {{v9}}, {update_log}",
            1,
        )

    event_anchor = "    invoke-virtual {v0, v1}, Landroidx/lifecycle/c0;->g(Ljava/lang/Object;)V"
    event_marker = "SSH_XHTTP update diagnostic: app_config update event published"
    if event_marker not in block:
        if block.count(event_anchor) != 1:
            raise RuntimeError("Could not uniquely locate the app_config update event")
        block = block.replace(
            event_anchor,
            event_anchor
            + "\n\n    const-string v9, \""
            + event_marker
            + "\"\n\n"
            + f"    invoke-static {{v9}}, {update_log}",
            1,
        )

    insert_before(
        "    invoke-virtual {v0}, Ljava/lang/Throwable;->printStackTrace()V",
        f"    invoke-static {{v0}}, {exception_log}\n\n",
        exception_log,
    )

    updated_method = method[:block_start] + block + method[block_end:]
    manual_update_path.write_text(text[:start] + updated_method + text[end:], encoding="utf-8")


def _patch_launcher(launcher_path: Path) -> None:
    text = _required(launcher_path)
    start, end = _method(text, ".method public static start(Landroid/content/Context;Lg4/e;)V")
    method = text[start:end]
    capture = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->captureProfileUrl(Landroid/content/Context;Lg4/e;)V"
    if capture not in method:
        marker = "    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpHostBridge;->starting(Landroid/content/Context;)V"
        if marker not in method:
            raise RuntimeError("XHTTP start bridge marker not found")
        method = method.replace(
            marker,
            "    invoke-static {p0, p1}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->captureProfileUrl(Landroid/content/Context;Lg4/e;)V\n\n"
            + marker,
            1,
        )

    clear = "    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->clearProfileUrl(Landroid/content/Context;)V"
    if clear not in method:
        catch = re.search(
            r"(?m)^\s*\.catch Ljava/lang/Exception;[^\n]*:([A-Za-z0-9_]+)\s*$",
            method,
        )
        if not catch:
            raise RuntimeError("XHTTP service-start failure handler not found")
        label = catch.group(1)
        handler = re.search(
            rf"(?m)^(\s*:{re.escape(label)}\s*\n\s*move-exception\s+[vp]\d+\s*)$",
            method,
        )
        if not handler:
            raise RuntimeError("XHTTP service-start exception label is malformed")
        method = method[: handler.end()] + "\n\n" + clear + method[handler.end() :]

    launcher_path.write_text(text[:start] + method + text[end:], encoding="utf-8")


def _patch_bridge(bridge_path: Path) -> None:
    text = _required(bridge_path)
    start, end = _method(text, ".method public static stopped(Landroid/content/Context;)V")
    method = text[start:end]
    clear = "Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->clearProfileUrl(Landroid/content/Context;)V"
    if clear not in method:
        locals_line = re.search(r"(?m)^(\s*\.locals \d+\s*)$", method)
        if not locals_line:
            raise RuntimeError("XHTTP stopped-bridge locals declaration not found")
        method = (
            method[: locals_line.end()]
            + "\n\n    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->clearProfileUrl(Landroid/content/Context;)V"
            + method[locals_line.end() :]
        )
    bridge_path.write_text(text[:start] + method + text[end:], encoding="utf-8")


def patch_xhttp_panel_sync(base: Path) -> None:
    """Patch SSH_XHTTP Checkuser behavior and diagnostics; preserve original routing."""
    checkuser = base / "smali/t4/d.smali"
    update_handler = base / "smali/bc/d.smali"
    manual_update = base / "smali/a5/a.smali"
    launcher = base / "smali_classes3/com/dtunnel/xhttp/XHttpLauncher.smali"
    bridge = base / "smali_classes3/com/dtunnel/xhttp/XHttpHostBridge.smali"
    helper = base / "smali_classes3/com/dtunnel/xhttp/XHttpCheckUserConfig.smali"

    # Deliberately do not patch Tunnel.smali: package-wide VPN exclusion is
    # required for the existing XHTTP upstream traffic path.
    _patch_checkuser(checkuser)
    _patch_config_update_handler(update_handler)
    _patch_manual_update_diagnostics(manual_update)
    _patch_launcher(launcher)
    _patch_bridge(bridge)
    helper.parent.mkdir(parents=True, exist_ok=True)
    if not helper.is_file() or helper.read_bytes() != HELPER_SOURCE.read_bytes():
        shutil.copy2(HELPER_SOURCE, helper)


__all__ = ["patch_xhttp_panel_sync"]
