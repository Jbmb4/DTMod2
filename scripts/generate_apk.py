#!/usr/bin/env python3
"""Generate a branded DTunnel APK from the integrated XHTTP base.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import shlex
import struct
import subprocess
import sys
import argparse
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape
from connection_notification_actions import install_connection_notification_actions
from patch_xhttp_http1 import patch_xhttp_http1

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(line_buffering=True)
    except (AttributeError, OSError):
        pass

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

MAX_USER_ID_LENGTH = 128
FOREGROUND_SPECIAL_USE_SERVICES = {
    "com.ssh.service.SshVpnService": "VPN tunnel used for SSH transport connections",
    "com.v2ray.ang.service.V2RayVpnService": "VPN tunnel used for V2Ray transport connections",
    "com.hysteria.service.HysteriaService": "VPN tunnel used for Hysteria transport connections",
    "com.hotspot.service.HotSpotService": "Foreground service for user-requested hotspot sharing",
}

SCRIPT_DIR = Path(__file__).resolve().parent
_apktool_bin = os.environ.get("APKTOOL_BIN") or shutil.which("apktool") or next((p for p in ("/usr/local/bin/apktool", "/home/ubuntu/tools/apktool") if Path(p).is_file()), None)
_apktool_jar = os.environ.get("APKTOOL_JAR") or next((p for p in ("/usr/local/bin/apktool.jar", "/home/ubuntu/tools/apktool/apktool_3.0.3.jar", "/home/ubuntu/tools/apktool.jar") if Path(p).is_file()), None)
APKTOOL_CMD = ([_apktool_bin] if _apktool_bin else (["java", "-jar", _apktool_jar] if _apktool_jar else ["apktool"]))
_signer_env = os.environ.get("UBER_APK_SIGNER_JAR")
SIGNER_JAR = Path(_signer_env) if _signer_env else next((Path(p) for p in ("/usr/local/bin/uber-apk-signer.jar", "/home/ubuntu/tools/uber-apk-signer.jar") if Path(p).is_file()), Path("/usr/local/bin/uber-apk-signer.jar"))

OLD_DOMAINS = (
    "device.dtunnel.com.br",
    "text.dtunnel.com.br",
    "config.dtunnel.com.br",
    "app.dtunnel.com.br",
)

RUNTIME_FILES = (
    "smali_classes3/com/dtunnel/xhttp/XHttpLauncher.smali",
    "smali_classes3/com/dragonssh/xhttpdemo/core/XHttpSshService.smali",
)

def run_command(command: list[str], *, cwd: Path | None = None) -> None:
    print(f"Executando: {shlex.join(command)}", flush=True)
    # Garantir que /usr/local/bin está no PATH para encontrar apktool/java
    env = os.environ.copy()
    if "/usr/local/bin" not in env.get("PATH", ""):
        env["PATH"] = f"/usr/local/bin:{env.get('PATH', '')}"
    
    try:
        completed = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, timeout=15 * 60)
    except FileNotFoundError as e:
        raise RuntimeError(f"Ferramenta não encontrada: {command[0]}. Certifique-se de que está instalada e no PATH.") from e
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"A etapa {command[0]} excedeu o limite de 15 minutos e foi interrompida.") from e

    if completed.returncode != 0:
        raise RuntimeError(f"Erro ao executar {command[0]} (código {completed.returncode})")

def normalize_domain(value: str) -> str:
    domain = value.strip()
    domain = re.sub(r"^https?://", "", domain, flags=re.IGNORECASE).strip("/")
    host_part = domain.split(":")[0]
    if not re.fullmatch(r"[A-Za-z0-9.-]+", host_part) or "." not in host_part:
        raise ValueError("Informe somente um domínio válido.")
    return domain

def verify_xhttp_runtime(work_dir: Path) -> None:
    missing = [str(path) for path in RUNTIME_FILES if not (work_dir / path).is_file()]
    manager = work_dir / "smali/com/ssh/service/SshVpnServiceManager.smali"
    dispatch_present = manager.is_file() and "XHttpLauncher;->start" in manager.read_text(encoding="utf-8")

    if missing or not dispatch_present:
        raise RuntimeError("A APK base não contém o runtime XHTTP integrado corretamente.")

    notice = work_dir / "assets/xhttp-runtime-notice.txt"
    if not notice.is_file() or "GNU General Public License v3.0 or later" not in notice.read_text(encoding="utf-8"):
        raise RuntimeError("A APK XHTTP deve incluir o aviso de licença do runtime incorporado.")

    # O runtime usa os nomes antigos nos campos R$string, mas esses campos
    # precisam apontar para os IDs dos recursos xhttp_* da base hospedeira.
    public_xml = work_dir / "res/values/public.xml"
    runtime_r_string = work_dir / "smali_classes3/com/dragonssh/xhttpdemo/core/R$string.smali"
    if not public_xml.is_file() or not runtime_r_string.is_file():
        raise RuntimeError("A APK base XHTTP não contém a tabela de recursos do runtime.")

    public_text = public_xml.read_text(encoding="utf-8")
    r_text = runtime_r_string.read_text(encoding="utf-8")
    expected = {}
    for name in ("state_starting", "stop"):
        resource_match = re.search(
            rf'<public type="string" name="xhttp_{name}" id="(0x[0-9a-fA-F]+)"',
            public_text,
        )
        field_match = re.search(
            rf'\.field public static(?: final)? {name}:I = (0x[0-9a-fA-F]+)',
            r_text,
        )
        if not resource_match or not field_match or resource_match.group(1).lower() != field_match.group(1).lower():
            expected[name] = (resource_match.group(1) if resource_match else "ausente", field_match.group(1) if field_match else "ausente")
    if expected:
        details = ", ".join(f"{name}: recurso={values[0]}, campo={values[1]}" for name, values in expected.items())
        raise RuntimeError(f"IDs de recursos XHTTP inconsistentes; regenere a base-xhttp.apk ({details}).")

def verify_hcr_base(apk_path: Path) -> None:
    """Fail early if the standard base loses the native HCR or BHTTP runtime."""
    try:
        with zipfile.ZipFile(apk_path) as archive:
            names = set(archive.namelist())
            dex_blobs = [
                archive.read(name)
                for name in names
                if re.fullmatch(r"classes(?:\d+)?\.dex", name)
            ]
    except (OSError, zipfile.BadZipFile) as error:
        raise RuntimeError(f"Não foi possível verificar a base HCR: {error}") from error

    required = {
        "lib/arm64-v8a/libhcrjni.so",
        "lib/armeabi-v7a/libhcrjni.so",
        "classes4.dex",
        "classes5.dex",
        "classes6.dex",
    }
    missing = sorted(required - names)
    if missing:
        raise RuntimeError(
            "A base padrão não contém o runtime SSH_HCR/SSH_BHTTP; arquivos ausentes: "
            + ", ".join(missing)
        )
    if not any(b"SSH_BHTTP" in dex for dex in dex_blobs):
        raise RuntimeError("A base padrão não reconhece o modo SSH_BHTTP.")


def verify_embedded_xhttp_base(apk_path: Path) -> None:
    """Fail early if the unified base does not contain its embedded SSH_XHTTP runtime."""
    markers = (
        b"SSH_XHTTP",
        b"xhttpHost",
        b"xhttpPath",
        b"XHttpSshService",
        b"com/dragonssh/xhttpdemo",
    )
    try:
        with zipfile.ZipFile(apk_path) as archive:
            dex_blobs = [
                archive.read(name)
                for name in archive.namelist()
                if re.fullmatch(r"classes(?:\d+)?\.dex", name)
            ]
    except (OSError, zipfile.BadZipFile) as error:
        raise RuntimeError(f"Não foi possível verificar o runtime XHTTP da base unificada: {error}") from error

    combined_dex = b"".join(dex_blobs)
    missing = [marker.decode("ascii") for marker in markers if marker not in combined_dex]
    if missing:
        raise RuntimeError(
            "A base padrão unificada não contém o runtime SSH_XHTTP esperado; marcadores ausentes: "
            + ", ".join(missing)
        )


def verify_bhttp_runtime(work_dir: Path) -> None:
    """Validate the active SSH_BHTTP route and the separate SSH_HCR route."""
    required_files = {
        "dispatcher": work_dir / "smali/com/ssh/service/SshVpnServiceManager.smali",
        "factory": work_dir / "smali/ga/a.smali",
        "marker": work_dir / "smali/ga/Bhttp.smali",
        "service": work_dir / "smali/com/ssh/service/SshVpnService.smali",
    }
    missing = [name for name, path in required_files.items() if not path.is_file()]
    if missing:
        raise RuntimeError("A base não contém os arquivos do dispatch SSH_BHTTP: " + ", ".join(missing))

    texts = {name: path.read_text(encoding="utf-8") for name, path in required_files.items()}
    checks = {
        "registro SSH_BHTTP": '"SSH_BHTTP"' in texts["dispatcher"] and "Map;->put" in texts["dispatcher"],
        "factory cria ga/Bhttp": "new-instance v2, Lga/Bhttp;" in texts["dispatcher"],
        "classe de tipo BHTTP": ".class public final Lga/Bhttp;" in texts["marker"] and ".super Lga/b;" in texts["marker"],
        "factory mantém a rota HCR independente": "Lga/Hcr;" in texts["factory"] and "HcrTransportManager;->open(Ljava/lang/String;I)I" in texts["factory"],
    }

    stable_route = "BhttpStableTransportManager;->open(Ljava/lang/String;I)I" in texts["factory"]
    legacy_route = "BhttpTransportManager;->open(Ljava/lang/String;I)I" in texts["factory"]
    if stable_route == legacy_route:
        raise RuntimeError("A factory deve selecionar exatamente um manager ativo para SSH_BHTTP.")
    if "instance-of v4, v4, Lga/Bhttp;" not in texts["factory"] or '"127.0.0.1"' not in texts["factory"]:
        raise RuntimeError("A factory SSH_BHTTP não encaminha o transporte pela porta loopback esperada.")

    if stable_route:
        stable_paths = list(work_dir.glob("smali*/com/dtunnel/bhttptest/BhttpStableTransportManager.smali"))
        async_paths = list(work_dir.glob("smali*/com/dtunnel/bhttptest/BhttpStableTransportManager$AsyncSession.smali"))
        bridge_paths = list(work_dir.glob("smali*/com/btun/client/BhttpBridge.smali"))
        if any(len(paths) != 1 for paths in (stable_paths, async_paths, bridge_paths)):
            raise RuntimeError("A bridge BHTTP estável está ausente ou duplicada na base.")
        stable_text = stable_paths[0].read_text(encoding="utf-8")
        async_text = async_paths[0].read_text(encoding="utf-8")
        checks.update({
            "manager estável cria BhttpBridge e inicia AsyncSession": "Lcom/btun/client/BhttpBridge;-><init>" in stable_text and "BhttpStableTransportManager$AsyncSession;->start()V" in stable_text,
            "sessão assíncrona inicia a engine BHTTP": "Lcom/btun/client/BhttpBridge;->start()I" in async_text,
            "manager tem fechamento da sessão/bridge": "BhttpStableTransportManager$AsyncSession;->close()V" in stable_text and "Lcom/btun/client/BhttpBridge;->close()V" in async_text,
        })
        if "BhttpStableTransportManager;->close()V" not in texts["service"]:
            print("Aviso: stop/destroy do serviço ainda referencia o manager BHTTP legado; revisão de cleanup não faz parte deste smoke test.")
    else:
        legacy_files = {
            "relay": "BhttpSocketRelay.smali",
            "callback": "BhttpSocketRelay$ProtectCallback.smali",
            "manager": "BhttpTransportManager.smali",
        }
        legacy_paths = {
            name: list(work_dir.glob(f"smali*/com/dtunnel/bhttptest/{filename}"))
            for name, filename in legacy_files.items()
        }
        if any(len(paths) != 1 for paths in legacy_paths.values()):
            raise RuntimeError("A integração BHTTP legada está ausente ou duplicada na base.")
        legacy_text = {name: paths[0].read_text(encoding="utf-8") for name, paths in legacy_paths.items()}
        checks.update({
            "relay abre o runtime real h18.r": "Lh18;->r(ILht;Ljava/lang/String;Lkotlin/jvm/functions/Function1;)Lbu;" in legacy_text["relay"],
            "relay copia streams bidirecionais": "getInputStream()Ljava/io/InputStream;" in legacy_text["relay"] and "getOutputStream()Ljava/io/OutputStream;" in legacy_text["relay"] and "->closePair(Ljava/net/Socket;Ljava/net/Socket;)V" in legacy_text["relay"],
            "callback protege sockets físicos": "Lkotlin/jvm/functions/Function1;" in legacy_text["callback"] and "HcrBridge$SocketProtector;->protect(Ljava/net/Socket;)Z" in legacy_text["callback"],
            "manager fecha no stop e destroy": texts["service"].count("BhttpTransportManager;->close()V") >= 2,
        })

    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError("Verificação de integração SSH_BHTTP falhou: " + ", ".join(failed))

    static_init = texts["dispatcher"].split(".method static constructor <clinit>()V", 1)[1].split(".end method", 1)[0]
    if '"SSH_DNSTT"' not in static_init or '"SSH_HCR"' not in static_init:
        raise RuntimeError("O registro de modos não preserva SSH_DNSTT e SSH_HCR juntos.")


def replace_domains(work_dir: Path, new_domain: str) -> int:
    new_host = new_domain.split(":")[0]
    replacements = 0
    for smali_file in work_dir.glob("smali*/**/*.smali"):
        content = smali_file.read_text(encoding="utf-8")
        updated = content
        for old_domain in OLD_DOMAINS:
            updated = updated.replace(old_domain, new_host)
        if updated != content:
            smali_file.write_text(updated, encoding="utf-8")
            replacements += 1
    return replacements

def update_user_id(work_dir: Path, user_id: str) -> None:
    user_id_file = work_dir / "assets" / "user_id.txt"
    if not user_id_file.is_file():
        user_id_file.parent.mkdir(parents=True, exist_ok=True)
    user_id_file.write_text(user_id + "\n", encoding="utf-8")

def install_panel_cdn_fetcher(work_dir: Path, domain: str) -> None:
    """Install or retarget the REST fetcher for CDN sync."""
    callsite = work_dir / "smali" / "bc" / "d.smali"
    if not callsite.is_file():
        raise RuntimeError("A APK base não contém o fluxo esperado de atualização de CDN.")

    source = callsite.read_text(encoding="utf-8")
    fetch_call = "invoke-static {v14}, Lcom/dtunnel/cdn/PanelCdnFetcher;->fetch(Ljava/lang/String;)Ljava/util/ArrayList;"
    existing_fetchers = sorted(work_dir.glob("smali*/com/dtunnel/cdn/PanelCdnFetcher.smali"))
    if existing_fetchers:
        helper_names = ("PanelCdnSync", "PanelCdnLifecycle", "PanelCdnInitProvider")
        helper_paths = [
            list(work_dir.glob(f"smali*/com/dtunnel/cdn/{helper_name}.smali"))
            for helper_name in helper_names
        ]
        if len(existing_fetchers) != 1 or any(len(paths) != 1 for paths in helper_paths):
            raise RuntimeError("A integração CDN existente está incompleta ou duplicada.")
        sync_call = "Lcom/dtunnel/cdn/PanelCdnSync;->readUserId(Landroid/content/Context;)Ljava/lang/String;"
        failure_guard = "sget-boolean v5, Lcom/dtunnel/cdn/PanelCdnFetcher;->success:Z"
        if source.count(fetch_call) != 1 or source.count(sync_call) != 1 or failure_guard not in source:
            raise RuntimeError("A integração CDN existente não contém o fluxo REST esperado.")
        panel_url = f"https://{domain}/api/dtunnelmod/update?update=cdn"
        escaped_url = json.dumps(panel_url, ensure_ascii=True)[1:-1]
        url_pattern = re.compile(
            r'(?m)^(\s*const-string(?:/jumbo)?\s+[vp]\d+,\s*)"https?://[^\"]+'
            r'/api/dtunnelmod/update\?update=cdn"\s*$'
        )
        helper_path = existing_fetchers[0]
        helper_source = helper_path.read_text(encoding="utf-8")
        updated_helper, url_count = url_pattern.subn(
            lambda match: f'{match.group(1)}"{escaped_url}"', helper_source, count=1
        )
        if url_count != 1:
            raise RuntimeError("Não foi possível atualizar exclusivamente a URL do fetcher CDN existente.")
        helper_path.write_text(updated_helper, encoding="utf-8")
        print("Fetchers e sincronização CDN existentes preservados; domínio do painel atualizado.")
        return

    grpc_call = "invoke-virtual {v3, v14}, Le5/b;->j(Ljava/lang/String;)Ljava/util/ArrayList;"
    rest_call = (
        "invoke-static {v12}, Lcom/dtunnel/cdn/PanelCdnSync;->readUserId(Landroid/content/Context;)Ljava/lang/String;\n"
        "    move-result-object v14\n"
        f"    {fetch_call}"
    )
    if source.count(grpc_call) != 1:
        raise RuntimeError("Não foi possível localizar exclusivamente a chamada gRPC de CDN na APK base.")
    source = source.replace(grpc_call, rest_call, 1)
    fetch_end = source.index(fetch_call) + len(fetch_call)
    result_pos = source.find("move-result-object v3", fetch_end)
    if result_pos < 0 or not re.search(r"(?m)^\s*:goto_15\s*$", source):
        raise RuntimeError("Não foi possível localizar o retorno/saída do handler de atualização CDN.")
    result_line_end = source.find("\n", result_pos)
    if result_line_end < 0:
        raise RuntimeError("Retorno do fetcher CDN incompleto no handler de atualização.")
    failure_guard = (
        "    sget-boolean v5, Lcom/dtunnel/cdn/PanelCdnFetcher;->success:Z\n"
        "    if-eqz v5, :goto_15\n"
    )
    source = source[: result_line_end + 1] + failure_guard + source[result_line_end + 1 :]
    callsite.write_text(source, encoding="utf-8")

    dex_numbers = [
        int(match.group(1))
        for path in work_dir.glob("smali_classes*")
        if (match := re.fullmatch(r"smali_classes(\d+)", path.name))
    ]
    helper_dex = max(8, max(dex_numbers, default=1) + 1)
    helper_dir = work_dir / f"smali_classes{helper_dex}" / "com" / "dtunnel" / "cdn"
    helper_dir.mkdir(parents=True, exist_ok=True)

    template_path = SCRIPT_DIR / "cdn-smali" / "PanelCdnFetcher.smali.template"
    if not template_path.is_file():
        raise FileNotFoundError(f"Modelo de busca CDN não encontrado: {template_path}")
    panel_url = f"https://{domain}/api/dtunnelmod/update?update=cdn"
    escaped_url = json.dumps(panel_url, ensure_ascii=True)[1:-1]
    helper_source = template_path.read_text(encoding="utf-8").replace("__PANEL_UPDATE_URL__", escaped_url)
    if "__PANEL_UPDATE_URL__" in helper_source:
        raise RuntimeError("Não foi possível inserir a URL do painel no cliente CDN.")
    (helper_dir / "PanelCdnFetcher.smali").write_text(helper_source, encoding="utf-8")
    for helper_name in ("PanelCdnSync", "PanelCdnLifecycle", "PanelCdnInitProvider"):
        helper_template = SCRIPT_DIR / "cdn-smali" / f"{helper_name}.smali.template"
        if not helper_template.is_file():
            raise FileNotFoundError(f"Modelo de sincronização CDN não encontrado: {helper_template}")
        (helper_dir / f"{helper_name}.smali").write_text(
            helper_template.read_text(encoding="utf-8"), encoding="utf-8"
        )
    print("Busca remota de CDN via API REST; sincronização de notificações FCM preservada.")


def install_fcm_registration(work_dir: Path, domain: str, registration_key: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", registration_key):
        raise ValueError("Chave de registro do APK inválida.")

    worker_paths = {
        path.name: path
        for path in work_dir.glob("smali*/com/dtunnel/framework/worker/*.smali")
        if path.name in {"FcmTokenSyncWorker.smali", "MonthlyFcmTokenSyncWorker.smali"}
    }
    required_workers = {"FcmTokenSyncWorker.smali", "MonthlyFcmTokenSyncWorker.smali"}
    missing = sorted(required_workers - worker_paths.keys())
    if missing:
        raise RuntimeError("A APK base não contém os sincronizadores FCM esperados: " + ", ".join(missing))

    template_path = SCRIPT_DIR / "PanelFcmTokenRegistrar.smali.template"
    if not template_path.is_file():
        raise FileNotFoundError(f"Modelo de registro FCM não encontrado: {template_path}")
    endpoint = f"https://{domain}/api/fcm/register"
    registrar = template_path.read_text(encoding="utf-8").replace("__PANEL_REGISTER_URL__", endpoint)
    existing_registrars = sorted(
        work_dir.glob("smali*/com/dtunnel/framework/worker/PanelFcmTokenRegistrar.smali")
    )
    if len(existing_registrars) > 1:
        raise RuntimeError("A APK base contém registradores FCM duplicados.")
    registrar_path = (
        existing_registrars[0]
        if existing_registrars
        else worker_paths["FcmTokenSyncWorker.smali"].parent / "PanelFcmTokenRegistrar.smali"
    )
    registrar_path.parent.mkdir(parents=True, exist_ok=True)
    registrar_path.write_text(registrar, encoding="utf-8")

    for filename, worker_path in worker_paths.items():
        source = worker_path.read_text(encoding="utf-8")
        method_pattern = re.compile(
            r"(?m)^\.method public final d\(Lfb/c;\)Ljava/lang/Object;\n(?P<body>.*?)(?=^\.end method$)",
            re.DOTALL,
        )
        match = method_pattern.search(source)
        if not match:
            raise RuntimeError(f"Método esperado não encontrado em {worker_path}")
        body = match.group("body")
        locals_match = re.search(r"(?m)^\s*\.locals\s+(\d+)\s*$", body)
        if not locals_match or int(locals_match.group(1)) < 1:
            raise RuntimeError(f"Contagem de registradores Smali inválida em {worker_path}")
        context_register = f"v{int(locals_match.group(1)) - 1}"

        if filename == "FcmTokenSyncWorker.smali":
            anchor = "    :try_start_0"
            registration_call = (
                f"    iget-object {context_register}, p0, Lj2/u;->a:Landroid/content/Context;\n"
                f"    invoke-static {{{context_register}, p1}}, "
                "Lcom/dtunnel/framework/worker/PanelFcmTokenRegistrar;->register(Landroid/content/Context;Ljava/lang/String;)V"
            )
        else:
            anchor = "    check-cast p1, Ljava/lang/String;"
            registration_call = (
                f"    iget-object {context_register}, p0, Lj2/u;->a:Landroid/content/Context;\n"
                f"    invoke-static {{{context_register}, p1}}, "
                "Lcom/dtunnel/framework/worker/PanelFcmTokenRegistrar;->register(Landroid/content/Context;Ljava/lang/String;)V"
            )

        method_start, method_end = match.span("body")
        method_body = source[method_start:method_end]
        if registration_call in method_body:
            continue
        if method_body.count(anchor) != 1:
            raise RuntimeError(f"Ponto de inserção FCM não encontrado exclusivamente em {worker_path}")
        updated_body = method_body.replace(anchor, f"{anchor}\n{registration_call}", 1)
        source = source[:method_start] + updated_body + source[method_end:]
        worker_path.write_text(source, encoding="utf-8")

    update_registration_key(work_dir, registration_key)
    print("Registro automático de tokens FCM vinculado à conta instalado nos sincronizadores do APK.")

def update_registration_key(work_dir: Path, registration_key: str) -> None:
    key_file = work_dir / "assets" / "registration_key.txt"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_text(registration_key + "\n", encoding="utf-8")

def install_in_app_message_provider(work_dir: Path) -> None:
    manifest = work_dir / "AndroidManifest.xml"
    dex_template = SCRIPT_DIR / "in_app_messages" / "classes7.dex"
    if not manifest.is_file() or not dex_template.is_file():
        raise RuntimeError("Cliente experimental de mensagens in-app ou manifesto ausente.")
    content = manifest.read_text(encoding="utf-8")
    package_match = re.search(r'\bpackage="([^"]+)"', content)
    if not package_match:
        raise RuntimeError("Pacote do APK inválido no manifesto.")
    providers = []
    if "com.dtunnel.cdn.PanelCdnInitProvider" not in content:
        cdn_provider = (
            f'        <provider android:name="com.dtunnel.cdn.PanelCdnInitProvider" '
            f'android:authorities="{package_match.group(1)}.dtmod-cdn-sync" '
            f'android:exported="false" android:initOrder="100"/>\n'
        )
        providers.append(cdn_provider)
    if "com.dtunnel.inapp.InAppMessageProvider" not in content:
        providers.append(
            f'        <provider android:name="com.dtunnel.inapp.InAppMessageProvider" '
            f'android:authorities="{package_match.group(1)}.dtmod-in-app-inbox" android:exported="false"/>\n'
        )
    if not providers:
        print("Providers CDN e in-app existentes preservados.")
        return
    if content.count("</application>") != 1:
        raise RuntimeError("Não foi possível localizar exclusivamente o fechamento de application no manifesto.")
    manifest.write_text(content.replace("</application>", "".join(providers) + "    </application>", 1), encoding="utf-8")

def add_in_app_dex(unsigned_apk: Path) -> None:
    dex_template = SCRIPT_DIR / "in_app_messages" / "classes7.dex"
    with zipfile.ZipFile(unsigned_apk, "a", compression=zipfile.ZIP_DEFLATED) as archive:
        names = set(archive.namelist())
        dex_names = [name for name in names if re.fullmatch(r"classes(\d*)\.dex", name)]
        dex_numbers = {int(match.group(1) or 1) for name in dex_names if (match := re.fullmatch(r"classes(\d*)\.dex", name))}
        if 1 not in dex_numbers:
            raise RuntimeError("A APK reconstruída não contém classes.dex; não é seguro injetar mensagens in-app.")
        has_in_app_provider = False
        has_in_app_namespace = False
        for name in dex_names:
            dex_content = archive.read(name)
            has_in_app_provider |= b"Lcom/dtunnel/inapp/InAppMessageProvider;" in dex_content
            has_in_app_namespace |= b"Lcom/dtunnel/inapp/" in dex_content
        if has_in_app_provider:
            print("DEX de mensagens in-app já presente; nenhuma cópia foi adicionada.")
            return
        if has_in_app_namespace:
            raise RuntimeError("A APK contém classes in-app parciais; não é seguro acrescentar outro DEX.")
        next_number = 2
        while next_number in dex_numbers:
            next_number += 1
        target = f"classes{next_number}.dex"
        archive.write(dex_template, target)
        print(f"DEX de mensagens in-app adicionado como {target}.")

def update_dtunnelmod_json(work_dir: Path, new_domain: str) -> None:
    dtunnelmod_json = work_dir / "assets" / "dtunnelmod.json"
    if not dtunnelmod_json.is_file():
        return
    try:
        # A base atual do APK ainda valida estas quatro chaves no manifesto.
        # A URL localiza o painel; as chaves sociais são mantidas para
        # compatibilidade e não controlam as APIs de atualização.
        data = {
            "url": f"https://{new_domain}",
            "credits": "@LightXVD and @Kiritosan",
            "channel": "@dtunnelmod",
            "group": "@dtunnelmodgroup",
        }
        dtunnelmod_json.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as error:
        print(f"Aviso: erro ao atualizar dtunnelmod.json: {error}")

def update_app_name(work_dir: Path, new_name: str) -> None:
    clean_name = new_name.strip()
    if not clean_name:
        raise ValueError("Informe um nome de aplicativo válido.")

    safe_name = xml_escape(clean_name)
    pattern = re.compile(r'(<string\b(?=[^>]*\bname="app_name")[^>]*>).*?(</string>)', re.DOTALL)
    replacements = 0
    for strings_xml in sorted((work_dir / "res").glob("values*/strings*.xml")):
        if not strings_xml.is_file():
            continue
        content = strings_xml.read_text(encoding="utf-8")
        updated, count = pattern.subn(rf'\1{safe_name}\2', content)
        if count:
            strings_xml.write_text(updated, encoding="utf-8")
            replacements += count

    if replacements == 0:
        raise RuntimeError("A APK base não possui um recurso app_name substituível; geração interrompida para evitar um rótulo fixo.")

    manifest = work_dir / "AndroidManifest.xml"
    manifest_replacements = 0
    if manifest.is_file():
        manifest_content = manifest.read_text(encoding="utf-8")
        label_pattern = re.compile(r'(android:label=")(?!@string/app_name)([^\"]*)(")')
        manifest_content, manifest_replacements = label_pattern.subn(rf'\1{safe_name}\3', manifest_content)
        if manifest_replacements:
            manifest.write_text(manifest_content, encoding="utf-8")

    if replacements == 0 and manifest_replacements == 0:
        raise RuntimeError("A APK base não possui app_name nem android:label substituível; geração interrompida para evitar um rótulo fixo.")

    print(f"Nome interno do app atualizado para: {clean_name} ({replacements} recurso(s), {manifest_replacements} label(s) no manifest).")


def validate_app_name(work_dir: Path, expected_name: str) -> None:
    expected = expected_name.strip()
    if not expected:
        raise ValueError("Nome do aplicativo vazio após a normalização.")
    expected_xml = xml_escape(expected)
    found_resource = False
    for strings_xml in sorted((work_dir / "res").glob("values*/strings*.xml")):
        if not strings_xml.is_file():
            continue
        content = strings_xml.read_text(encoding="utf-8")
        if re.search(rf'<string\b(?=[^>]*\bname="app_name")[^>]*>\s*{re.escape(expected_xml)}\s*</string>', content, re.DOTALL):
            found_resource = True
            break

    manifest = work_dir / "AndroidManifest.xml"
    if not manifest.is_file():
        raise RuntimeError("A APK não possui AndroidManifest.xml para validar o nome interno.")
    manifest_content = manifest.read_text(encoding="utf-8")
    literal_labels = re.findall(r'android:label="([^\"]*)"', manifest_content)
    invalid_labels = [label for label in literal_labels if label != expected_xml and label != "@string/app_name"]
    application_match = re.search(r'<application\b[^>]*android:label="([^\"]*)"', manifest_content, re.DOTALL)
    application_label = application_match.group(1) if application_match else None
    application_ok = application_label in {expected_xml, "@string/app_name"}
    if (not found_resource and not application_ok) or invalid_labels or not application_ok:
        raise RuntimeError("A validação encontrou um android:label fixo diferente do nome informado; geração interrompida.")

def download_icon(icon_url: str) -> bytes:
    """Baixa o ícone (com retries e User-Agent de navegador, validando que é uma imagem válida)."""
    try:
        import requests
    except ImportError as error:
        raise RuntimeError("Instale o pacote Python requests para baixar um ícone personalizado.") from error

    if not re.fullmatch(r"https?://[^\s]+", icon_url.strip(), flags=re.IGNORECASE):
        raise ValueError("A URL do ícone deve ser HTTP ou HTTPS.")

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
    last_error = None
    for attempt in range(3):
        try:
            response = requests.get(icon_url.strip(), timeout=30, allow_redirects=True, headers=headers)
            response.raise_for_status()
            data = response.content
            if not data:
                raise RuntimeError("O servidor retornou um ícone vazio.")
            # Validar assinatura do arquivo de imagem
            if not data.startswith((b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"GIF8")):
                raise RuntimeError("A URL não retornou uma imagem válida.")
            return data
        except Exception as error:
            last_error = error
            print(f"Tentativa {attempt + 1} falhou: {error}")
    raise RuntimeError(f"Não foi possível baixar o ícone: {last_error}")

def parse_icon_urls(icon_value: str) -> list[str]:
    """Separa URLs alternativas (formato 'url1|url2') enviadas pelo painel."""
    urls = [part.strip() for part in icon_value.split("|") if part.strip()]
    if not urls:
        raise ValueError("Nenhuma URL de ícone foi informada.")
    return urls

def update_app_icon(work_dir: Path, icon_value: str) -> None:
    """Baixa o ícone (com URLs alternativas) e substitui todos os recursos referenciados pelo launcher."""
    icon_data = None
    last_error = None
    for url in parse_icon_urls(icon_value):
        try:
            icon_data = download_icon(url)
            break
        except Exception as error:
            last_error = error
            print(f"URL '{url}' falhou: {error}")
    if icon_data is None:
        raise RuntimeError(f"Todas as URLs do ícone falharam: {last_error}")

    manifest = work_dir / "AndroidManifest.xml"
    manifest_text = manifest.read_text(encoding="utf-8") if manifest.is_file() else ""
    resource_names = {"ic_launcher", "ic_launcher_round"}
    for attr in ("android:icon", "android:roundIcon"):
        match = re.search(rf'{attr}="@(?:drawable|mipmap)/([^"/]+)"', manifest_text)
        if match:
            resource_names.add(match.group(1))

    icon_files = [
        path for name in resource_names
        for path in work_dir.glob(f"res/**/{name}.png")
        if path.is_file()
    ]
    if not icon_files:
        raise RuntimeError("Nenhum recurso de ícone do launcher foi encontrado na APK base.")

    if HAS_PIL:
        from io import BytesIO
        with Image.open(BytesIO(icon_data)) as source:
            source.load()
            image = source.convert("RGBA")
            size_map = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
            
            # Compatibilidade com versões antigas do Pillow (antes da v9.1.0)
            resample_filter = getattr(Image, "Resampling", Image).LANCZOS
            
            for icon_path in icon_files:
                target_size = next((size for density, size in size_map.items() if density in icon_path.parent.name), 192)
                image.resize((target_size, target_size), resample=resample_filter).save(icon_path, format="PNG")
    else:
        for icon_path in icon_files:
            icon_path.write_bytes(icon_data)

    # Remover XMLs adaptativos que poderiam continuar apontando para o ícone antigo.
    for name in resource_names:
        for xml_icon in work_dir.glob(f"res/**/{name}.xml"):
            xml_icon.unlink()
    print(f"Ícone aplicado na APK ({len(icon_files)} recurso(s)).")

def update_manifest_package(work_dir: Path, new_package: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+", new_package.strip()):
        raise ValueError("Nome de pacote inválido. Use o formato com.exemplo.aplicativo.")
    new_package = new_package.strip()
    manifest = work_dir / "AndroidManifest.xml"
    if not manifest.is_file():
        return
    content = manifest.read_text(encoding="utf-8")
    
    # Obter pacote antigo
    match = re.search(r'package="([^"]+)"', content)
    if not match:
        return
    old_package = match.group(1)
    
    if old_package == new_package:
        return

    print(f"Iniciando renomeação global: {old_package} -> {new_package}")
    
    # 1. Atualizar Manifest
    content = content.replace(f'package="{old_package}"', f'package="{new_package}"')
    # Atualizar autoridades de providers e outros campos que usem o pacote
    content = content.replace(old_package, new_package)
    manifest.write_text(content, encoding="utf-8")
    
    # 2. Preparar caminhos para Smali
    old_path = old_package.replace('.', '/')
    new_path = new_package.replace('.', '/')
    
    # 3. Renomeação em massa em arquivos Smali e XML
    count = 0
    for file_path in work_dir.glob("**/*"):
        if file_path.suffix in ['.smali', '.xml', '.yml']:
            try:
                f_content = file_path.read_text(encoding="utf-8")
                f_updated = f_content.replace(f'L{old_path}/', f'L{new_path}/')
                f_updated = f_updated.replace(old_package, new_package)
                
                if f_updated != f_content:
                    file_path.write_text(f_updated, encoding="utf-8")
                    count += 1
            except Exception:
                continue
    
    # O caminho físico dos arquivos smali também precisa acompanhar o novo namespace.
    for smali_root in sorted(work_dir.glob("smali*"), key=lambda item: len(item.parts)):
        if not smali_root.is_dir():
            continue
        old_dir = smali_root / old_path
        if not old_dir.is_dir():
            continue
        new_dir = smali_root / new_path
        new_dir.parent.mkdir(parents=True, exist_ok=True)
        old_dir.rename(new_dir)

    print(f"Renomeação concluída em {count} arquivos.")

def update_version(work_dir: Path, version_name: str | None, version_code: str | None) -> None:
    apktool_yml = work_dir / "apktool.yml"
    old_version_name = None
    old_version_code = None
    content = apktool_yml.read_text(encoding="utf-8") if apktool_yml.is_file() else ""
    old_name_match = re.search(r'^\s*versionName:\s*(.+?)\s*$', content, re.MULTILINE)
    old_code_match = re.search(r'^\s*versionCode:\s*(\d+)\s*$', content, re.MULTILINE)
    if old_name_match:
        old_version_name = old_name_match.group(1).strip()
    if old_code_match:
        old_version_code = int(old_code_match.group(1))

    clean_name = str(version_name).strip() if version_name else None
    if clean_name and ("\n" in clean_name or '"' in clean_name):
        raise ValueError("O nome da versão contém caracteres inválidos.")
    normalized_code = str(version_code).strip() if version_code else None
    if normalized_code and (not normalized_code.isdigit() or int(normalized_code) < 1):
        raise ValueError("O código da versão deve ser um número inteiro positivo.")

    if clean_name and apktool_yml.is_file():
        content = re.sub(r'versionName:.*', f'versionName: {clean_name}', content)
    if normalized_code and apktool_yml.is_file():
        content = re.sub(r'versionCode:.*', f"versionCode: {normalized_code}", content)
    if apktool_yml.is_file():
        apktool_yml.write_text(content, encoding="utf-8")

    if not clean_name and not normalized_code:
        return

    # O cliente exibe a versão no bloco LBL_APP_VERSION. Algumas bases
    # mantêm nome/código antigos em Smali, além do metadata do APK.
    legacy_versions = {value for value in (old_version_name, "4.5.7", "4.5.8") if value}
    if clean_name:
        for smali_file in work_dir.glob("smali*/**/*.smali"):
            smali_content = smali_file.read_text(encoding="utf-8")
            updated = smali_content
            for legacy in legacy_versions:
                updated = updated.replace(f'"DTunnel v{legacy}"', f'"DTunnel v{clean_name}"')
                updated = updated.replace(f'"{legacy}"', f'"{clean_name}"')
            if updated != smali_content:
                smali_file.write_text(updated, encoding="utf-8")

        app_config = work_dir / "assets" / "app_config.json"
        if app_config.is_file():
            try:
                data = json.loads(app_config.read_text(encoding="utf-8"))
                entries = data.get("content", []) if isinstance(data, dict) else data
                changed = False
                for item in entries if isinstance(entries, list) else []:
                    if isinstance(item, dict) and item.get("name") == "APP_CURRENT_VERSION":
                        item["value"] = clean_name
                        changed = True
                if changed:
                    app_config.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except (OSError, json.JSONDecodeError):
                pass

    if normalized_code and old_version_code is not None:
        old_hex = f"0x{old_version_code:x}"
        new_hex = f"0x{int(normalized_code):x}"
        for smali_file in work_dir.glob("smali*/**/*.smali"):
            smali_content = smali_file.read_text(encoding="utf-8")
            if "LBL_APP_VERSION" not in smali_content:
                continue
            marker = smali_content.find('const-string v6, "LBL_APP_VERSION"')
            if marker < 0:
                marker = smali_content.find('LBL_APP_VERSION')
            window_start = max(0, marker - 1800)
            window = smali_content[window_start:marker]
            matches = list(re.finditer(rf'const/(?:4|16) (v\d+), {re.escape(old_hex)}', window, re.IGNORECASE))
            if not matches:
                continue
            match = matches[-1]
            replacement = f"const/16 {match.group(1)}, {new_hex}"
            absolute_start = window_start + match.start()
            absolute_end = window_start + match.end()
            updated = smali_content[:absolute_start] + replacement + smali_content[absolute_end:]
            smali_file.write_text(updated, encoding="utf-8")
            break

def fix_foreground_service_type(work_dir: Path) -> None:
    manifest = work_dir / "AndroidManifest.xml"
    if not manifest.is_file():
        return
    content = manifest.read_text(encoding="utf-8")
    if 'android.permission.FOREGROUND_SERVICE_DATA_SYNC' not in content:
        content = re.sub(
            r'(<uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>)',
            r'\1\n    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_DATA_SYNC"/>',
            content,
            count=1
        )
        manifest.write_text(content, encoding="utf-8")

    content = manifest.read_text(encoding="utf-8")
    special_permission = "android.permission.FOREGROUND_SERVICE_SPECIAL_USE"
    if special_permission not in content:
        foreground_permission = re.search(
            r'(<uses-permission\b[^>]*android:name="android\.permission\.FOREGROUND_SERVICE"[^>]*/>)',
            content,
        )
        if not foreground_permission:
            raise RuntimeError("Manifesto sem a permissão base FOREGROUND_SERVICE.")
        content = content[:foreground_permission.end()] + (
            f'\n    <uses-permission android:name="{special_permission}"/>'
        ) + content[foreground_permission.end():]

    subtype_property = "android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE"
    for service_name, subtype in FOREGROUND_SPECIAL_USE_SERVICES.items():
        service_pattern = re.compile(
            rf'(<service\b(?=[^>]*\bandroid:name="{re.escape(service_name)}")[^>]*>)'
            r'(.*?)'
            r'(</service>)',
            re.DOTALL,
        )
        service_match = service_pattern.search(content)
        if not service_match:
            if service_name == "com.ssh.service.SshVpnService":
                raise RuntimeError(f"Manifesto sem a declaração de {service_name}.")
            continue

        service_tag = service_match.group(1)
        if re.search(r'\bandroid:foregroundServiceType="[^"]*"', service_tag):
            updated_tag = service_tag
        else:
            updated_tag = service_tag[:-1] + ' android:foregroundServiceType="">'

        service_body = service_match.group(2)
        if subtype_property not in service_body:
            service_body += (
                f'\n            <property android:name="{subtype_property}" '
                f'android:value="{subtype}"/>'
            )
        elif not re.search(
            rf'<property\b(?=[^>]*\bandroid:name="{re.escape(subtype_property)}")'
            r'(?=[^>]*\bandroid:value="[^"]+")[^>]*/>',
            service_body,
        ):
            raise RuntimeError(f"{service_name} tem propriedade specialUse sem descrição de subtipo.")

        updated_service = updated_tag + service_body + service_match.group(3)
        content = content[:service_match.start()] + updated_service + content[service_match.end():]
        if "android:foregroundServiceType" not in updated_tag:
            raise RuntimeError(f"Manifesto sem foregroundServiceType para {service_name}.")

    if special_permission not in content:
        raise RuntimeError("Manifesto sem a permissão FOREGROUND_SERVICE_SPECIAL_USE.")
    manifest.write_text(content, encoding="utf-8")


def patch_foreground_service_type_binary(apk_path: Path) -> None:
    """Set ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE in compiled AXML.

    Apktool's bundled framework may predate the symbolic `specialUse` flag, so
    compile the rest of the manifest normally and patch the typed integer value.
    """
    no_index = 0xFFFFFFFF
    android_ns = "http://schemas.android.com/apk/res/android"
    target_services = set(FOREGROUND_SPECIAL_USE_SERVICES)

    def read_length8(blob: bytes, pos: int) -> tuple[int, int]:
        first = blob[pos]
        pos += 1
        if first & 0x80:
            return (((first & 0x7F) << 8) | blob[pos]), pos + 1
        return first, pos

    def read_string_pool(blob: bytes, chunk_offset: int, header_size: int) -> tuple[list[int], int, int, bool]:
        string_count = struct.unpack_from("<I", blob, chunk_offset + 8)[0]
        flags = struct.unpack_from("<I", blob, chunk_offset + 16)[0]
        strings_start = struct.unpack_from("<I", blob, chunk_offset + 20)[0]
        offsets_start = chunk_offset + header_size
        offsets = [struct.unpack_from("<I", blob, offsets_start + 4 * index)[0] for index in range(string_count)]
        return offsets, chunk_offset, strings_start, bool(flags & 0x00000100)

    def get_string(blob: bytes, pool: tuple[list[int], int, int, bool], index: int) -> str | None:
        offsets, pool_offset, strings_start, is_utf8 = pool
        if index == no_index:
            return None
        if index < 0 or index >= len(offsets):
            raise RuntimeError(f"Índice de string inválido no Manifesto binário: {index}.")
        pos = pool_offset + strings_start + offsets[index]
        if is_utf8:
            _, pos = read_length8(blob, pos)
            byte_length, pos = read_length8(blob, pos)
            return blob[pos:pos + byte_length].decode("utf-8")
        char_length = struct.unpack_from("<H", blob, pos)[0]
        pos += 2
        if char_length & 0x8000:
            char_length = ((char_length & 0x7FFF) << 16) | struct.unpack_from("<H", blob, pos)[0]
            pos += 2
        return blob[pos:pos + 2 * char_length].decode("utf-16le")

    def patch_axml(blob: bytes) -> bytes:
        if len(blob) < 8:
            raise RuntimeError("Manifesto binário truncado.")
        root_type, root_header_size, root_size = struct.unpack_from("<HHI", blob, 0)
        if root_type != 0x0003 or root_size > len(blob):
            raise RuntimeError("AndroidManifest.xml não está no formato AXML esperado.")

        pool = None
        offset = root_header_size
        while offset < root_size:
            chunk_type, chunk_header_size, chunk_size = struct.unpack_from("<HHI", blob, offset)
            if chunk_size < chunk_header_size or offset + chunk_size > root_size:
                raise RuntimeError("Chunk inválido no Manifesto binário.")
            if chunk_type == 0x0001:
                pool = read_string_pool(blob, offset, chunk_header_size)
                break
            offset += chunk_size
        if pool is None:
            raise RuntimeError("Manifesto binário sem string pool.")

        patched = bytearray(blob)
        patched_services = set()
        offset = root_header_size
        while offset < root_size:
            chunk_type, chunk_header_size, chunk_size = struct.unpack_from("<HHI", blob, offset)
            if chunk_type == 0x0102:
                element_name = get_string(blob, pool, struct.unpack_from("<I", blob, offset + 20)[0])
                attr_start = struct.unpack_from("<H", blob, offset + 24)[0]
                attr_size = struct.unpack_from("<H", blob, offset + 26)[0]
                attr_count = struct.unpack_from("<H", blob, offset + 28)[0]
                if attr_size < 20:
                    raise RuntimeError("Tamanho de atributo inválido no Manifesto binário.")
                attrs = []
                for index in range(attr_count):
                    attr_offset = offset + 16 + attr_start + index * attr_size
                    namespace_index, name_index, raw_index = struct.unpack_from("<III", blob, attr_offset)
                    data_type = blob[attr_offset + 15]
                    value = struct.unpack_from("<I", blob, attr_offset + 16)[0]
                    attr_name = get_string(blob, pool, name_index)
                    raw_value = get_string(blob, pool, raw_index)
                    typed_string = get_string(blob, pool, value) if data_type == 0x03 else None
                    attrs.append((attr_offset, get_string(blob, pool, namespace_index), attr_name, raw_value or typed_string, data_type))

                service_name = next((item[3] for item in attrs if item[2] == "name"), None)
                if element_name == "service" and service_name in target_services:
                    candidates = [item for item in attrs if item[1] == android_ns and item[2] == "foregroundServiceType"]
                    if len(candidates) != 1:
                        raise RuntimeError(f"{service_name} deve declarar exatamente um foregroundServiceType.")
                    attr_offset = candidates[0][0]
                    struct.pack_into("<I", patched, attr_offset + 8, no_index)
                    patched[attr_offset + 15] = 0x11  # TYPE_INT_HEX
                    struct.pack_into("<I", patched, attr_offset + 16, 0x40000000)
                    patched_services.add(service_name)
            offset += chunk_size

        if "com.ssh.service.SshVpnService" not in patched_services:
            raise RuntimeError("Não foi possível localizar o foregroundServiceType do SshVpnService.")
        return bytes(patched)

    temporary_path = None
    try:
        with zipfile.ZipFile(apk_path, "r") as source:
            manifest_infos = [item for item in source.infolist() if item.filename == "AndroidManifest.xml"]
            if len(manifest_infos) != 1:
                raise RuntimeError("A APK deve conter exatamente um AndroidManifest.xml.")
            manifest_info = manifest_infos[0]
            patched_manifest = patch_axml(source.read(manifest_info))
            fd, temporary_name = tempfile.mkstemp(prefix=f".{apk_path.name}.", suffix=".tmp", dir=apk_path.parent)
            os.close(fd)
            temporary_path = Path(temporary_name)
            with zipfile.ZipFile(temporary_path, "w") as destination:
                destination.comment = source.comment
                for item in source.infolist():
                    payload = patched_manifest if item.filename == "AndroidManifest.xml" else source.read(item)
                    destination.writestr(item, payload)
        os.replace(temporary_path, apk_path)
        print("Manifesto binário: specialUse declarado nos serviços VPN e hotspot.", flush=True)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

def generate_apk(args: argparse.Namespace) -> Path:
    script_dir = Path(__file__).resolve().parent
    panel_dir = script_dir.parent
    registration_key = os.environ.pop("DTUNNEL_FCM_REGISTRATION_KEY", "") or sys.stdin.read().strip()
    if not registration_key:
        raise ValueError("Chave individual de registro FCM não informada. Atualize o menuop e os scripts do painel.")
    base_filename = "base_xhttp.apk" if getattr(args, "xhttp", False) else "base.apk"
    apk_path = script_dir / base_filename
    work_dir = panel_dir / "apk_work"
    output_dir = panel_dir / "apk_output"

    if not apk_path.is_file():
        raise FileNotFoundError(f"APK base não encontrada: {apk_path}")

    print("Preparando diretórios temporários...", flush=True)
    for directory in (work_dir, output_dir):
        if directory.exists():
            print(f"Removendo diretório temporário anterior: {directory}", flush=True)
            shutil.rmtree(directory)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        print(f"Decompilando APK base ({base_filename})... Isso pode levar alguns minutos.", flush=True)
        is_legacy_xhttp_base = getattr(args, "xhttp", False)
        if not is_legacy_xhttp_base:
            verify_hcr_base(apk_path)
            verify_embedded_xhttp_base(apk_path)
        run_command([*APKTOOL_CMD, "d", "-f", str(apk_path), "-o", str(work_dir)])
        if patch_xhttp_http1(work_dir):
            print("XHTTP: negociação HTTP/2 desativada; usando HTTP/1.1.", flush=True)
        if not is_legacy_xhttp_base:
            verify_bhttp_runtime(work_dir)
        print("Aplicando domínio, usuário e registro FCM...", flush=True)
        notice_source = script_dir / "base_xhttp_decoded/assets/xhttp-runtime-notice.txt"
        if not notice_source.is_file():
            raise RuntimeError("Aviso de licença do runtime XHTTP ausente no repositório.")
        notice_target = work_dir / "assets/xhttp-runtime-notice.txt"
        notice_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(notice_source, notice_target)
        if is_legacy_xhttp_base:
            verify_xhttp_runtime(work_dir)

        replace_domains(work_dir, args.domain)
        update_user_id(work_dir, args.user_id)
        install_panel_cdn_fetcher(work_dir, args.domain)
        install_fcm_registration(work_dir, args.domain, registration_key)
        install_connection_notification_actions(work_dir)
        update_dtunnelmod_json(work_dir, args.domain)
        
        if args.name:
            update_app_name(work_dir, args.name)
            validate_app_name(work_dir, args.name)
        
        if args.icon:
            print(f"Aplicando ícone customizado: {args.icon[:80]}")
            update_app_icon(work_dir, args.icon)
            
        if args.package:
            update_manifest_package(work_dir, args.package)
            
        update_version(work_dir, args.version_name or "3.0.9", args.version_code or "22")

        install_in_app_message_provider(work_dir)
        fix_foreground_service_type(work_dir)

        unsigned_apk = output_dir / "unsigned.apk"
        print("Reconstruindo APK...", flush=True)
        
        # Detectar versão do apktool para lidar com o parâmetro --use-aapt2
        try:
            # Usar o mesmo PATH que o run_command
            env = os.environ.copy()
            if "/usr/local/bin" not in env.get("PATH", ""):
                env["PATH"] = f"/usr/local/bin:{env.get('PATH', '')}"
            
            version_proc = subprocess.run([*APKTOOL_CMD, "--version"], capture_output=True, text=True, env=env)
            version_str = (version_proc.stdout + version_proc.stderr).strip()
            match = re.search(r"(\d+)", version_str)
            major_version = int(match.group(1)) if match else 2
        except Exception:
            major_version = 2

        build_cmd = [*APKTOOL_CMD, "b"]
        # Versões 2.x precisam de --use-aapt2 para apps modernos, 3.x+ já usa por padrão ou mudou o parâmetro
        if major_version < 3:
            build_cmd.append("--use-aapt2")
        
        build_cmd.extend([str(work_dir), "-o", str(unsigned_apk)])
        run_command(build_cmd)
        patch_foreground_service_type_binary(unsigned_apk)
        add_in_app_dex(unsigned_apk)

        print("Assinando APK...", flush=True)
        run_command([sys.executable, str(SCRIPT_DIR / "sign_apk.py"), str(unsigned_apk), str(output_dir)])
        signed_apk = output_dir / "signed.apk"
        if not signed_apk.is_file() or signed_apk.stat().st_size == 0:
            raise RuntimeError("A assinatura não produziu o APK final validado.")
        final_destination = Path(args.output).resolve()
        final_destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(signed_apk), final_destination)
        print(f"Sucesso: APK gerada em {final_destination}")

        return final_destination
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("domain")
    parser.add_argument("user_id")
    parser.add_argument("output")
    parser.add_argument("--name")
    parser.add_argument("--icon")
    parser.add_argument("--package")
    parser.add_argument("--version-name")
    parser.add_argument("--version-code")
    parser.add_argument("--aab", action="store_true")
    parser.add_argument("--xhttp", action="store_true")
    
    args = parser.parse_args()
    try:
        args.domain = normalize_domain(args.domain)
        generate_apk(args)
    except Exception as error:
        print(f"Erro: {error}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
