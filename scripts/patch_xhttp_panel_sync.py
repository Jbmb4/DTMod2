"""Apply SSH_XHTTP-only routing and profile Checkuser fixes to a decoded app APK."""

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


def _patch_tunnel(tunnel_path: Path) -> None:
    text = _required(tunnel_path)
    method_start, method_end = _method(text, ".method private startVpn(")
    method = text[method_start:method_end]
    call = "Landroid/net/VpnService$Builder;->addDisallowedApplication(Ljava/lang/String;)"
    if call in method:
        call_at = method.index(call)
        try_start = method.rfind(":try_start_", 0, call_at)
        try_end = method.find(":try_end_", call_at)
        if try_start < 0 or try_end < 0:
            raise RuntimeError("Could not identify the package-exclusion try/catch region")
        start_line_end = method.find("\n", try_start)
        if start_line_end < 0:
            raise RuntimeError("Malformed package-exclusion try label")
        region = method[start_line_end + 1 : try_end]
        if "getPackageName()Ljava/lang/String;" not in region:
            raise RuntimeError("Refusing to modify an unexpected VPN builder block")

        # Keep the try labels and surrounding catches structurally intact, but
        # remove the package-wide VPN bypass. Control sockets use SocketProtector.
        method = method[: start_line_end + 1] + "    const/4 v3, 0x0\n    " + method[try_end:]
        # The removed call was the only source of this checked exception; eliminate
        # its now-dead catch handler and keep the other builder exception handlers.
        method = re.sub(
            r"(?m)^\s*\.catch Landroid/content/pm/PackageManager\$NameNotFoundException;.*\n",
            "",
            method,
            count=1,
        )
        dead_handler = re.search(r"(?ms)^\s*:catch_2\n.*?(?=^\s*:catchall_0\s*$)", method)
        if dead_handler and "Unable to exclude VPN control process from TUN" in dead_handler.group(0):
            method = method[: dead_handler.start()] + method[dead_handler.end() :]

    establish = method.find("VpnService$Builder;->establish()Landroid/os/ParcelFileDescriptor;")
    vpn_ready = method.find("->onVpnEstablished()V", establish)
    if establish < 0 or vpn_ready < 0:
        raise RuntimeError("Could not identify the established VPN callback")
    bypass = re.search(
        r"invoke-static \{([vp]\d+)\}, Lcom/dragonssh/xhttpdemo/core/tunnel/vpn/SocketProtector;->setProcessBypassConfigured\(Z\)V",
        method[establish:vpn_ready],
    )
    if not bypass:
        raise RuntimeError("Post-establish SocketProtector bypass state not found")
    if bypass.group(1) != "v0":
        register_start = establish + bypass.start(1)
        register_end = establish + bypass.end(1)
        method = method[:register_start] + "v0" + method[register_end:]

    text = text[:method_start] + method + text[method_end:]
    tunnel_path.write_text(text, encoding="utf-8")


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

'''
        method = method.replace(marker, mode_gate + marker, 1)
    checkuser_path.write_text(text[:start] + method + text[end:], encoding="utf-8")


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
    """Patch only XHTTP VPN routing and Checkuser behavior in a decoded APK tree."""
    tunnel = base / "smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/vpn/Tunnel.smali"
    checkuser = base / "smali/t4/d.smali"
    launcher = base / "smali_classes3/com/dtunnel/xhttp/XHttpLauncher.smali"
    bridge = base / "smali_classes3/com/dtunnel/xhttp/XHttpHostBridge.smali"
    helper = base / "smali_classes3/com/dtunnel/xhttp/XHttpCheckUserConfig.smali"

    _patch_tunnel(tunnel)
    _patch_checkuser(checkuser)
    _patch_launcher(launcher)
    _patch_bridge(bridge)
    helper.parent.mkdir(parents=True, exist_ok=True)
    if not helper.is_file() or helper.read_bytes() != HELPER_SOURCE.read_bytes():
        shutil.copy2(HELPER_SOURCE, helper)


__all__ = ["patch_xhttp_panel_sync"]
