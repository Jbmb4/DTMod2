"""Patch only the unified SSH_XHTTP runtime registration log behavior."""

from __future__ import annotations

import re
from pathlib import Path

BRIDGE_RELATIVE_PATH = Path("smali_classes3/com/dtunnel/xhttp/XHttpHostBridge.smali")
RUNTIME_RELATIVE_PATH = Path(
    "smali_classes3/com/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread.smali"
)


def _replace_exactly_once(text: str, old: str, new: str, description: str) -> str:
    count = text.count(old)
    if count == 0:
        if new in text:
            return text
        raise RuntimeError(f"Trecho ausente ao aplicar correção XHTTP: {description}")
    if count != 1:
        raise RuntimeError(f"Trecho ambíguo ao aplicar correção XHTTP: {description} ({count} ocorrências)")
    return text.replace(old, new, 1)


def patch_bridge_text(text: str) -> str:
    """Emit PROXIES/PROCESSOS after the existing deduplicated starting-state update."""
    helper = '''.method private static logCount(Ljava/lang/String;Ljava/lang/String;)V
    .locals 2

    const/4 v0, 0x1

    new-array v0, v0, [Ljava/lang/Object;

    const/4 v1, 0x0

    aput-object p1, v0, v1

    invoke-static {p0, v0}, Lcom/dtunnel/xhttp/XHttpHostBridge;->log(Ljava/lang/String;[Ljava/lang/Object;)V

    return-void
.end method


'''
    if ".method private static logCount(Ljava/lang/String;Ljava/lang/String;)V" not in text:
        marker = ".method public static starting(Landroid/content/Context;)V"
        if text.count(marker) != 1:
            raise RuntimeError("Método starting da ponte XHTTP ausente ou ambíguo")
        text = text.replace(marker, helper + marker, 1)

    method_marker = ".method public static starting(Landroid/content/Context;)V"
    start = text.find(method_marker)
    if start < 0 or text.find(method_marker, start + 1) >= 0:
        raise RuntimeError("Método starting da ponte XHTTP ausente ou duplicado")
    end = text.find(".end method", start)
    if end < 0:
        raise RuntimeError("Método starting da ponte XHTTP sem terminador")
    method = text[start:end]

    method = _replace_exactly_once(
        method,
        "    .locals 1\n",
        "    .locals 2\n",
        "registradores locais do método starting",
    )
    calls = '''    const-string v0, "LBL_QUANTITY_PROXY"

    const-string v1, "01"

    invoke-static {v0, v1}, Lcom/dtunnel/xhttp/XHttpHostBridge;->logCount(Ljava/lang/String;Ljava/lang/String;)V

    const-string v0, "LBL_QUANTITY_PROCESS"

    invoke-static {v0, v1}, Lcom/dtunnel/xhttp/XHttpHostBridge;->logCount(Ljava/lang/String;Ljava/lang/String;)V

'''
    panel_call = "    invoke-static {p0}, Lcom/dtunnel/xhttp/XHttpPanelState;->starting(Landroid/content/Context;)V\n"
    proxy_count = method.count('"LBL_QUANTITY_PROXY"')
    process_count = method.count('"LBL_QUANTITY_PROCESS"')
    if proxy_count == 0 and process_count == 0:
        method = _replace_exactly_once(
            method,
            panel_call,
            panel_call + "\n" + calls.rstrip() + "\n",
            "inserção dos contadores após o estado de conexão",
        )
    elif proxy_count == 1 and process_count == 1:
        panel_position = method.index(panel_call)
        proxy_position = method.index('"LBL_QUANTITY_PROXY"')
        process_position = method.index('"LBL_QUANTITY_PROCESS"')
        if not panel_position < proxy_position < process_position:
            raise RuntimeError("Contadores da ponte XHTTP estão fora de ordem")
    else:
        raise RuntimeError("Contadores da ponte XHTTP estão parcialmente presentes ou duplicados")
    return text[:start] + method + text[end:]


def _remove_process_count_log(method: str) -> str:
    """Remove the runtime's duplicate process count; the bridge logs the panel value."""
    pattern = re.compile(
        r"    iget-object v1, p0, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;->mConfig:Lcom/dragonssh/xhttpdemo/core/config/Settings;\n\n"
        r"    invoke-virtual \{v1\}, Lcom/dragonssh/xhttpdemo/core/config/Settings;->getMaximoThreadsSocks\(\)I\n\n"
        r"    move-result v1\n\n"
        r"    invoke-static \{v1\}, Ljava/lang/Integer;->valueOf\(I\)Ljava/lang/Integer;\n\n"
        r"    move-result-object v1\n\n"
        r"    const-string v2, \"PROCESSOS: %02d\"\n\n"
        r"    const/4 v3, 0x1\n\n"
        r"    new-array v3, v3, \[Ljava/lang/Object;\n\n"
        r"    const/4 v4, 0x0\n\n"
        r"    aput-object v1, v3, v4\n\n"
        r"    invoke-static \{v2, v3\}, Ljava/lang/String;->format\(Ljava/lang/String;\[Ljava/lang/Object;\)Ljava/lang/String;\n\n"
        r"    move-result-object v1\n\n"
        r"    invoke-static \{v1\}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo\(Ljava/lang/String;\)V\n"
    )
    previous_patch = re.compile(
        r'    const-string (?P<register>[vp]\d+), "PROCESSOS: 01"\n(?:[ \t]*\n)?'
        r'    invoke-static \{(?P=register)\}, Lcom/dragonssh/xhttpdemo/core/logger/SkStatus;->logInfo\(Ljava/lang/String;\)V\n'
    )
    source_count = len(pattern.findall(method))
    previous_count = len(previous_patch.findall(method))
    if source_count > 1 or previous_count > 1:
        raise RuntimeError("Registro PROCESSOS do runtime XHTTP ambíguo")

    method = pattern.sub("", method, count=1)
    method = previous_patch.sub("", method, count=1)
    if "PROCESSOS:" in method:
        raise RuntimeError("Formato de registro PROCESSOS do runtime XHTTP desconhecido")
    return method


def _patch_authentication_order(method: str) -> str:
    fingerprint_marker = (
        "    iget-object v0, p0, Lcom/dragonssh/xhttpdemo/core/tunnel/TunnelManagerThread;"
        "->mVerifiedServerFingerprint:Ljava/lang/String;\n"
    )
    if method.count(fingerprint_marker) != 1:
        raise RuntimeError("Leitura do fingerprint validado ausente ou duplicada em authenticate()")
    block_start = method.index(fingerprint_marker)
    block_end_marker = "    :cond_0\n"
    block_end = method.find(block_end_marker, block_start)
    if block_end < 0:
        raise RuntimeError("Bloco de emissão do fingerprint sem destino condicional")
    block_end += len(block_end_marker)
    fingerprint_block = method[block_start:block_end]

    auth_state_marker = "    .line 413\n"
    if method.count(auth_state_marker) != 1:
        raise RuntimeError("Marcador da atualização AUTENTICANDO ausente ou ambíguo")
    state_position = method.index(auth_state_marker)
    if block_start < state_position:
        return method

    method = method[:block_start] + method[block_end:]
    state_position = method.index(auth_state_marker)
    return method[:state_position] + fingerprint_block + method[state_position:]


def _transform_method(text: str, marker: str, transform) -> str:
    if text.count(marker) != 1:
        raise RuntimeError(f"Método runtime ausente ou duplicado: {marker}")
    start = text.index(marker)
    end = text.find(".end method", start)
    if end < 0:
        raise RuntimeError(f"Método runtime sem terminador: {marker}")
    end += len(".end method")
    method = text[start:end]
    return text[:start] + transform(method) + text[end:]


def patch_runtime_text(text: str) -> str:
    """Remove the duplicate runtime count and preserve the required log ordering."""
    start_marker = ".method protected startSshClient()V"
    auth_marker = ".method protected authenticate(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V"
    text = _transform_method(text, start_marker, _remove_process_count_log)
    text = _transform_method(text, auth_marker, _patch_authentication_order)

    # The marker must precede the actual SSH authentication call on every run.
    start = text.index(start_marker)
    end = text.find(".end method", start)
    start_method = text[start:end]
    log_marker = '    const-string v1, "XHTTP download started."\n'
    auth_call = "->authenticate(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V"
    if auth_call not in start_method:
        raise RuntimeError("Chamada authenticate() não encontrada em startSshClient()")
    if log_marker not in start_method:
        raise RuntimeError("Marcador XHTTP download started ausente em startSshClient()")
    if start_method.index(log_marker) > start_method.index(auth_call):
        raise RuntimeError("Marcador XHTTP download started ocorre depois da autenticação")
    return text


def patch_xhttp_registration(work_dir: Path) -> None:
    """Patch the smali emitted by apktool; safe to call repeatedly."""
    bridge_path = work_dir / BRIDGE_RELATIVE_PATH
    runtime_path = work_dir / RUNTIME_RELATIVE_PATH
    if not bridge_path.is_file() or not runtime_path.is_file():
        raise RuntimeError("A base decodificada não contém os arquivos do runtime XHTTP unificado")

    bridge_before = bridge_path.read_text(encoding="utf-8")
    runtime_before = runtime_path.read_text(encoding="utf-8")
    bridge_after = patch_bridge_text(bridge_before)
    runtime_after = patch_runtime_text(runtime_before)

    if bridge_after != bridge_before:
        bridge_path.write_text(bridge_after, encoding="utf-8")
    if runtime_after != runtime_before:
        runtime_path.write_text(runtime_after, encoding="utf-8")
