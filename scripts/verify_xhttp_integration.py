"""Static regression checks for the panel's embedded SSH_XHTTP runtime."""

from __future__ import annotations

import sys
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_APK = ROOT / "scripts/base_xhttp.apk"
UNIFIED_BASE_APK = ROOT / "scripts/base.apk"

SOURCE_ASSERTIONS = {
    ROOT / "frontend/public/static/js/config/components/form.js": (
        "ConfigXhttpHost",
        "ConfigXhttpPath",
        "SSH_XHTTP",
        "'NONE'",
    ),
    ROOT / "frontend/public/static/js/config/components/fields.js": (
        'streamSettings.network = "xhttp"',
        "xhttpSettings com host, path e mode.",
    ),
    ROOT / "src/routes/DTunnel/AppConfig/zod-schema.ts": (
        "'SSH_XHTTP'",
        "'NONE'",
    ),
    ROOT / "scripts/generate_apk.py": (
        "verify_xhttp_runtime",
        "XHttpLauncher;->start",
        "xhttp-runtime-notice.txt",
        "patch_xhttp_registration",
    ),
    ROOT / "scripts/patch_xhttp_registration.py": (
        "patch_bridge_text",
        "LBL_QUANTITY_PROXY",
        "LBL_QUANTITY_PROCESS",
        "_remove_process_count_log",
        "mVerifiedServerFingerprint",
    ),
    ROOT / "scripts/test_xhttp_registration_patch.py": (
        "test_bridge_counts_follow_existing_start_state_and_are_idempotent",
        "test_runtime_removes_duplicate_process_log_and_orders_fingerprint",
        "test_previous_literal_process_log_is_removed_idempotently",
        "test_directory_patch_writes_both_files_and_is_idempotent",
    ),
    ROOT / "scripts/base_xhttp_decoded/smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy.smali": (
        "Lokhttp3/Protocol;->HTTP_2:Lokhttp3/Protocol;",
        "Lokhttp3/Protocol;->HTTP_1_1:Lokhttp3/Protocol;",
        "Lokhttp3/OkHttpClient$Builder;->protocols(Ljava/util/List;)Lokhttp3/OkHttpClient$Builder;",
    ),
    ROOT / "scripts/base_xhttp_decoded/assets/xhttp-runtime-notice.txt": (
        "SocksRevive-XHTTP-DEMO",
        "GNU General Public License v3.0 or later",
    ),
    ROOT / "scripts/xhttp-smali/XHttpLauncher.smali": (
        "xhttpPath",
        "xhttpHost",
        "xhttpTls",
        "XHttpSshService",
        "SharedPreferences$Editor;->commit()Z",
        "catch_xhttp_service_start",
        "XHttpHostBridge;->starting",
    ),
    ROOT / "scripts/xhttp-smali/XHttpHostBridge.smali": (
        "LBL_CONNECTING",
        "LBL_AUTHENTICATING",
        "LBL_AUTHENTICATION_SUCCESS",
        "LBL_DISCONNECTED",
        "logText",
    ),
    ROOT / "scripts/xhttp-smali/XHttpStopReceiver.smali": (
        "TunnelManagerHelper;->stopXHttpSsh",
        "PARANDO",
    ),
    ROOT / "scripts/xhttp-smali/XHttpPanelState.smali": (
        "Le4/g;->q:Le4/g;",
        "Le4/g;->o:Le4/g;",
        "Le4/g;->p:Le4/g;",
    ),
    ROOT / "scripts/patch_vpn_stability.py": (
        "isRoutingHealthy",
        "VPN routing unhealthy",
        "vpn-watchdog",
        "mRoutingThroughTunnel",
        "mTun2Socks",
    ),
    ROOT / "scripts/stage_xhttp_core.py": (
        "DYNAMIC_ROOTS",
        "CryptoUpcalls",
        "missing_dynamic",
    ),
    ROOT / "scripts/integrate_xhttp_base.py": (
        "main-process XHTTP services",
        "xhttp_pdnsd_local",
        "copy_runtime_strings",
        "copy_runtime_drawables",
        "libsystem.so",
        'registry_entry = \'    const-string v2, "SSH_XHTTP"',
        "mode_constants",
        "patch_notification_action",
        "AndroidX legado",
        "bad_dispatch",
        "guarded_dispatch",
        "XHttpPanelState",
        "XHttpHostBridge",
        "XHttpStopReceiver",
        "hostStopReceiverRegistered",
        "SSH_XHTTP",
    ),
    ROOT / "docs/XHTTP.md": (
        "## SSH_XHTTP e Xray XHTTP (SplitHTTP) são modos distintos",
        '"network": "xhttp"',
        "Xray XHTTP",
    ),
    ROOT / "scripts/xhttp-res/strings.xml": (
        "channel_name_background",
        "state_starting",
        "failedvpn",
    ),
    ROOT / "scripts/xhttp-res/drawable-anydpi-v21/ic_cloud_black_24dp.xml": (
        "<vector",
        "pathData",
    ),
    ROOT / "scripts/xhttp-res/drawable-anydpi-v21/ic_power_settings_new_black_24dp.xml": (
        "<vector",
        "pathData",
    ),
}

ZIP_MEMBERS = {
    "classes3.dex",
    "lib/arm64-v8a/libconscrypt_jni.so",
    "lib/armeabi-v7a/libconscrypt_jni.so",
}

UNWANTED_ZIP_MEMBERS = {
    "lib/arm64-v8a/libsystem.so",
    "lib/armeabi-v7a/libsystem.so",
}

DEX_MARKERS = (
    b"com/dtunnel/xhttp/XHttpLauncher",
    b"com/dragonssh/xhttpdemo/core/XHttpSshService",
    b"com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy",
    b"XhttpSettingsBean",
    b"xhttpSettings",
    b"getXhttpSettings",
    b"setXhttpSettings",

    b"org/conscrypt/CryptoUpcalls",
    b"SSH_XHTTP",
    b"randomUUID",
    b"addPathSegment",
    b"com/dtunnel/xhttp/XHttpPanelState",
    b"com/dtunnel/xhttp/XHttpHostBridge",
    b"com/dtunnel/xhttp/XHttpStopReceiver",
    b"VPN routing unhealthy",
    b"vpn-watchdog",
    b"isRoutingHealthy",
)

APK_TEXT_MARKERS = (
    b"xhttp_state_starting",
    b"xhttp_channel_name_background",
    b"xhttp_pdnsd_local",
)

XRAY_NATIVE_MARKERS = (
    b"github.com/xtls/xray-core/transport/internet/splithttp",
    b"XHTTP is dialing to %s",
    b"XHTTP is downloading from %s",
)


def verify_source() -> list[str]:
    failures: list[str] = []
    for path, markers in SOURCE_ASSERTIONS.items():
        if not path.is_file():
            failures.append(f"arquivo ausente: {path.relative_to(ROOT)}")
            continue
        content = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in content:
                failures.append(f"marcador ausente em {path.relative_to(ROOT)}: {marker}")
    transport_path = ROOT / "scripts/base_xhttp_decoded/smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy.smali"
    if transport_path.is_file():
        transport = transport_path.read_text(encoding="utf-8")
        start = transport.find("new-array v1, v1, [Lokhttp3/Protocol;")
        end = transport.find("goto :goto_1", start)
        protocol_block = transport[start:end] if start >= 0 and end >= 0 else ""
        positions = [protocol_block.find(marker) for marker in (
            "Lokhttp3/Protocol;->HTTP_2:Lokhttp3/Protocol;",
            "Lokhttp3/Protocol;->HTTP_1_1:Lokhttp3/Protocol;",
            "Lokhttp3/OkHttpClient$Builder;->protocols(Ljava/util/List;)Lokhttp3/OkHttpClient$Builder;",
        )]
        if any(position < 0 for position in positions) or positions != sorted(positions):
            failures.append("o runtime SSH_XHTTP deve manter HTTP/2 e HTTP/1.1, nessa ordem, para compatibilidade com o servidor")
    manager_path = ROOT / "scripts/base_xhttp_decoded/smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread.smali"
    if manager_path.is_file():
        manager = manager_path.read_text(encoding="utf-8")
        verify_start = manager.find(".method public verifyServerHostKey(")
        verify_end = manager.find(".end method", verify_start)
        auth_start = manager.find(".method protected authenticate(")
        auth_end = manager.find(".end method", auth_start)
        start_start = manager.find(".method protected startSshClient()V")
        start_end = manager.find(".end method", start_start)
        verify_method = manager[verify_start:verify_end] if verify_start >= 0 and verify_end >= 0 else ""
        auth_method = manager[auth_start:auth_end] if auth_start >= 0 and auth_end >= 0 else ""
        start_method = manager[start_start:start_end] if start_start >= 0 and start_end >= 0 else ""
        if "XHttpHostBridge;->fingerprint" in verify_method:
            failures.append("o fingerprint não deve ser emitido durante a validação inicial da chave SSH")
        fingerprint_pos = auth_method.find("XHttpHostBridge;->fingerprint")
        auth_state_pos = auth_method.find("SkStatus;->updateStateString")
        if auth_method.count("mVerifiedServerFingerprint") < 1 or fingerprint_pos < 0 or auth_state_pos < 0 or fingerprint_pos > auth_state_pos:
            failures.append("o fingerprint validado deve ser emitido antes do estado AUTENTICANDO")
        if start_method.find("XHTTP download started.") < 0 or start_method.find("XHTTP download started.") > start_method.find("->authenticate("):
            failures.append("o marcador de download XHTTP deve preceder authenticate()")
    path_field = ROOT / "frontend/public/static/js/config/components/fields.js"
    if path_field.is_file() and "if (!value || value === '/')" in path_field.read_text(encoding="utf-8"):
        failures.append("o formulário SSH_XHTTP não deve rejeitar o path raiz `/`")
    return failures


def contains_android_string(blob: bytes, marker: bytes) -> bool:
    """Match resource strings regardless of AAPT's UTF-8/UTF-16 pool encoding."""
    return marker in blob or marker.decode("utf-8").encode("utf-16le") in blob


def verify_apk() -> list[str]:
    failures: list[str] = []
    if not BASE_APK.is_file():
        return [f"APK base ausente: {BASE_APK}"]

    with zipfile.ZipFile(BASE_APK) as apk:
        members = set(apk.namelist())
        for member in sorted(ZIP_MEMBERS):
            if member not in members:
                failures.append(f"membro APK ausente: {member}")
        for member in sorted(UNWANTED_ZIP_MEMBERS):
            if member in members:
                failures.append(f"membro APK incompatível presente: {member}")

        dex_content = b"".join(apk.read(member) for member in sorted(members) if member.startswith("classes") and member.endswith(".dex"))
        for marker in DEX_MARKERS:
            if marker not in dex_content:
                failures.append(f"marcador DEX ausente: {marker.decode()}")

        apk_text = apk.read("AndroidManifest.xml") + apk.read("resources.arsc")
        for marker in APK_TEXT_MARKERS:
            if not contains_android_string(apk_text, marker):
                failures.append(f"marcador de manifesto/recurso ausente: {marker.decode()}")

        native_core = "lib/arm64-v8a/libgojni.so"
        if native_core not in members:
            failures.append(f"biblioteca Xray ausente: {native_core}")
        else:
            native_content = apk.read(native_core)
            for marker in XRAY_NATIVE_MARKERS:
                if marker not in native_content:
                    failures.append(f"marcador Xray SplitHTTP ausente: {marker.decode()}")
    return failures


def verify_unified_base() -> list[str]:
    failures: list[str] = []
    if not UNIFIED_BASE_APK.is_file():
        return [f"base padrão unificada ausente: {UNIFIED_BASE_APK}"]

    with zipfile.ZipFile(UNIFIED_BASE_APK) as apk:
        dex_names = [name for name in apk.namelist() if re.fullmatch(r"classes(?:\d+)?\.dex", name)]
        dex_content = b"".join(apk.read(name) for name in dex_names)
        for marker in (b"SSH_XHTTP", b"xhttpHost", b"xhttpPath", b"XHttpSshService", b"SSH_BHTTP"):
            if marker not in dex_content:
                failures.append(f"marcador ausente na base padrão unificada: {marker.decode()}")
    return failures


def main() -> None:
    failures = verify_source() + verify_apk() + verify_unified_base()
    if failures:
        print("Falha na verificação XHTTP:", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        raise SystemExit(1)
    print("Verificação XHTTP concluída: painel, recursos, isolamento e APK base estão alinhados.")


if __name__ == "__main__":
    main()
