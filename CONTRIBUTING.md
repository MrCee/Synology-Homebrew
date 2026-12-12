# Contributing to Synology-Homebrew

## Propose a change

1. Fork the repository, clone your fork, and create a branch, for example `git switch -c my-fix`.
2. Make and test a focused change.
3. Commit and push your branch to your fork, then open a pull request against `main`. Summarize the change, link any relevant issue, and describe the tests you ran.

The project uses the [MIT License](LICENSE).

## Test your change

From the repository root, run the offline tests with Python 3.

```bash
python3 -m unittest discover -s tests -v
```

The test output reports skipped cases and their prerequisites, such as macOS, zsh, or `yq`.

Run `bash -n` for each changed Bash script. For example, run `bash -n install-synology-homebrew.sh` after editing the installer.

When you change installer behavior, test the relevant Minimal or Advanced path on a test system. Use DSM 7.2 or newer for the recommended Synology test environment, or see the [macOS guide](docs/intel-macos.md) for the Mac paths. Record the OS version, architecture, mode, and which paths you tested. Review the [installation instructions](README.md) before running the installer on a test machine.

## Code and configuration

- Follow existing Bash conventions and keep error handling readable. Make any necessary `eval` use explicit.
- Preserve user-owned configuration when changing installer or recovery behavior.
- Put Homebrew formulae under `packages` and shell or editor plugins under `plugins` in [`config.yaml`](config.yaml). Follow the existing `action`, `aliases`, and `eval` structure.
- Add aliases or initialization only when the tool needs them. Check expanded aliases and initialization in the relevant shell, and note any new dependencies in the pull request.

## Report a problem

For ordinary bugs and feature requests, use [GitHub Issues](https://github.com/MrCee/Synology-Homebrew/issues). For a bug, include the project revision, OS and architecture, the command or mode, expected and actual behavior, and relevant redacted output.

For a suspected vulnerability, follow the [private reporting instructions](SECURITY.md).
