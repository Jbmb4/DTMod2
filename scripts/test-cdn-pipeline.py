#!/usr/bin/env python3
"""Regression test for the CDN REST fetcher installed into generated APKs."""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("generate_apk", SCRIPT_DIR / "generate_apk.py")
assert SPEC and SPEC.loader
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)


class CdnApkPipelineTest(unittest.TestCase):
    def test_installs_rest_fetcher_and_replaces_grpc_call(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            work_dir = Path(temporary)
            callsite = work_dir / "smali" / "bc" / "d.smali"
            callsite.parent.mkdir(parents=True)
            grpc_call = "invoke-virtual {v3, v14}, Le5/b;->j(Ljava/lang/String;)Ljava/util/ArrayList;"
            callsite.write_text(
                ".method test()V\n    " + grpc_call + "\n    move-result-object v3\n.end method\n",
                encoding="utf-8",
            )

            GENERATOR.install_panel_cdn_fetcher(work_dir, "panel.example.test")

            patched = callsite.read_text(encoding="utf-8")
            self.assertNotIn(grpc_call, patched)
            self.assertIn(
                "invoke-static {v14}, Lcom/dtunnel/cdn/PanelCdnFetcher;->fetch(Ljava/lang/String;)Ljava/util/ArrayList;",
                patched,
            )
            helper = work_dir / "smali_classes8" / "com" / "dtunnel" / "cdn" / "PanelCdnFetcher.smali"
            helper_source = helper.read_text(encoding="utf-8")
            self.assertIn('const-string v2, "https://panel.example.test/api/dtunnelmod/update"', helper_source)
            self.assertIn('const-string v2, "token"', helper_source)
            self.assertIn('const-string v2, "update"', helper_source)
            self.assertIn('const-string v3, "cdn"', helper_source)
            self.assertIn('getJSONArray(Ljava/lang/String;)Lorg/json/JSONArray;', helper_source)
            self.assertIn('getJSONObject(I)Lorg/json/JSONObject;', helper_source)
            self.assertIn('const-string v6, "url"', helper_source)
            self.assertNotIn("__PANEL_UPDATE_URL__", helper_source)


if __name__ == "__main__":
    unittest.main()
