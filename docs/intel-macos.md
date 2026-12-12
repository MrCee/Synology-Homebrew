# macOS companion setup

[Back to Synology-Homebrew](../README.md)

This guide covers the optional Apple Silicon and Intel Mac setup. For a NAS, use
the [DSM install instructions](../README.md#fresh-synology-nas).

## Running the installer on a Mac

Run the installer from a terminal as your normal Mac administrator. Use a native
Apple Silicon terminal on an Apple Silicon Mac so the installer selects
`/opt/homebrew`. On Intel, it selects `/usr/local` and uses a pinned official
Homebrew installer if Homebrew is missing. Intel bottle installs require Apple's
Command Line Tools. [Homebrew macOS requirements](https://docs.brew.sh/Installation#macos-requirements)

For a new checkout with Git available:

```sh
git clone https://github.com/MrCee/Synology-Homebrew.git ~/Synology-Homebrew
cd ~/Synology-Homebrew
bash ./install-synology-homebrew.sh
```

For an existing checkout, [update it first](../README.md#update-an-existing-checkout).
Choose one of the interactive modes:

| Option | What it sets up |
| --- | --- |
| `1` Minimal | Homebrew and the platform baseline. Intel reuses Apple's tools and working Git, Python and zsh. |
| `2` Advanced | Applies the packages, shell settings and Neovim options in `config.yaml`. |
| `3` Background | Prepares Homebrew and the shell, then [queues packages](#background-packages-and-status-window). |

## Intel Mac binary-only setup

Intel package installation uses `install-macos-binaries.py`. The interactive
installer uses standard macOS `sudo` when it needs to install Homebrew or Python.
Advanced setup can also prompt when fixing zsh completion permissions. macOS can
reuse a recent `sudo` approval. The background package worker runs as your
regular user.

The installer reuses Python 3.12+ or installs the SHA-256-verified Python
3.13.17 package and configures its HTTPS certificates. It adds the Homebrew
environment line to `~/.zprofile` if missing.

From the checkout on Intel macOS:

```sh
bash ./install-synology-homebrew.sh --plan
bash ./install-synology-homebrew.sh --packages-only
bash ./install-synology-homebrew.sh --packages-only jq fd
```

`--plan` lists package routes without downloading or installing them.
`--packages-only` processes the formulas with `action: install` in `config.yaml`
or the formula names you provide. It requires existing Homebrew in `/usr/local`.
Both commands need Python 3.12+ at `/usr/local/bin/python3` or at the path selected
with `SYNOBREW_PYTHON`. Both are Intel-only. Use the interactive Advanced option
for shell and plugin setup.

- Reuses installed Homebrew formulae, then uses pinned Intel binaries in
  `upstream-binaries.json` where available.
- For remaining Homebrew formulae, a process-local guard refuses source builds
  for both requested formulae and dependencies. It supports Homebrew 7.0.x and
  refuses other versions until reviewed. Homebrew's files are not patched.
- Upstream binaries live in `~/.local/share/synology-homebrew/binaries` with
  command symlinks in `/usr/local/bin`. Unrelated existing commands are preserved.
- eza uses the self-contained conda-forge Intel binary, whose only declared
  dependency is macOS >=11; it does not install a conda package manager.
- Delta is pinned to 0.18.2 because the newer releases checked did not publish
  an Intel Mac asset. Its SHA256 was recorded from the official HTTPS release;
  other GitHub assets use release API digests and Node uses official SHASUMS256.
- Perl reuses Apple's system Perl. The Fuck uses `/usr/bin/python3` in an isolated
  environment with binary wheels and needs an Apple Python runtime that still
  provides `imp`.
- Normal Intel background queues are marked binary-only and use the same guarded
  package backend. Source queues require separate explicit approval; old queues
  without either policy cannot run or resume on Intel.

The package installer writes results to `binary-install-results.json` as it
processes packages and returns a nonzero status if any requested package fails.
Advanced setup can also build native Neovim plugins and install configured Mason
tools. Those builds run separately from guarded Homebrew formula installation.

### Optional guard for other scripts on the Mac

On Intel, with the standard Homebrew symlink and Python 3.12+ available at
`/usr/local/bin/python3`, run this from the checkout:

```sh
/usr/local/bin/python3 enable-binary-brew.py
```

The wrapper routes plain `brew install` formula calls through the binary-only
installer. It refuses casks, source or HEAD options, and unguarded upgrade,
reinstall, bundle, postinstall and test commands. Other commands work through
the original Homebrew entry. Keep the checkout in place while the wrapper is
enabled. A script calling `/usr/local/Homebrew/bin/brew` directly bypasses it.

To remove an enabled wrapper, restore the symlink it saved:

```sh
mv /usr/local/bin/brew.before-synobrew /usr/local/bin/brew
```

### Last resort: compile only when binaries are unavailable

For an Intel formula that has no usable bottle after binary alternatives have
been tried, explicitly request a source queue. Replace `FORMULA` with the
Homebrew formula name.

```bash
python3 compile-macos-packages.py --allow-source-builds FORMULA
```

This retries the binary-only path first. Only failures explicitly reported by
the build guard as a missing usable bottle are eligible for the source queue.
Network errors, checksum mismatches and unrelated install failures do not trigger
compilation. The command saves only those selected formulae, without adding the
whole baseline, and opens the custom floating progress window **paused**.
Choose **Resume** to start; **Stop queue** retains progress. Build parallelism
defaults to two jobs (`SYNOBREW_BUILD_JOBS=1` reduces it further).

```bash
bash background-packages.sh status
bash background-packages.sh window
bash background-packages.sh resume
bash background-packages.sh stop
```

An interrupted formula may restart its compiler work when resumed. The source
queue uses the preserved official Homebrew entry when the optional wrapper is
installed. See [queue behaviour](#background-packages-and-status-window) for
what is retained across logins.

## Background packages and status window

Menu option **3** prepares Oh My Zsh, Powerlevel10k and selected shell plugins,
then offers **Start now** or **Install later**. Install later saves a paused
queue. A terminal run hands off to zsh after cleanup. Once packages are ready,
choose **Finish setup** in the window or run Advanced mode to complete Neovim
and package integrations.

On Intel, with Homebrew and Python 3.12+ already available, you can also create a
binary-only queue from the checkout:

```sh
bash ./background-packages.sh start ./config.yaml --binary-only
# Or save it paused:
bash ./background-packages.sh start ./config.yaml --binary-only --paused
```

The floating window shows progress and logs and provides pause, stop, resume and
retry controls. The worker keeps running when the window closes or minimises.
Reopen it with `bash ./background-packages.sh window`. Queues save a copy of
their YAML and run as the Mac user signed in to the desktop. Running or
interrupted work resumes at the next desktop login. Paused or stopped work
waits for **Resume**, and completed work is retained.

## Troubleshooting

- **Homebrew says Apple Silicon only:** update this checkout and use its retained
  Intel bootstrap helper if Homebrew is missing. Reinstalling macOS does not
  restore upstream Intel support.
- **Unexpected compilation:** normal Intel package installs refuse source builds.
  Advanced Neovim setup allows its native plugin builds. Formula source builds
  require the explicit last-resort command above.
- **Wrong menu or missing zsh handoff:** check which checkout you ran. A second,
  older checkout may still contain an earlier Intel entry point.
- **Shell features missing after setup:** start a fresh interactive login shell
  with `exec /bin/zsh -il`. Minimal mode does not install the Advanced shell profile.

For shared YAML, shell completion and Neovim troubleshooting, return to the
[main README](../README.md#troubleshooting).
