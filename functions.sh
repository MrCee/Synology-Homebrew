#!/bin/bash

# -----------------------------------------------------------------------------
# functions.sh
#
# Library file — must be sourced by install-synology-homebrew.sh
# Do NOT execute directly.
# -----------------------------------------------------------------------------

# Check if the script is being sourced
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    echo "🚫 This file should not be run directly; it should be sourced from the main script."
    exit 1
fi

SYNOBREW_PROFILE_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

# Legacy functions share the same install policy on Intel macOS, including when
# sourced by another script. Resolve this file rather than the caller's cwd.
if [[ "$(uname -s)/$(uname -m)" == Darwin/x86_64 ]]; then
    SYNOBREW_BINARY_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
    export SYNOBREW_BINARY_ROOT
    export SYNOBREW_PYTHON="${SYNOBREW_PYTHON:-/usr/local/bin/python3}"
    export PIP_ONLY_BINARY=:all: npm_config_ignore_scripts=true
    brew() {
        "$SYNOBREW_PYTHON" "$SYNOBREW_BINARY_ROOT/binary-brew.py" "$@"
    }
fi

# -----------------------------------------------
# Install missing Oh My Zsh without discarding an incomplete user directory.
# Stage/validate the clone first, retain custom content, and keep the original
# directory as a sibling backup. A subshell scopes cleanup traps to this call.
# -----------------------------------------------
func_ensure_oh_my_zsh() (
    # These variables stay in this subshell even while a signal trap unwinds
    # the function; function-local variables may be gone before EXIT runs.
    omz_dir="${1:-$HOME/.oh-my-zsh}"
    staging= backup= parent= lock= activated=0
    omz_dir=${omz_dir%/}
    if [[ -z "$omz_dir" || "$omz_dir" == . || "$omz_dir" == .. ]]; then
        echo "Invalid Oh My Zsh destination: $omz_dir" >&2
        return 1
    fi

    if [[ -f "$omz_dir/oh-my-zsh.sh" ]]; then
        echo "Oh My Zsh already installed."
        return 0
    fi
    if [[ -L "$omz_dir" || ( -e "$omz_dir" && ! -d "$omz_dir" ) ]]; then
        echo "Cannot repair an incomplete Oh My Zsh symlink or non-directory: $omz_dir. Preserving it." >&2
        return 1
    fi
    parent=$(dirname -- "$omz_dir") || return 1
    helper="$(dirname -- "${BASH_SOURCE[0]}")/oh-my-zsh-recovery.py"
    if ! command -v python3 >/dev/null || [[ ! -r "$helper" ]]; then
        echo "Oh My Zsh recovery requires Python 3 and $helper. The existing directory was not changed." >&2
        return 1
    fi
    lock="$omz_dir.synobrew-lock"
    if ! mkdir -- "$lock"; then
        echo "Could not lock Oh My Zsh recovery at $lock. The existing directory was not changed." >&2
        return 1
    fi
    _func_omz_cleanup() {
        local exit_status=$?
        trap - EXIT INT TERM HUP
        if [[ "$activated" == 0 && -n "$backup" && -d "$backup/.oh-my-zsh" ]]; then
            if [[ ! -e "$omz_dir" && ! -L "$omz_dir" ]] &&
               python3 "$helper" rename "$backup/.oh-my-zsh" "$omz_dir"; then
                rmdir -- "$backup" 2>/dev/null || true
                echo "The original directory was restored." >&2
            else
                echo "Original files remain at $backup/.oh-my-zsh; the destination was not overwritten." >&2
            fi
        fi
        [[ -z "$staging" ]] || rm -rf -- "$staging"
        rmdir -- "$lock" || true
        exit "$exit_status"
    }
    trap _func_omz_cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM HUP
    staging=$(mktemp -d "$parent/.synobrew-omz.XXXXXX") || return 1

    echo "Installing Oh My Zsh (non-interactive, staged clone)..."
    if ! git clone --depth=1 -- https://github.com/ohmyzsh/ohmyzsh.git "$staging/.oh-my-zsh"; then
        echo "Oh My Zsh clone failed; the existing directory was not changed." >&2
        return 1
    fi
    if [[ ! -f "$staging/.oh-my-zsh/oh-my-zsh.sh" ]]; then
        echo "Oh My Zsh clone has no oh-my-zsh.sh; the existing directory was not changed." >&2
        return 1
    fi
    # A concurrent installer may have completed while Git was running.
    if [[ -f "$omz_dir/oh-my-zsh.sh" ]]; then
        echo "Oh My Zsh is now installed; preserving the existing directory."
        return 0
    fi
    if [[ -L "$omz_dir" || ( -e "$omz_dir" && ! -d "$omz_dir" ) ]]; then
        echo "Oh My Zsh destination changed during cloning; preserving it." >&2
        return 1
    fi

    if [[ -e "$omz_dir/custom" || -L "$omz_dir/custom" ]]; then
        if [[ ! -d "$omz_dir/custom" && ! -L "$omz_dir/custom" ]]; then
            echo "Oh My Zsh custom path is not a directory or symlink; preserving the original installation." >&2
            return 1
        fi
        # Only remove the disposable clone's custom directory. Copy the user's
        # directory as a unit so symlinks (including custom itself) stay intact.
        if ! rm -rf -- "$staging/.oh-my-zsh/custom" ||
           ! cp -a -- "$omz_dir/custom" "$staging/.oh-my-zsh/custom"; then
            echo "Could not preserve Oh My Zsh custom content; the existing directory was not changed." >&2
            return 1
        fi
        if ! python3 "$helper" verify-custom "$omz_dir" "$staging/.oh-my-zsh"; then
            echo "Could not safely preserve Oh My Zsh custom symlinks; the existing directory was not changed." >&2
            return 1
        fi
    fi
    if [[ -d "$omz_dir" ]]; then
        backup=$(mktemp -d "$parent/.oh-my-zsh-backup.$(date +%Y%m%d-%H%M%S).XXXXXX") || return 1
        if ! python3 "$helper" rename "$omz_dir" "$backup/.oh-my-zsh"; then
            rmdir -- "$backup" 2>/dev/null || true
            echo "Could not back up Oh My Zsh; the existing directory was not replaced." >&2
            return 1
        fi
    fi
    if [[ -e "$omz_dir" || -L "$omz_dir" ]]; then
        echo "Oh My Zsh destination reappeared before activation; preserving both copies." >&2
        return 1
    fi
    if ! python3 "$helper" rename "$staging/.oh-my-zsh" "$omz_dir"; then
        echo "Could not activate Oh My Zsh." >&2
        return 1
    fi
    activated=1
    if [[ -n "$backup" ]]; then
        echo "Previous Oh My Zsh directory preserved at $backup/.oh-my-zsh"
    fi
    echo "Oh My Zsh installed; existing custom functions, plugins and themes retained."
)

# -----------------------------------------------
# Function: func_sed
# Description: Performs a sed operation in a portable way.
# Arguments:
#   $1 - Sed expression
#   $2 - Input file
# -----------------------------------------------
func_sed() {
    local sed_expr="$1"
    local input_file="$2"
    local tmp_file

    tmp_file=$(mktemp) || { echo "❌ Error: Failed to create temporary file." >&2; return 1; }

    # Run sed and capture output
    if sed -E "$sed_expr" "$input_file" > "$tmp_file"; then
        # Check if the file actually needs changes
        if cmp -s "$input_file" "$tmp_file"; then
            echo "✅ Sed operation: No changes needed in '$input_file'."
        else
            mv "$tmp_file" "$input_file" || {
                echo "❌ Error: Failed to move temporary file to '$input_file'." >&2
                rm -f "$tmp_file"
                return 1
            }
            echo "🛠️ Sed operation: Fix applied in '$input_file' :: '$sed_expr'"
        fi
    else
        # Handle sed errors
        echo "❌ Error: Sed operation failed for '$input_file' with expression '$sed_expr'" >&2
        rm -f "$tmp_file"
        return 1
    fi
    # Cleanup temporary file
    rm -f "$tmp_file"

    return 0  # Ensure the function returns success
}

# -----------------------------------------------
# Function: func_ensure_zsh_function_path_guard
# Description: Inserts an idempotent pre-Oh My Zsh guard so compinit can
#              autoload zsh core helpers such as compdump.
# Arguments:
#   $1 - zshrc file path (defaults to ~/.zshrc)
# -----------------------------------------------
func_ensure_zsh_function_path_guard() {
    local zshrc_file="${1:-$HOME/.zshrc}"
    local tmp_file

    [[ -f "$zshrc_file" ]] || touch "$zshrc_file"

    tmp_file=$(mktemp) || { echo "❌ Error: Failed to create temporary file." >&2; return 1; }

    awk '
      BEGIN { skip = 0 }
      /^# >>> Synology-Homebrew zsh function path guard >>>$/ { skip = 1; next }
      /^# <<< Synology-Homebrew zsh function path guard <<<$/{ skip = 0; next }
      skip == 0 { print }
    ' "$zshrc_file" > "$tmp_file" || {
        rm -f "$tmp_file"
        echo "❌ Error: Failed to remove existing zsh function path guard from '$zshrc_file'." >&2
        return 1
    }

    mv "$tmp_file" "$zshrc_file" || {
        rm -f "$tmp_file"
        echo "❌ Error: Failed to update '$zshrc_file'." >&2
        return 1
    }

    tmp_file=$(mktemp) || { echo "❌ Error: Failed to create temporary file." >&2; return 1; }

    awk '
      function print_guard() {
        print "# >>> Synology-Homebrew zsh function path guard >>>"
        print "# Keep zsh core functions available before Oh My Zsh runs compinit."
        print "typeset -gaU fpath"
        print "_synology_homebrew_zsh_function_dirs=("
        print "  \"${HOMEBREW_PATH:-}/share/zsh/functions\""
        print "  \"${HOMEBREW_PATH:-}/share/zsh/site-functions\""
        print "  \"${HOMEBREW_PATH:-}\"/share/zsh/*/functions(N)"
        print "  /opt/homebrew/share/zsh/functions"
        print "  /opt/homebrew/share/zsh/site-functions"
        print "  /opt/homebrew/share/zsh/*/functions(N)"
        print "  /usr/local/share/zsh/functions"
        print "  /usr/local/share/zsh/site-functions"
        print "  /usr/local/share/zsh/*/functions(N)"
        print "  /home/linuxbrew/.linuxbrew/share/zsh/functions"
        print "  /home/linuxbrew/.linuxbrew/share/zsh/site-functions"
        print "  /home/linuxbrew/.linuxbrew/share/zsh/*/functions(N)"
        print "  /usr/share/zsh/functions"
        print "  /usr/share/zsh/site-functions"
        print "  /usr/share/zsh/*/functions(N)"
        print ")"
        print "for _synology_homebrew_zsh_function_dir in ${_synology_homebrew_zsh_function_dirs[@]}; do"
        print "  [[ -d \"$_synology_homebrew_zsh_function_dir\" ]] || continue"
        print "  fpath=(\"$_synology_homebrew_zsh_function_dir\" \"${fpath[@]}\")"
        print "done"
        print "unset _synology_homebrew_zsh_function_dir _synology_homebrew_zsh_function_dirs"
        print "# <<< Synology-Homebrew zsh function path guard <<<"
      }

      /^[[:space:]]*source[[:space:]].*oh-my-zsh\.sh/ && inserted == 0 {
        print_guard()
        inserted = 1
      }

      { print }

      END {
        if (inserted == 0) {
          print ""
          print_guard()
        }
      }
    ' "$zshrc_file" > "$tmp_file" || {
        rm -f "$tmp_file"
        echo "❌ Error: Failed to insert zsh function path guard into '$zshrc_file'." >&2
        return 1
    }

    mv "$tmp_file" "$zshrc_file" || {
        rm -f "$tmp_file"
        echo "❌ Error: Failed to update '$zshrc_file'." >&2
        return 1
    }

    echo "✅ Ensured zsh function path guard in '$zshrc_file'."
}

# -----------------------------------------------
# Function: func_harden_zsh_completion_permissions
# Description: Removes group/other write access from Oh My Zsh and active
#              Homebrew zsh completion directories before compinit runs.
# -----------------------------------------------
func_harden_zsh_completion_permissions() {
    local status=0
    local current_user
    local current_uid
    local prefix
    local dir
    local brew_prefixes=()
    local seen_prefixes=":"

    current_user=$(/usr/bin/whoami 2>/dev/null || whoami)
    current_uid=$(/usr/bin/id -u 2>/dev/null || id -u)

    echo "Hardening zsh completion permissions for user '$current_user'..."

    _func_harden_chmod_go_w() {
        local target_dir="$1"

        [[ -d "$target_dir" ]] || return 0

        echo "Removing group/other write permission from: $target_dir"
        if /bin/chmod -R go-w "$target_dir" 2>/dev/null; then
            return 0
        fi

        if [[ "$current_uid" -ne 0 ]] && command -v sudo >/dev/null 2>&1; then
            sudo /bin/chmod -R go-w "$target_dir"
            return $?
        fi

        return 1
    }

    if [[ -d "$HOME/.oh-my-zsh" ]]; then
        _func_harden_chmod_go_w "$HOME/.oh-my-zsh" || status=1
    else
        echo "Oh My Zsh directory not found at '$HOME/.oh-my-zsh'; skipping."
    fi

    if [[ -n "${HOMEBREW_PATH:-}" ]]; then
        brew_prefixes+=("$HOMEBREW_PATH")
    else
        brew_prefixes+=("/home/linuxbrew/.linuxbrew" "/opt/homebrew" "/usr/local")
    fi

    for prefix in "${brew_prefixes[@]}"; do
        [[ -n "$prefix" ]] || continue
        [[ -d "$prefix" ]] || continue

        case "$seen_prefixes" in
            *:"$prefix":*) continue ;;
        esac
        seen_prefixes="${seen_prefixes}${prefix}:"

        # Keep hardening scoped to zsh completion/share directories below a
        # Homebrew prefix. This avoids broad chmods on unrelated paths.
        if [[ -d "$prefix/share/zsh" ]]; then
            _func_harden_chmod_go_w "$prefix/share/zsh" || status=1
        fi

        if [[ -d "$prefix/share/zsh/site-functions" ]]; then
            _func_harden_chmod_go_w "$prefix/share/zsh/site-functions" || status=1
        fi

        if [[ -d "$prefix/share/zsh/functions" ]]; then
            _func_harden_chmod_go_w "$prefix/share/zsh/functions" || status=1
        fi

        if [[ -d "$prefix/Cellar/zsh" ]]; then
            while IFS= read -r -d '' dir; do
                _func_harden_chmod_go_w "$dir" || status=1
            done < <(/usr/bin/find "$prefix/Cellar/zsh" -mindepth 3 -maxdepth 3 -type d -path "$prefix/Cellar/zsh/*/share/zsh" -print0 2>/dev/null)
        fi
    done

    if [[ -d "$HOME" ]]; then
        /usr/bin/find "$HOME" -maxdepth 1 -type f -name '.zcompdump*' -exec /bin/rm -f {} + 2>/dev/null || status=1
    fi

    if [[ "$status" -eq 0 ]]; then
        echo "✅ zsh completion permissions hardened."
    else
        echo "❌ Failed to harden one or more zsh completion paths." >&2
    fi

    unset -f _func_harden_chmod_go_w
    return "$status"
}


# -----------------------------------------------
# Function: func_sudoers
# Description: Sets up the sudoers file with necessary permissions.
# Handles both macOS and Synology NAS environments.
# -----------------------------------------------
func_sudoers() {
    # Determine the sudoers directory and file path based on OS
    local sudoers_dir=""
    local current_user=""
    local is_synology=0

    if [[ $DARWIN -eq 0 ]]; then
        sudoers_dir="/etc/sudoers.d"
    elif [[ $DARWIN -eq 1 ]]; then
        sudoers_dir="/private/etc/sudoers.d"
    else
        # Detect Synology DSM
        if [[ -f /usr/syno/bin/synopkg ]]; then
            sudoers_dir="/etc/sudoers.d"
            is_synology=1
        else
            echo "❌ Unsupported OS."
            return 1
        fi
    fi

    sudoers_file="$sudoers_dir/custom_homebrew_sudoers"
    current_user=$(whoami)

    # Register the sudoers file for cleanup early
    export SUDOERS_FILE="$sudoers_file"

    # Check if sudoers setup is already done and the file exists
    if [[ "${SUDOERS_SETUP_DONE:-0}" -eq 1 && -f "$sudoers_file" ]]; then
        echo "✅ Sudoers setup already completed and sudoers file exists. Skipping."
        return 0
    fi

    # Proceed with sudoers setup
    echo "🛠️ Setting up sudoers file..."

    # Cache sudo credentials upfront
    sudo -k  # Reset cached credentials
    if ! sudo -v; then
        echo "❌ Failed to cache sudo credentials." >&2
        return 1
    fi

    # Ensure the sudoers directory exists
    if [[ ! -e "$sudoers_dir" ]]; then
        echo "🔧 Creating sudoers directory at '$sudoers_dir'..."
        sudo mkdir -p "$sudoers_dir" || { echo "❌ Failed to create '$sudoers_dir'."; return 1; }
    fi

    # Set the correct permissions for the sudoers directory
    sudo chmod 0755 "$sudoers_dir" || { echo "❌ Failed to set permissions for '$sudoers_dir'."; return 1; }

    # Install the sudoers file using tee
    echo "📝 Installing sudoers file at '$sudoers_file'..."
    sudo tee "$sudoers_file" > /dev/null <<EOF
Defaults syslog=authpriv
root ALL=(ALL) ALL
$current_user ALL=NOPASSWD: ALL
EOF

    # Set permissions for the sudoers file
    sudo chmod 0440 "$sudoers_file" || { echo "❌ Failed to set permissions for '$sudoers_file'."; return 1; }

    echo "✅ Sudoers file installed successfully at '$sudoers_file'."

    # Mark sudoers setup as done
    export SUDOERS_SETUP_DONE=1
}



# -----------------------------------------------
# Function: func_setup_logging
# Description: Sets up logging by redirecting stdout and stderr to a log file
# Arguments:
#   $1 - Path to the log file
# -----------------------------------------------
func_setup_logging() {
    local log_file="$1"

    # Save original stdout and stderr
    exec 3>&1 4>&2

    # Redirect all output to both terminal and log file (overwrite each run)
    exec > >(tee "$log_file") 2>&1

    # Log the start time
    echo "=== Script Started at $(date) ==="
}

# -----------------------------------------------
# Function: func_cleanup_exit
# Description: Cleans up the environment upon script exit or interruption.
#              Restores stdout and stderr, closes duplicated file descriptors,
#              and performs other necessary cleanup tasks.
# Arguments:
#   $1 - Exit code (default: 0)
# -----------------------------------------------
func_cleanup_exit() {
    local exit_code=${1:-0}  # Use $1 if provided, otherwise default to 0

    [[ $DEBUG == 1 ]] && echo "🔄 Debug: func_cleanup_exit called with exit code $exit_code."

    # Restore original stdout and stderr
    exec 1>&3 2>&4

    # Close the duplicated file descriptors
    exec 3>&- 4>&-

    # Restore stty settings if they were saved
    if [[ -n "${orig_stty:-}" ]]; then
        stty "$orig_stty"
    fi

    if [[ $exit_code -eq 0 ]]; then
        printf "🎉 Script completed successfully."
    else
        printf "\n⚠️ Script exited with code $exit_code."
    fi

    # Perform existing sudoers cleanup
    if [[ -n "${SUDOERS_FILE:-}" ]]; then
        if [[ -f "$SUDOERS_FILE" ]]; then
            printf "\n🗑️ Removing sudoers file at '$SUDOERS_FILE'..."
            sudo rm -f "$SUDOERS_FILE" 2>/dev/null && printf "\n🗑️ Sudoers file removed."
        else
            printf "\nℹ️ Sudoers file '$SUDOERS_FILE' does not exist. No removal needed."
        fi

        printf "\n🔒 Revoking sudo access..."
        sudo -k && printf "\n🔒 Sudo access revoked."

        # Reset the SUDOERS_SETUP_DONE flag
        export SUDOERS_SETUP_DONE=0
    else
        printf "\n🔍 Debug: SUDOERS_FILE is not set."
    fi

    # Unset the EXIT trap to prevent recursion
    trap - EXIT

    # Exit with the original exit code if it is non-zero
    if [[ $exit_code -ne 0 ]]; then
        exit "$exit_code"
    fi
}

# -----------------------------------------------
# Function: func_check_sudoers
# Description: Checks if the sudoers file exists without modifying it.
# -----------------------------------------------
func_check_sudoers() {
    if [[ $DARWIN -eq 0 ]]; then
        sudoers_dir="/etc/sudoers.d"
    elif [[ $DARWIN -eq 1 ]]; then
        sudoers_dir="/private/etc/sudoers.d"
    else
        # Detect Synology DSM
        if [[ -f /usr/syno/bin/synoservice ]]; then
            sudoers_dir="/etc/sudoers.d"
        else
            echo "❌ Unsupported OS." >&2
            return 1
        fi
    fi

    sudoers_file="$sudoers_dir/custom_homebrew_sudoers"

    if [[ -f "$sudoers_file" ]]; then
        echo "✅ Sudoers file exists at '$sudoers_file'."
    else
        echo "❌ Sudoers file does not exist at '$sudoers_file'."
    fi
}

# -----------------------------------------------
# Function: func_initialize_env_vars
# Description: Initializes environment variables and FAILS FAST on
#              known-incompatible platforms for Homebrew.
# -----------------------------------------------
func_initialize_env_vars() {
    local arch os
    arch=$(uname -m)
    os=$(uname -s)

    USERNAME=$(id -un)
    USERGROUP=$(id -gn)
    ROOTGROUP=$(id -gn root | awk '{print $1}')  # Primary group only

    # ------------------------------------------------------------
    # HARD BLOCK: Unsupported CPU architectures (Homebrew limit)
    # ------------------------------------------------------------
    case "$arch" in
        x86_64|aarch64)
            # Supported by Homebrew on Linux
            ;;
        arm64)
            # macOS Apple Silicon (handled under Darwin)
            ;;
        *)
            echo "❌ Unsupported architecture: $arch"
            echo "Homebrew supports ONLY:"
            echo "  - x86_64 (Intel 64-bit)"
            echo "  - aarch64 / arm64 (ARM64)"
            echo ""
            echo "32-bit architectures (armv7, armv6, i386, etc.) are permanently unsupported."
            echo "This is a Homebrew limitation, not a bug in this installer."
            exit 1
            ;;
    esac

    # ------------------------------------------------------------
    # OS detection + Homebrew root
    # ------------------------------------------------------------
    if [[ "$os" == "Darwin" ]]; then
        DARWIN=1

        if [[ "$arch" == "arm64" ]]; then
            # Apple Silicon macOS
            HOMEBREW_PATH="/opt/homebrew"
        else
            # Intel macOS
            HOMEBREW_PATH="/usr/local"
        fi

    elif [[ "$os" == "Linux" ]]; then
        DARWIN=0

        # Linuxbrew root (Synology / generic Linux)
        HOMEBREW_PATH="/home/linuxbrew/.linuxbrew"

    else
        echo "❌ Unsupported operating system: $os"
        exit 1
    fi

    # ------------------------------------------------------------
    # Export authoritative environment
    # ------------------------------------------------------------
    export DARWIN HOMEBREW_PATH USERNAME USERGROUP ROOTGROUP
}

# Reuse a working Git, including the DSM package's /usr/local/bin link.
func_ensure_dsm_git() {
    local bootstrap
    # Keep the reviewed Synology-Git version tied to this installer revision.
    local bootstrap_url="https://raw.githubusercontent.com/MrCee/Synology-Git/22551dc04d5f48ca8f7ac6318d279d6be9af0d85/install-synology-git.sh"

    if [[ ":$PATH:" != *:/usr/local/bin:* ]]; then
        export PATH="$PATH:/usr/local/bin"
    fi
    if git --version >/dev/null 2>&1; then
        echo "✅ Git is already installed."
        return 0
    fi

    echo "Git is missing. Running the Synology-Git bootstrap..."
    if ! bootstrap=$(curl -fsSL --connect-timeout 15 --max-time 90 "$bootstrap_url"); then
        echo "❌ Could not download the Synology-Git bootstrap." >&2
        return 1
    fi
    if ! /bin/bash <<< "$bootstrap"; then
        echo "❌ The Synology-Git bootstrap failed. See https://github.com/MrCee/Synology-Git for setup instructions." >&2
        return 1
    fi
    if ! git --version >/dev/null 2>&1; then
        echo "❌ Git is unavailable after bootstrapping. Check git --version before retrying the installer." >&2
        return 1
    fi
    echo "✅ Git has been installed."
}

# -----------------------------------------------
# Function: get_minimal_baseline
# Description: Returns the minimal baseline packages for the current OS
# -----------------------------------------------
get_minimal_baseline() {
  if [[ $DARWIN -eq 0 ]]; then
    # Synology/Linux baseline
    echo "yq binutils glibc gcc git ruby python3 zsh"
  else
    # macOS baseline - without zsh (already included in macOS)
    echo "yq git ruby python3 coreutils findutils gnu-sed grep gawk"
  fi
}

get_minimal_extra_formulas() {
    local info canonical leaves formula protected extras count=0 seen=$'\n'
    local formula_name='^([[:alnum:]][[:alnum:]_.-]*/[[:alnum:]][[:alnum:]_.-]*/)?[[:alnum:]][[:alnum:]@+_.-]*$'
    local -a baseline=()
    IFS=' ' read -r -a baseline <<< "$(get_minimal_baseline)"
    # Keep a separately installed macOS zsh, as earlier Basic installs did.
    if [[ $DARWIN -eq 1 ]]; then baseline+=(zsh); fi

    # Homebrew resolves requests such as python3 to a versioned formula.
    # brew leaves emits each installed formula's full name, including its tap.
    info=$(brew info --json=v2 --formula "${baseline[@]}") || return 1
    canonical=$(yq -p=json -e -r '.formulae[].full_name | select(tag == "!!str")' <<< "$info") || return 1
    protected=$'\n'
    for formula in "${baseline[@]}"; do protected+="$formula"$'\n'; done
    while IFS= read -r formula; do
        [[ $formula =~ $formula_name && $seen != *$'\n'"$formula"$'\n'* ]] || return 1
        seen+="$formula"$'\n'
        protected+="$formula"$'\n'
        (( count += 1 ))
    done <<< "$canonical"
    [[ $count -eq ${#baseline[@]} ]] || return 1

    leaves=$(brew leaves) || return 1
    [[ -n $leaves ]] || return 0
    extras=
    while IFS= read -r formula; do
        [[ $formula =~ $formula_name ]] || return 1
        if [[ $protected != *$'\n'"$formula"$'\n'* ]]; then extras+="$formula"$'\n'; fi
    done <<< "$leaves"
    printf '%s' "$extras"
}

func_prune_minimal_extras() {
    local extra_formulas confirmed_extras package reply=
    local -a extras=()
    echo 'Minimal mode: checking for formulas beyond the baseline…'
    if ! extra_formulas=$(get_minimal_extra_formulas); then
        echo 'Could not verify the Homebrew baseline and extra formulas. Skipping prune.' >&2
        return 0
    fi
    if [[ -z $extra_formulas ]]; then
        echo 'No additional leaf formulas found.'
        return 0
    fi
    while IFS= read -r package; do extras+=("$package"); done <<< "$extra_formulas"
    echo "Found ${#extras[@]} additional formulas beyond minimal baseline:"
    printf '  - %s\n' "${extras[@]}"

    IFS= read -r -p 'Prune these back to minimal now? [y/N]: ' reply || reply=
    case "$reply" in
        [Yy]|[Yy][Ee][Ss])
            if ! confirmed_extras=$(get_minimal_extra_formulas); then
                echo 'Could not recheck the Homebrew baseline and extra formulas. Skipping prune.' >&2
                return 0
            fi
            confirmed_extras=$'\n'"$confirmed_extras"$'\n'
            for package in "${extras[@]}"; do
                if [[ $confirmed_extras != *$'\n'"$package"$'\n'* ]]; then
                    echo "Skipping $package because it no longer qualifies for removal."
                    continue
                fi
                echo "🔄 Uninstalling: $package"
                HOMEBREW_NO_AUTOREMOVE=1 brew uninstall --quiet --formula -- "$package" || echo "⚠️ Could not uninstall $package"
            done
            ;;
        *) echo 'Keeping existing formulas (no prune).' ;;
    esac
}



# -----------------------------------------------
# Function: install_brew_and_packages
# Description: Installs Homebrew and necessary packages based on the operating system.
# -----------------------------------------------
func_homebrew_installer_url() {
    if [[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]]; then
        # Upstream HEAD rejects Intel macOS since September 2026. This official
        # revision still bootstraps Intel into /usr/local and recognises Tahoe.
        echo "https://raw.githubusercontent.com/Homebrew/install/0f5b7666a65fc2d1a2615549f02771353c250f9a/install.sh"
    else
        echo "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
    fi
}

# Reuse a working yq, or obtain a pinned official binary without a source build.
# Keep it separate from Homebrew-managed files and available to child scripts.
func_bootstrap_yq() {
    local platform arch asset expected actual tmp_dir target_dir
    hash -r
    if command -v yq >/dev/null 2>&1 && yq eval -n 'true' >/dev/null 2>&1; then
        return 0
    fi

    platform=$(uname -s)
    arch=$(uname -m)
    case "$platform/$arch" in
        Darwin/x86_64) asset=yq_darwin_amd64; expected=216ddfa03e7ba0e5aba00b236ec78324b5bfc49b610db254fe92310878baea20 ;;
        Darwin/arm64) asset=yq_darwin_arm64; expected=559a594ef7a6ebc5b81a67b7717fb3accedd266d8fa7d8352da7fec9e463f48b ;;
        Linux/x86_64) asset=yq_linux_amd64; expected=a2c097180dd884a8d50c956ee16a9cec070f30a7947cf4ebf87d5f36213e9ed7 ;;
        Linux/aarch64|Linux/arm64) asset=yq_linux_arm64; expected=0e7e1524f68d91b3ff9b089872d185940ab0fa020a5a9052046ef10547023156 ;;
        *) echo "No standalone yq available for $platform/$arch." >&2; return 1 ;;
    esac
    target_dir="$HOME/.local/share/synology-homebrew/bin"
    if [[ -x "$target_dir/yq" ]] && "$target_dir/yq" eval -n 'true' >/dev/null 2>&1; then
        export PATH="$target_dir:$PATH"
        hash -r
        return 0
    fi
    echo "Downloading official standalone yq v4.44.3 ($asset)..."
    tmp_dir=$(mktemp -d) || return 1
    if ! curl -fL --retry 2 -o "$tmp_dir/yq" "https://github.com/mikefarah/yq/releases/download/v4.44.3/$asset"; then
        rm -rf "$tmp_dir"
        return 1
    fi
    if command -v shasum >/dev/null 2>&1; then
        actual=$(shasum -a 256 "$tmp_dir/yq")
    elif command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum "$tmp_dir/yq")
    else
        echo "Cannot verify the yq download: no SHA-256 tool available." >&2
        rm -rf "$tmp_dir"
        return 1
    fi
    actual=${actual%% *}
    if [[ "$actual" != "$expected" ]]; then
        echo "The yq download failed SHA-256 verification." >&2
        rm -rf "$tmp_dir"
        return 1
    fi
    if ! chmod 755 "$tmp_dir/yq" || ! "$tmp_dir/yq" eval -n 'true' >/dev/null; then
        echo "The downloaded yq cannot run on this system." >&2
        rm -rf "$tmp_dir"
        return 1
    fi
    if ! mkdir -p "$target_dir" || ! mv "$tmp_dir/yq" "$target_dir/yq"; then
        rm -rf "$tmp_dir"
        return 1
    fi
    rm -rf "$tmp_dir"
    export PATH="$target_dir:$PATH"
    hash -r
    echo "Standalone yq is ready; continuing the installation."
}

func_bootstrap_intel_python() {
    local candidate
    # Honour an explicit selection and reuse suitable installed runtimes.
    for candidate in "${SYNOBREW_PYTHON:-}" /usr/local/bin/python3 "$(command -v python3 2>/dev/null)"; do
        if [[ -n "$candidate" && -x "$candidate" ]] &&
            "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' >/dev/null 2>&1; then
            export SYNOBREW_PYTHON="$candidate"
            return 0
        fi
    done

    echo "Preparing Python 3.13.17 for Intel binary package installation..."
    func_install_intel_python_pkg || return 1
    candidate=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13
    if ! "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
        echo "❌ Python bootstrap failed; stopping before package installation." >&2
        return 1
    fi
    export SYNOBREW_PYTHON="$candidate"
}

func_install_intel_python_pkg() (
    # Bootstrap without Python or Homebrew formula builds. Verify the official
    # universal2 package before allowing macOS Installer to execute it.
    local temporary
    temporary=$(mktemp -d) || return 1
    trap 'rm -rf "$temporary"' EXIT
    curl -fL --retry 2 -o "$temporary/python.pkg" \
        https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg || return 1
    printf '%s  %s\n' \
        3053592af66128269efab37fe7851a4894920b27c442aeec99ce4d34d17c07e3 \
        "$temporary/python.pkg" | shasum -a 256 -c - || return 1
    sudo -v || return 1
    sudo /usr/sbin/installer -pkg "$temporary/python.pkg" -target / || return 1
    # python.org's runtime needs its certificate setup for HTTPS downloads.
    /bin/bash '/Applications/Python 3.13/Install Certificates.command' || return 1
)

func_ensure_homebrew() {
    local brew_installer brew_installer_url
    echo "Initializing environment variables..."
    func_initialize_env_vars
    if [[ $? -ne 0 ]]; then
        echo "Failed to initialize environment variables."
        return 1
    fi

    if [[ $DARWIN == 0 ]]; then 
        echo "System detected as LINUX"
    fi
    if [[ $DARWIN == 1 ]]; then 
        echo "System detected as DARWIN (macOS)"
    fi
    
    echo "Using HOMEBREW_PATH=$HOMEBREW_PATH"

    # DSM/Synology: ensure large-temp on /home before any brew calls
    if [[ $DARWIN -eq 0 ]]; then
        export HOMEBREW_TEMP="${HOMEBREW_TEMP:-$HOME/tmp}"
        export TMPDIR="${TMPDIR:-$HOMEBREW_TEMP}"
        mkdir -p "$HOMEBREW_TEMP" || {
            echo "❌ Failed to create $HOMEBREW_TEMP for brew temporary files." >&2
            return 1
        }
    fi

    # Remove Homebrew git environment variable if git is not executable
    if [[ ! -x "$HOMEBREW_PATH/bin/git" ]]; then
        unset HOMEBREW_GIT_PATH
        echo "Unset HOMEBREW_GIT_PATH because git is not executable in HOMEBREW_PATH."
    fi

    # Check the executable we actually use below. On Intel macOS, brew is
    # already a shell function even before Homebrew has been installed.
    if [[ ! -x "$HOMEBREW_PATH/bin/brew" ]]; then
        echo "Homebrew not found. Installing Homebrew..."
        if [[ "$DARWIN" == 1 ]] && ! sudo -v; then
            echo "❌ Unable to authenticate sudo for Homebrew installation. Run as a Mac administrator." >&2
            return 1
        fi
        brew_installer_url=$(func_homebrew_installer_url)
        if [[ "$brew_installer_url" != */HEAD/install.sh ]]; then
            echo "Intel Mac detected: using the pinned Intel-compatible Homebrew installer (/usr/local)."
        fi
        if ! brew_installer=$(curl -fsSL "$brew_installer_url"); then
            echo "Failed to download the Homebrew installer." >&2
            return 1
        fi
        if ! NONINTERACTIVE=1 /bin/bash -c "$brew_installer"; then
            echo "Homebrew installation failed."
            return 1
        fi
    else
        echo "Homebrew is already installed. Proceeding..."
    fi

    # Initialize Homebrew environment
    if [[ -x "$HOMEBREW_PATH/bin/brew" ]]; then
        eval "$("$HOMEBREW_PATH/bin/brew" shellenv)"
        echo "Homebrew environment initialized."
    else
        echo "Homebrew executable not found at $HOMEBREW_PATH/bin/brew."
        return 1
    fi

    "$HOMEBREW_PATH/bin/brew" --version >/dev/null || return 1
    if [[ "$DARWIN" == 1 && "$(uname -m)" == x86_64 ]]; then
        func_bootstrap_intel_python || return 1
    fi
}

func_persist_macos_brew_env() {
    [[ "$DARWIN" == 1 ]] || return 0
    local line
    printf -v line 'eval "$(%q shellenv)"' "$HOMEBREW_PATH/bin/brew"
    if ! grep -Fxq "$line" "$HOME/.zprofile" 2>/dev/null; then
        printf '\n# Homebrew environment (background package setup)\n%s\n' "$line" >> "$HOME/.zprofile" || return 1
    fi
}

install_brew_and_packages() {
    local intel_macos=0
    local -a failed_packages=()
    func_ensure_homebrew || return 1
    if [[ "$DARWIN" == 1 && "$(uname -m)" == x86_64 ]]; then
        intel_macos=1
    fi

    if [[ "$intel_macos" == 1 ]]; then
        # Apple's baseline tools and the existing Python already work. Avoid
        # replacing the user's profile or building Ruby/coreutils just to set up a shell.
        func_bootstrap_yq || return 1
        func_persist_macos_brew_env || return 1
        command -v git >/dev/null && command -v python3 >/dev/null && command -v zsh >/dev/null || return 1
        echo "Intel baseline ready: existing system tools and verified binary package routes."
        return 0
    fi

    # Increase the maximum number of open file descriptors
    ulimit -n 2048
    echo "Set ulimit -n to 2048."

    # Use get_minimal_baseline to get the package list
    echo "Preparing to install minimal baseline packages for the system..."
    IFS=' ' read -ra PACKAGES <<< "$(get_minimal_baseline)"

    # Define the profile template path based on OS
    if [[ $DARWIN -eq 0 ]]; then
        PROFILE_TEMPLATE="./profile-templates/synology-profile-template"
    elif [[ $DARWIN -eq 1 ]]; then
        PROFILE_TEMPLATE="./profile-templates/macos-profile-template"
    else
        echo "Invalid DARWIN value: $DARWIN"
        return 1
    fi

    # Homebrew is ready; install yq first, then attempt every other dependency.
    echo "Starting package installations..."
    for pkg in "${PACKAGES[@]}"; do
        if [[ "$DARWIN" == 1 && "${SYNOBREW_PACKAGES_READY:-0}" == 1 ]]; then
            continue
        fi
        if [[ "$pkg" == yq ]]; then
            if [[ "$intel_macos" == 1 ]]; then
                echo "Intel macOS: reusing a working yq or downloading the official binary; skipping the Homebrew source build."
            elif ! brew install --quiet yq; then
                echo "Homebrew could not install yq; trying the standalone fallback." >&2
            fi
            if ! func_bootstrap_yq; then
                failed_packages+=("yq")
            fi
            continue
        fi
        if ! brew install --quiet "$pkg"; then
            echo "Failed to install $pkg; continuing with the remaining packages." >&2
            failed_packages+=("$pkg")
        else
            echo "Installed $pkg."
        fi
    done

    # A blanket upgrade can rebuild yq and its compiler/documentation chain on
    # Intel, even after we deliberately selected the standalone executable.
    if [[ "$DARWIN" == 1 && "${SYNOBREW_PACKAGES_READY:-0}" == 1 ]]; then
        echo "Reusing verified background packages; skipping baseline installs and upgrades."
    elif [[ "$intel_macos" == 1 ]]; then
        echo "Skipping blanket Homebrew upgrades on Intel macOS to avoid unrelated source builds."
    else
        echo "Upgrading Homebrew packages..."
        if ! brew upgrade --quiet; then
            echo "Failed to upgrade Homebrew packages." >&2
            failed_packages+=("Homebrew upgrades")
        else
            echo "Upgraded Homebrew packages."
        fi
    fi

    if (( ${#failed_packages[@]} > 0 )); then
        printf 'Warning: dependency operations reported errors: %s\n' "${failed_packages[*]}" >&2
        echo "All baseline packages were attempted; continuing with available tools." >&2
    fi

    if [[ "${INSTALL_MODE:-}" == "advanced" ]]; then
        hash -r
        if ! func_bootstrap_yq; then
            echo "Could not obtain a working yq; see the bootstrap errors above." >&2
            return 1
        fi
    fi

    # Keep user settings outside managed blocks. Do not source the existing
    # profile here: it can contain arbitrary commands or an unconditional exec.
    local profile_path
    if [[ $DARWIN -eq 0 ]]; then
        profile_path="$HOME/.profile"
    else
        profile_path="$HOME/.zprofile"
    fi
    if ! /bin/bash "$SYNOBREW_PROFILE_ROOT/update-brew-profile.sh" \
        "$profile_path" "$PROFILE_TEMPLATE" "$HOMEBREW_PATH"; then
        return 1
    fi
    # Activate the installer template without sourcing the existing profile.
    source "$PROFILE_TEMPLATE" || return 1
# ------------------------------------------------------------
# Minimal mode: suppress zsh first-run wizard without adding
# opinionated configuration.
# ------------------------------------------------------------
if [[ "${INSTALL_MODE:-}" == "minimal" ]]; then
    if [[ ! -f "$HOME/.zshrc" ]]; then
        echo "# Minimal zsh config (intentionally empty)" > "$HOME/.zshrc"
        echo "Created minimal ~/.zshrc to suppress zsh first-run prompt."
    fi
fi

    # Sourcing a profile can put Homebrew's broken yq ahead of the fallback again.
    if [[ "${INSTALL_MODE:-}" == "advanced" ]] && ! func_bootstrap_yq; then
        echo "Could not activate yq after loading the shell profile." >&2
        return 1
    fi

    echo "Homebrew setup completed; baseline package installation attempts finished."
}

func_git_commit_check() {
  # Show commit if we are in a git repo; otherwise skip quietly
  if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    # Get short commit hash (fallback to unknown)
    if rev_short=$(git rev-parse --short HEAD 2>/dev/null); then
      echo "${INFO} Git Commit: ${rev_short}"
    else
      echo "${INFO} Git Commit: (unknown)"
    fi

    # Show current branch if possible
    branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)
    if [[ -n "$branch" && "$branch" != "HEAD" ]]; then
      echo "${INFO} Branch: ${branch}"
    else
      echo "${INFO} Branch: (detached or unknown)"
    fi
  else
    echo "${INFO} Not a git repository; skipping commit info."
  fi
}
