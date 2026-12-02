#!/bin/bash
# Existing-install repair, not an installer. No packages, shell files or Homebrew
# source files are changed. Run with bash; --check is the default.
set -euo pipefail
export LC_ALL=C
mode=check
home_source=/var/services/homes
prefix=/home/linuxbrew/.linuxbrew
restore_dir=
work=
backup=
committing=0
complete=0
mounted=0
home_created=0
lock=
roots=()
files=(/usr/bin/ldd /etc/os-release)
modes=(755 644)
changes=(0 0)
reasons=('' '')
originals=('' '')
backup_base=
mount_needed=0
conflicts=0
as_root() { "${roots[@]}" "$@"; }
say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'HELP'
Usage: bash repair-dsm-homebrew.sh [--check|--apply|--restore BACKUP] [--home-source PATH]
  --check      Default. Inspect and show proposed changes; no sudo or writes.
  --apply      Repair recognized DSM compatibility files and a missing /home bind mount.
  --restore    Restore file changes from a completed backup made by this tool.
  --home-source  Homes directory; defaults to /var/services/homes (resolved to its volume).
  -h, --help   Show help.
Scope: existing x86_64/ARM64 Synology DSM installation at /home/linuxbrew/.linuxbrew.
No downloads, package changes, shell edits, recursive ownership fixes, scheduler edits,
or edits to Homebrew itself. Unknown conflicts stop all repairs before any changes.
Apply/restore use sudo for necessary system writes, or accept an explicit root run.
Stop other Homebrew operations before applying. Backups stay in the existing Homebrew
prefix under var/homebrew/dsm-repair-backups/. Each changed run prints its backup path.
Restore reverts compatibility files only, not /home mounts; it refuses changed files.
HELP
}
fingerprint() {
    if [[ -L $1 ]]; then printf 'symlink:%s\n' "$(readlink "$1")"
    elif [[ -f $1 ]]; then cksum < "$1"
    elif [[ -e $1 ]]; then printf 'other\n'
    else printf 'missing\n'; fi
}
rollback() {
    local i target staged failed=0
    say 'Rolling back compatibility file changes.' >&2
    for i in 0 1; do
        [[ ${changes[$i]} == 1 ]] || continue
        target=${files[$i]}
        if [[ -f $work/$i.was-missing ]]; then
            as_root rm -f -- "$target" || failed=1
        elif [[ -f $work/$i.before ]]; then
            staged="${target}.dsm-repair-rollback.$$"
            as_root cp -p -- "$work/$i.before" "$staged" && as_root mv -f -- "$staged" "$target" || failed=1
        fi
    done
    if [[ $mounted == 1 ]]; then
        if as_root umount /home; then
            [[ $home_created == 0 ]] || as_root rmdir /home || failed=1
        else
            say "Could not undo this run's mount (it may be busy); /home was left mounted." >&2
            failed=1
        fi
    elif [[ $home_created == 1 ]]; then
        as_root rmdir /home || failed=1
    fi
    return "$failed"
}
finish() {
    local rc=$?
    trap - EXIT
    set +e
    if [[ $committing == 1 && $complete == 0 ]]; then
        if ! rollback; then
            say "Rollback incomplete. Keep recovery files: $work" >&2
            work=
        fi
        [[ -z $backup ]] || say "Backup/recovery directory: $backup" >&2
    fi
    [[ -z $lock ]] || as_root rmdir -- "$lock" 2>/dev/null
    [[ -z $work ]] || rm -rf -- "$work"
    exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
chosen=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --check|--apply|--restore)
            [[ $chosen == 0 ]] || die 'Select one mode.'
            mode=${1#--}; chosen=1
            if [[ $mode == restore ]]; then
                [[ $# -ge 2 ]] || die '--restore needs a backup directory.'
                restore_dir=$2; shift
            fi ;;
        --home-source) [[ $# -ge 2 ]] || die '--home-source needs a directory.'; home_source=$2; shift ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown option: $1" ;;
    esac
    shift
done
for utility in uname readlink awk grep find wc head cksum cat; do
    command -v "$utility" >/dev/null 2>&1 || die "Required existing system utility is unavailable: $utility"
done
if [[ $mode != check ]]; then
    for utility in install cp mv rm mkdir rmdir mount umount mktemp date; do
        command -v "$utility" >/dev/null 2>&1 || die "Required existing system utility is unavailable: $utility"
    done
fi
[[ $(uname -s) == Linux ]] || die 'This tool is for Synology DSM, not this operating system.'
case $(uname -m) in x86_64|aarch64|arm64) ;; *) die 'Only x86_64 and ARM64 DSM are in scope.' ;; esac
[[ -f /etc.defaults/VERSION && -d /usr/syno ]] || die 'Synology DSM markers not found.'
[[ $home_source == /* && -d $home_source ]] || die 'Homes source must be an existing absolute directory.'
home_source=$(readlink -f "$home_source")
case "$home_source" in *[$'\t\n ']*|/|/home|/home/*) die 'Ambiguous homes source; refusing automatic mount repair.' ;; esac
source_prefix=$home_source/linuxbrew/.linuxbrew
[[ -x $source_prefix/bin/brew && -d $source_prefix/Homebrew/Library/Homebrew ]] || die "No existing original-layout Homebrew found at $source_prefix. Nothing changed."
backup_base=$source_prefix/var/homebrew/dsm-repair-backups
if [[ $mode != check && $EUID != 0 ]]; then roots=(sudo); fi

if [[ $mode == restore ]]; then
    [[ $restore_dir == /* ]] || die 'Backup path must be absolute.'
    [[ $EUID == 0 ]] || sudo -v
    as_root test -f "$restore_dir/COMPLETE" || die 'Not a completed backup from this tool.'
    [[ $(as_root cat "$restore_dir/FORMAT") == 'dsm-homebrew-repair-v1' ]] || die 'Unknown backup format.'
    [[ $(as_root cat "$restore_dir/source") == "$home_source" ]] || die 'Backup belongs to another homes source.'
    work=$(mktemp -d "${TMPDIR:-/tmp}/dsm-homebrew-restore.XXXXXXXX")
    for i in 0 1; do
        if as_root test -f "$restore_dir/$i.changed"; then
            changes[$i]=1
            target=${files[$i]}
            [[ -f $target && ! -L $target ]] || die "Current target missing or symlinked: $target"
            as_root cmp -s -- "$target" "$restore_dir/$i.after" || die "Target changed after repair: $target. Nothing restored."
            as_root cp -p -- "$target" "$work/$i.before"
            if as_root test -f "$restore_dir/$i.was-missing"; then
                : > "$work/$i.restore-missing"
            else
                as_root sh -c 'cksum < "$1"' sh "$restore_dir/$i.before" > "$work/$i.sum"
                as_root cmp -s -- "$work/$i.sum" "$restore_dir/$i.before.cksum" || die 'Original backup checksum mismatch.'
            fi
        fi
    done
    [[ ${changes[0]} == 1 || ${changes[1]} == 1 ]] || die 'Backup contains no compatibility file changes.'
    as_root mkdir "$backup_base/.repair-lock" 2>/dev/null || die 'Another repair/restore lock exists.'
    lock=$backup_base/.repair-lock
    committing=1
    for i in 0 1; do
        [[ ${changes[$i]} == 1 ]] || continue
        target=${files[$i]}
        if [[ -f $work/$i.restore-missing ]]; then
            as_root rm -- "$target"
        else
            staged="${target}.dsm-repair-restore.$$"
            as_root cp -p -- "$restore_dir/$i.before" "$staged"
            as_root mv -f -- "$staged" "$target"
        fi
    done
    complete=1
    say 'Compatibility files restored. Existing /home mount was left in place.'
    exit 0
fi

say '=== DSM Homebrew repair assessment ==='
say "Existing installation: $source_prefix"
if [[ -d /home && /home -ef $home_source ]]; then
    say 'PASS  /home already resolves to the expected homes directory.'
elif [[ -L /home ]]; then
    say 'CONFLICT  /home is a symlink to a different or unavailable location.'; conflicts=$((conflicts+1))
elif [[ -e /home && ! -d /home ]]; then
    say 'CONFLICT  /home is not a directory.'; conflicts=$((conflicts+1))
elif awk '$2=="/home" {found=1} END {exit !found}' /proc/mounts; then
    say 'CONFLICT  /home is mounted from a different source; it will not be replaced.'; conflicts=$((conflicts+1))
elif [[ -d /home ]] && [[ -n $(find /home -mindepth 1 -maxdepth 1 -print -quit) ]]; then
    say 'CONFLICT  /home contains files; a bind mount would hide them.'; conflicts=$((conflicts+1))
else
    mount_needed=1; say "REPAIR  Bind mount $home_source at /home (only an empty/missing target)."
fi

libc=
glibc=
for candidate in /lib/libc.so.6 /lib64/libc.so.6 /usr/lib/libc.so.6; do
    [[ -x $candidate ]] || continue
    resolved=$(readlink -f "$candidate")
    case "$resolved" in */.linuxbrew/*) continue ;; esac
    output=$("$candidate" 2>&1) || continue
    if [[ $output == *'GNU C Library'* && $output =~ version[[:space:]]+([0-9]+\.[0-9]+) ]]; then
        libc=$candidate; glibc=${BASH_REMATCH[1]}; break
    fi
done
[[ -n $libc ]] || die 'Cannot identify DSM system glibc from a system libc executable.'
say "PASS  DSM system glibc is $glibc ($libc); no minimum-version checks are bypassed."

# The wrapper intentionally implements --version only, just as the old installer
# required. It must never pretend to provide full ELF dependency inspection.
ldd_expected=$(cat <<EOF
#!/bin/bash
# dsm-homebrew-repair: ldd-version v1
# DSM compatibility shim: --version only, not a full ldd implementation.
export LC_ALL=C
if [[ \$# != 1 || \$1 != --version ]]; then
    printf '%s\\n' 'DSM compatibility ldd supports --version only.' >&2
    exit 2
fi
info=\$("$libc" 2>&1) || exit 1
if [[ \$info == *'GNU C Library'* && \$info =~ version[[:space:]]+([0-9]+\\.[0-9]+) ]]; then
    printf 'ldd (DSM compatibility version query) %s\\n' "\${BASH_REMATCH[1]}"
else
    printf '%s\\n' 'Cannot determine DSM system glibc version.' >&2
    exit 1
fi
EOF
)
originals[0]=$(fingerprint /usr/bin/ldd)
if [[ -x /usr/bin/ldd ]]; then
    current=$(/usr/bin/ldd --version 2>&1) || current=
    if [[ $current =~ [[:space:]]([0-9]+\.[0-9]+) && ${BASH_REMATCH[1]} == "$glibc" ]]; then
        say 'PASS  /usr/bin/ldd already reports the real system glibc; preserved.'
    elif [[ ! -L /usr/bin/ldd ]] && grep -Fq '# dsm-homebrew-repair: ldd-version v1' /usr/bin/ldd; then
        changes[0]=1; reasons[0]='refresh managed ldd wrapper'; say 'REPAIR  Refresh the recognized version-query wrapper.'
    elif [[ ! -L /usr/bin/ldd ]] && grep -Fq '/usr/lib/libc.so.6' /usr/bin/ldd && grep -Fq 'BASH_REMATCH[1]' /usr/bin/ldd && [[ $(wc -l < /usr/bin/ldd) -le 4 ]]; then
        changes[0]=1; reasons[0]='repair old installer ldd wrapper'; say 'REPAIR  Replace a broken recognized legacy version-query wrapper.'
    else
        say 'CONFLICT  Existing /usr/bin/ldd does not report the verified system version; preserved for review.'; conflicts=$((conflicts+1))
    fi
elif [[ -e /usr/bin/ldd || -L /usr/bin/ldd ]]; then
    say 'CONFLICT  /usr/bin/ldd exists but is not executable; it will not be overwritten.'; conflicts=$((conflicts+1))
else
    changes[0]=1; reasons[0]='restore missing ldd wrapper'; say 'REPAIR  Create the missing /usr/bin/ldd version-query wrapper.'
fi

# Read known DSM fields as text; never source firmware files or os-release.
field() {
    awk -v key="$1" 'index($0,key "=")==1 {v=substr($0,length(key)+2);gsub(/^"|"$/, "",v);gsub(/^\047|\047$/, "",v);print v;exit}' /etc.defaults/VERSION
}
product=$(field productversion); build=$(field buildnumber); update=$(field smallfixnumber)
[[ $product =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ && $build =~ ^[0-9]+$ && $update =~ ^[0-9]+$ ]] || die 'Unrecognized DSM VERSION fields; metadata changes refused.'
os_expected=$(cat <<EOF
# dsm-homebrew-repair: os-release v1
ID=synology
NAME="Synology DSM"
PRETTY_NAME="Synology DSM $product-$build Update $update"
VERSION_ID="$product"
VERSION="$product-$build Update $update"
EOF
)
originals[1]=$(fingerprint /etc/os-release)
if [[ ! -e /etc/os-release && ! -L /etc/os-release ]]; then
    changes[1]=1; reasons[1]='restore missing OS metadata'; say 'REPAIR  Create standard DSM OS metadata in /etc/os-release.'
elif [[ -f /etc/os-release ]] && grep -Fq '# dsm-homebrew-repair: os-release v1' /etc/os-release && [[ ! -L /etc/os-release ]]; then
    if [[ $(cat /etc/os-release) == "$os_expected" ]]; then say 'PASS  Managed DSM OS metadata is current.'
    else changes[1]=1; reasons[1]='refresh managed OS metadata'; say 'REPAIR  Refresh managed DSM OS metadata after a firmware update.'; fi
elif [[ -f /etc/os-release && ! -L /etc/os-release ]] && grep -Eq '^#!/bin/bash$' /etc/os-release && grep -Fq 'source /etc.defaults/VERSION' /etc/os-release && grep -Fq 'PRETTY_NAME=' /etc/os-release && [[ $(wc -l < /etc/os-release) -le 4 ]]; then
    changes[1]=1; reasons[1]='replace legacy executable OS metadata'; say 'REPAIR  Replace the legacy executable os-release with standard data-only metadata.'
elif [[ -f /etc/os-release ]] && grep -Eq '^ID=' /etc/os-release && grep -Eq '^PRETTY_NAME=' /etc/os-release && ! head -n 1 /etc/os-release | grep -q '^#!'; then
    say 'PASS  Existing data-only OS metadata is present; preserved.'
else
    say 'CONFLICT  Unrecognized /etc/os-release; it will not be overwritten.'; conflicts=$((conflicts+1))
fi

for file in "$source_prefix/Homebrew/Library/Homebrew/cmd/vendor-install.sh" "$source_prefix/Homebrew/Library/Homebrew/os/linux/glibc.rb"; do
    if [[ -f $file ]] && grep -Eq '\$\(("?/lib(64)?/libc\.so\.6"?)\)|Utils\.popen_read\("/lib(64)?/libc\.so\.6"\)' "$file"; then
        say "INFO  Existing manual libc probe preserved: ${file#"$source_prefix/Homebrew/"}"
    fi
done
say 'INFO  Shell files, Oh My Zsh, custom functions, packages, and Homebrew source are outside this repair.'
if [[ $conflicts -gt 0 ]]; then die "$conflicts conflict(s) found; no repairs applied."; fi
if [[ $mount_needed == 0 && ${changes[0]} == 0 && ${changes[1]} == 0 ]]; then say 'No repair needed. No files changed.'; exit 0; fi
if [[ $mode == check ]]; then say 'Assessment only. Use --apply to perform the listed repairs.'; exit 2; fi

# Everything is planned before sudo or file mutations.
[[ $EUID == 0 ]] || sudo -v
work=$(mktemp -d "${TMPDIR:-/tmp}/dsm-homebrew-repair.XXXXXXXX")
printf '%s\n' "$ldd_expected" > "$work/0.after"
printf '%s\n' "$os_expected" > "$work/1.after"
bash -n "$work/0.after" || die 'Generated wrapper failed syntax validation.'
as_root mkdir -p -- "$backup_base"
as_root mkdir -- "$backup_base/.repair-lock" 2>/dev/null || die 'Another repair/restore lock exists.'
lock=$backup_base/.repair-lock
backup=$backup_base/$(date '+%Y-%m-%d_%H-%M-%S%z')_$$
as_root install -d -m 700 -- "$backup"
printf 'dsm-homebrew-repair-v1\n' > "$work/FORMAT"
printf '%s\n' "$home_source" > "$work/source"
printf 'mount_needed=%s\n' "$mount_needed" > "$work/mount-info"
as_root cp -- "$work/FORMAT" "$work/source" "$work/mount-info" "$backup/"
for i in 0 1; do
    [[ ${changes[$i]} == 1 ]] || continue
    target=${files[$i]}
    [[ $(fingerprint "$target") == "${originals[$i]}" ]] || die "Target changed while planning: $target"
    : > "$work/$i.changed"
    as_root cp -- "$work/$i.changed" "$work/$i.after" "$backup/"
    if [[ ${originals[$i]} == missing ]]; then
        : > "$work/$i.was-missing"; as_root cp -- "$work/$i.was-missing" "$backup/"
    else
        as_root cp -p -- "$target" "$work/$i.before"
        cksum < "$work/$i.before" > "$work/$i.before.cksum"
        as_root cp -p -- "$target" "$backup/$i.before"
        as_root cp -- "$work/$i.before.cksum" "$backup/"
    fi
done
committing=1
if [[ $mount_needed == 1 ]]; then
    if [[ ! -e /home && ! -L /home ]]; then as_root mkdir -m 755 /home; home_created=1; fi
    [[ -d /home && ! -L /home && -z $(find /home -mindepth 1 -maxdepth 1 -print -quit) ]] || die '/home changed since assessment; mount refused.'
    as_root mount -o bind "$home_source" /home
    mounted=1
    [[ /home -ef $home_source ]] || die 'Mount did not expose the expected homes directory.'
fi
for i in 0 1; do
    [[ ${changes[$i]} == 1 ]] || continue
    target=${files[$i]}
    [[ $(fingerprint "$target") == "${originals[$i]}" ]] || die "Target changed before writing: $target"
    staged="${target}.dsm-repair.$$"
    as_root install -o 0 -g 0 -m "${modes[$i]}" -- "$work/$i.after" "$staged"
    as_root mv -f -- "$staged" "$target"
    say "REPAIRED  $target (${reasons[$i]})"
done
output=$(/usr/bin/ldd --version 2>&1)
[[ $output =~ [[:space:]]([0-9]+\.[0-9]+) && ${BASH_REMATCH[1]} == "$glibc" ]] || die 'Post-repair ldd version verification failed.'
[[ /home -ef $home_source ]] || die 'Post-repair /home verification failed.'
printf 'Complete\n' > "$work/COMPLETE"
as_root cp -- "$work/COMPLETE" "$backup/COMPLETE"
complete=1
say "PASS  Repairs verified. Backup: $backup"
say 'Run brew config in your normal user shell to verify Homebrew; this script never runs brew as root.'
printf 'Restore compatibility files if needed:\n  bash %q --restore %q\n' "$0" "$backup"
say 'No scheduled task was added. A later DSM update can require this repair again.'
