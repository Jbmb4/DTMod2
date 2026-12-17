#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'if [[ "${KEEP_TEST_TMP:-0}" == 1 ]]; then printf "Teste preservado em %s\n" "$TMP_DIR"; else rm -rf "$TMP_DIR"; fi' EXIT

REMOTE_DIR="$TMP_DIR/remote.git"
SEED_DIR="$TMP_DIR/seed"
PANEL_DIR="$TMP_DIR/panel"
BIN_DIR="$TMP_DIR/bin"
HOME_DIR="$TMP_DIR/home"
mkdir -p "$BIN_DIR" "$HOME_DIR"

cat > "$BIN_DIR/fake-ssh" <<'SH'
#!/usr/bin/env bash
exec git-upload-pack "$FAKE_REMOTE"
SH
cat > "$BIN_DIR/pnpm" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$PNPM_LOG"
SH
cat > "$BIN_DIR/pm2" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$PM2_LOG"
SH
chmod 0755 "$BIN_DIR/fake-ssh" "$BIN_DIR/pnpm" "$BIN_DIR/pm2"

export PATH="$BIN_DIR:$PATH"
export GIT_SSH="$BIN_DIR/fake-ssh"
export FAKE_REMOTE="$REMOTE_DIR"
export PNPM_LOG="$TMP_DIR/pnpm.log"
export PM2_LOG="$TMP_DIR/pm2.log"

# Prepare a local bare remote that the updater sees as the authorized GitHub origin.
git init --quiet --bare --initial-branch=main "$REMOTE_DIR"
git init --quiet --initial-branch=main "$SEED_DIR"
git -C "$SEED_DIR" config user.name "Updater Test"
git -C "$SEED_DIR" config user.email "updater-test@example.invalid"
printf 'base\n' > "$SEED_DIR/tracked.txt"
git -C "$SEED_DIR" add tracked.txt
git -C "$SEED_DIR" commit --quiet -m "base"
git -C "$SEED_DIR" remote add origin "$REMOTE_DIR"
git -C "$SEED_DIR" push --quiet -u origin main
git clone --quiet "$REMOTE_DIR" "$PANEL_DIR"
git -C "$PANEL_DIR" remote set-url origin git@github.com:Jbmb4/DTMod2.git

# Incoming update changes a tracked file and adds a path colliding with a local file.
printf 'remote update\n' > "$SEED_DIR/tracked.txt"
printf 'new upstream file\n' > "$SEED_DIR/conflict.txt"
git -C "$SEED_DIR" add tracked.txt conflict.txt
git -C "$SEED_DIR" commit --quiet -m "incoming update"
git -C "$SEED_DIR" push --quiet origin main

# Local tracked customization, conflicting untracked file, and unrelated generated APK.
printf 'local customization\n' >> "$PANEL_DIR/tracked.txt"
printf 'local conflicting file\n' > "$PANEL_DIR/conflict.txt"
mkdir -p "$PANEL_DIR/frontend/public/downloads"
printf 'local generated APK\n' > "$PANEL_DIR/frontend/public/downloads/app.apk"

printf 's\n' | env \
    DTMOD_INSTALL_DIR="$PANEL_DIR" \
    PM2_BIN="$BIN_DIR/pm2" \
    HOME="$HOME_DIR" \
    bash "$ROOT_DIR/scripts/update_panel.sh"

[[ "$(git -C "$PANEL_DIR" rev-parse HEAD)" == "$(git -C "$REMOTE_DIR" rev-parse refs/heads/main)" ]]
[[ "$(git -C "$PANEL_DIR" status --porcelain --untracked-files=no)" == "" ]]
grep -q '^remote update$' "$PANEL_DIR/tracked.txt"
grep -q '^new upstream file$' "$PANEL_DIR/conflict.txt"
grep -q '^local generated APK$' "$PANEL_DIR/frontend/public/downloads/app.apk"
git -C "$PANEL_DIR" stash list --format='%s' | grep -q 'DTMod2 pre-update'
git -C "$PANEL_DIR" stash list --format='%s' | grep -q 'untracked conflicts'
git -C "$PANEL_DIR" show 'stash@{1}:tracked.txt' | grep -q 'local customization'
git -C "$PANEL_DIR" show 'stash@{0}^3:conflict.txt' | grep -q 'local conflicting file'
grep -q '^restart DTunnel --update-env$' "$PM2_LOG"
grep -q '^build$' "$PNPM_LOG"
printf 'Atualizador: fast-forward, stash seletivo de conflitos, APK local preservada e reinício verificados.\n'

# Recovery case: option 9 previously advanced HEAD, then stopped on P3005.
# The next published update restores the Prisma schema to the exact parent state
# and adds no migration, so it must build/restart without trying migrate deploy.
RECOVERY_REMOTE="$TMP_DIR/recovery-remote.git"
RECOVERY_SEED="$TMP_DIR/recovery-seed"
RECOVERY_PANEL="$TMP_DIR/recovery-panel"
git init --quiet --bare --initial-branch=main "$RECOVERY_REMOTE"
git init --quiet --initial-branch=main "$RECOVERY_SEED"
git -C "$RECOVERY_SEED" config user.name "Updater Recovery Test"
git -C "$RECOVERY_SEED" config user.email "updater-recovery@example.invalid"
mkdir -p "$RECOVERY_SEED/prisma/migrations/20261217190000_add_user_admin_approval"
printf 'model User { id String }\n' > "$RECOVERY_SEED/prisma/schema.prisma"
printf 'historical migration\n' > "$RECOVERY_SEED/prisma/migrations/20261217190000_add_user_admin_approval/migration.sql"
git -C "$RECOVERY_SEED" add prisma
git -C "$RECOVERY_SEED" commit --quiet -m "known parent schema"
printf 'model User { id String; is_approved Boolean }\n' > "$RECOVERY_SEED/prisma/schema.prisma"
git -C "$RECOVERY_SEED" add prisma/schema.prisma
git -C "$RECOVERY_SEED" commit --quiet -m "interrupted approval update"
git -C "$RECOVERY_SEED" remote add origin "$RECOVERY_REMOTE"
git -C "$RECOVERY_SEED" push --quiet -u origin main
git clone --quiet "$RECOVERY_REMOTE" "$RECOVERY_PANEL"
git -C "$RECOVERY_PANEL" remote set-url origin git@github.com:Jbmb4/DTMod2.git
printf 'model User { id String }\n' > "$RECOVERY_SEED/prisma/schema.prisma"
git -C "$RECOVERY_SEED" add prisma/schema.prisma
git -C "$RECOVERY_SEED" commit --quiet -m "recover interrupted update"
git -C "$RECOVERY_SEED" push --quiet origin main
: > "$PNPM_LOG"
: > "$PM2_LOG"
printf 's\n' | env \
    DTMOD_INSTALL_DIR="$RECOVERY_PANEL" \
    FAKE_REMOTE="$RECOVERY_REMOTE" \
    PM2_BIN="$BIN_DIR/pm2" \
    HOME="$HOME_DIR" \
    bash "$ROOT_DIR/scripts/update_panel.sh"
[[ "$(git -C "$RECOVERY_PANEL" rev-parse HEAD)" == "$(git -C "$RECOVERY_REMOTE" rev-parse refs/heads/main)" ]]
! grep -q 'migrate deploy' "$PNPM_LOG"
grep -q '^build$' "$PNPM_LOG"
grep -q '^restart DTunnel --update-env$' "$PM2_LOG"
printf 'Atualizador: recuperação do schema pós-P3005 sem baseline/reset/migrate deploy verificada.\n'
