"""Managed profile updates use private files and never execute user startup code."""
import os
from pathlib import Path
import subprocess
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
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = self.profile.read_text()
        self.assertIn(original, text)
        self.assertLess(text.index(END), text.index(original))
        self.assertLess(text.index(original), text.index(HANDOFF_START))
        self.assertEqual(self.profile.stat().st_mode & 0o777, 0o640)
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
