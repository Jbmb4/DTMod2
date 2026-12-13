"""Regression checks for SSH_XHTTP panel updates and profile Checkuser URL."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from integrate_xhttp_base import install_launcher  # noqa: E402
from patch_xhttp_registration import patch_bridge_text  # noqa: E402


class XHttpPanelSyncTest(unittest.TestCase):
    def test_integration_copies_new_checkuser_helper(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            install_launcher(base)
            helper = base / "smali_classes3/com/dtunnel/xhttp/XHttpCheckUserConfig.smali"
            self.assertEqual(
                (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8"),
                helper.read_text(encoding="utf-8"),
            )

    def test_profile_url_is_captured_before_start_and_cleared_on_failure_or_stop(self) -> None:
        launcher = (SCRIPTS / "xhttp-smali/XHttpLauncher.smali").read_text(encoding="utf-8")
        capture = launcher.index("XHttpCheckUserConfig;->captureProfileUrl")
        service_start = launcher.index("Lb0/b;->e(Landroid/content/Context;Landroid/content/Intent;)V")
        failure = launcher.index(":catch_xhttp_service_start")
        failure_clear = launcher.index("XHttpCheckUserConfig;->clearProfileUrl", failure)
        self.assertLess(capture, service_start)
        self.assertLess(failure_clear, launcher.index("Throwable;->toString()", failure))

        bridge = (SCRIPTS / "xhttp-smali/XHttpHostBridge.smali").read_text(encoding="utf-8")
        stopped = bridge[bridge.index(".method public static stopped("):]
        stopped = stopped[:stopped.index(".end method")]
        self.assertIn("XHttpCheckUserConfig;->clearProfileUrl", stopped)
        self.assertIn("XHttpCheckUserConfig;->clearProfileUrl", patch_bridge_text(bridge))

    def test_checkuser_prefers_profile_url_but_retains_global_fallback(self) -> None:
        checkuser = (ROOT / "scripts/base_xhttp_decoded/smali/t4/d.smali").read_text(encoding="utf-8")
        method = checkuser[checkuser.index(".method public static e(Landroid/content/Context;Z)V"):]
        method = method[:method.index(".end method")]
        self.assertIn('"xhttpCheckUserUrl"', method)
        self.assertIn('"SSH_XHTTP"', method)
        self.assertIn("if-eqz v1, :cond_xhttp_use_global_url", method)
        self.assertIn("iget-object v1, v0, Lq4/m;->x:Ljava/lang/String;", method)

        helper = (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8")
        for field in ("app_config", "url_check_user", "server", "host", "port", "auth", "username"):
            self.assertIn(f'"{field}"', helper)
        self.assertIn("MMKV;->b(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", helper)

    def test_xhttp_application_remains_inside_vpn_while_upstream_socket_is_protected(self) -> None:
        tunnel = (
            ROOT
            / "scripts/base_xhttp_decoded/smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/vpn/Tunnel.smali"
        ).read_text(encoding="utf-8")
        self.assertNotIn("addDisallowedApplication", tunnel)
        self.assertNotIn("NameNotFoundException", tunnel)
        self.assertIn("Keep the host app inside the VPN", tunnel)
        self.assertIn(
            "invoke-static {v0}, Lcom/dragonssh/xhttpdemo/core/tunnel/vpn/SocketProtector;->setProcessBypassConfigured(Z)V",
            tunnel,
        )
        start_vpn = tunnel[tunnel.index(".method private startVpn("):]
        start_vpn = start_vpn[:start_vpn.index(".end method")]
        establish = start_vpn.index("VpnService$Builder;->establish()Landroid/os/ParcelFileDescriptor;")
        vpn_ready = start_vpn.index("->onVpnEstablished()V", establish)
        self.assertIn(
            "invoke-static {v0}, Lcom/dragonssh/xhttpdemo/core/tunnel/vpn/SocketProtector;->setProcessBypassConfigured(Z)V",
            start_vpn[establish:vpn_ready],
        )

        protected_factory = (
            ROOT
            / "scripts/base_xhttp_decoded/smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/"
            "XHttpProxy$ProtectedSocketFactory.smali"
        ).read_text(encoding="utf-8")
        self.assertIn("SocketProtector;->protect(Ljava/net/Socket;)Z", protected_factory)

    def test_panel_update_handler_still_stores_updated_config_without_touching_log_pipeline(self) -> None:
        handler = (ROOT / "scripts/base_xhttp_decoded/smali/bc/d.smali").read_text(encoding="utf-8")
        self.assertIn("APP_CONFIG_UPDATE", handler)
        self.assertIn('"app_config"', handler)
        self.assertIn('"app_config_version"', handler)


if __name__ == "__main__":
    unittest.main()
