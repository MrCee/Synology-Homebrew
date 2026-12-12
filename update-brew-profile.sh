#!/bin/bash
# Update only installer-managed blocks; never execute the existing user profile.
set -euo pipefail
umask 077
[[ $# == 3 ]] || { echo "Usage: $0 PROFILE TEMPLATE HOMEBREW_PREFIX" >&2; exit 1; }
profile=$1
template=$2
brew_prefix=$3
[[ -f $template ]] || { echo "Profile template not found: $template" >&2; exit 1; }
start='# >>> Synology-Homebrew profile environment >>>'
end='# <<< Synology-Homebrew profile environment <<<'
handoff_start='# >>> Synology-Homebrew profile shell handoff >>>'
handoff_end='# <<< Synology-Homebrew profile shell handoff <<<'

file_info() {
    if [[ $OSTYPE == darwin* ]]; then
        /usr/bin/stat -f '%d:%i:%u:%g:%Lp' -- "$1"
    else
        stat -c '%d:%i:%u:%g:%a' -- "$1"
    fi
}

set_private_mode() {
    local path=$1 mode=$2 info owner actual_mode
    # Set permissions explicitly because Synology ACLs can override mktemp's mode.
    if [[ $OSTYPE == darwin* ]]; then
        /bin/chmod -N "$path" && /bin/chmod "$mode" "$path" || return 1
    else
        chmod "$mode" -- "$path" || return 1
    fi
    info=$(file_info "$path") || return 1
    info=${info#*:*:}
    owner=${info%%:*}
    actual_mode=${info##*:}
    if [[ $owner != "$EUID" || $actual_mode != "$mode" ]]; then
        echo "Could not verify owner-only mode $mode before writing: $path" >&2
        return 1
    fi
}

private_directory() {
    local directory
    directory=$(mktemp -d "$@") || return 1
    if [[ -L $directory || ! -d $directory ]] || ! set_private_mode "$directory" 700; then
        rmdir -- "$directory"
        return 1
    fi
    printf '%s\n' "$directory"
}

private_file() {
    local file
    file=$(mktemp "$@") || return 1
    if [[ -L $file || ! -f $file ]] || ! set_private_mode "$file" 600; then
        rm -f -- "$file"
        return 1
    fi
    printf '%s\n' "$file"
}

work=$(private_directory)
profile_work=
backup_work=
backup=
publish_started=0
cleanup() {
    local status=$?
    trap - EXIT
    set +e
    rm -rf -- "$work"
    [[ -z $profile_work ]] || rm -rf -- "$profile_work"
    [[ -z $backup_work ]] || rm -rf -- "$backup_work"
    [[ $publish_started == 1 || -z $backup ]] || rm -f -- "$backup"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

# Follow a profile symlink to its file, but keep the symlink itself intact.
resolve_target() {
    local path=$1 link parent hops=0
    while [[ -L $path ]]; do
        hops=$((hops+1))
        [[ $hops -le 40 ]] || { echo "Profile symlink loop: $1" >&2; return 1; }
        link=$(readlink "$path") || return 1
        case "$link" in /*) path=$link ;; *) path=$(dirname -- "$path")/$link ;; esac
    done
    if [[ -e $path && ! -f $path ]]; then
        echo "Profile is not a regular file: $1" >&2; return 1
    fi
    if [[ -L $1 && ! -f $path ]]; then
        echo "Profile symlink has no existing file target: $1" >&2; return 1
    fi
    parent=$(CDPATH= cd -- "$(dirname -- "$path")" && pwd -P) || return 1
    printf '%s/%s\n' "$parent" "$(basename -- "$path")"
}

target=$(resolve_target "$profile")
parent=$(dirname -- "$target")
existed=0
if [[ -f $target ]]; then
    existed=1
    [[ -w $target ]] || { echo "Profile is not writable: $profile" >&2; exit 1; }
    original_info=$(file_info "$target")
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
profile_work=$(private_directory "$parent/.synobrew-profile.XXXXXX")
staged=$(private_file "$profile_work/profile.XXXXXX")
if [[ $existed == 1 ]]; then
    cp -p -- "$work/original" "$staged"
fi
cat "$work/ready" > "$staged"
if [[ $existed == 1 ]]; then
    staged_info=$(file_info "$staged")
    # The fields after device and inode are the ownership and mode.
    if [[ ${staged_info#*:*:} != "${original_info#*:*:}" ]]; then
        echo "Could not preserve profile ownership and permissions: $profile" >&2; exit 1
    fi
    backup_dir="${XDG_STATE_HOME:-$HOME/.local/state}/synology-homebrew/backups"
    mkdir -p -- "$backup_dir"
    backup_work=$(private_directory "$backup_dir/.synobrew-backup.XXXXXX")
    backup_file=$(private_file "$backup_work/profile.XXXXXX")
    cat "$work/original" > "$backup_file"
    backup_path="$backup_dir/$(basename -- "$profile").before-$(date +%Y%m%d-%H%M%S).${backup_file##*.}"
    mv -- "$backup_file" "$backup_path"
    backup=$backup_path

    # Finish backup preparation before checking for another writer's changes.
    if ! current_target=$(resolve_target "$profile") || [[ $current_target != "$target" ]] ||
       [[ -L $target || ! -f $target ]] || ! current_info=$(file_info "$target") ||
       [[ $current_info != "$original_info" ]] || ! cmp -s -- "$target" "$work/original"; then
        echo "Profile changed during setup; preserving it: $profile" >&2; exit 1
    fi
    publish_started=1
    mv -f -- "$staged" "$target"
else
    if ! current_target=$(resolve_target "$profile") || [[ $current_target != "$target" || -e $target || -L $target ]] ||
       ! ln -- "$staged" "$target"; then
        echo "Could not create the profile without replacing an existing path: $profile" >&2; exit 1
    fi
    if [[ ! $target -ef $staged || -L $target ]]; then
        # A directory could have appeared while creating the new profile.
        unexpected_link="$target/${staged##*/}"
        if [[ $unexpected_link -ef $staged ]]; then rm -f -- "$unexpected_link"; fi
        echo "Profile path changed during creation; preserving it: $profile" >&2; exit 1
    fi
fi
echo "Updated managed Homebrew profile blocks: $profile"
[[ -z $backup ]] || echo "Previous profile saved at $backup"
