#!/usr/bin/env python3
"""Disable HTTP/2 negotiation in the OkHttp XHTTP tunnel client.

Some XHTTP peers reset HTTP/2 download streams with CANCEL. Restricting this
client to HTTP/1.1 avoids negotiating the affected transport while leaving
other app networking clients untouched.
"""

from __future__ import annotations

import re
from pathlib import Path

CLASS_GLOB = "smali*/com/dragonssh/xhttpdemo/core/tunnel/XHttpProxy.smali"


def patch_xhttp_http1(work_dir: Path) -> bool:
    """Patch the XHTTP protocol list. Return True if the source changed."""
    paths = list(work_dir.glob(CLASS_GLOB))
    if len(paths) != 1:
        raise RuntimeError(
            "Esperada exatamente uma classe XHttpProxy.smali; "
            f"encontradas: {len(paths)}"
        )

    path = paths[0]
    source = path.read_text(encoding="utf-8")
    already_patched = re.search(
        r"(?s)new-array\s+v1,\s*v1,\s*\[Lokhttp3/Protocol;.*?"
        r"sget-object\s+v\d+,\s*Lokhttp3/Protocol;->HTTP_1_1:Lokhttp3/Protocol;.*?"
        r"invoke-virtual\s+\{p1,\s*v0\},\s*Lokhttp3/OkHttpClient\$Builder;->protocols",
        source,
    )
    if already_patched:
        protocol_block = source[already_patched.start():already_patched.end()]
        if "Lokhttp3/Protocol;->HTTP_2:Lokhttp3/Protocol;" not in protocol_block:
            return False
    block_pattern = re.compile(
        r"(?m)^([ \t]*)const/4 v1, 0x2\n"
        r"\n\1\.line 241\n"
        r"\1new-array v1, v1, \[Lokhttp3/Protocol;\n"
        r"\n\1sget-object v3, Lokhttp3/Protocol;->HTTP_2:Lokhttp3/Protocol;\n"
        r"\n\1aput-object v3, v1, v0\n"
        r"\n\1sget-object v0, Lokhttp3/Protocol;->HTTP_1_1:Lokhttp3/Protocol;\n"
        r"\n\1aput-object v0, v1, v2\n"
        r"\n\1invoke-static \{v1\}, Ljava/util/Arrays;->asList\(\[Ljava/lang/Object;\)Ljava/util/List;\n"
        r"\n\1move-result-object v0\n"
        r"\n\1invoke-virtual \{p1, v0\}, Lokhttp3/OkHttpClient\$Builder;->protocols\(Ljava/util/List;\)Lokhttp3/OkHttpClient\$Builder;"
    )

    match = block_pattern.search(source)
    if match is None:
        raise RuntimeError(
            "Bloco de negociação HTTP/2 do XHttpProxy não corresponde ao padrão esperado; "
            "nenhuma alteração foi feita."
        )

    indent = match.group(1)
    replacement = "\n".join((
        f"{indent}const/4 v1, 0x1",
        "",
        f"{indent}.line 241",
        f"{indent}new-array v1, v1, [Lokhttp3/Protocol;",
        "",
        f"{indent}sget-object v0, Lokhttp3/Protocol;->HTTP_1_1:Lokhttp3/Protocol;",
        "",
        f"{indent}const/4 v2, 0x0",
        "",
        f"{indent}aput-object v0, v1, v2",
        "",
        f"{indent}invoke-static {{v1}}, Ljava/util/Arrays;->asList([Ljava/lang/Object;)Ljava/util/List;",
        "",
        f"{indent}move-result-object v0",
        "",
        f"{indent}invoke-virtual {{p1, v0}}, Lokhttp3/OkHttpClient$Builder;->protocols(Ljava/util/List;)Lokhttp3/OkHttpClient$Builder;",
    ))
    updated, count = block_pattern.subn(lambda _: replacement, source, count=1)
    if count != 1:
        raise RuntimeError("Falha ao aplicar patch HTTP/1.1 no XHttpProxy.")
    path.write_text(updated, encoding="utf-8")
    return True
