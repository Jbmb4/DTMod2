"""Regression tests for the unified SSH_XHTTP log patcher."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_xhttp_registration import (  # noqa: E402
    BRIDGE_RELATIVE_PATH,
    RUNTIME_RELATIVE_PATH,
    patch_bridge_text,
    patch_runtime_text,
    patch_xhttp_registration,
)


BRIDGE_FIXTURE = '''.class public final Lcom/dtunnel/xhttp/XHttpHostBridge;
.super Ljava/lang/Object;

.field private static lastLoggedState:Ljava/lang/String;

.method private static log(Ljava/lang/String;[Ljava/lang/Object;)V
    .locals 1
    return-void
.end method

.method public static starting(Landroid/content/Context;)V
    .locals 1
    const-string v0, "CONECTANDO"
    invoke-static {v0}, Lcom/dtunnel/xhttp/XHttpHostBridge;->markState(Ljava/lang/String;)V
    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpPanelState;->starting(Landroid/content/Context;)V
    return-void
.end method
'''

RUNTIME_FIXTURE = '''.class public Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;

.method protected authenticate(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    .locals 3
    if-eqz p3, :cond_3
    .line 413
    iget-object p3, p0, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;->mContext:Landroid/content/Context;
    const-string v0, "AUTENTICANDO"
    invoke-static {v0, p3}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->updateStateString(Ljava/lang/String;Ljava/lang/String;)V
    const-string v0, "Autenticando..."
    invoke-static {v0}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo(Ljava/lang/String;)V
    iget-object v0, p0, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;->mVerifiedServerFingerprint:Ljava/lang/String;
    if-eqz v0, :cond_0
    new-instance v1, Ljava/lang/StringBuilder;
    const-string v2, "Impress\\u00e3o digital: "
    invoke-direct {v1, v2}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V
    invoke-virtual {v1, v0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    move-result-object v1
    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;
    move-result-object v0
    invoke-static {v0}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo(Ljava/lang/String;)V
    :cond_0
    .line 416
.end method

.method protected startSshClient()V
    .locals 10
    iget-object v1, p0, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;->mConfig:Lcom/dragonssh/xhttpdemo/core/config/Settings;
    invoke-virtual {v1}, Lcom/dragonssh/xhttpdemo/core/config/Settings;->getMaximoThreadsSocks()I
    move-result v1
    invoke-static {v1}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;
    move-result-object v1
    const-string v2, "PROCESSOS: %02d"
    const/4 v3, 0x1
    new-array v3, v3, [Ljava/lang/Object;
    const/4 v4, 0x0
    aput-object v1, v3, v4
    invoke-static {v2, v3}, Ljava/lang/String;->format(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;
    move-result-object v1
    invoke-static {v1}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo(Ljava/lang/String;)V
    const-string v1, "XHTTP download started."
    invoke-static {v1}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo(Ljava/lang/String;)V
    invoke-virtual {p0, v3, v4, v1}, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;->authenticate(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void
.end method

.method private unrelatedConcurrency()V
    .locals 1
    invoke-virtual {p0}, Lcom/dragonssh/xhttpdemo/core/config/Settings;->getMaximoThreadsSocks()I
    move-result v0
    return-void
.end method
'''.replace("\n", "\n\n")


class XHttpRegistrationPatchTest(unittest.TestCase):
    def test_bridge_counts_follow_existing_start_state_and_are_idempotent(self) -> None:
        once = patch_bridge_text(BRIDGE_FIXTURE)
        twice = patch_bridge_text(once)
        self.assertEqual(once, twice)
        self.assertIn("lastLoggedState", once)
        self.assertIn("markState(Ljava/lang/String;)V", once)
        self.assertEqual(1, once.count('"LBL_QUANTITY_PROXY"'))
        self.assertEqual(1, once.count('"LBL_QUANTITY_PROCESS"'))
        panel_start = once.index("XHttpPanelState;->starting")
        proxy = once.index('"LBL_QUANTITY_PROXY"')
        process = once.index('"LBL_QUANTITY_PROCESS"')
        self.assertLess(panel_start, proxy)
        self.assertLess(proxy, process)

    def test_runtime_removes_duplicate_process_log_and_orders_fingerprint(self) -> None:
        once = patch_runtime_text(RUNTIME_FIXTURE)
        twice = patch_runtime_text(once)
        self.assertEqual(once, twice)

        start = once[once.index(".method protected startSshClient()V"):]
        start = start[:start.index(".end method")]
        self.assertNotIn('"PROCESSOS: %02d"', start)
        self.assertNotIn("PROCESSOS:", start)
        self.assertNotIn("getMaximoThreadsSocks()I", start)
        self.assertLess(start.index("XHTTP download started."), start.index("->authenticate("))
        self.assertIn("getMaximoThreadsSocks()I", once[once.index(".method private unrelatedConcurrency()V"):])

        auth = once[once.index(".method protected authenticate("):]
        auth = auth[:auth.index(".end method")]
        self.assertLess(auth.index("mVerifiedServerFingerprint"), auth.index('"AUTENTICANDO"'))
        self.assertLess(auth.index('"Autenticando..."'), auth.index(".line 416"))

    def test_previous_literal_process_log_is_removed_idempotently(self) -> None:
        start = RUNTIME_FIXTURE.index(
            "    iget-object v1, p0, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;->mConfig:"
        )
        end = RUNTIME_FIXTURE.index('    const-string v1, "XHTTP download started."', start)
        previous_log = (
            '    const-string v1, "PROCESSOS: 01"\n\n'
            "    invoke-static {v1}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo(Ljava/lang/String;)V\n\n"
        )
        previously_patched = RUNTIME_FIXTURE[:start] + previous_log + RUNTIME_FIXTURE[end:]

        once = patch_runtime_text(previously_patched)
        twice = patch_runtime_text(once)
        self.assertEqual(once, twice)
        start_method = once[once.index(".method protected startSshClient()V"):]
        start_method = start_method[:start_method.index(".end method")]
        self.assertNotIn("PROCESSOS:", start_method)
        self.assertLess(start_method.index("XHTTP download started."), start_method.index("->authenticate("))

    def test_directory_patch_writes_both_files_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bridge_path = root / BRIDGE_RELATIVE_PATH
            runtime_path = root / RUNTIME_RELATIVE_PATH
            bridge_path.parent.mkdir(parents=True)
            runtime_path.parent.mkdir(parents=True)
            bridge_path.write_text(BRIDGE_FIXTURE, encoding="utf-8")
            runtime_path.write_text(RUNTIME_FIXTURE, encoding="utf-8")

            patch_xhttp_registration(root)
            state = (bridge_path.read_text(encoding="utf-8"), runtime_path.read_text(encoding="utf-8"))
            patch_xhttp_registration(root)
            self.assertEqual(state, (bridge_path.read_text(encoding="utf-8"), runtime_path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
