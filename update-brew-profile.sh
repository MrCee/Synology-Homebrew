#!/bin/bash
# Update only installer-managed blocks; never execute the existing user profile.
set -euo pipefail
[[ $# == 3 ]] || { echo "Usage: $0 PROFILE TEMPLATE HOMEBREW_PREFIX" >&2; exit 1; }
profile=$1
template=$2
brew_prefix=$3
[[ -f $template ]] || { echo "Profile template not found: $template" >&2; exit 1; }
start='# >>> Synology-Homebrew profile environment >>>'
end='# <<< Synology-Homebrew profile environment <<<'
handoff_start='# >>> Synology-Homebrew profile shell handoff >>>'
handoff_end='# <<< Synology-Homebrew profile shell handoff <<<'
work=$(mktemp -d)
staged=
trap 'rm -rf -- "$work"; [[ -z "$staged" ]] || rm -f -- "$staged"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

# Follow a profile symlink to its file, but keep the symlink itself intact.
target=$profile
hops=0
while [[ -L $target ]]; do
    hops=$((hops+1))
    [[ $hops -le 40 ]] || { echo "Profile symlink loop: $profile" >&2; exit 1; }
    link=$(readlink "$target")
    case "$link" in /*) target=$link ;; *) target=$(dirname -- "$target")/$link ;; esac
done
if [[ -e $target && ! -f $target ]]; then
    echo "Profile is not a regular file: $profile" >&2; exit 1
fi
if [[ -L $profile && ! -f $target ]]; then
    echo "Profile symlink has no existing file target: $profile" >&2; exit 1
fi
parent=$(cd -- "$(dirname -- "$target")" && pwd -P)
target=$parent/$(basename -- "$target")
existed=0
if [[ -f $target ]]; then
    existed=1
    [[ -w $target ]] || { echo "Profile is not writable: $profile" >&2; exit 1; }
    cp -p -- "$target" "$work/original"
else
    : > "$work/original"
fi

# Validate both managed blocks before dropping any old generated lines.
awk -v a="$start" -v b="$end" -v c="$handoff_start" -v d="$handoff_end" '
    $0==a { if (section || env++) exit 2; section=1; next }
    $0==c { if (section || handoff++) exit 2; section=2; next }
    $0==b { if (section!=1) exit 2; section=0; next }
    $0==d { if (section!=2) exit 2; section=0; next }
    !section { print }
    END { if (section) exit 2 }
' "$work/original" > "$work/user" || {
    echo "Malformed managed profile block; preserving $profile unchanged." >&2; exit 1
}
filled=$(<"$template")
filled=${filled//\$HOMEBREW_PATH/$brew_prefix}
printf '%s\n' "$filled" > "$work/template"
# Keep Synology's interactive zsh handoff after all user settings, not before.
awk -v a="$handoff_start" -v b="$handoff_end" -v tail="$work/handoff" '
    $0==a { if (inside || count++) exit 2; inside=1 }
    inside { print > tail; if ($0==b) inside=0; next }
    $0==b { exit 2 }
    { print }
    END { if (inside) exit 2 }
' "$work/template" > "$work/environment" || {
    echo "Malformed handoff in profile template; preserving $profile unchanged." >&2; exit 1
}
{
    printf '%s\n' "$start"
    cat "$work/environment"
    printf '%s\n' "$end"
    cat "$work/user"
    [[ ! -f $work/handoff ]] || cat "$work/handoff"
} > "$work/ready"
case "${profile##*/}" in
    .zprofile) /bin/zsh -n "$work/ready" ;;
    *) /bin/bash -n "$work/ready" ;;
esac
if cmp -s -- "$work/original" "$work/ready" && [[ $existed == 1 ]]; then
    echo "Profile already current: $profile"
    exit 0
fi
staged=$(mktemp "$parent/.synobrew-profile.XXXXXX")
if [[ $existed == 1 ]]; then
    cp -p -- "$work/original" "$staged"
fi
cat "$work/ready" > "$staged"
backup=
if [[ $existed == 1 ]]; then
    cmp -s -- "$target" "$work/original" || { echo "Profile changed during setup; preserving it." >&2; exit 1; }
    backup_dir="${XDG_STATE_HOME:-$HOME/.local/state}/synology-homebrew/backups"
    (umask 077; mkdir -p -- "$backup_dir")
    backup=$(mktemp "$backup_dir/$(basename -- "$profile").before-$(date +%Y%m%d-%H%M%S).XXXXXX")
    cp -p -- "$work/original" "$backup"
    chmod 600 "$backup"
else
    [[ ! -e $target && ! -L $target ]] || { echo "Profile appeared during setup; preserving it." >&2; exit 1; }
fi
mv -f -- "$staged" "$target"
staged=
echo "Updated managed Homebrew profile blocks: $profile"
[[ -z $backup ]] || echo "Previous profile saved at $backup"
