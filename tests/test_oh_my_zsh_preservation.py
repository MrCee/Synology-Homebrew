"""Exercise framework recovery in a private HOME with fake Git; no downloads."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]


class OhMyZshPreservationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="omz preservation ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.binaries = self.root / "bin"
        self.home.mkdir()
        self.binaries.mkdir()
        self.target = self.home / ".oh-my-zsh"
        self.environment = dict(
            os.environ, HOME=str(self.home), PATH=str(self.binaries) + ":/usr/bin:/bin",
            OMZ_TARGET=str(self.target), TEST_LOG=str(self.root / "git-calls"), TEST_PYTHON=sys.executable,
        )
        self.command("python3", 'exec "$TEST_PYTHON" "$@"\n')
        self.command("git", r'''printf '%s\n' "$*" >> "$TEST_LOG"
for destination; do :; done
mkdir -p "$destination/custom"
printf 'upstream example\n' > "$destination/custom/example.zsh"
if [[ "${TEST_CLONE_FAIL:-0}" == 1 ]]; then exit 1; fi
if [[ "${TEST_CLONE_MISSING_MAIN:-0}" != 1 ]]; then
    printf '# fresh framework\n' > "$destination/oh-my-zsh.sh"
fi
if [[ "${TEST_CONCURRENT_INSTALL:-0}" == 1 ]]; then
    mkdir -p "$OMZ_TARGET"
    printf '# concurrent framework\n' > "$OMZ_TARGET/oh-my-zsh.sh"
fi
''')

    def command(self, name, body):
        command = self.binaries / name
        command.write_text("#!/bin/bash\n" + body)
        command.chmod(0o755)

    def ensure(self, **extra):
        return subprocess.run(
            ["/bin/bash", "-c", 'set -euo pipefail; source "$1/functions.sh"; func_ensure_oh_my_zsh',
             "test", str(REPO)],
            env=dict(self.environment, **extra), capture_output=True, text=True,
        )

    def backups(self):
        return list(self.home.glob(".oh-my-zsh-backup.*/.oh-my-zsh"))

    def partial(self):
        custom = self.target / "custom"
        (custom / "plugins/personal").mkdir(parents=True)
        (custom / "themes/personal").mkdir(parents=True)
        (custom / "aliases.zsh").write_text("alias personal='echo kept'\n")
        (custom / "plugins/personal/plugin.zsh").write_text("# personal plugin\n")
        (custom / "themes/personal/theme.zsh-theme").write_text("# personal theme\n")
        (custom / "example.zsh").write_text("# customized example\n")
        (custom / "aliases.zsh").chmod(0o600)
        (self.target / "personal-note").write_text("not an upstream file\n")

    def assert_no_staging(self):
        self.assertEqual(list(self.home.glob(".synobrew-omz.*")), [])
        self.assertFalse(self.target.with_name(".oh-my-zsh.synobrew-lock").exists())

    def test_fresh_install_and_second_run_do_not_clone_again(self):
        first = self.ensure()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        framework = self.target / "oh-my-zsh.sh"
        before = framework.stat().st_mtime_ns
        second = self.ensure()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(framework.stat().st_mtime_ns, before)
        self.assertEqual(len((self.root / "git-calls").read_text().splitlines()), 1)
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_healthy_install_and_custom_files_are_untouched(self):
        self.partial()
        main = self.target / "oh-my-zsh.sh"
        main.write_text("# existing framework\n")
        before = main.stat().st_mtime_ns
        result = self.ensure()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(main.read_text(), "# existing framework\n")
        self.assertEqual(main.stat().st_mtime_ns, before)
        self.assertFalse((self.root / "git-calls").exists())
        self.assertEqual(self.backups(), [])
        self.assertEqual((self.target / "custom/aliases.zsh").stat().st_mode & 0o777, 0o600)

    def test_partial_install_preserves_active_custom_content_and_original(self):
        self.partial()
        result = self.ensure()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        backup, = self.backups()
        for path in ("custom/aliases.zsh", "custom/plugins/personal/plugin.zsh",
                     "custom/themes/personal/theme.zsh-theme", "custom/example.zsh"):
            self.assertEqual((self.target / path).read_bytes(), (backup / path).read_bytes())
        self.assertEqual((backup / "personal-note").read_text(), "not an upstream file\n")
        self.assertFalse((self.target / "personal-note").exists())
        self.assertFalse((backup / "oh-my-zsh.sh").exists())
        self.assertEqual((self.target / "custom/aliases.zsh").stat().st_mode & 0o777, 0o600)
        self.assertIn(str(backup), result.stdout)
        self.assertEqual(self.ensure().returncode, 0)
        self.assertEqual(len(self.backups()), 1)
        self.assert_no_staging()

    def test_failed_clone_preserves_original_without_backing_it_up(self):
        self.partial()
        result = self.ensure(TEST_CLONE_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.target / "custom/aliases.zsh").exists())
        self.assertTrue((self.target / "personal-note").exists())
        self.assertFalse((self.target / "oh-my-zsh.sh").exists())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_successful_clone_without_main_is_not_activated(self):
        self.partial()
        result = self.ensure(TEST_CLONE_MISSING_MAIN="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.target / "personal-note").exists())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_failed_custom_copy_preserves_original(self):
        self.partial()
        self.command("cp", "exit 1\n")
        result = self.ensure()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.target / "custom/aliases.zsh").exists())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def intercept_publish(self, action):
        self.command("python3", '''if [[ "${2:-}" == rename && "$4" == "$OMZ_TARGET" ]]; then
    source=$3
''' + action + '\nfi\nexec "$TEST_PYTHON" "$@"\n')

    def fail_activation(self):
        self.intercept_publish('''    case "$source" in */.synobrew-omz.*/.oh-my-zsh) exit 1 ;; esac
    if [[ "${TEST_RESTORE_FAIL:-0}" == 1 ]]; then exit 1; fi''')

    def test_failed_activation_restores_original(self):
        self.partial()
        self.fail_activation()
        result = self.ensure()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.target / "custom/aliases.zsh").exists())
        self.assertTrue((self.target / "personal-note").exists())
        self.assertFalse((self.target / "oh-my-zsh.sh").exists())
        self.assertEqual(self.backups(), [])
        self.assertIn("original directory was restored", result.stderr)
        self.assert_no_staging()

    def test_failed_restore_retains_backup_and_reports_its_path(self):
        self.partial()
        self.fail_activation()
        result = self.ensure(TEST_RESTORE_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        backup, = self.backups()
        self.assertTrue((backup / "custom/aliases.zsh").exists())
        self.assertTrue((backup / "personal-note").exists())
        self.assertIn(str(backup), result.stderr)
        self.assert_no_staging()

    def test_interrupted_activation_restores_original(self):
        self.partial()
        self.intercept_publish('''    case "$source" in
        */.synobrew-omz.*/.oh-my-zsh) kill -TERM "$PPID"; exit 1 ;;
    esac''')
        result = self.ensure()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.target / "custom/aliases.zsh").exists())
        self.assertTrue((self.target / "personal-note").exists())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_destination_created_during_activation_keeps_backup_and_empty_directory(self):
        self.partial()
        self.intercept_publish('    mkdir "$OMZ_TARGET"')

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Could not activate Oh My Zsh", result.stderr)
        self.assertEqual(list(self.target.iterdir()), [])
        backup, = self.backups()
        self.assertTrue((backup / "custom/aliases.zsh").is_file())
        self.assertIn(str(backup), result.stderr)
        self.assert_no_staging()

    def test_destination_created_during_rollback_keeps_backup_and_new_files(self):
        self.partial()
        self.intercept_publish('''    case "$source" in
        */.synobrew-omz.*/.oh-my-zsh) exit 1 ;;
    esac
    mkdir "$OMZ_TARGET"
    printf 'independent work\\n' > "$OMZ_TARGET/keep"''')

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.target.iterdir()), [self.target / "keep"])
        self.assertEqual((self.target / "keep").read_text(), "independent work\n")
        backup, = self.backups()
        self.assertTrue((backup / "custom/aliases.zsh").is_file())
        self.assertIn(str(backup), result.stderr)
        self.assert_no_staging()

    def test_partial_symlink_is_refused_without_changing_its_target(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "keep").write_text("kept\n")
        self.target.symlink_to(outside, target_is_directory=True)
        result = self.ensure()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.target.is_symlink())
        self.assertEqual((outside / "keep").read_text(), "kept\n")
        self.assertFalse((self.root / "git-calls").exists())

    def test_healthy_symlink_is_reused_without_cloning(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "oh-my-zsh.sh").write_text("# framework\n")
        self.target.symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.ensure().returncode, 0)
        self.assertTrue(self.target.is_symlink())
        self.assertFalse((self.root / "git-calls").exists())

    def test_custom_directory_symlink_is_preserved(self):
        self.target.mkdir()
        shared = self.home / "shared"
        shared.mkdir()
        (shared / "aliases.zsh").write_text("# shared aliases\n")
        (self.target / "custom").symlink_to("../shared", target_is_directory=True)
        result = self.ensure()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        custom = self.target / "custom"
        self.assertTrue(custom.is_symlink())
        self.assertEqual(os.readlink(custom), "../shared")
        self.assertEqual((custom / "aliases.zsh").read_text(), "# shared aliases\n")
        self.assertEqual((shared / "aliases.zsh").read_text(), "# shared aliases\n")

    def test_custom_directory_link_to_old_framework_stops_before_backup(self):
        saved = self.target / "saved-custom"
        saved.mkdir(parents=True)
        (saved / "aliases.zsh").write_text("# private alias\n")
        custom = self.target / "custom"
        custom.symlink_to("saved-custom", target_is_directory=True)

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("custom symlink uses a path outside the custom tree", result.stderr)
        self.assertEqual(os.readlink(custom), "saved-custom")
        self.assertEqual((custom / "aliases.zsh").read_text(), "# private alias\n")
        self.assertFalse((self.target / "oh-my-zsh.sh").exists())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_custom_link_through_old_framework_to_external_file_stops_before_backup(self):
        self.partial()
        external = self.home / "external.zsh"
        external.write_text("# external aliases\n")
        (self.target / "redirect").symlink_to(external)
        link = self.target / "custom/linked.zsh"
        link.symlink_to("../redirect")

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(link.read_text(), "# external aliases\n")
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_symlink_wholly_within_custom_tree_stays_active(self):
        self.partial()
        link = self.target / "custom/plugins/aliases.zsh"
        link.symlink_to("../aliases.zsh")

        result = self.ensure()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(os.readlink(link), "../aliases.zsh")
        self.assertEqual(link.read_text(), "alias personal='echo kept'\n")

    def test_checks_custom_symlinks_in_staged_copy_before_backup(self):
        self.partial()
        self.command("cp", '''/bin/cp "$@" || exit $?
destination=${@: -1}
ln -s ../personal-note "$destination/new-link"
''')

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("custom symlink uses a path outside the custom tree", result.stderr)
        self.assertTrue((self.target / "personal-note").is_file())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_custom_link_through_framework_path_alias_stops_before_backup(self):
        self.partial()
        alias = self.target.with_name(self.target.name.upper())
        framework = alias if alias.is_dir() else self.target
        link = self.target / "custom/linked-note"
        link.symlink_to("/" + str(framework / "personal-note"))
        self.assertTrue(link.is_file())

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("custom symlink uses a path outside the custom tree", result.stderr)
        self.assertTrue(link.is_file())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_non_directory_destination_is_not_removed(self):
        self.target.write_text("keep this file\n")
        result = self.ensure()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.target.read_text(), "keep this file\n")
        self.assertFalse((self.root / "git-calls").exists())

    def test_invalid_custom_file_is_preserved_for_review(self):
        self.target.mkdir()
        (self.target / "custom").write_text("keep this file\n")
        result = self.ensure()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.target / "custom").read_text(), "keep this file\n")
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_concurrent_completed_install_is_not_replaced(self):
        self.partial()
        result = self.ensure(TEST_CONCURRENT_INSTALL="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.target / "oh-my-zsh.sh").read_text(), "# concurrent framework\n")
        self.assertTrue((self.target / "personal-note").exists())
        self.assertEqual(self.backups(), [])
        self.assert_no_staging()

    def test_existing_recovery_lock_preserves_incomplete_framework(self):
        self.partial()
        lock = self.target.with_name(".oh-my-zsh.synobrew-lock")
        lock.mkdir()

        result = self.ensure()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Could not lock Oh My Zsh recovery", result.stderr)
        self.assertTrue(lock.is_dir())
        self.assertTrue((self.target / "personal-note").is_file())
        self.assertFalse((self.root / "git-calls").exists())

    def test_installer_recovery_keeps_existing_custom_functions(self):
        self.partial()
        script = (REPO / "install-synology-homebrew.sh").read_text()
        start = script.index("# Advanced: GUARANTEE Oh My Zsh")
        end = script.index("# Advanced: Ensure Powerlevel10k", start)
        # Execute the production framework stage, not the full installer.
        harness = ('set -euo pipefail; source "$1/functions.sh"; '
                   'func_ensure_zsh_function_path_guard() { :; }; '
                   'INSTALL_MODE=advanced; YAML_READY=1; ' + script[start:end])
        result = subprocess.run(
            ["/bin/bash", "-c", harness, "test", str(REPO)],
            env=self.environment, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.target / "custom/aliases.zsh").exists())
        self.assertTrue((self.target / "oh-my-zsh.sh").exists())
        self.assertEqual(len(self.backups()), 1)


if __name__ == "__main__":
    unittest.main()
