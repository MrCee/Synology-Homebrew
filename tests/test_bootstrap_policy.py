"""Exercise bootstrap policy without installing packages or changing user files.

Run with: python3 -m unittest discover -s tests
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]


class BootstrapPolicyTests(unittest.TestCase):
    def run_bootstrap(self, platform, arch, fail_package="", packages_ready=False, existing_profile=""):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "bin").mkdir()
            (root / "profile-templates").mkdir()
            if existing_profile:
                (root / ".profile").write_text(existing_profile)
            for name in ("macos-profile-template", "synology-profile-template"):
                (root / "profile-templates" / name).write_text("# isolated profile\n")
            brew = root / "bin" / "brew"
            brew.write_text('''#!/bin/bash
printf '%s\n' "$*" >> "$TEST_LOG"
if [[ "$1" == install && "$3" == "$TEST_FAIL_PACKAGE" ]]; then
    echo "Simulated package failure: $3" >&2
    exit 1
fi
exit 0
''')
            brew.chmod(0o755)
            environment = os.environ.copy()
            environment.update(
                HOME=temporary,
                PATH=str(root / "bin") + ":/usr/bin:/bin",
                TEST_ROOT=temporary,
                TEST_LOG=str(root / "calls"),
                TEST_PLATFORM=platform,
                TEST_ARCH=arch,
                TEST_FAIL_PACKAGE=fail_package,
                INSTALL_MODE="advanced",
                SYNOBREW_PACKAGES_READY="1" if packages_ready else "0",
                HOMEBREW_TEMP=str(root / "tmp"),
            )
            script = '''uname() {
    if [[ "$1" == -s ]]; then echo "$TEST_PLATFORM"; else echo "$TEST_ARCH"; fi
}
source "$1/functions.sh"
# These tests exercise the legacy baseline loop using only a fake brew.
# Machine entry routing and build refusal have separate regression tests.
brew() { command brew "$@"; }
func_initialize_env_vars() {
    DARWIN=0
    [[ "$TEST_PLATFORM" == Darwin ]] && DARWIN=1
    HOMEBREW_PATH="$TEST_ROOT"
    return 0
}
func_bootstrap_intel_python() { return 0; }
func_bootstrap_yq() {
    echo standalone-yq-ready >> "$TEST_LOG"
    return 0
}
if install_brew_and_packages; then exit 0; else exit 1; fi
'''
            result = subprocess.run(
                ["/bin/bash", "-c", script, "test", str(REPO)],
                cwd=root, env=environment, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return (root / "calls").read_text().splitlines(), result

    def test_existing_user_profile_is_preserved_but_not_executed_by_installer(self):
        calls, _ = self.run_bootstrap(
            "Linux", "x86_64", existing_profile='echo user-profile-executed >> "$TEST_LOG"\nexit 1\n',
        )
        self.assertNotIn("user-profile-executed", calls)

    def test_brew_wrapper_does_not_hide_missing_homebrew(self):
        for installed in (False, True):
            with self.subTest(installed=installed), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / "bin").mkdir()
                brew = root / "bin" / "brew"
                if installed:
                    brew.write_text("#!/bin/bash\nexit 0\n")
                    brew.chmod(0o755)
                script = r'''source "$1/functions.sh"
func_initialize_env_vars() {
    DARWIN=1
    HOMEBREW_PATH="$TEST_ROOT"
}
# Match the Intel wrapper: command -v succeeds without an installed brew.
brew() { echo wrapper-must-not-run >&2; return 1; }
func_homebrew_installer_url() { echo https://example.invalid/HEAD/install.sh; }
curl() {
    echo installer-downloaded >&2
    printf '%s\n' '#!/bin/bash' 'printf "#!/bin/bash\\nexit 0\\n" > "$TEST_ROOT/bin/brew"' 'chmod +x "$TEST_ROOT/bin/brew"'
}
sudo() { echo "sudo $*" >&2; return "${TEST_SUDO_RESULT:-0}"; }
func_bootstrap_intel_python() { echo python-ready >&2; }
func_ensure_homebrew
'''
                result = subprocess.run(
                    ["/bin/bash", "-c", script, "test", str(REPO)],
                    env=dict(os.environ, TEST_ROOT=temporary), capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual("installer-downloaded" in result.stderr, not installed)
                if not installed:
                    self.assertLess(result.stderr.index("sudo -v"), result.stderr.index("installer-downloaded"))
                self.assertNotIn("wrapper-must-not-run", result.stderr)
                self.assertIn("Homebrew environment initialized.", result.stdout)

    def test_intel_macos_never_installs_or_upgrades_homebrew_yq(self):
        calls, _ = self.run_bootstrap("Darwin", "x86_64")
        self.assertNotIn("install --quiet yq", calls)
        self.assertFalse(any(call.startswith("upgrade") for call in calls))
        self.assertIn("standalone-yq-ready", calls)
        self.assertFalse(any(call.startswith("install ") for call in calls))

    def test_intel_macos_uses_system_baseline_instead_of_building_replacements(self):
        calls, result = self.run_bootstrap("Darwin", "x86_64", "git")
        self.assertFalse(any(call.startswith("install ") for call in calls))
        self.assertIn("Intel baseline ready", result.stdout)
        self.assertNotIn("install --quiet yq", calls)

    def test_other_platforms_retain_homebrew_yq_and_upgrade(self):
        for platform, arch in (("Darwin", "arm64"), ("Linux", "x86_64"), ("Linux", "aarch64")):
            with self.subTest(platform=platform, arch=arch):
                calls, _ = self.run_bootstrap(platform, arch)
                self.assertIn("install --quiet yq", calls)
                self.assertIn("upgrade --quiet", calls)
                self.assertLess(calls.index("install --quiet yq"), calls.index("standalone-yq-ready"))

    def test_homebrew_yq_failure_on_other_platforms_uses_fallback(self):
        calls, result = self.run_bootstrap("Darwin", "arm64", "yq")
        self.assertIn("standalone-yq-ready", calls)
        self.assertIn("install --quiet gawk", calls)
        self.assertIn("trying the standalone fallback", result.stderr)

    def test_background_profile_setup_preserves_content_and_unchanged_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile = root / ".zprofile"
            profile.write_text("# existing user configuration\nexport MY_SETTING=kept\n")
            environment = os.environ.copy()
            environment.update(HOME=temporary, TEST_ROOT=temporary)
            script = '''source "$1/functions.sh"
DARWIN=1
HOMEBREW_PATH="$TEST_ROOT/prefix with spaces"
func_persist_macos_brew_env
'''
            for run in range(2):
                subprocess.run(["/bin/bash", "-c", script, "test", str(REPO)], env=environment, check=True)
                if run == 0:
                    first_modified = profile.stat().st_mtime_ns
            self.assertEqual(profile.stat().st_mtime_ns, first_modified)
            self.assertIn("export MY_SETTING=kept", profile.read_text())
            self.assertEqual(profile.read_text().count("shellenv"), 1)

    def test_verified_mac_queue_skips_foreground_baseline_installs_and_upgrades(self):
        calls, _ = self.run_bootstrap("Darwin", "x86_64", packages_ready=True)
        self.assertFalse(any(call.startswith(("install ", "upgrade ")) for call in calls))

    def test_verified_mac_queue_flag_does_not_change_linux_installation(self):
        calls, _ = self.run_bootstrap("Linux", "x86_64", packages_ready=True)
        self.assertIn("install --quiet yq", calls)
        self.assertIn("upgrade --quiet", calls)


class DsmGitBootstrapTests(unittest.TestCase):
    def test_reuses_git_or_runs_a_complete_bootstrap_and_verifies_git(self):
        fixture = r'''source "$1/functions.sh"
git() {
    [[ "$1" == --version ]] || return 1
    [[ "$CASE" == existing ]] ||
        [[ "$CASE" == local_bin && ":$PATH:" == *:/usr/local/bin:* ]] ||
        [[ -f "$TEST_ROOT/git_ready" ]]
}
curl() {
    printf '%s\n' "$*" > "$TEST_ROOT/download"
    printf '%s\n' ': > "$TEST_ROOT/executed"'
    case "$CASE" in
        download_failure) printf '%s\n' 'exit 0'; return 22 ;;
        bootstrap_failure) printf '%s\n' 'exit 17' ;;
        success) printf '%s\n' ': > "$TEST_ROOT/git_ready"' ;;
    esac
    return 0
}
func_ensure_dsm_git
status=$?
[[ "$PATH" == "$TEST_EXPECTED_PATH" ]] || exit 99
exit "$status"
'''
        cases = (
            ("existing", 0, False, False, "Git is already installed"),
            ("local_bin", 0, False, False, "Git is already installed"),
            ("success", 0, True, True, "Git has been installed"),
            ("download_failure", 1, True, False, "Could not download"),
            ("bootstrap_failure", 1, True, True, "bootstrap failed"),
            ("missing_after_bootstrap", 1, True, True, "Git is unavailable after bootstrapping"),
        )
        for scenario, status, downloaded, executed, message in cases:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                path = "/usr/bin:/bin"
                if scenario == "existing":
                    path += ":/usr/local/bin"
                environment = dict(
                    os.environ,
                    PATH=path,
                    TEST_ROOT=temporary,
                    TEST_EXPECTED_PATH="/usr/bin:/bin:/usr/local/bin",
                    CASE=scenario,
                )
                result = subprocess.run(
                    ["/bin/bash", "-c", fixture, "test", str(REPO)],
                    cwd=root, env=environment, capture_output=True, text=True,
                )
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, status, output)
                self.assertIn(message, output)
                self.assertEqual((root / "download").exists(), downloaded)
                self.assertEqual((root / "executed").exists(), executed)
                if downloaded:
                    self.assertIn(
                        "MrCee/Synology-Git/22551dc04d5f48ca8f7ac6318d279d6be9af0d85/install-synology-git.sh",
                        (root / "download").read_text(),
                    )


class MinimalPruneTests(unittest.TestCase):
    def run_prune(
        self, darwin, leaves, *, answer="y\n", info_status=0, incomplete=False, duplicate=False,
        leaves_status=0, updated_python="python@3.15", updated_leaves=None, recheck_status=0,
    ):
        if darwin:
            baseline = "yq git ruby python3 coreutils findutils gnu-sed grep gawk zsh"
        else:
            baseline = "yq binutils glibc gcc git ruby python3 zsh"
        aliases = {"python3": "python@3.15", "gcc": "gcc@16"}
        formulae = [{"full_name": aliases.get(name, name)} for name in baseline.split()]
        updated_formulae = [
            {"full_name": updated_python if name == "python3" else aliases.get(name, name)}
            for name in baseline.split()
        ]
        if incomplete:
            formulae.pop()
        if duplicate:
            formulae[-1] = formulae[0]

        script = r'''source "$1/functions.sh"
DARWIN=$TEST_DARWIN
brew() {
    case "$1" in
        info)
            [[ "$2" == --json=v2 && "$3" == --formula ]] || return 1
            shift 3
            [[ "$*" == "$TEST_BASELINE" ]] || return 1
            if [[ -f $TEST_INVENTORY_READ ]]; then
                printf '%s\n' "$TEST_UPDATED_INFO"
                return 0
            fi
            printf '%s\n' "$TEST_INFO"
            return "$TEST_INFO_STATUS"
            ;;
        leaves)
            if [[ -f $TEST_INVENTORY_READ ]]; then
                printf '%s\n' "$TEST_UPDATED_LEAVES"
                return "$TEST_RECHECK_STATUS"
            fi
            : > "$TEST_INVENTORY_READ"
            printf '%s\n' "$TEST_LEAVES"
            return "$TEST_LEAVES_STATUS"
            ;;
        uninstall)
            [[ ${HOMEBREW_NO_AUTOREMOVE:-0} == 1 ]] || return 1
            printf '%s\n' "$*" >> "$TEST_LOG"
            ;;
        *) return 1 ;;
    esac
}
yq() {
    "$TEST_PYTHON" -c 'import json, sys
for formula in json.load(sys.stdin)["formulae"]:
    if isinstance(formula.get("full_name"), str):
        print(formula["full_name"])'
}
func_prune_minimal_extras
'''
        with tempfile.TemporaryDirectory() as temporary:
            log = Path(temporary) / "brew-calls"
            environment = dict(
                os.environ, HOME=temporary, TEST_DARWIN=str(int(darwin)), TEST_BASELINE=baseline,
                TEST_INFO=json.dumps({"formulae": formulae}), TEST_INFO_STATUS=str(info_status),
                TEST_LEAVES="\n".join(leaves), TEST_LEAVES_STATUS=str(leaves_status),
                TEST_UPDATED_INFO=json.dumps({"formulae": updated_formulae}),
                TEST_UPDATED_LEAVES="\n".join(leaves if updated_leaves is None else updated_leaves),
                TEST_INVENTORY_READ=str(Path(temporary) / "inventory-read"), TEST_RECHECK_STATUS=str(recheck_status),
                TEST_LOG=str(log), TEST_PYTHON=sys.executable,
            )
            environment.pop("HOMEBREW_NO_AUTOREMOVE", None)
            result = subprocess.run(
                ["/bin/bash", "-c", script, "test", str(REPO)],
                env=environment, input=answer, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return log.read_text().splitlines() if log.exists() else [], result

    def test_versioned_baseline_formulas_are_not_prune_candidates(self):
        calls, result = self.run_prune(False, ["python@3.15", "gcc@16", "zsh"])
        self.assertEqual(calls, [])
        self.assertIn("No additional leaf formulas", result.stdout)
        self.assertNotIn("Skipping prune", result.stderr)

    def test_confirmed_prune_removes_only_genuine_extras_on_both_platforms(self):
        for darwin in (False, True):
            with self.subTest(darwin=darwin):
                calls, result = self.run_prune(
                    darwin, ["git", "jq", "python@3.15", "user/tap/python@3.15", "zsh"], answer="YeS\n",
                )
                self.assertEqual(calls, [
                    "uninstall --quiet --formula -- jq", "uninstall --quiet --formula -- user/tap/python@3.15",
                ])
                self.assertIn("Found 2 additional formulas", result.stdout)

    def test_confirmed_prune_rechecks_aliases_and_removes_only_still_eligible_original_extras(self):
        calls, result = self.run_prune(
            False, ["jq", "python@3.15", "python@3.16", "tree"], updated_python="python@3.16",
            updated_leaves=["jq", "python@3.15", "python@3.16", "wget"],
        )
        self.assertIn("  - python@3.16", result.stdout)
        self.assertIn("Skipping python@3.16", result.stdout)
        self.assertIn("Skipping tree", result.stdout)
        self.assertEqual(calls, ["uninstall --quiet --formula -- jq"])

    def test_confirmation_with_failed_recheck_removes_nothing(self):
        calls, result = self.run_prune(False, ["jq"], recheck_status=1)
        self.assertIn("Found 1 additional formulas", result.stdout)
        self.assertIn("Could not recheck", result.stderr)
        self.assertEqual(calls, [])

    def test_declined_or_unverified_prune_removes_nothing(self):
        for answer in ("n\n", "yesterday\n", "yes please\n"):
            with self.subTest(answer=answer):
                calls, result = self.run_prune(False, ["jq"], answer=answer)
                self.assertEqual(calls, [])
                self.assertIn("Keeping existing formulas", result.stdout)
        cases = [("info error", {"info_status": 1}), ("missing metadata", {"incomplete": True}),
                 ("duplicate metadata", {"duplicate": True}),
                 ("leaf error", {"leaves_status": 1}), ("malformed leaves", {})]
        for failure, options in cases:
            with self.subTest(failure=failure):
                leaves = ["jq", "not a formula"] if failure == "malformed leaves" else ["jq"]
                calls, result = self.run_prune(False, leaves, **options)
                self.assertEqual(calls, [])
                self.assertIn("Skipping prune", result.stderr)
                self.assertNotIn("Found", result.stdout)


if __name__ == "__main__":
    unittest.main()
