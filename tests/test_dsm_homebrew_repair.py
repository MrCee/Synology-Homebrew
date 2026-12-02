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
        self.bin=self.root/'commands';self.bin.mkdir()
        def executable(name,body):
            p=self.bin/name;p.write_text('#!/bin/bash\n'+body);p.chmod(0o755)
        executable('uname','[[ $1 == -s ]] && echo Linux || echo x86_64\n')
        executable('sudo','[[ $1 == -v ]] && exit 0\nexec "$@"\n')
        executable('install','args=(); while (( $# )); do case "$1" in -o|-g) shift 2;; --) shift;; *) args+=("$1");shift;; esac; done\nexec /usr/bin/install "${args[@]}"\n')
        executable('mount','args=("$@"); n=${#args[@]}; src=${args[$((n-2))]}; dest=${args[$((n-1))]}; rmdir "$dest" || exit 1; ln -s "$src" "$dest"\n')
        executable('umount','rm "$1" && mkdir "$1"\n')
        text=SCRIPT.read_text()
        # Substitute literal system paths only in this private test copy.
        for old,new in [('/var/services/homes',self.source),('/home/linuxbrew/.linuxbrew',self.prefix),('/usr/bin/ldd',self.ldd),('/etc/os-release',self.osrelease),('/etc.defaults/VERSION',self.version),('/usr/syno',self.syno),('/proc/mounts',self.mounts),('/lib/libc.so.6',self.lib),('/lib64/libc.so.6',self.root/'missing-lib64'),('/usr/lib/libc.so.6',self.root/'missing-usrlib')]:text=text.replace(old,str(new))
        # Remaining /home standalone tokens are fixture mount targets, not prefix paths.
        import re
        text=re.sub(r'(?<![A-Za-z0-9_/])/home(?![A-Za-z0-9_/])',str(self.home),text)
        self.script=self.root/'repair.sh';self.script.write_text(text)
        self.env=dict(os.environ,PATH=str(self.bin)+':'+os.environ['PATH'],TMPDIR=str(self.root))
    def tearDown(self):self.t.cleanup()
    def run_mode(self,*args):return subprocess.run(['bash',str(self.script),*args],env=self.env,text=True,capture_output=True,timeout=15)
    def backups(self):return [p for p in (self.prefix/'var/homebrew/dsm-repair-backups').glob('*') if p.is_dir()]
    def apply(self):
        r=self.run_mode('--apply');self.assertEqual(r.returncode,0,r.stdout+r.stderr);return r
    def test_readonly_plan_and_missing_ldd_osrelease_repair(self):
        before=list(self.root.rglob('*'));r=self.run_mode('--check');self.assertEqual(r.returncode,2,r.stderr)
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
    def test_no_hiding_nonempty_home(self):
        self.home.unlink();self.home.mkdir();(self.home/'keep').write_text('data')
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('would hide',r.stdout);self.assertFalse(self.ldd.exists())
    def test_unknown_metadata_stops_entire_apply(self):
        self.osrelease.write_text('CUSTOM STUFF\n');r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertFalse(self.ldd.exists());self.assertFalse(self.backups())
    def test_conflicting_ldd_version_is_not_overwritten(self):
        self.ldd.write_text('#!/bin/bash\necho "ldd 2.39"\n');self.ldd.chmod(0o755);r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('2.39',self.ldd.read_text());self.assertFalse(self.osrelease.exists())
    def test_missing_home_mount_repaired(self):
        self.home.unlink();self.apply();self.assertTrue(self.home.samefile(self.source));self.assertTrue(self.ldd.exists())
    def test_restore_refuses_later_edits(self):
        self.apply();self.osrelease.write_text(self.osrelease.read_text()+'# later edit\n');r=self.run_mode('--restore',str(self.backups()[0]));self.assertNotEqual(r.returncode,0);self.assertTrue(self.ldd.exists())
    def test_mid_commit_failure_rolls_back_files_and_mount(self):
        self.home.unlink();fail=self.bin/'mv';fail.write_text('#!/bin/bash\ncase "${@: -1}" in */os-release) exit 1;; esac\nexec /bin/mv "$@"\n');fail.chmod(0o755)
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('Rolling back',r.stdout+r.stderr);self.assertFalse(self.ldd.exists());self.assertFalse(self.osrelease.exists());self.assertFalse(self.home.exists())
        self.assertFalse((self.backups()[0]/'COMPLETE').exists())
    def test_managed_metadata_refresh(self):
        self.apply();self.version.write_text('productversion="7.4.2"\nbuildnumber="90100"\nsmallfixnumber="0"\n');self.apply();self.assertIn('7.4.2-90100 Update 0',self.osrelease.read_text())
    def test_wrong_home_symlink_is_preserved(self):
        self.home.unlink(); other=self.root/'other';other.mkdir();self.home.symlink_to(other,target_is_directory=True)
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertTrue(self.home.samefile(other));self.assertFalse(self.ldd.exists())
    def test_existing_mount_from_another_source_is_preserved(self):
        self.home.unlink();self.home.mkdir();self.mounts.write_text('other '+str(self.home)+' ext4 rw 0 0\n')
        r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertIn('different source',r.stdout);self.assertFalse(self.ldd.exists())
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
    def test_failed_libc_probe_refuses_repair(self):
        self.lib.write_text('#!/bin/bash\necho unrelated\n');r=self.run_mode('--apply');self.assertNotEqual(r.returncode,0);self.assertFalse(self.ldd.exists())
if __name__=='__main__':unittest.main(verbosity=2)
