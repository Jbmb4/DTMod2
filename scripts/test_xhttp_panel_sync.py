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
from patch_xhttp_panel_sync import (  # noqa: E402
    _patch_config_update_handler,
    _patch_manual_update_diagnostics,
)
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
        self.assertIn("xhttpCheckUserProfileName", (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8"))
        self.assertIn("xhttpCheckUserProfileId", (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8"))
        self.assertIn("refreshProfileUrl(Landroid/content/Context;)V", (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8"))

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
        self.assertIn("refreshProfileUrl(Landroid/content/Context;)V", method)
        self.assertIn("if-eqz v1, :cond_xhttp_use_global_url", method)
        self.assertIn("iget-object v1, v0, Lq4/m;->x:Ljava/lang/String;", method)

        helper = (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8")
        for field in ("app_config", "url_check_user", "server", "host", "port", "auth", "username"):
            self.assertIn(f'"{field}"', helper)
        self.assertIn("MMKV;->b(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", helper)
        refresh = helper[helper.index(".method public static refreshProfileUrl("):]
        refresh = refresh[:refresh.index(".end method")]
        self.assertLess(refresh.index('"xhttpCheckUserUrl"'), refresh.index('"app_config"'))
        capture = helper[helper.index(".method public static captureProfileUrl("):]
        self.assertGreater(capture.index('"xhttpCheckUserProfileName"'), capture.index(":username_compare"))

    def test_original_xhttp_routing_and_process_bypass_state_are_preserved(self) -> None:
        tunnel = (
            ROOT
            / "scripts/base_xhttp_decoded/smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/vpn/Tunnel.smali"
        ).read_text(encoding="utf-8")
        self.assertIn("addDisallowedApplication(Ljava/lang/String;)", tunnel)
        self.assertIn("NameNotFoundException", tunnel)
        self.assertIn(
            "invoke-static {v3}, Lcom/dragonssh/xhttpdemo/core/tunnel/vpn/SocketProtector;->setProcessBypassConfigured(Z)V",
            tunnel,
        )
        patcher = (SCRIPTS / "patch_xhttp_panel_sync.py").read_text(encoding="utf-8")
        self.assertNotIn("_patch_tunnel(tunnel)", patcher)

    def test_panel_update_handler_still_stores_updated_config_without_touching_log_pipeline(self) -> None:
        handler = (ROOT / "scripts/base_xhttp_decoded/smali/bc/d.smali").read_text(encoding="utf-8")
        self.assertIn("APP_CONFIG_UPDATE", handler)
        self.assertIn('"app_config"', handler)
        self.assertIn('"app_config_version"', handler)
        update = handler[handler.index('const-string v0, "APP_CONFIG_UPDATE"'):]
        update = update[:update.index(":sswitch_8")]
        stored = update.index('const-string v3, "app_config_version"')
        refreshed = update.index("XHttpCheckUserConfig;->refreshProfileUrl")
        dispatched = update.index("Le4/g;->H:Le4/g;")
        self.assertLess(stored, refreshed)
        self.assertLess(refreshed, dispatched)

    def test_config_update_patcher_injects_refresh_once_after_persistence(self) -> None:
        source = (ROOT / "scripts/base_xhttp_decoded/smali/bc/d.smali").read_text(encoding="utf-8")
        refresh_call = "    invoke-static {v12}, Lcom/dtunnel/xhttp/XHttpCheckUserConfig;->refreshProfileUrl(Landroid/content/Context;)V\n\n"
        self.assertEqual(source.count(refresh_call), 1)
        source = source.replace(refresh_call, "", 1)
        with tempfile.TemporaryDirectory() as temporary:
            handler_path = Path(temporary) / "bc.smali"
            handler_path.write_text(source, encoding="utf-8")
            _patch_config_update_handler(handler_path)
            first = handler_path.read_text(encoding="utf-8")
            _patch_config_update_handler(handler_path)
            second = handler_path.read_text(encoding="utf-8")
        self.assertEqual(first, second)
        self.assertEqual(second.count("XHttpCheckUserConfig;->refreshProfileUrl"), 1)

    def test_manual_update_diagnostics_are_idempotent_and_cover_fetch_stages(self) -> None:
        source = (ROOT / "scripts/base_xhttp_decoded/smali/a5/a.smali").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "a.smali"
            target.write_text(source, encoding="utf-8")
            _patch_manual_update_diagnostics(target)
            first = target.read_text(encoding="utf-8")
            _patch_manual_update_diagnostics(target)
            second = target.read_text(encoding="utf-8")

        self.assertEqual(first, second)
        self.assertIn("manual refresh started; querying remote version", second)
        self.assertIn("logManualVersionComparisonIfXHttp(II)V", second)
        self.assertIn("no newer app_config version", second)
        self.assertIn("downloading app_config JSON", second)
        self.assertIn("logManualConfigResultIfXHttp(Ljava/lang/String;)V", second)
        self.assertIn("app_config stored in MMKV", second)
        self.assertIn("app_config update event published", second)
        self.assertIn("logManualExceptionTypeIfXHttp(Ljava/lang/Exception;)V", second)
        self.assertLess(second.index("Lc5/d;->k(Ljava/lang/String;)I"), second.index("Lc5/d;->l(Ljava/lang/String;)Ljava/lang/String;"))

    def test_diagnostic_helpers_are_guarded_by_xhttp_service_and_redact_response(self) -> None:
        helper = (SCRIPTS / "xhttp-smali/XHttpCheckUserConfig.smali").read_text(encoding="utf-8")
        for name in (
            "logManualUpdateIfXHttp",
            "logManualVersionComparisonIfXHttp",
            "logManualConfigResultIfXHttp",
            "logManualExceptionTypeIfXHttp",
        ):
            method = helper[helper.index(f".method public static {name}("):]
            method = method[:method.index(".end method")]
            self.assertIn("SocketProtector;->isVpnServiceReady()Z", method)
            self.assertIn("if-eqz", method)

        result = helper[helper.index(".method public static logManualConfigResultIfXHttp("):]
        result = result[:result.index(".end method")]
        self.assertIn("JSON response received; chars=", result)
        self.assertIn("JSON response is null", result)
        self.assertIn("JSON response is empty", result)
        self.assertNotIn("invoke-static {p0}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo", result)
        self.assertNotIn("Throwable;->getMessage()", helper)


if __name__ == "__main__":
    unittest.main()
