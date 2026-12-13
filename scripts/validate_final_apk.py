#!/usr/bin/env python3
"""Validate the generated SSH_XHTTP APK contains the complete runtime pipeline."""
from __future__ import annotations
import sys
import struct
from pathlib import Path
from zipfile import ZipFile

APK = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/test_xhttp.apk")

def axml_strings(data: bytes) -> set[str]:
    """Extract the string pool from Android binary XML."""
    strings: set[str] = set()
    offset = 8
    while offset + 8 <= len(data):
        chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", data, offset)
        if chunk_size < 8 or offset + chunk_size > len(data):
            break
        if chunk_type == 0x0001 and header_size >= 28:
            count, _, flags, strings_start, _ = struct.unpack_from("<IIIII", data, offset + 8)
            offsets_start = offset + header_size
            utf8 = bool(flags & 0x100)

            def length8(pos: int) -> tuple[int, int]:
                first = data[pos]
                if first & 0x80:
                    return (((first & 0x7F) << 8) | data[pos + 1], pos + 2)
                return first, pos + 1

            def length16(pos: int) -> tuple[int, int]:
                first = struct.unpack_from("<H", data, pos)[0]
                if first & 0x8000:
                    second = struct.unpack_from("<H", data, pos + 2)[0]
                    return (((first & 0x7FFF) << 16) | second, pos + 4)
                return first, pos + 2

            for index in range(count):
                relative = struct.unpack_from("<I", data, offsets_start + index * 4)[0]
                pos = offset + strings_start + relative
                if utf8:
                    _, pos = length8(pos)
                    byte_length, pos = length8(pos)
                    value = data[pos:pos + byte_length].decode("utf-8", "replace")
                else:
                    char_length, pos = length16(pos)
                    value = data[pos:pos + char_length * 2].decode("utf-16le", "replace")
                strings.add(value)
            return strings
        offset += chunk_size
    return strings

z = ZipFile(APK)
names = set(z.namelist())
dex_blob = b"".join(z.read(n) for n in sorted(names) if n.startswith("classes") and n.endswith(".dex"))
xhttp_blob = z.read("classes3.dex") if "classes3.dex" in names else b""
text = dex_blob.decode("utf-8", "ignore")

checks = [
    ("runtime XHttpSshService", b"XHttpSshService" in dex_blob),
    ("runtime XHttpProxy", b"XHttpProxy" in dex_blob),
    ("runtime TunnelVpnService", b"TunnelVpnService" in dex_blob),
    ("runtime TunnelManagerThread", b"TunnelManagerThread" in dex_blob),
    ("runtime Settings", b"xhttpPath" in dex_blob and b"getPrivString" in dex_blob),
    ("XHttpLauncher runtime class", b"Lcom/dtunnel/xhttp/XHttpLauncher;" in dex_blob and b"XHttpLauncher.smali" in dex_blob),
    ("XHTTP profile Checkuser URL helper", b"XHttpCheckUserConfig" in dex_blob and b"url_check_user" in dex_blob and b"xhttpCheckUserUrl" in dex_blob),
    ("SSH_XHTTP dynamic Checkuser refresh", b"refreshProfileUrl" in dex_blob and b"xhttpCheckUserProfileId" in dex_blob and b"APP_CONFIG_UPDATE" in dex_blob),
    ("SSH_XHTTP-only manual update diagnostics", b"logManualVersionComparisonIfXHttp" in dex_blob and b"logManualConfigResultIfXHttp" in dex_blob and b"manual refresh started; querying remote version" in dex_blob),
    ("XHTTP original package exclusion and socket protection preserved", b"addDisallowedApplication" in xhttp_blob and b"SocketProtector" in xhttp_blob and b"setProcessBypassConfigured" in xhttp_blob),
    ("SSH_XHTTP mode registry", b"SSH_XHTTP" in dex_blob),
    ("pdnsd binary", b"pdnsd_local" in dex_blob),
    ("prefs xhttpSni/path/host/tls", all(k in text for k in ("xhttpSni", "xhttpPath", "xhttpHost", "xhttpTls", "tls12", "sshServer", "sshPort", "sshUser", "sshPass", "dnsForward", "dnsResolver", "udpResolver"))),
    ("VPN process classes", b"dragonssh" in dex_blob),
    ("conscrypt JNI lib", "lib/arm64-v8a/libconscrypt_jni.so" in names and "lib/armeabi-v7a/libconscrypt_jni.so" in names),
    ("XHTTP UUID path session", b"randomUUID" in dex_blob and b"addPathSegment" in dex_blob),
    ("VPN watchdog and TUN health check", b"vpn-watchdog" in dex_blob and b"isRoutingHealthy" in dex_blob and b"VPN routing unhealthy" in dex_blob),
]

manifest = axml_strings(z.read("AndroidManifest.xml"))
checks.append(("XHTTP components registered", all(any(token in value for value in manifest) for token in ("com.dragonssh.xhttpdemo.core.XHttpSshService", "TunnelVpnService", "MainReceiver"))))

fail = False
for label, ok in checks:
    status = "OK " if ok else "FAIL"
    if not ok:
        fail = True
    print(f"[{status}] {label}")

if fail:
    sys.exit("VALIDATION FAILED")
print("VALIDATION PASSED: APK pronta para o modo SSH_XHTTP.")
