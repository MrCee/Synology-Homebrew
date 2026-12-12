# Synology-Homebrew

[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/MrCee/Synology-Homebrew/pulls)
[![Last Commit](https://img.shields.io/github/last-commit/MrCee/Synology-Homebrew)](https://github.com/MrCee/Synology-Homebrew/commits)
[![Platform](https://img.shields.io/badge/Platform-DSM%207.2%2B%20%7C%20macOS-1C1C1C)](https://www.synology.com/en-global/dsm)
[![Architecture](https://img.shields.io/badge/Architecture-x86__64%20%7C%20ARM64-1793D1)](https://en.wikipedia.org/wiki/X86-64)

**Homebrew/Linuxbrew and shell setup for Synology DSM.** Install the command-line tools, Oh My Zsh, Powerlevel10k and Neovim you use on your NAS, with Basic and YAML-driven Advanced modes.

macOS is an optional companion platform for using the same package profile on a Mac. See the [macOS guide](docs/intel-macos.md) for Mac-specific setup and Intel binary downloads.

---

## 🧭 What This Project Does

The installer prepares the DSM `/home` mount and installs Homebrew at `/home/linuxbrew/.linuxbrew`. Basic mode installs the baseline tools. Advanced mode also applies the packages, shell plugins, aliases and Neovim configuration selected in [`config.yaml`](./config.yaml).

---

## ✅ Current Status

| Area | Status |
| --- | --- |
| DSM 7.2+ | Tested and recommended |
| DSM 7.1 | Allowed, best effort |
| DSM older than 7.1 | Blocked |
| Synology x86_64 | Supported |
| Synology ARM64 / aarch64 | Supported where Homebrew supports the platform |
| 32-bit ARM / i386 | Blocked by design |
| macOS Apple Silicon | Supported via `/opt/homebrew` |
| macOS Intel | Best effort via `/usr/local`. [Homebrew Tier 3](https://docs.brew.sh/Support-Tiers#tier-3). |

The installer checks the CPU architecture before setup. This project supports 64-bit x86 and ARM.

For Mac requirements, Intel support and background package installation, see the [macOS guide](docs/intel-macos.md).

---

## ✨ Key Features

- Optional pruning of additional leaf formulas in Basic mode
- Non-interactive Oh My Zsh setup, Powerlevel10k and completion permission fixes in Advanced mode
- Standalone recovery for existing DSM installations and optional macOS background package setup

---

## ⚠️ Important Safety Notes

- Do not run `install-synology-homebrew.sh` as root. Run it as your normal user; it will request sudo when required.
- The interactive installer on DSM and Apple Silicon creates a temporary sudoers fragment and removes it during cleanup. Intel Mac installs authenticate with sudo when needed.
- Synology user homes must be enabled in DSM before installation.
- Synology uses `/home` as a bind mount to `/var/services/homes`; the installer prepares this for the active session.
- Homebrew is isolated from DSM packages, but the installer does create compatibility files such as `/usr/bin/ldd` and `/etc/os-release` on Synology.
- Advanced mode edits shell files such as `~/.zshrc`.
- See the [Neovim configuration rules](#neovim-setup) and [uninstall effects](#uninstall) for how each workflow handles existing shell and editor settings.

---

## 🚀 Install

### Fresh Synology NAS

#### 1. Enable user homes in DSM

Sign in to DSM with an account in the `administrators` group. Open **Control Panel → User & Group → Advanced → User Home**, tick **Enable user home service**, choose the volume for the `homes` shared folder if DSM offers a choice, and click **Apply**.

#### 2. Enable SSH and connect

In DSM, open **Control Panel → Terminal & SNMP → Terminal**, tick **Enable SSH service**, and click **Apply**. From a terminal on your computer, connect using your usual DSM administrator account. Replace `your-dsm-user` and `your-nas-address` with your username and NAS hostname or IP address.

```bash
ssh your-dsm-user@your-nas-address
```

If you set a different SSH port in DSM, use `ssh -p PORT your-dsm-user@your-nas-address` with that port number. Run the remaining commands in the NAS SSH session.

<a name="fresh-synology-nas-install-git-first"></a>

#### 3. Check Git

```bash
git --version
```

If Git is missing, run the [Synology-Git bootstrap command](https://github.com/MrCee/Synology-Git#readme) and check Git again. Enter your DSM administrator password if `sudo` prompts for it.

```bash
curl -sSL https://raw.githubusercontent.com/MrCee/Synology-Git/refs/heads/main/install-synology-git.sh | bash
git --version
```

You can also install Git through DSM Package Center or [SynoCommunity](https://synocommunity.com/). Continue once `git --version` prints a version number.

#### 4. Clone and run the Basic installer

```bash
git clone https://github.com/MrCee/Synology-Homebrew.git ~/Synology-Homebrew
~/Synology-Homebrew/install-synology-homebrew.sh
```

The installer prompts for your password when it needs `sudo`. Choose `1` (**Minimal Install**) for Basic mode. When setup finishes, check Homebrew in the NAS shell.

```bash
brew --version
brew config
```

To make Homebrew available automatically after a restart, follow the [optional DSM Boot-up task instructions](#synology-boot-up-task).

### Synology Installation Order

You do not need Homebrew or `yq` installed before running the Synology installer.

1. Check that [Git is available on the NAS](#3-check-git).
2. Prepare the Synology `/home` layout and reuse or install Linuxbrew.
3. Initialise Homebrew and install `yq`, using a verified standalone binary if needed.
4. Attempt all baseline packages and run `brew upgrade` for installed formulas.
5. In Advanced mode, validate `config.yaml` and apply its packages, plugins, aliases and shell setup.
6. Clean up and start an interactive zsh login shell.

Basic mode ignores the YAML profile. Homebrew/bootstrap errors stop setup; other
package failures are reported, so reaching the end does not guarantee every
package installed successfully.

### Update an Existing Checkout

To get the current integrated installer, run these commands inside your existing checkout:

```zsh
cd ~/Synology-Homebrew
git switch main
git pull --ff-only
bash ./install-synology-homebrew.sh
```

If Git reports local changes or divergent history, keep those changes and resolve that message before retrying the update. Do not reset your checkout or replace a customised `config.yaml` just to update the installer.

### Basic

Basic mode installs Homebrew plus the platform baseline packages. It ignores optional packages and plugins in `config.yaml`.

Follow the [fresh NAS steps](#fresh-synology-nas) to install in Basic mode.

Baseline packages:

| Platform | Packages |
| --- | --- |
| Synology/Linux | `yq binutils glibc gcc git ruby python3 zsh` |

At the end of Basic mode, the installer offers to remove leaf formulas outside the baseline. It resolves baseline aliases such as `python3` to their actual formula names, rechecks the selected extras after confirmation, and disables Homebrew's automatic dependency removal for those uninstalls. If it cannot verify the baseline, it skips pruning.

### Advanced

Advanced mode validates and applies `config.yaml` after Homebrew and `yq` are ready.

On a fresh NAS, complete [steps 1–3](#fresh-synology-nas) before running the Advanced commands.

```zsh
git clone https://github.com/MrCee/Synology-Homebrew.git ~/Synology-Homebrew
cd ~/Synology-Homebrew
${EDITOR:-vi} config.yaml
./install-synology-homebrew.sh
```

Choose `2` (**Advanced Install**) when prompted.

Each package or plugin in `config.yaml` uses an action:

| Action | Meaning |
| --- | --- |
| `install` | Ensure the item is installed. An existing formula is reused during the profile phase. |
| `uninstall` | Remove the item where the script owns the path |
| `skip` | Leave the item alone |

### Optional macOS Support

The same installer and `config.yaml` can also be used on macOS. Intel Macs use
verified direct binaries or guarded Homebrew bottles; native Neovim plugin
builds are a separate Advanced-mode step. macOS also offers a background queue
and progress window. See the [macOS setup guide](docs/intel-macos.md) for
requirements, commands, limitations and troubleshooting.

---

## 🛠️ Advanced Mode Details

### 🧰 Homebrew / Linuxbrew

The Synology DSM installation path is:

```zsh
/home/linuxbrew/.linuxbrew
```

On macOS, the standard Homebrew locations are used:

```zsh
/opt/homebrew   # Apple Silicon
/usr/local      # Intel
```

The foreground DSM and Apple Silicon installers manage marked Homebrew blocks in `~/.profile` and `~/.zprofile` respectively. Existing settings retain their relative order. If an existing profile changes, the installer saves a backup under `${XDG_STATE_HOME:-~/.local/state}/synology-homebrew/backups`. It preserves profile symlinks and permissions, and skips unchanged rewrites. Review unmarked legacy installer settings manually. The installer loads its own template during setup.

Intel Mac and macOS background setup add a Homebrew environment line to `~/.zprofile` if that exact line is missing.

<a name="synology-boot-up-task"></a>

### 🔁 Synology Reboot Startup

The installer mounts `/home` for the current run. On Synology, that mount does not necessarily survive a DSM reboot, so create a DSM Scheduled Task if you want the Linuxbrew path prepared automatically after each startup.

DSM path:

```text
Control Panel -> Task Scheduler -> Create -> Triggered Task -> User-defined script
```

Recommended settings:

| Setting | Value |
| --- | --- |
| User | `root` |
| Event | `Boot-up` |
| Enabled | yes |

Task script:

```bash
#!/bin/bash
set -e
homes=$(readlink -f /var/services/homes)
[[ -d "$homes" && ! -L /home ]] || exit 1
case "$homes" in /|/home|/home/*) exit 1 ;; esac

home_mount=$(awk '$2 == "/home" { print; exit }' /proc/mounts)
if [[ -z "$home_mount" ]]; then
  [[ -d /home ]] || mkdir /home
  entries=$(find /home -mindepth 1 -maxdepth 1 -print -quit)
  if [[ -n "$entries" ]]; then
    echo '/home contains files. Leaving it alone.' >&2
    exit 1
  fi
  mount -o bind "$homes" /home
fi

if [[ ! /home -ef "$homes" ]]; then
  echo '/home is not the expected DSM homes mount. Leaving it alone.' >&2
  exit 1
fi
chown root:root /home
chmod 775 /home

if [[ -d /home/linuxbrew && ! -L /home/linuxbrew ]]; then
  chown root:root /home/linuxbrew
  chmod 775 /home/linuxbrew
fi
```

The task prepares the expected mount and permissions so shells can find `/home/linuxbrew/.linuxbrew` after a reboot. It leaves `/home` alone if it is mounted from somewhere else or is unmounted and contains files.

### Repair an existing DSM installation

If a previously working installation loses its `/home` mount or DSM compatibility files, run the standalone repair from this checkout:

```bash
bash repair-dsm-homebrew.sh --check
```

The default check makes no changes and does not request sudo. Exit status `0` means no
repair is needed, `2` means recognized repairs are proposed, and `1` means an error or
conflict. Review the plan, then apply it and verify Homebrew as your normal user:

```bash
bash repair-dsm-homebrew.sh --apply
brew config
```

The command reports the detected CPU architecture and accepts x86_64 (Intel or AMD)
and ARM64 DSM. It requires an existing `/home/linuxbrew/.linuxbrew` installation backed
by `/var/services/homes`. It can restore a missing `/home` bind mount after verifying
the target is empty, recreate the `ldd --version` wrapper using DSM's actual system glibc,
and repair missing or recognized legacy OS metadata. The wrapper handles only the
version query. Working native files are preserved and unknown conflicts stop the repair
before any changes. Use `--home-source /absolute/path` for a different homes location.

Apply requests sudo only when needed. Changed compatibility files are backed up in a
private root-owned directory at `/var/lib/synology-homebrew/TIMESTAMP_PID/`.
The command prints its backup path and a restore command:

```bash
bash repair-dsm-homebrew.sh --restore /var/lib/synology-homebrew/TIMESTAMP_PID
```

Restore accepts completed backups from this directory, verifies the backup and refuses
to overwrite files changed after the repair.
It restores compatibility files only and leaves an established `/home` mount in place.
A failed apply attempts to roll back this run's file and mount changes. Do not run the
repair concurrently with other Homebrew or configuration operations.

The repair is limited to the mount and compatibility files. It leaves packages, shell settings and Homebrew source, including any local probe patches, in place. Check compatibility files again after a DSM update. The [Boot-up task](#synology-boot-up-task) handles the mount only.

Isolated regression tests can be run without changing system files or performing mounts:

```bash
python3 -m unittest discover -s tests -p 'test_dsm_homebrew_repair.py' -v
```

### 🐚 zsh

The installer ends an interactive setup by starting a zsh login shell. On DSM, it points `/bin/zsh` to Homebrew's zsh. Advanced mode configures the Oh My Zsh integrations.

### 🧩 Oh My Zsh

Oh My Zsh is installed non-interactively by cloning the upstream repository. The installer disables Oh My Zsh update prompts during setup and ensures the expected source line is present in `~/.zshrc`.

A working installation is reused without cloning again. If `~/.oh-my-zsh` exists but its main script is missing, the installer validates a fresh clone first, copies the existing `custom` directory, and preserves the entire previous directory in a sibling `.oh-my-zsh-backup.TIMESTAMP.XXXXXX/.oh-my-zsh` backup. Files outside `custom` stay in that backup. If a custom symlink relies on another part of the old framework, recovery stops before moving the original. An incomplete symlinked installation also requires manual review.

Recovery uses Python 3 and requires filesystem support for an exclusive rename. If activation fails, the installer attempts to restore the original. If another process has created the destination, the installer reports the backup path and leaves the new destination alone.

### ⚡ Powerlevel10k

Powerlevel10k is cloned into the Oh My Zsh custom theme directory when enabled in `config.yaml`. The installer also places the theme selection before the Oh My Zsh source line so the prompt loads correctly.

### 🔌 Plugins And Tools

The baseline and default Advanced profile together include these tools:

| Tool | Purpose |
| --- | --- |
| `jq`, `yq` | Structured data processing |
| `ripgrep`, `fd`, `fzf` | Search and fuzzy finding |
| `bat`, `eza`, `git-delta` | Better terminal output |
| `zoxide`, `lazygit` | Navigation and Git workflows |
| `node`, `python3`, `ruby`, `perl` | Runtime/provider support |
| `zsh-autosuggestions`, `zsh-syntax-highlighting` | zsh usability |

Directory navigation keeps the standard `cd` command. Use `z folder` for zoxide
directory jumps. The Synology installer loads Homebrew before shell integrations
and repairs its former `cd=z` alias while preserving your other shell settings.
Root-only directories retain their normal permission checks.

To repair an existing Synology shell from the updated checkout:

```bash
python3 fix-shell-navigation.py --write ~/.zshrc
exec zsh
```

The authoritative package and plugin list is [`config.yaml`](./config.yaml).

### 📝 Neovim Using nvim-mrcee

See [Neovim setup](#neovim-setup) for the default config location and using a separate directory.

---

<a name="neovim-setup"></a>

## 📝 Neovim

The canonical Neovim config for this project is [`MrCee/nvim-mrcee`](https://github.com/MrCee/nvim-mrcee).

When Advanced mode installs the Neovim profile:

- DSM and Apple Silicon use Homebrew and set up a Python provider under `~/.local/share/neovim-python`.
- Intel uses the [Mac binary route](docs/intel-macos.md#intel-mac-binary-only-setup) for Neovim and Node, then installs the configured plugins and Mason tools.
- For a config under `~/.config/nvim-mrcee`, select that app name when launching Neovim:

```zsh
alias nvim="NVIM_APPNAME=\"nvim-mrcee\" nvim"
```

### Config Directory Behaviour

The default config target in `config.yaml` is `~/.config/nvim`. The installer uses `git pull --ff-only` to update an existing checkout with the configured origin. A checkout from a different origin stops config setup. Set `plugins.mrcee.nvim.directory` to `~/.config/nvim-mrcee` before Advanced setup to use a separate config alongside your own.

On DSM and Apple Silicon, a non-empty, non-Git default config causes the installer to try `~/.config/nvim-mrcee`. The Neovim setup on those platforms also scans files under `~/.config` for `unnamedplus` and can add its OSC52 clipboard configuration to matching files. To skip the Neovim package and config setup, set both `packages.neovim.action` and `plugins.mrcee.nvim.action` to `skip` in `config.yaml`.

On Intel, choose a separate directory explicitly when the default directory already contains your own config. The Intel Neovim helper also preserves local edits in an existing matching checkout.

---

## 🧯 zsh Completion Hardening

Synology can expose completion-related directories with permissions that zsh considers insecure. When Oh My Zsh runs `compinit`, this can surface as:

- `compaudit` warnings about insecure directories
- `compinit` refusing or prompting during shell startup
- missing `compdump`/autoload behaviour when zsh function paths are incomplete
- stale `~/.zcompdump` files carrying bad state between runs

Advanced mode now hardens this before the final zsh handoff by:

- inserting a zsh function-path guard before Oh My Zsh loads
- keeping Homebrew zsh function directories available in `fpath`
- removing group/other write permissions from Oh My Zsh and active Homebrew zsh completion directories
- deleting stale `~/.zcompdump*` files so zsh rebuilds completion state cleanly

Do not treat `ZSH_DISABLE_COMPFIX=true` as the main fix. It can suppress Oh My Zsh's warning, but it does not correct the underlying permissions or function-path problem.

---

<a name="uninstall"></a>

## 🧹 Uninstall

Save any personal shell profiles and Oh My Zsh custom files you want to keep before uninstalling. The script removes `~/.zshrc`, `~/.oh-my-zsh` and `~/.p10k.zsh`. On macOS, it also removes `~/.zprofile`. On DSM, it replaces `~/.profile` with `/etc.defaults/profile`.

On a Mac with an unfinished [package queue](docs/intel-macos.md#background-packages-and-status-window), pause the queue, wait for the current formula to finish, then run `bash ./background-packages.sh abandon` from the checkout. This cancels the queue and keeps installed packages and logs.

Run the uninstall script from the repository:

```zsh
cd ~/Synology-Homebrew
./uninstall-synology-homebrew.sh
```

The confirmed uninstall also performs these actions:

- Homebrew using Homebrew's official non-interactive uninstall script
- Removal of `/usr/bin/ldd`, `/etc/os-release`, `/etc/ld.so.conf` and `/home/linuxbrew` on DSM
- Powerlevel10k and package-manager cache cleanup, including `~/perl5`, `~/.cpan` and `~/.npm`
- canonical Neovim config/state when you opt in

### Neovim Cleanup Rules

If you choose to remove Neovim config and cached files, uninstall checks both:

```zsh
~/.config/nvim
~/.config/nvim-mrcee
```

Each of the two directories can be removed if either of these conditions applies:

- it is a git checkout whose origin is `https://github.com/MrCee/nvim-mrcee`
- it is a non-Git directory of at most 16 KiB and at most 3 files

When it removes a qualifying directory, the script also clears the `nvim-mrcee` cache, data and state directories.

---

## 🧪 Verification Commands

After install, useful checks are:

```zsh
brew doctor
```

```zsh
zsh -ic 'autoload -Uz compinit && compinit -D && echo compinit-ok'
```

```zsh
NVIM_APPNAME="nvim-mrcee" nvim --headless "+checkhealth" "+qa"
```

On Synology, also confirm Homebrew is coming from the Linuxbrew prefix:

```zsh
command -v brew
brew --prefix
```

Expected prefix:

```zsh
/home/linuxbrew/.linuxbrew
```

---

<a name="troubleshooting"></a>

## 🩺 Troubleshooting

### Missing yq or a YAML Error

Older script versions could label a missing or incompatible `yq` as invalid YAML because the parser error was hidden. The current installer sets up `yq` before validation and shows the actual parser errors. Intel macOS uses a working existing executable or the verified standalone download directly; Apple Silicon and Linux use that download if Homebrew cannot supply a working version.

Update the checkout and rerun the installer. If `yq` bootstrap fails, inspect the displayed errors, including download, checksum or executable-compatibility failures. If `yq` is ready and reports a YAML syntax error, correct the indicated location in `config.yaml`; removing validation will not make malformed YAML usable by later package and plugin processing.

### `git clone` Is Not Available

On a fresh Synology DSM system, `git clone` may fail because Git is not installed yet. [Check and install Git](#3-check-git), then rerun the Synology-Homebrew clone command.

### Insecure Completion Directories

If zsh reports insecure completion directories, inspect them with:

```zsh
compaudit
```

Advanced mode should remove group/other write bits from Oh My Zsh and Homebrew zsh completion paths. If you changed permissions after install, rerun Advanced mode or manually correct the listed directories.

### `compdump` Missing

If zsh cannot autoload `compdump`, the shell's `fpath` is likely missing zsh function directories. Advanced mode writes a guarded block into `~/.zshrc` before Oh My Zsh loads so Homebrew and system zsh function paths are available.

### Stale `.zcompdump`

If completion keeps failing after permissions are fixed, remove stale dumps and start a new shell:

```zsh
rm -f ~/.zcompdump*
exec zsh -il
```

### Homebrew Temp Sticky-Bit Warning

On Synology, Homebrew may warn if temporary paths are on DSM's small system volume or have unexpected permissions. The installer uses these defaults when the variables are unset or empty:

```zsh
HOMEBREW_TEMP="$HOME/tmp"
TMPDIR="$HOMEBREW_TEMP"
```

for the installer run so large Homebrew work happens under the user's home area rather than DSM's small system partition.

### Neovim Config Leftovers

If `nvim` starts with the wrong config, check the alias and app config:

```zsh
alias nvim
ls -la ~/.config/nvim ~/.config/nvim-mrcee 2>/dev/null
git -C ~/.config/nvim-mrcee remote get-url origin
```

The maintained config comes from [MrCee/nvim-mrcee](https://github.com/MrCee/nvim-mrcee).

If you keep a personal `~/.config/nvim`, use `NVIM_APPNAME="nvim-mrcee"` for this project's config.

---

## 📌 Repository Notes

- Public repository: [`MrCee/Synology-Homebrew`](https://github.com/MrCee/Synology-Homebrew)
- Stage 0 Git bootstrap helper: [`MrCee/Synology-Git`](https://github.com/MrCee/Synology-Git)
- Canonical Neovim config: [`MrCee/nvim-mrcee`](https://github.com/MrCee/nvim-mrcee)
- Main installer: [`install-synology-homebrew.sh`](./install-synology-homebrew.sh)
- Uninstaller: [`uninstall-synology-homebrew.sh`](./uninstall-synology-homebrew.sh)
- Advanced profile: [`config.yaml`](./config.yaml)

This project is maintained as a practical utility repo. Changes should keep the installer auditable, avoid destructive assumptions, and preserve user-owned configs unless the path is known to be managed by this project.

---

## Contributors

<a href="https://github.com/metaclam">
  <img src="https://avatars.githubusercontent.com/u/40186215?v=4" width="40" height="40" alt="metaclam on GitHub">
</a>

Thanks to **metaclam** for contributing the [DSM Homebrew repair](https://github.com/MrCee/Synology-Homebrew/pull/42), [Oh My Zsh recovery](https://github.com/MrCee/Synology-Homebrew/pull/40) and [shell profile preservation](https://github.com/MrCee/Synology-Homebrew/pull/41). Much appreciated.

---

## Support

For installation questions or bugs, use [GitHub Issues](https://github.com/MrCee/Synology-Homebrew/issues). For private vulnerability reports, see the [security policy](./SECURITY.md).

[Buy me a coffee](https://www.buymeacoffee.com/MrCee)
