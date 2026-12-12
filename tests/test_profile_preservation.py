"""Managed updates use private files and preserve existing shell profiles."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
START = '# >>> Synology-Homebrew profile environment >>>'
END = '# <<< Synology-Homebrew profile environment <<<'
HANDOFF_START = '# >>> Synology-Homebrew profile shell handoff >>>'
HANDOFF_END = '# <<< Synology-Homebrew profile shell handoff <<<'


class ProfilePreservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='profile preservation ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        self.profile = self.home / '.profile'
        self.template = self.root / 'template'
        self.template.write_text('export FROM_BREW="$HOMEBREW_PATH"\n' + HANDOFF_START + '\n# shell handoff\n' + HANDOFF_END + '\n')
        self.env = dict(os.environ, HOME=str(self.home), XDG_STATE_HOME=str(self.home / '.state'))

    def update(self, profile=None, template=None):
        return subprocess.run(
            ['/bin/bash', str(REPO / 'update-brew-profile.sh'), str(profile or self.profile),
             str(template or self.template), '/home/linuxbrew/.linuxbrew'],
            env=self.env, capture_output=True, text=True,
        )

    def backups(self):
        return list((self.home / '.state/synology-homebrew/backups').glob('*'))

    def test_existing_settings_and_order_preserved_before_handoff(self):
        original = '# personal settings\nexport PERSONAL=kept\npersonal_function() { echo kept; }\n'
        self.profile.write_text(original)
        self.profile.chmod(0o640)
        before = self.profile.stat()
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.profile.read_text()
        self.assertIn(original, text)
        self.assertLess(text.index(END), text.index(original))
        self.assertLess(text.index(original), text.index(HANDOFF_START))
        self.assertEqual(self.profile.stat().st_mode & 0o777, 0o640)
        after = self.profile.stat()
        self.assertEqual((after.st_uid, after.st_gid), (before.st_uid, before.st_gid))
        backup, = self.backups()
        self.assertEqual(backup.read_text(), original)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

    def test_rerun_is_noop_and_template_update_replaces_only_managed_content(self):
        self.profile.write_text('export PERSONAL=kept\n')
        self.assertEqual(self.update().returncode, 0)
        before = self.profile.stat().st_mtime_ns
        self.assertEqual(self.update().returncode, 0)
        self.assertEqual(self.profile.stat().st_mtime_ns, before)
        self.assertEqual(len(self.backups()), 1)
        self.template.write_text('export UPDATED=yes\n')
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.profile.read_text()
        self.assertIn('export PERSONAL=kept', text)
        self.assertIn('export UPDATED=yes', text)
        self.assertNotIn('FROM_BREW', text)
        self.assertNotIn(HANDOFF_START, text)
        self.assertEqual(text.count(START), 1)

    def test_missing_profile_is_created_without_a_spurious_backup(self):
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.profile.exists())
        self.assertEqual(self.profile.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.backups(), [])

    def test_generated_files_are_private_before_writing_with_permissive_mktemp(self):
        commands = self.root / 'commands'
        commands.mkdir()
        mktemp = commands / 'mktemp'
        mktemp.write_text(
            '#!/bin/bash\n'
            'path=$("$TEST_REAL_MKTEMP" "$@") || exit 1\n'
            'chmod 777 "$path" || exit 1\n'
            'printf "%s\\n" "$path"\n'
        )
        cat = commands / 'cat'
        cat.write_text(
            '#!/bin/bash\n'
            'case "$1" in\n'
            '    */ready|*/original)\n'
            '        "$TEST_PYTHON" -c "import os, stat, sys; sys.exit(stat.S_IMODE(os.fstat(1).st_mode) != 0o600)" || exit 1\n'
            '        printf "%s\\n" "${1##*/}" >> "$TEST_WRITES" ;;\n'
            'esac\n'
            'exec "$TEST_REAL_CAT" "$@"\n'
        )
        mktemp.chmod(0o755)
        cat.chmod(0o755)
        writes = self.root / 'writes'
        self.env.update(
            PATH=f'{commands}:{self.env["PATH"]}', TEST_REAL_MKTEMP=shutil.which('mktemp'),
            TEST_REAL_CAT=shutil.which('cat'), TEST_PYTHON=sys.executable, TEST_WRITES=str(writes),
        )

        created = self.update()
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertEqual(self.profile.stat().st_mode & 0o777, 0o600)

        original = 'export PERSONAL=kept\n'
        self.profile.write_text(original)
        saved = self.update()
        self.assertEqual(saved.returncode, 0, saved.stderr)
        backup, = self.backups()
        self.assertEqual(backup.read_text(), original)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(writes.read_text().splitlines(), ['ready', 'ready', 'original'])

    def test_profile_saved_while_the_backup_is_prepared_is_preserved(self):
        original = 'export PERSONAL=before\n'
        edited = 'export PERSONAL=edited_during_setup\n'
        self.profile.write_text(original)
        commands = self.root / 'commands'
        commands.mkdir()
        mock = commands / 'mktemp'
        mock.write_text(
            '#!/bin/bash\n'
            'for argument in "$@"; do\n'
            '    case $argument in\n'
            '        */synology-homebrew/backups/*) printf "%s\\n" "$TEST_NEW_PROFILE" > "$TEST_PROFILE" ;;\n'
            '    esac\n'
            'done\n'
            'exec "$TEST_REAL_MKTEMP" "$@"\n'
        )
        mock.chmod(0o755)
        self.env.update(
            PATH=f'{commands}:{self.env["PATH"]}', TEST_REAL_MKTEMP=shutil.which('mktemp'),
            TEST_PROFILE=str(self.profile), TEST_NEW_PROFILE=edited.rstrip('\n'),
        )

        result = self.update()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Profile changed during setup', result.stderr)
        self.assertEqual(self.profile.read_text(), edited)
        self.assertEqual(self.backups(), [])

    def test_profile_created_at_publish_time_is_preserved(self):
        created = 'export PERSONAL=created_during_setup\n'
        commands = self.root / 'commands'
        commands.mkdir()
        mock = commands / 'ln'
        mock.write_text(
            '#!/bin/bash\n'
            'printf "%s\\n" "$TEST_NEW_PROFILE" > "$TEST_PROFILE"\n'
            'exec "$TEST_REAL_LN" "$@"\n'
        )
        mock.chmod(0o755)
        self.env.update(
            PATH=f'{commands}:{self.env["PATH"]}', TEST_REAL_LN=shutil.which('ln'),
            TEST_PROFILE=str(self.profile), TEST_NEW_PROFILE=created.rstrip('\n'),
        )

        result = self.update()

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.profile.read_text(), created)
        self.assertEqual(self.backups(), [])

    @unittest.skipUnless(sys.platform == 'darwin', 'Requires macOS ACLs')
    def test_backup_excludes_source_and_inherited_acls(self):
        original = 'export PERSONAL=kept\n'
        self.profile.write_text(original)
        self.profile.chmod(0o644)
        subprocess.run(['/bin/chmod', '+a', 'everyone allow read', str(self.profile)], check=True)
        backup_dir = self.home / '.state/synology-homebrew/backups'
        backup_dir.mkdir(parents=True)
        subprocess.run(
            ['/bin/chmod', '+a', 'everyone allow read,file_inherit,directory_inherit', str(backup_dir)],
            check=True,
        )

        result = self.update()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        backup, = self.backups()
        self.assertEqual(backup.read_text(), original)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        kept_acl = subprocess.check_output(['/bin/ls', '-le', str(self.profile)], text=True)
        backup_acl = subprocess.check_output(['/bin/ls', '-le', str(backup)], text=True)
        self.assertIn('everyone allow read', kept_acl)
        self.assertEqual(len(backup_acl.splitlines()), 1, backup_acl)

    def test_relative_symlink_and_target_permissions_are_preserved(self):
        target = self.home / 'real profile'
        target.write_text('# custom config\n')
        target.chmod(0o600)
        self.profile.symlink_to(target.name)
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.profile.is_symlink())
        self.assertEqual(os.readlink(self.profile), target.name)
        self.assertIn('# custom config', target.read_text())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_dangling_profile_symlink_is_not_replaced(self):
        self.profile.symlink_to('not-here')
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.profile.is_symlink())
        self.assertFalse((self.home / 'not-here').exists())

    def test_user_profile_is_not_executed_during_update(self):
        self.profile.write_text('touch "$HOME/should-not-exist"\nexec /bin/false\n')
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.home / 'should-not-exist').exists())
        self.assertIn('exec /bin/false', self.profile.read_text())

    def test_malformed_existing_markers_leave_profile_unchanged(self):
        for original in (START + '\nunfinished\n', END + '\n', START + '\n' + START + '\n' + END + '\n'):
            with self.subTest(original=original):
                self.profile.write_text(original)
                result = self.update()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.profile.read_text(), original)
                self.assertEqual(self.backups(), [])

    def test_malformed_template_and_syntax_errors_leave_profile_unchanged(self):
        original = 'export PERSONAL=kept\n'
        self.profile.write_text(original)
        for content in (HANDOFF_START + '\nmissing end\n', 'if then broken\n'):
            with self.subTest(content=content):
                self.template.write_text(content)
                self.assertNotEqual(self.update().returncode, 0)
                self.assertEqual(self.profile.read_text(), original)
                self.assertEqual(self.backups(), [])

    def test_zprofile_keeps_zsh_specific_user_syntax(self):
        profile = self.home / '.zprofile'
        original = 'typeset -a custom_files\ncustom_files=("$HOME"/*.local(N))\n'
        profile.write_text(original)
        result = self.update(profile=profile)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(original, profile.read_text())

    def test_real_synology_template_keeps_inherited_path_and_user_overrides(self):
        # Use a prefix without spaces, as required by Homebrew's standard layout.
        prefix = self.root / 'brew'
        # The fixture root has spaces; use a dedicated no-space temporary prefix.
        with tempfile.TemporaryDirectory(prefix='profile-brew-') as brew_temp:
            prefix = Path(brew_temp)
            (prefix / 'bin').mkdir()
            (prefix / 'opt/gcc/bin').mkdir(parents=True)
            (prefix / 'opt/gcc/bin/gcc-16').touch()
            brew = prefix / 'bin/brew'
            brew.write_text('#!/bin/bash\nprintf \'export PATH="%s/bin:$PATH"\\n\' "$TEST_BREW"\n')
            brew.chmod(0o755)
            self.profile.write_text('export USER_SETTING=kept\nexport XDG_CONFIG_HOME="$HOME/personal-config"\n')
            result = subprocess.run(
                ['/bin/bash', str(REPO / 'update-brew-profile.sh'), str(self.profile),
                 str(REPO / 'profile-templates/synology-profile-template'), str(prefix)],
                env=self.env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            loaded = subprocess.run(
                ['/bin/bash', '-c', 'source "$HOME/.profile"; printf "%s\\n" "$PATH" "$USER_SETTING" "$XDG_CONFIG_HOME"'],
                env=dict(self.env, TEST_BREW=str(prefix), PATH='/personal-inherited-path:/usr/bin:/bin'),
                capture_output=True, text=True,
            )
            self.assertEqual(loaded.returncode, 0, loaded.stderr)
            self.assertIn('/personal-inherited-path', loaded.stdout)
            self.assertIn('kept', loaded.stdout)
            self.assertIn(str(self.home / 'personal-config'), loaded.stdout)


if __name__ == '__main__':
    unittest.main()
