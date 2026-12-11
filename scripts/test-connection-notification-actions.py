#!/usr/bin/env python3
"""Regression tests for controls injected into generated APK notifications."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from connection_notification_actions import install_connection_notification_actions

SCRIPT_DIR = Path(__file__).resolve().parent
DECODED_BASE = SCRIPT_DIR / "base_xhttp_decoded"
NOTIFICATION_FILES = (
    Path("smali/com/ssh/service/SshVpnServiceManager.smali"),
    Path("smali_classes3/com/dragonssh/xhttpdemo/core/XHttpSshService.smali"),
    Path("smali_classes3/com/dragonssh/xhttpdemo/core/MainReceiver.smali"),
)


class ConnectionNotificationActionsTest(unittest.TestCase):
    def test_patches_real_notification_sources_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work_dir = Path(temporary)
            for relative_path in NOTIFICATION_FILES:
                source = DECODED_BASE / relative_path
                destination = work_dir / relative_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)

            install_connection_notification_actions(work_dir)

            manager_path = work_dir / NOTIFICATION_FILES[0]
            manager_text = manager_path.read_text(encoding="utf-8")
            self.assertIn('const-string v9, "STOP_VPN_SERVICE"', manager_text)
            self.assertIn("PendingIntent;->getService(Landroid/content/Context;ILandroid/content/Intent;I)", manager_text)
            self.assertIn('const-string v11, "PARAR"', manager_text)
            self.assertIn("invoke-direct/range {v9 .. v15}", manager_text)
            self.assertIn("0x7f0f005a", manager_text)  # Existing RECONECTAR resource.

            service_path = work_dir / NOTIFICATION_FILES[1]
            service_text = service_path.read_text(encoding="utf-8")
            self.assertIn(".locals 10", service_text)
            self.assertIn('const-string v4, "RECONECTAR"', service_text)
            self.assertIn('const-string v4, "PARAR"', service_text)
            self.assertIn('const-string v3, "sshTunnelServiceRestsrt"', service_text)
            self.assertEqual(service_text.count("DTMod2 notification actions"), 1)

            receiver_text = (work_dir / NOTIFICATION_FILES[2]).read_text(encoding="utf-8")
            self.assertIn('"sshTunnelServiceRestsrt"', receiver_text)
            self.assertIn('"sshtunnelservicestop"', receiver_text)
            self.assertIn("LocalBroadcastManager;->sendBroadcast", receiver_text)
            self.assertIn("TunnelManagerHelper;->stopXHttpSsh", receiver_text)

            before_second_install = {
                relative_path: (work_dir / relative_path).read_text(encoding="utf-8")
                for relative_path in NOTIFICATION_FILES
            }
            install_connection_notification_actions(work_dir)
            after_second_install = {
                relative_path: (work_dir / relative_path).read_text(encoding="utf-8")
                for relative_path in NOTIFICATION_FILES
            }
            self.assertEqual(after_second_install, before_second_install)

    def test_generator_runs_the_patch_for_every_generated_apk(self) -> None:
        generator_source = (SCRIPT_DIR / "generate_apk.py").read_text(encoding="utf-8")
        self.assertIn(
            "install_connection_notification_actions(work_dir)",
            generator_source,
        )


if __name__ == "__main__":
    unittest.main()
