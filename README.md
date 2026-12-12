# Synology-Homebrew

[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/MrCee/Synology-Homebrew/pulls)
[![Last Commit](https://img.shields.io/github/last-commit/MrCee/Synology-Homebrew)](https://github.com/MrCee/Synology-Homebrew/commits)
[![Platform](https://img.shields.io/badge/Platform-DSM%207.2%2B%20%7C%20macOS-1C1C1C)](https://www.synology.com/en-global/dsm)
[![Architecture](https://img.shields.io/badge/Architecture-x86__64%20%7C%20ARM64-1793D1)](https://en.wikipedia.org/wiki/X86-64)

**Homebrew/Linuxbrew and shell setup for Synology DSM.** Install the command-line tools, Oh My Zsh, Powerlevel10k and Neovim you use on your NAS, with Basic and YAML-driven Advanced modes.

macOS is an optional companion platform for using the same package profile on a Mac. See the [macOS guide](docs/intel-macos.md) for Mac-specific setup and Intel binary downloads.

This repository is the public source of truth for the installer, uninstall flow, zsh hardening, and the current Neovim integration.

| Area | Included |
| --- | --- |
| 🧰 Homebrew/Linuxbrew | Basic and Advanced install flows |
| 🐚 zsh | Oh My Zsh, Powerlevel10k, plugins, completion hardening |
| 📝 Neovim | Canonical `nvim-mrcee` config via `NVIM_APPNAME` |
| 🧹 Uninstall | Conservative cleanup for managed paths only |

---

## 🧭 What This Project Does

Synology-Homebrew installs and maintains a Homebrew/Linuxbrew environment without replacing Synology system packages.

It can:

- install Homebrew/Linuxbrew on Synology DSM
- prepare the Synology `/home` layout Homebrew expects
- install a conservative baseline package set
- optionally apply a richer `config.yaml` package/plugin profile
- configure zsh, Oh My Zsh, Powerlevel10k, aliases, and shell integrations
- install Neovim and its language providers
- install the canonical public Neovim config from [`MrCee/nvim-mrcee`](https://github.com/MrCee/nvim-mrcee)
- uninstall Homebrew, Oh My Zsh, and only known-safe Neovim config/state paths

macOS support is included so the same `config.yaml` can be used for local development or parity with a Synology NAS.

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
| macOS Intel | Best effort via `/usr/local`; upstream Tier 3 |

The installer performs upfront CPU architecture checks. Homebrew does not support 32-bit platforms, so those systems are blocked early instead of failing halfway through the Homebrew installer.

For Mac requirements, Intel support and background package installation, see the [macOS guide](docs/intel-macos.md).

---

## ✨ Key Features

- Basic and Advanced install modes, plus an optional macOS background package stage
- Synology/Linuxbrew install root at `/home/linuxbrew/.linuxbrew`
- macOS Homebrew roots handled automatically
- Minimal baseline mode with an optional safe prune prompt
- YAML-driven Advanced mode using `config.yaml`
- Non-interactive Oh My Zsh install
- Powerlevel10k theme setup
- zsh autosuggestions and syntax highlighting support
- zsh completion permission hardening before final shell handoff
- Neovim bootstrap using `NVIM_APPNAME="nvim-mrcee"` when needed
- Uninstall flow with conservative Neovim cleanup rules

---

## ⚠️ Important Safety Notes

- Do not run `install-synology-homebrew.sh` as root. Run it as your normal user; it will request sudo when required.
- The installer creates a temporary sudoers fragment during a run and removes it during cleanup.
- Synology user homes must be enabled in DSM before installation.
- Synology uses `/home` as a bind mount to `/var/services/homes`; the installer prepares this for the active session.
- Homebrew is isolated from DSM packages, but the installer does create compatibility files such as `/usr/bin/ldd` and `/etc/os-release` on Synology.
- Advanced mode edits shell files such as `~/.zshrc`.
- Existing user Neovim configs are not blindly overwritten.
- Uninstall is intentionally conservative around unknown Neovim directories.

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
4. Install the baseline tools, reporting package failures while attempting the remaining items.
5. In Advanced mode, validate `config.yaml` and apply its packages, plugins, aliases and shell setup.
6. Complete cleanup and hand the interactive terminal to zsh.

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

At the end of Basic mode, the installer can optionally prune extra explicitly installed leaf formulas back to the baseline. It does not remove dependencies that are still required by remaining formulas or Homebrew itself.

### Advanced

Advanced mode follows the installation order above, then validates and applies `config.yaml`. YAML validation runs after Homebrew and `yq` setup; it does not require a preinstalled `yq` or a separate Ruby/Psych validation step.

On a fresh NAS, complete [steps 1–3](#fresh-synology-nas) before running the Advanced commands.

```zsh
git clone https://github.com/MrCee/Synology-Homebrew.git ~/Synology-Homebrew
cd ~/Synology-Homebrew
$EDITOR config.yaml
./install-synology-homebrew.sh
```

Choose `2` when prompted.

Each package or plugin in `config.yaml` uses an action:

| Action | Meaning |
| --- | --- |
| `install` | Install or update the item |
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

On Synology and Linux, Homebrew is installed under:

```zsh
/home/linuxbrew/.linuxbrew
```

On macOS, the standard Homebrew locations are used:

```zsh
/opt/homebrew   # Apple Silicon
/usr/local      # Intel
```

The installer writes the appropriate Homebrew shell environment into the platform profile file so `brew` is available in future shells. It updates clearly marked environment and interactive-shell handoff blocks instead of replacing the profile. Existing settings remain in their original order after the environment block and before Synology's zsh handoff. Changed existing profiles are backed up under `${XDG_STATE_HOME:-~/.local/state}/synology-homebrew/backups`; profile symlinks and permissions are preserved, and an unchanged rerun does not rewrite the file. Unmarked legacy installer configuration is retained for manual review. The installer activates its template directly and does not execute the existing user profile during setup.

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

Script:

```bash
#!/bin/bash
[[ ! -d /home ]] && mkdir /home

if ! grep -qs ' /home ' /proc/mounts; then
  mount -o bind "$(readlink -f /var/services/homes)" /home
fi

chown root:root /home
chmod 775 /home

if [[ -d /home/linuxbrew ]]; then
  chown root:root /home/linuxbrew
  chmod 775 /home/linuxbrew
fi
```

This task does not start Homebrew as a service. It only restores the expected `/home` mount and permissions so shells can find `/home/linuxbrew/.linuxbrew` after a reboot.

### Repair an existing DSM installation

If a previously working installation loses its `/home` mount or DSM compatibility files,
use the standalone repair command rather than rerunning the full installer:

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

The repair does not install or upgrade packages, edit shell configuration or Homebrew
source, change directory ownership recursively, or add scheduled tasks. Existing manual
Homebrew probe patches are left alone; restoring the expected wrapper makes those local
patches unnecessary after a later upstream update replaces them. The documented boot
task above still only prepares `/home`; check compatibility files again after DSM updates.
This is an existing-install recovery command, not a fresh-install bootstrap.

Isolated regression tests can be run without changing system files or performing mounts:

```bash
python3 -m unittest discover -s tests -p 'test_dsm_homebrew_repair.py' -v
```

### 🐚 zsh

Advanced mode configures zsh as the interactive shell experience after the installer finishes. On Synology, Homebrew's zsh is symlinked at `/bin/zsh` and the final installer step hands the session to zsh.

### 🧩 Oh My Zsh

Oh My Zsh is installed non-interactively by cloning the upstream repository. The installer disables Oh My Zsh update prompts during setup and ensures the expected source line is present in `~/.zshrc`.

A working installation is reused without cloning again. If `~/.oh-my-zsh` exists but its main script is missing, the installer validates a fresh clone first, copies the existing `custom` directory, and preserves the entire previous directory in a sibling `.oh-my-zsh-backup.TIMESTAMP.XXXXXX/.oh-my-zsh` backup. Files outside `custom` stay in that backup. If a custom symlink relies on another part of the old framework, recovery stops before moving the original. An incomplete symlinked installation also requires manual review.

Recovery uses Python 3 and requires filesystem support for an exclusive rename. If activation fails, the installer attempts to restore the original. If another process has created the destination, the installer reports the backup path and leaves the new destination alone.

### ⚡ Powerlevel10k

Powerlevel10k is cloned into the Oh My Zsh custom theme directory when enabled in `config.yaml`. The installer also places the theme selection before the Oh My Zsh source line so the prompt loads correctly.

### 🔌 Plugins And Tools

The default Advanced profile currently includes useful shell and editor tools such as:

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

Advanced mode can install Neovim and the canonical public config:

```zsh
https://github.com/MrCee/nvim-mrcee
```

The preferred config path is:

```zsh
~/.config/nvim-mrcee
```

This avoids depending on `~/.config/nvim`, which is a common location for personal Neovim configs.

---

## 📝 Neovim

The canonical Neovim config for this project is [`MrCee/nvim-mrcee`](https://github.com/MrCee/nvim-mrcee).

When Advanced mode installs the Neovim profile:

- `neovim` is installed through Homebrew
- Python provider support is created under `~/.local/share/neovim-python`
- Node, npm, Ruby gem, and fzf helper setup is handled for the editor workflow
- the canonical config is cloned or updated from `https://github.com/MrCee/nvim-mrcee`
- when the config lives at `~/.config/nvim-mrcee`, the shell alias uses:

```zsh
alias nvim="NVIM_APPNAME=\"nvim-mrcee\" nvim"
```

### Config Directory Behaviour

The installer is deliberately cautious:

- If `~/.config/nvim` is absent or empty, the canonical repo may be installed there.
- If `~/.config/nvim` is already the canonical repo, it can be updated with `git pull --ff-only`.
- If `~/.config/nvim` contains an existing user config, it is left untouched.
- In that case, the canonical config is installed at `~/.config/nvim-mrcee` and selected with `NVIM_APPNAME="nvim-mrcee"`.

For ongoing use, `~/.config/nvim-mrcee` is preferred over `~/.config/nvim` because it keeps this repo's maintained config separate from any personal default Neovim setup.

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

## 🧹 Uninstall

Run the uninstall script from the repository:

```zsh
cd ~/Synology-Homebrew
./uninstall-synology-homebrew.sh
```

The uninstall flow can remove:

- Homebrew using Homebrew's official non-interactive uninstall script
- Synology compatibility files created by this project
- `/home/linuxbrew` on Synology after Homebrew removal
- Oh My Zsh at `~/.oh-my-zsh`
- `~/.zshrc`, `~/.p10k.zsh`, Powerlevel10k cache files, and related package-manager cache paths
- canonical Neovim config/state when you opt in

### Neovim Cleanup Rules

If you choose to remove Neovim config and cached files, uninstall checks both:

```zsh
~/.config/nvim
~/.config/nvim-mrcee
```

It removes a directory only when one of these is true:

- it is a git checkout whose origin is `https://github.com/MrCee/nvim-mrcee`
- it is a tiny non-git `~/.config/nvim` leftover of at most 16 KiB and at most 3 files

It does not remove large unknown user configs, non-canonical git checkouts, or substantial personal `~/.config/nvim` directories.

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

## 🩺 Troubleshooting

### Missing yq or a YAML Error

Older script versions could label a missing or incompatible `yq` as invalid YAML because the parser error was hidden. The current installer sets up `yq` before validation and shows the actual parser errors. Intel macOS uses a working existing executable or the verified standalone download directly; Apple Silicon and Linux use that download if Homebrew cannot supply a working version.

Update the checkout and rerun the installer. If `yq` bootstrap fails, inspect the displayed errors, including download, checksum or executable-compatibility failures. If `yq` is ready and reports a YAML syntax error, correct the indicated location in `config.yaml`; removing validation will not make malformed YAML usable by later package and plugin processing.

### `git clone` Is Not Available

On a fresh Synology DSM system, `git clone` may fail because Git is not installed yet. [Check and install Git](#3-check-git), then rerun the Synology-Homebrew clone command.

This is a Stage 0 bootstrap step. Synology-Homebrew is the Stage 1 Homebrew/Linuxbrew environment installer and should be cloned after Git is working.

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

On Synology, Homebrew may warn if temporary paths are on DSM's small system volume or have unexpected permissions. This installer sets:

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

The maintained config should come from:

```zsh
https://github.com/MrCee/nvim-mrcee
```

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

[Buy me a coffee](https://www.buymeacoffee.com/MrCee)
