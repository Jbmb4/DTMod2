#!/usr/bin/env python3
"""Regression test for the CDN REST fetcher installed into generated APKs."""
from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("generate_apk", SCRIPT_DIR / "generate_apk.py")
assert SPEC and SPEC.loader
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)
REGISTRATION_SPEC = importlib.util.spec_from_file_location(
    "prepare_cli_apk_registration", SCRIPT_DIR / "prepare_cli_apk_registration.py"
)
assert REGISTRATION_SPEC and REGISTRATION_SPEC.loader
REGISTRATION = importlib.util.module_from_spec(REGISTRATION_SPEC)
REGISTRATION_SPEC.loader.exec_module(REGISTRATION)


class CdnApkPipelineTest(unittest.TestCase):
    def test_installs_rest_fetcher_and_replaces_grpc_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work_dir = Path(temporary)
            callsite = work_dir / "smali" / "bc" / "d.smali"
            callsite.parent.mkdir(parents=True)
            grpc_call = "invoke-virtual {v3, v14}, Le5/b;->j(Ljava/lang/String;)Ljava/util/ArrayList;"
            callsite.write_text(
                ".method test()V\n    " + grpc_call + "\n    move-result-object v3\n    :goto_15\n.end method\n",
                encoding="utf-8",
            )

            GENERATOR.install_panel_cdn_fetcher(work_dir, "panel.example.test")

            patched = callsite.read_text(encoding="utf-8")
            self.assertNotIn(grpc_call, patched)
            self.assertIn(
                "invoke-static {v14}, Lcom/dtunnel/cdn/PanelCdnFetcher;->fetch(Ljava/lang/String;)Ljava/util/ArrayList;",
                patched,
            )
            self.assertIn(
                "invoke-static {v12}, Lcom/dtunnel/cdn/PanelCdnSync;->readUserId(Landroid/content/Context;)Ljava/lang/String;",
                patched,
            )
            self.assertIn(
                "sget-boolean v5, Lcom/dtunnel/cdn/PanelCdnFetcher;->success:Z\n"
                "    if-eqz v5, :goto_15",
                patched,
            )
            helper = work_dir / "smali_classes8" / "com" / "dtunnel" / "cdn" / "PanelCdnFetcher.smali"
            helper_source = helper.read_text(encoding="utf-8")
            self.assertIn('const-string v2, "https://panel.example.test/api/dtunnelmod/update?update=cdn"', helper_source)
            self.assertIn('const-string v2, "Authorization"', helper_source)
            self.assertIn('const-string v4, "Bearer "', helper_source)
            self.assertNotIn('const-string v2, "token"', helper_source)
            self.assertIn('getJSONArray(Ljava/lang/String;)Lorg/json/JSONArray;', helper_source)
            self.assertIn('Le5/c;->a(Lorg/json/JSONArray;)Ljava/util/ArrayList;', helper_source)
            self.assertIn(
                'move-result-object v7\n    if-eqz v7, :check_empty_data\n    move-object v0, v7',
                helper_source,
            )
            self.assertNotIn('move-result-object v0\n    if-eqz v0, :check_empty_data', helper_source)
            self.assertEqual(helper_source.count('new-instance v0, Ljava/util/ArrayList;'), 1)
            self.assertIn('const-string v2, "User-Agent"', helper_source)
            self.assertIn('Dalvik/2.1.0 (Linux; U; Android 13; DTunnelMod)', helper_source)
            self.assertNotIn('getJSONObject(I)Lorg/json/JSONObject;', helper_source)
            self.assertIn('.field public static volatile success:Z', helper_source)
            sync_source = (helper.parent / "PanelCdnSync.smali").read_text(encoding="utf-8")
            self.assertIn('PanelCdnFetcher;->fetch(Ljava/lang/String;)Ljava/util/ArrayList;', sync_source)
            self.assertIn('PanelCdnFetcher;->success:Z', sync_source)
            self.assertIn('Le5/c;->c(Ljava/util/ArrayList;)V', sync_source)
            self.assertIn('Le4/g;->G:Le4/g;', sync_source)
            lifecycle_source = (helper.parent / "PanelCdnLifecycle.smali").read_text(encoding="utf-8")
            self.assertIn('onActivityResumed(Landroid/app/Activity;)V', lifecycle_source)
            self.assertIn('onActivityCreated(Landroid/app/Activity;Landroid/os/Bundle;)V', lifecycle_source)
            self.assertIn('MonthlyFcmTokenSyncWorker', lifecycle_source)
            self.assertIn('PanelFcmTokenBootstrap', lifecycle_source)
            self.assertIn('Lj2/b0;->d(Ljava/lang/String;ILj2/w;)V', lifecycle_source)
            self.assertIn('fcmBootstrapEnqueued:Z', lifecycle_source)
            provider_source = (helper.parent / "PanelCdnInitProvider.smali").read_text(encoding="utf-8")
            self.assertIn('registerActivityLifecycleCallbacks', provider_source)
            self.assertIn('.method public constructor <init>()V', provider_source)
            self.assertIn('invoke-direct {p0}, Landroid/content/ContentProvider;-><init>()V', provider_source)
            self.assertNotIn("__PANEL_UPDATE_URL__", helper_source)

    def test_registers_sync_provider_in_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work_dir = Path(temporary)
            manifest = work_dir / "AndroidManifest.xml"
            manifest.write_text(
                '<manifest package="com.example.app"><application></application></manifest>\n',
                encoding="utf-8",
            )

            GENERATOR.install_in_app_message_provider(work_dir)

            patched = manifest.read_text(encoding="utf-8")
            self.assertIn('android:name="com.dtunnel.cdn.PanelCdnInitProvider"', patched)
            self.assertIn('android:authorities="com.example.app.dtmod-cdn-sync"', patched)
            self.assertIn('android:exported="false"', patched)
            self.assertIn('android:name="com.dtunnel.inapp.InAppMessageProvider"', patched)


class CdnCliAccountSelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute(
            'CREATE TABLE "users" (id TEXT PRIMARY KEY, is_admin INTEGER, created_at TEXT)'
        )
        self.db.execute(
            'CREATE TABLE "cdn" (id TEXT PRIMARY KEY, user_id TEXT, status TEXT)'
        )

    def test_selects_the_only_user_with_active_cdns(self) -> None:
        self.db.executemany(
            'INSERT INTO "users" VALUES (?, ?, ?)',
            [("admin", 1, "2025-01-01"), ("cdn-owner", 0, "2025-02-01")],
        )
        self.db.execute('INSERT INTO "cdn" VALUES (?, ?, ?)', ("cdn-1", "cdn-owner", "ACTIVE"))

        self.assertEqual(REGISTRATION.select_user_id(self.db), "cdn-owner")

    def test_refuses_to_guess_when_multiple_accounts_have_active_cdns(self) -> None:
        self.db.executemany(
            'INSERT INTO "users" VALUES (?, ?, ?)',
            [("owner-1", 0, "2025-01-01"), ("owner-2", 0, "2025-02-01")],
        )
        self.db.executemany(
            'INSERT INTO "cdn" VALUES (?, ?, ?)',
            [("cdn-1", "owner-1", "ACTIVE"), ("cdn-2", "owner-2", "ACTIVE")],
        )

        with self.assertRaisesRegex(RuntimeError, "mais de uma conta"):
            REGISTRATION.select_user_id(self.db)

    def test_falls_back_to_old_admin_choice_when_no_cdns_are_active(self) -> None:
        self.db.executemany(
            'INSERT INTO "users" VALUES (?, ?, ?)',
            [("older-user", 0, "2025-01-01"), ("admin", 1, "2025-02-01")],
        )
        self.db.execute('INSERT INTO "cdn" VALUES (?, ?, ?)', ("cdn-1", "older-user", "INACTIVE"))

        self.assertEqual(REGISTRATION.select_user_id(self.db), "admin")


class FcmRegistrationRegressionTest(unittest.TestCase):
    def test_apk_generator_still_installs_fcm_registration(self) -> None:
        source = (SCRIPT_DIR / "generate_apk.py").read_text(encoding="utf-8")
        self.assertIn("install_fcm_registration(work_dir, args.domain, registration_key)", source)
        self.assertIn("DTUNNEL_FCM_REGISTRATION_KEY", source)

    def test_panel_reconciles_app_config_after_device_registration(self) -> None:
        route_source = (SCRIPT_DIR.parent / "src" / "routes" / "Notifications" / "register-fcm-token.ts").read_text(encoding="utf-8")
        self.assertIn("notifyAppConfigUpdate(keyRecord.user_id, req.log)", route_source)
        self.assertIn("notifyCdnUpdate(keyRecord.user_id, req.log)", route_source)

    def test_panel_logs_when_no_fcm_recipient_is_registered(self) -> None:
        source = (SCRIPT_DIR.parent / "src" / "utils" / "notify-cdn-update.ts").read_text(encoding="utf-8")
        self.assertIn("deviceCount: 0", source)
        self.assertIn("Não há dispositivos registrados", source)

    def test_apk_generator_exposes_one_unified_base_and_next_version(self) -> None:
        root = SCRIPT_DIR.parent
        modal = (root / "frontend" / "public" / "static" / "js" / "app_config" / "modals" / "apkDownload.js").read_text(encoding="utf-8")
        route = (root / "src" / "routes" / "DTunnel" / "apk-generate.ts").read_text(encoding="utf-8")
        generator = (SCRIPT_DIR / "generate_apk.py").read_text(encoding="utf-8")
        self.assertIn("Versão Base", modal)
        self.assertIn("Padrão", modal)
        self.assertIn("SSH_XHTTP, SSH_HCR e SSH_BHTTP", modal)
        self.assertNotIn("base_xhttp", modal)
        self.assertNotIn("base_version:", modal)
        self.assertIn("DEFAULT_APK_VERSION_NAME = '3.0.9'", route)
        self.assertIn("DEFAULT_APK_VERSION_CODE = '22'", route)
        self.assertNotIn("args.push('--xhttp')", route)
        self.assertIn('args.version_name or "3.0.9"', generator)
        self.assertIn('args.version_code or "22"', generator)
        self.assertIn("verify_embedded_xhttp_base(apk_path)", generator)


if __name__ == "__main__":
    unittest.main()
