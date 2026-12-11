#!/usr/bin/env python3
"""Regression tests for the HTTP/1.1-only XHTTP OkHttp patch."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_xhttp_http1 import patch_xhttp_http1


OLD_PROTOCOL_BLOCK = """    const/4 v1, 0x2

    .line 241
    new-array v1, v1, [Lokhttp3/Protocol;

    sget-object v3, Lokhttp3/Protocol;->HTTP_2:Lokhttp3/Protocol;

    aput-object v3, v1, v0

    sget-object v0, Lokhttp3/Protocol;->HTTP_1_1:Lokhttp3/Protocol;

    aput-object v0, v1, v2

    invoke-static {v1}, Ljava/util/Arrays;->asList([Ljava/lang/Object;)Ljava/util/List;

    move-result-object v0

    invoke-virtual {p1, v0}, Lokhttp3/OkHttpClient$Builder;->protocols(Ljava/util/List;)Lokhttp3/OkHttpClient$Builder;
"""


class PatchXhttpHttp1Tests(unittest.TestCase):
    def _make_work_dir(self, body: str) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        smali = root / "smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy.smali"
        smali.parent.mkdir(parents=True)
        smali.write_text(body, encoding="utf-8")
        return root

    def test_http2_replaced_with_http11_and_patch_is_idempotent(self) -> None:
        root = self._make_work_dir(OLD_PROTOCOL_BLOCK)
        self.assertTrue(patch_xhttp_http1(root))
        smali = next(root.glob("smali*/com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy.smali"))
        patched = smali.read_text(encoding="utf-8")
        self.assertIn("HTTP_1_1", patched)
        self.assertNotIn("HTTP_2", patched)
        self.assertIn("const/4 v1, 0x1", patched)
        self.assertIn("const/4 v2, 0x0", patched)
        self.assertFalse(patch_xhttp_http1(root))

    def test_unrecognized_source_is_not_modified(self) -> None:
        original = "not the expected XHttpProxy implementation\n"
        root = self._make_work_dir(original)
        with self.assertRaises(RuntimeError):
            patch_xhttp_http1(root)
        smali = next(root.glob("smali*/com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy.smali"))
        self.assertEqual(smali.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
