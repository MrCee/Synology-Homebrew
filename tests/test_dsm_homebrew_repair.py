"""Filesystem and command fixtures: never touches real system files, mounts or sudo."""
import os, pathlib, subprocess, tempfile, unittest
SCRIPT=pathlib.Path(__file__).resolve().parents[1]/'repair-dsm-homebrew.sh'
class RepairTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix='dsm-repair-test-');self.root=pathlib.Path(self.t.name)
        self.source=self.root/'homes';self.source.mkdir();self.prefix=self.source/'linuxbrew/.linuxbrew'
        (self.prefix/'bin').mkdir(parents=True);brew=self.prefix/'bin/brew';brew.write_text('#!/bin/bash\nexit 99\n');brew.chmod(0o755)
        (self.prefix/'Homebrew/Library/Homebrew/cmd').mkdir(parents=True)
        (self.prefix/'Homebrew/Library/Homebrew/os/linux').mkdir(parents=True)
        self.shell=self.prefix/'Homebrew/Library/Homebrew/cmd/vendor-install.sh';self.shell.write_text('probe=$(/lib/libc.so.6)\n')
        self.ruby=self.prefix/'Homebrew/Library/Homebrew/os/linux/glibc.rb';self.ruby.write_text('Utils.popen_read("/lib/libc.so.6")\n')
        self.home=self.root/'home';self.home.symlink_to(self.source,target_is_directory=True)
        self.ldd=self.root/'usr/bin/ldd';self.ldd.parent.mkdir(parents=True)
        self.osrelease=self.root/'etc/os-release';self.osrelease.parent.mkdir()
        self.version=self.root/'VERSION';self.version.write_text('productversion="7.4.1"\nbuildnumber="90080"\nsmallfixnumber="2"\n')
        self.syno=self.root/'syno';self.syno.mkdir();self.mounts=self.root/'mounts';self.mounts.write_text('')
        self.lib=self.root/'libc.so.6';self.lib.write_text('#!/bin/bash\nprintf "GNU C Library (GNU libc) stable release version 2.36.\\n"\n');self.lib.chmod(0o755)
        self.lib64 = self.root / 'lib64' / 'libc.so.6'
        self.backup_root = self.root / 'state'
        self.backup_parent = self.backup_root / 'lib'
        self.backup_parent.mkdir(parents=True)
        self.backup_base = self.backup_parent / 'synology-homebrew'
        self.bin=self.root/'commands';self.bin.mkdir()
        def executable(name,body):
            p=self.bin/name;p.write_text('#!/bin/bash\n'+body);p.chmod(0o755)
        executable('uname','[[ $1 == -s ]] && echo Linux || printf "%s\\n" "${DSM_TEST_ARCH:-x86_64}"\n')
        executable('sudo','[[ $1 == -v ]] && exit 0\nexec "$@"\n')
        executable('install','args=(); while (( $# )); do case "$1" in -o|-g) shift 2;; --) shift;; *) args+=("$1");shift;; esac; done\nexec /usr/bin/install "${args[@]}"\n')
        executable('mount','args=("$@"); n=${#args[@]}; src=${args[$((n-2))]}; dest=${args[$((n-1))]}; rmdir "$dest" || exit 1; ln -s "$src" "$dest"\n')
        executable('umount','rm "$1" && mkdir "$1"\n')
        is_macos = os.uname().sysname == 'Darwin'
        stat_format = "-f '%d:%i:%u:%g:%Lp:%l:%p'" if is_macos else "-c '%d:%i:%u:%g:%a:%h:%f'"
        mode_conversion = 'printf -v raw_mode "%x" "$((8#$raw_mode))"\n' if is_macos else ''
        executable(
            'stat',
            f'details=$(/usr/bin/stat {stat_format} -- "${{@: -1}}") || exit 1\n'
            'IFS=: read -r device inode owner group mode links raw_mode <<< "$details"\n'
            + mode_conversion
            + '[[ $owner != "$EUID" ]] || owner=0\n'
            f'[[ $group != {os.getegid()} ]] || group=0\n'
            'case "$2" in\n'
            '    "%u:%a:%h:%f") printf "%s:%s:%s:%s\\n" "$owner" "$mode" "$links" "$raw_mode" ;;\n'
            '    "%d:%i:%u:%g:%a:%h") printf "%s:%s:%s:%s:%s:%s\\n" "$device" "$inode" "$owner" "$group" "$mode" "$links" ;;\n'
            '    *) exit 1 ;;\n'
            'esac\n',
        )
        text=SCRIPT.read_text()
        # Substitute literal system paths only in this private test copy.
        paths = [
            ('backup_root=/var', f'backup_root={self.backup_root}'),
            ('/var/services/homes', self.source),
            ('/home/linuxbrew/.linuxbrew', self.prefix),
            ('/usr/bin/ldd', self.ldd),
            ('/etc/os-release', self.osrelease),
            ('/etc.defaults/VERSION', self.version),
            ('/usr/syno', self.syno),
            ('/proc/mounts', self.mounts),
            ('/usr/lib/libc.so.6', self.root / 'missing-usrlib'),
            ('/lib/libc.so.6', self.lib),
            ('/lib64/libc.so.6', self.lib64),
        ]
        for old, new in paths:
            text = text.replace(old, str(new))
        # Remaining /home standalone tokens are fixture mount targets, not prefix paths.
        import re
        text=re.sub(r'(?<![A-Za-z0-9_/])/home(?![A-Za-z0-9_/])',str(self.home),text)
        self.script=self.root/'repair.sh';self.script.write_text(text)
        self.env=dict(os.environ,PATH=str(self.bin)+':'+os.environ['PATH'],TMPDIR=str(self.root))
    def tearDown(self):self.t.cleanup()
    def run_mode(self,*args):return subprocess.run(['bash',str(self.script),*args],env=self.env,text=True,capture_output=True,timeout=15)
    def backups(self):return [p for p in self.backup_base.glob('*') if p.is_dir()]
    def apply(self):
        r=self.run_mode('--apply');self.assertEqual(r.returncode,0,r.stdout+r.stderr);return r
    def test_readonly_plan_and_missing_ldd_osrelease_repair(self):
        before=list(self.root.rglob('*'));r=self.run_mode('--check');self.assertEqual(r.returncode,2,r.stderr)
        self.assertIn('Detected DSM CPU architecture: x86_64', r.stdout)
        self.assertFalse(self.ldd.exists());self.assertFalse(self.osrelease.exists());self.assertEqual(before,list(self.root.rglob('*')))
        old=(self.shell.read_bytes(),self.ruby.read_bytes());self.apply()
        output=subprocess.run(['bash',str(self.ldd),'--version'],capture_output=True,text=True);self.assertIn('2.36',output.stdout);self.assertEqual(output.returncode,0)
        self.assertIn('ID=synology',self.osrelease.read_text());self.assertNotIn('#!/bin',self.osrelease.read_text())
        self.assertEqual(old,(self.shell.read_bytes(),self.ruby.read_bytes()));self.assertEqual(self.ldd.stat().st_mode&0o777,0o755)
        self.assertEqual(self.osrelease.stat().st_mode&0o777,0o644)
    def test_second_apply_is_noop_and_wrapper_rejects_other_uses(self):
        self.apply();count=len(self.backups());r=self.run_mode('--apply');self.assertEqual(r.returncode,0,r.stderr);self.assertIn('No repair needed',r.stdout);self.assertEqual(len(self.backups()),count)
        r=subprocess.run(['bash',str(self.ldd),'/bin/ls'],capture_output=True,text=True);self.assertEqual(r.returncode,2)
    def test_preserve_working_native_ldd_and_native_osrelease(self):
        self.ldd.write_text('#!/bin/bash\necho "ldd (GNU libc) 2.36"\n');self.ldd.chmod(0o755)
        self.osrelease.write_text('ID=synology\nPRETTY_NAME="Native DSM"\n');before=(self.ldd.read_bytes(),self.osrelease.read_bytes())
        r=self.run_mode('--apply');self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(before,(self.ldd.read_bytes(),self.osrelease.read_bytes()));self.assertFalse(self.backups())
    def test_replace_legacy_osrelease_and_retain_prior_file_on_restore(self):
        legacy='#!/bin/bash\necho "PRETTY_NAME=\\"$(source /etc.defaults/VERSION && echo ${os_name})\\""\n'
        legacy=legacy.replace('/etc.defaults/VERSION',str(self.version));self.osrelease.write_text(legacy);self.osrelease.chmod(0o755)
        self.apply();backup=self.backups()[0];r=self.run_mode('--restore',str(backup));self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertEqual(self.osrelease.read_text(),legacy);self.assertEqual(self.osrelease.stat().st_mode&0o777,0o755);self.assertFalse(self.ldd.exists())
    def test_repair_one_line_dsm_label_and_restore_original(self):
        original = 'PRETTY_NAME="DSM 7.4.1-90080 Update 1"\n'
        self.osrelease.write_text(original)
        self.ldd.write_text('#!/bin/bash\necho "ldd (GNU libc) 2.36"\n')
        self.ldd.chmod(0o755)
        ldd_before = self.ldd.read_bytes()

        check = self.run_mode('--check')

        self.assertEqual(check.returncode, 2, check.stdout + check.stderr)
        self.assertIn('Replace the one-line DSM version label', check.stdout)
        self.assertEqual(self.osrelease.read_text(), original)
        self.assertFalse(self.backups())

        self.apply()

        self.assertIn('ID=synology\n', self.osrelease.read_text())
        self.assertIn('PRETTY_NAME="Synology DSM 7.4.1-90080 Update 2"\n', self.osrelease.read_text())
        self.assertEqual(self.ldd.read_bytes(), ldd_before)
        self.assertEqual(self.run_mode('--check').returncode, 0)
        backup, = self.backups()
        self.assertEqual((backup / '1.before').read_text(), original)
        restore = self.run_mode('--restore', str(backup))
        self.assertEqual(restore.returncode, 0, restore.stdout + restore.stderr)
        self.assertEqual(self.osrelease.read_text(), original)
        self.assertEqual(self.ldd.read_bytes(), ldd_before)

    def test_one_line_dsm_label_without_trailing_newline(self):
        original = b'PRETTY_NAME="DSM 7.4.1-90080 Update 1"'
        self.osrelease.write_bytes(original)

        self.apply()

        backup, = self.backups()
        self.assertEqual((backup / '1.before').read_bytes(), original)

    def test_matching_one_line_dsm_label_needs_no_change(self):
        self.version.write_text('productversion="7.5.0"\nbuildnumber="91500"\nsmallfixnumber="4"\n')
        label = b'PRETTY_NAME="DSM 7.5.0-91500 Update 4"\n'
        self.osrelease.write_bytes(label)
        self.ldd.write_text('#!/bin/bash\necho "ldd (GNU libc) 2.36"\n')
        self.ldd.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('matches the installed firmware; preserved', result.stdout)
        self.assertIn('No repair needed', result.stdout)
        self.assertEqual(self.osrelease.read_bytes(), label)
        self.assertFalse(self.backups())

    def test_mismatched_one_line_dsm_labels_use_the_installed_firmware(self):
        self.version.write_text('productversion="7.5.0"\nbuildnumber="91500"\nsmallfixnumber="4"\n')
        labels = (
            'PRETTY_NAME="DSM 7.5.0-91500 Update 5"\n',  # Update number differs.
            'PRETTY_NAME="DSM 7.5.0-91499 Update 4"\n',  # Build differs.
            'PRETTY_NAME="DSM 7.4.1-90080 Update 2"\n',  # Firmware version differs.
        )
        for label in labels:
            with self.subTest(label=label):
                self.osrelease.write_text(label)

                result = self.run_mode('--check')

                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn('Replace the one-line DSM version label', result.stdout)
                self.assertEqual(self.osrelease.read_text(), label)
                self.assertFalse(self.backups())

        self.apply()

        self.assertIn('PRETTY_NAME="Synology DSM 7.5.0-91500 Update 4"\n', self.osrelease.read_text())
        backup, = self.backups()
        self.assertEqual((backup / '1.before').read_text(), labels[-1])

    def test_other_one_line_labels_and_extra_fields_remain_conflicts(self):
        labels = (
            'PRETTY_NAME="Custom DSM"\n',
            'PRETTY_NAME="DSM 7.4.1-90080 Update unknown"\n',
            'PRETTY_NAME="DSM 7.4.1-90080 Update 1"\0\n',
            'PRETTY_NAME="DSM 7.4.1-90080 Update 1"\n\n',
            'PRETTY_NAME="DSM 7.4.1-90080 Update 1"\nCUSTOM=keep\n',
        )
        for label in labels:
            with self.subTest(label=label):
                self.osrelease.write_text(label)

                result = self.run_mode('--apply')

                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('CONFLICT', result.stdout)
                self.assertEqual(self.osrelease.read_text(), label)
                self.assertFalse(self.ldd.exists())
                self.assertFalse(self.backups())

    def test_linked_one_line_dsm_label_remains_a_conflict(self):
        label = self.root / 'linked-os-release'
        label.write_text('PRETTY_NAME="DSM 7.4.1-90080 Update 1"\n')
        self.osrelease.symlink_to(label)

        result = self.run_mode('--apply')

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('CONFLICT', result.stdout)
        self.assertTrue(self.osrelease.is_symlink())
        self.assertEqual(label.read_text(), 'PRETTY_NAME="DSM 7.4.1-90080 Update 1"\n')
        self.assertFalse(self.ldd.exists())
        self.assertFalse(self.backups())

    def test_no_hiding_nonempty_home(self):
        self.home.unlink();self.home.mkdir();(self.home/'keep').write_text('data')
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('would hide',r.stderr);self.assertFalse(self.ldd.exists())

    def test_unreadable_home_stops_before_writing(self):
        self.home.unlink()
        self.home.mkdir()
        (self.home / 'keep').write_text('data')
        find = self.bin / 'find'
        find.write_text('#!/bin/bash\necho "Permission denied" >&2\nexit 1\n')
        find.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Cannot verify', result.stderr)
        self.assertEqual((self.home / 'keep').read_text(), 'data')
        self.assertFalse(self.ldd.exists())
        self.assertFalse(self.backups())

    def test_failed_second_home_read_refuses_mount(self):
        self.home.unlink()
        self.home.mkdir()
        find = self.bin / 'find'
        find.write_text(
            '#!/bin/bash\n'
            'if [[ -e "$TMPDIR/home-listed" ]]; then echo "Permission denied" >&2; exit 1; fi\n'
            'touch "$TMPDIR/home-listed"\n'
        )
        find.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Cannot recheck', result.stderr)
        self.assertTrue(self.home.is_dir())
        self.assertFalse(self.home.is_symlink())
        self.assertFalse(self.ldd.exists())
        self.assertFalse(self.osrelease.exists())

    def test_rollback_preserves_replacement_home_mount(self):
        self.home.unlink()
        replacement = self.root / 'replacement-homes'
        replacement.mkdir()
        self.env['TEST_HOME'] = str(self.home)
        self.env['TEST_REPLACEMENT'] = str(replacement)
        self.env['TEST_OS_RELEASE'] = str(self.osrelease)
        move = self.bin / 'mv'
        move.write_text(
            '#!/bin/bash\n'
            'if [[ ${@: -1} == "$TEST_OS_RELEASE" ]]; then\n'
            '    rm "$TEST_HOME" && ln -s "$TEST_REPLACEMENT" "$TEST_HOME"\n'
            '    exit 1\n'
            'fi\n'
            'exec /bin/mv "$@"\n'
        )
        move.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('changed after mounting', result.stderr)
        self.assertTrue(self.home.samefile(replacement))
        self.assertFalse(self.ldd.exists())

    def test_arm64_uses_available_system_libc(self):
        self.env['DSM_TEST_ARCH'] = 'aarch64'
        self.lib64.parent.mkdir()
        self.lib.rename(self.lib64)

        result = self.apply()

        self.assertIn('Detected DSM CPU architecture: aarch64', result.stdout)
        self.assertIn(str(self.lib64), self.ldd.read_text())

    def test_unsupported_processor_refuses_before_writing(self):
        self.env['DSM_TEST_ARCH'] = 'armv7l'

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unsupported CPU architecture: armv7l', result.stderr)
        self.assertFalse(self.ldd.exists())
        self.assertFalse(self.backups())

    def test_unknown_metadata_stops_entire_apply(self):
        self.osrelease.write_text('CUSTOM STUFF\n');r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertFalse(self.ldd.exists());self.assertFalse(self.backups())
    def test_conflicting_ldd_version_is_not_overwritten(self):
        self.ldd.write_text('#!/bin/bash\necho "ldd 2.39"\n');self.ldd.chmod(0o755);r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('2.39',self.ldd.read_text());self.assertFalse(self.osrelease.exists())
    def test_missing_home_mount_repaired(self):
        self.home.unlink();self.apply();self.assertTrue(self.home.samefile(self.source));self.assertTrue(self.ldd.exists())
    def test_restore_refuses_later_edits(self):
        self.apply();self.osrelease.write_text(self.osrelease.read_text()+'# later edit\n');r=self.run_mode('--restore',str(self.backups()[0]));self.assertNotEqual(r.returncode,0);self.assertTrue(self.ldd.exists())
    def test_restore_refuses_later_permission_changes(self):
        self.apply()
        self.osrelease.chmod(0o600)

        result = self.run_mode('--restore', str(self.backups()[0]))

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Target changed after repair', result.stderr)
        self.assertEqual(self.osrelease.stat().st_mode & 0o777, 0o600)
        self.assertTrue(self.ldd.exists())

    def test_mid_commit_failure_rolls_back_files_and_mount(self):
        self.home.unlink();fail=self.bin/'mv';fail.write_text('#!/bin/bash\ncase "${@: -1}" in */os-release) exit 1;; esac\nexec /bin/mv "$@"\n');fail.chmod(0o755)
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('Rolling back',r.stdout+r.stderr);self.assertFalse(self.ldd.exists());self.assertFalse(self.osrelease.exists());self.assertFalse(self.home.exists())
        self.assertFalse((self.backups()[0]/'COMPLETE').exists())
    def test_rollback_preserves_concurrent_creation_before_publication(self):
        self.env.update(DSM_TEST_LDD=str(self.ldd), DSM_TEST_OSRELEASE=str(self.osrelease))
        move = self.bin / 'mv'
        move.write_text(
            '#!/bin/bash\n'
            '/bin/mv "$@" || exit $?\n'
            'if [[ ${@: -1} == "$DSM_TEST_LDD" ]]; then\n'
            '    printf "independent metadata\\n" > "$DSM_TEST_OSRELEASE"\n'
            'fi\n'
        )
        move.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Target changed before writing', result.stderr)
        self.assertFalse(self.ldd.exists())
        self.assertEqual(self.osrelease.read_text(), 'independent metadata\n')
        self.assertEqual(list(self.osrelease.parent.glob('*.dsm-repair.*')), [])

    def test_rollback_preserves_target_changed_after_publication(self):
        self.env.update(DSM_TEST_LDD=str(self.ldd), DSM_TEST_OSRELEASE=str(self.osrelease))
        move = self.bin / 'mv'
        move.write_text(
            '#!/bin/bash\n'
            'if [[ ${@: -1} == "$DSM_TEST_OSRELEASE" ]]; then\n'
            '    printf "independent replacement\\n" > "$DSM_TEST_LDD"\n'
            '    exit 1\n'
            'fi\n'
            'exec /bin/mv "$@"\n'
        )
        move.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rollback left it alone', result.stderr)
        self.assertEqual(self.ldd.read_text(), 'independent replacement\n')
        self.assertFalse(self.osrelease.exists())

    def test_rollback_preserves_mode_changed_after_publication(self):
        self.env.update(DSM_TEST_LDD=str(self.ldd), DSM_TEST_OSRELEASE=str(self.osrelease))
        move = self.bin / 'mv'
        move.write_text(
            '#!/bin/bash\n'
            'if [[ ${@: -1} == "$DSM_TEST_OSRELEASE" ]]; then\n'
            '    chmod 700 "$DSM_TEST_LDD"\n'
            '    exit 1\n'
            'fi\n'
            'exec /bin/mv "$@"\n'
        )
        move.chmod(0o755)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rollback left it alone', result.stderr)
        self.assertEqual(self.ldd.stat().st_mode & 0o777, 0o700)
        self.assertFalse(self.osrelease.exists())

    def test_failed_restore_reinstates_only_its_own_changes(self):
        self.apply()
        ldd_before_restore = self.ldd.read_bytes()
        self.env.update(DSM_TEST_LDD=str(self.ldd), DSM_TEST_OSRELEASE=str(self.osrelease))
        remove = self.bin / 'rm'
        remove.write_text(
            '#!/bin/bash\n'
            '/bin/rm "$@" || exit $?\n'
            'if [[ ${@: -1} == "$DSM_TEST_LDD" ]]; then\n'
            '    printf "independent metadata\\n" > "$DSM_TEST_OSRELEASE"\n'
            'fi\n'
        )
        remove.chmod(0o755)

        result = self.run_mode('--restore', str(self.backups()[0]))

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Target changed before writing', result.stderr)
        self.assertEqual(self.ldd.read_bytes(), ldd_before_restore)
        self.assertEqual(self.osrelease.read_text(), 'independent metadata\n')

    def test_managed_metadata_refresh(self):
        self.apply();self.version.write_text('productversion="7.4.2"\nbuildnumber="90100"\nsmallfixnumber="0"\n');self.apply();self.assertIn('7.4.2-90100 Update 0',self.osrelease.read_text())
    def test_wrong_home_symlink_is_preserved(self):
        self.home.unlink(); other=self.root/'other';other.mkdir();self.home.symlink_to(other,target_is_directory=True)
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertTrue(self.home.samefile(other));self.assertFalse(self.ldd.exists())
    def test_existing_mount_from_another_source_is_preserved(self):
        self.home.unlink();self.home.mkdir();self.mounts.write_text('other '+str(self.home)+' ext4 rw 0 0\n')
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('different source',r.stderr);self.assertFalse(self.ldd.exists())
    def test_custom_functions_and_profiles_untouched(self):
        user=self.root/'user';(user/'.oh-my-zsh/custom').mkdir(parents=True)
        protected=[user/'.profile',user/'.zshrc',user/'.oh-my-zsh/custom/trmcheck.zsh']
        for p in protected:p.write_text('custom configuration sentinel\n')
        self.env['HOME']=str(user);self.apply()
        for p in protected:self.assertEqual(p.read_text(),'custom configuration sentinel\n')
    def test_restore_verifies_original_checksum(self):
        self.osrelease.write_text('ID=synology\nPRETTY_NAME="original"\n')
        # A managed wrapper is the one metadata type deliberately refreshed.
        self.osrelease.write_text('# dsm-homebrew-repair: os-release v1\nID=synology\nPRETTY_NAME="old"\n')
        self.apply();b=self.backups()[0];(b/'1.before').write_text('tampered\n')
        r=self.run_mode('--restore',str(b));self.assertNotEqual(r.returncode,0);self.assertIn('checksum',r.stderr);self.assertTrue(self.ldd.exists())

    def test_apply_refuses_writable_backup_ancestor(self):
        self.backup_parent.chmod(0o777)

        result = self.run_mode('--apply')

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Untrusted repair backup parent', result.stderr)
        self.assertFalse(self.backup_base.exists())
        self.assertFalse(self.ldd.exists())

    def test_restore_refuses_backup_outside_state_and_linked_manifest(self):
        self.apply()
        backup = self.backups()[0]
        outside = self.root / backup.name
        backup.rename(outside)

        result = self.run_mode('--restore', str(outside))

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Restore requires a backup created under', result.stderr)
        self.assertTrue(self.ldd.exists())
        outside.rename(backup)
        manifest = backup / '0.changed'
        manifest.unlink()
        manifest.symlink_to(backup / '1.changed')

        result = self.run_mode('--restore', str(backup))

        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Untrusted repair backup entry', result.stderr)
        self.assertTrue(self.ldd.exists())

    def test_failed_libc_probe_refuses_repair(self):
        self.lib.write_text('#!/bin/bash\necho unrelated\n');r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertFalse(self.ldd.exists())
if __name__=='__main__':unittest.main(verbosity=2)
