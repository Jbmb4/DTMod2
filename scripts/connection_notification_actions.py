#!/usr/bin/env python3
"""Install stop/reconnect actions in generated Android VPN notifications."""
from __future__ import annotations

from pathlib import Path

SSH_MANAGER = Path("smali/com/ssh/service/SshVpnServiceManager.smali")
XHTTP_SERVICE = Path(
    "smali_classes3/com/dragonssh/xhttpdemo/core/XHttpSshService.smali"
)

SSH_MARKER = "# DTMod2 notification action: PARAR"
XHTTP_MARKER = "# DTMod2 notification actions: RECONECTAR + PARAR"
XHTTP_RECEIVER = Path("smali_classes3/com/dragonssh/xhttpdemo/core/MainReceiver.smali")

SSH_ACTION_ANCHOR = """    invoke-virtual {v2, v10}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z

    .line 233
    :cond_9"""

SSH_STOP_ACTION = """    invoke-virtual {v2, v10}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z

    # DTMod2 notification action: PARAR
    new-instance v8, Landroid/content/Intent;

    const-class v9, Lcom/ssh/service/SshVpnService;

    invoke-direct {v8, v0, v9}, Landroid/content/Intent;-><init>(Landroid/content/Context;Ljava/lang/Class;)V

    const-string v9, "STOP_VPN_SERVICE"

    invoke-virtual {v8, v9}, Landroid/content/Intent;->setAction(Ljava/lang/String;)Landroid/content/Intent;

    move-result-object v8

    const/4 v9, 0x1

    const/high16 v10, 0x14000000

    invoke-static {v0, v9, v8, v10}, Landroid/app/PendingIntent;->getService(Landroid/content/Context;ILandroid/content/Intent;I)Landroid/app/PendingIntent;

    move-result-object v10

    move-object v13, v10

    new-instance v9, La0/i;

    const/4 v10, 0x0

    const-string v11, "PARAR"

    move-object v12, v13

    const/4 v13, 0x0

    const/4 v14, 0x0

    const/4 v15, 0x0

    invoke-direct/range {v9 .. v15}, La0/i;-><init>(Landroidx/core/graphics/drawable/IconCompat;Ljava/lang/CharSequence;Landroid/app/PendingIntent;Landroid/os/Bundle;[La0/w;[La0/w;)V

    invoke-virtual {v2, v9}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z

    .line 233
    :cond_9"""

XHTTP_METHOD_HEADER = """.method private buildNotification(Ljava/lang/String;)Landroid/app/Notification;
    .locals 5"""
XHTTP_STOP_PENDING_INTENT_ANCHOR = """    invoke-static {p0, v4, v3, v1}, Landroid/app/PendingIntent;->getBroadcast(Landroid/content/Context;ILandroid/content/Intent;I)Landroid/app/PendingIntent;

    move-result-object v1"""
XHTTP_BUILD_ANCHOR = """    invoke-virtual {p1}, Landroidx/core/app/NotificationCompat$Builder;->build()Landroid/app/Notification;

    move-result-object p1"""

XHTTP_NOTIFICATION_ACTIONS = """    # DTMod2 notification actions: RECONECTAR + PARAR
    new-instance v2, Landroid/content/Intent;

    const-class v3, Lcom/dragonssh/xhttpdemo/core/MainReceiver;

    invoke-direct {v2, p0, v3}, Landroid/content/Intent;-><init>(Landroid/content/Context;Ljava/lang/Class;)V

    const-string v3, "sshTunnelServiceRestsrt"

    invoke-virtual {v2, v3}, Landroid/content/Intent;->setAction(Ljava/lang/String;)Landroid/content/Intent;

    move-result-object v2

    const/4 v3, 0x3

    const v4, 0xc000000

    invoke-static {p0, v3, v2, v4}, Landroid/app/PendingIntent;->getBroadcast(Landroid/content/Context;ILandroid/content/Intent;I)Landroid/app/PendingIntent;

    move-result-object v5

    new-instance v2, Landroidx/core/app/NotificationCompat$Action;

    const/4 v3, 0x0

    const-string v4, "RECONECTAR"

    invoke-direct {v2, v3, v4, v5}, Landroidx/core/app/NotificationCompat$Action;-><init>(Landroidx/core/graphics/drawable/IconCompat;Ljava/lang/CharSequence;Landroid/app/PendingIntent;)V

    invoke-virtual {p1, v2}, Landroidx/core/app/NotificationCompat$Builder;->addAction(Landroidx/core/app/NotificationCompat$Action;)Landroidx/core/app/NotificationCompat$Builder;

    move-result-object p1

    new-instance v2, Landroidx/core/app/NotificationCompat$Action;

    const/4 v3, 0x0

    const-string v4, "PARAR"

    invoke-direct {v2, v3, v4, v6}, Landroidx/core/app/NotificationCompat$Action;-><init>(Landroidx/core/graphics/drawable/IconCompat;Ljava/lang/CharSequence;Landroid/app/PendingIntent;)V

    invoke-virtual {p1, v2}, Landroidx/core/app/NotificationCompat$Builder;->addAction(Landroidx/core/app/NotificationCompat$Action;)Landroidx/core/app/NotificationCompat$Builder;

    move-result-object p1

    invoke-virtual {p1}, Landroidx/core/app/NotificationCompat$Builder;->build()Landroid/app/Notification;

    move-result-object p1"""


def _replace_once(path: Path, old: str, new: str, marker: str, description: str) -> None:
    text = path.read_text(encoding="utf-8")
    if marker in text:
        return
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            f"Não foi possível aplicar {description}: esperado exatamente um ponto de inserção em {path}, encontrado {count}."
        )
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def install_ssh_stop_action(work_dir: Path) -> None:
    """Add PARAR beside the existing RECONECTAR action for SSH-based modes."""
    manager = work_dir / SSH_MANAGER
    if not manager.is_file():
        raise RuntimeError(f"Gerenciador de notificação SSH ausente: {manager}")
    _replace_once(
        manager,
        SSH_ACTION_ANCHOR,
        SSH_STOP_ACTION,
        SSH_MARKER,
        "a ação PARAR da notificação SSH",
    )
    text = manager.read_text(encoding="utf-8")
    required = (
        SSH_MARKER,
        'const-string v9, "STOP_VPN_SERVICE"',
        'const-string v11, "PARAR"',
        "0x7f0f005a",
    )
    missing = [marker for marker in required if marker not in text]
    if missing:
        raise RuntimeError(
            "As ações da notificação SSH estão incompletas; marcadores ausentes: "
            + ", ".join(missing)
        )


def install_xhttp_notification_actions(work_dir: Path) -> None:
    """Add RECONECTAR and PARAR to the embedded SSH_XHTTP foreground notification."""
    service = work_dir / XHTTP_SERVICE
    receiver = work_dir / XHTTP_RECEIVER
    if not service.is_file():
        raise RuntimeError(f"Serviço de notificação SSH_XHTTP ausente: {service}")
    if not receiver.is_file():
        raise RuntimeError(f"Receiver de ações SSH_XHTTP ausente: {receiver}")

    text = service.read_text(encoding="utf-8")
    if XHTTP_MARKER not in text:
        if XHTTP_METHOD_HEADER not in text:
            raise RuntimeError(
                f"Não foi possível localizar buildNotification() no serviço SSH_XHTTP: {service}"
            )
        text = text.replace(
            XHTTP_METHOD_HEADER,
            XHTTP_METHOD_HEADER.replace(".locals 5", ".locals 10"),
            1,
        )
        count = text.count(XHTTP_STOP_PENDING_INTENT_ANCHOR)
        if count != 1:
            raise RuntimeError(
                f"Não foi possível preservar o PendingIntent PARAR da notificação XHTTP: esperado exatamente um ponto de inserção em {service}, encontrado {count}."
            )
        text = text.replace(
            XHTTP_STOP_PENDING_INTENT_ANCHOR,
            XHTTP_STOP_PENDING_INTENT_ANCHOR + "\n\n    move-object v6, v1",
            1,
        )
        count = text.count(XHTTP_BUILD_ANCHOR)
        if count != 1:
            raise RuntimeError(
                f"Não foi possível aplicar as ações da notificação XHTTP: esperado exatamente um ponto de inserção em {service}, encontrado {count}."
            )
        text = text.replace(
            XHTTP_BUILD_ANCHOR,
            XHTTP_NOTIFICATION_ACTIONS,
            1,
        )
        service.write_text(text, encoding="utf-8")

    required = (
        'const-string v3, "sshTunnelServiceRestsrt"',
        'const-string v4, "RECONECTAR"',
        'const-string v4, "PARAR"',
        'const-string v4, "sshtunnelservicestop"',
        "move-object v6, v1",
        "invoke-direct {v2, v3, v4, v6}, Landroidx/core/app/NotificationCompat$Action;-><init>(Landroidx/core/graphics/drawable/IconCompat;Ljava/lang/CharSequence;Landroid/app/PendingIntent;)V",
        "NotificationCompat$Builder;->addAction(Landroidx/core/app/NotificationCompat$Action;)",
    )
    final_text = service.read_text(encoding="utf-8")
    missing = [marker for marker in required if marker not in final_text]
    receiver_text = receiver.read_text(encoding="utf-8")
    missing.extend(
        marker
        for marker in ('"sshTunnelServiceRestsrt"', '"sshtunnelservicestop"')
        if marker not in receiver_text
    )
    if missing:
        raise RuntimeError(
            "As ações da notificação XHTTP estão incompletas; marcadores ausentes: "
            + ", ".join(missing)
        )


def install_connection_notification_actions(work_dir: Path) -> None:
    """Apply notification controls to all generated SSH modes and SSH_XHTTP."""
    install_ssh_stop_action(work_dir)
    install_xhttp_notification_actions(work_dir)
