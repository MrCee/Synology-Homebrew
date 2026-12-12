"""Filesystem operations for recovering an incomplete Oh My Zsh installation."""

from collections import deque
import ctypes
import errno
import os
from pathlib import Path
import sys


def rename_exclusive(source, destination):
    """Atomically rename without replacing or entering an occupied path."""
    libc = ctypes.CDLL(None, use_errno=True)
    source_name = ctypes.c_char_p(os.fsencode(source))
    destination_name = ctypes.c_char_p(os.fsencode(destination))
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rename_excl = ctypes.c_uint(0x4)
        libc.renamex_np.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        result = libc.renamex_np(source_name, destination_name, rename_excl)
    elif sys.platform == "linux":
        at_fdcwd = ctypes.c_int(-100)
        rename_noreplace = ctypes.c_uint(1)
        arguments = (at_fdcwd, source_name, at_fdcwd, destination_name, rename_noreplace)
        if hasattr(libc, "renameat2"):
            libc.renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
            result = libc.renameat2(*arguments)
        else:
            # Older DSM libc may lack the wrapper even when its kernel supports it.
            syscall_numbers = {"x86_64": 316, "aarch64": 276}
            number = syscall_numbers.get(os.uname().machine)
            if number is None or ctypes.sizeof(ctypes.c_void_p) != 8:
                raise OSError(errno.ENOTSUP, "exclusive rename is unavailable", str(destination))
            libc.syscall.argtypes = (ctypes.c_long,)
            libc.syscall.restype = ctypes.c_long
            result = libc.syscall(ctypes.c_long(number), *arguments)
    else:
        raise OSError(errno.ENOTSUP, "exclusive rename is unavailable", str(destination))
    if result != 0:
        failure = ctypes.get_errno()
        if failure in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP):
            raise OSError(failure, "the system or filesystem cannot rename exclusively", str(destination))
        raise OSError(failure, os.strerror(failure), str(destination))


def verify_custom_link(link, framework, custom, staged_custom):
    """Refuse links that rely on framework paths outside the copied custom tree."""
    pending = deque((link.name,))
    directory = link.parent
    remaining_links = 40
    while pending:
        component = pending.popleft()
        if component == "..":
            directory = directory.parent
            continue
        path = directory / component
        if framework in path.parents and path != custom and custom not in path.parents:
            raise ValueError(f"custom symlink uses a path outside the custom tree: {link} -> {path}")
        if path == custom or custom in path.parents:
            entry = staged_custom / path.relative_to(custom)
        else:
            entry = path
        if entry.is_symlink():
            remaining_links -= 1
            if remaining_links < 0:
                raise ValueError(f"cannot resolve custom symlink: {link}")
            # Interpret relative links at their final location, while reading the copy.
            target = Path(os.readlink(entry))
            if target.is_absolute():
                directory = Path("/")
                target = target.relative_to(target.anchor)
            pending.extendleft(reversed(target.parts))
        else:
            directory = path
            if path != framework and path.name.casefold() == framework.name.casefold():
                try:
                    if path.samefile(framework):
                        directory = framework
                except (FileNotFoundError, NotADirectoryError):
                    pass
    if directory == framework:
        raise ValueError(f"custom symlink points to the old framework: {link}")


def verify_custom_tree(framework, staged_framework):
    framework = framework.resolve(strict=True)
    custom = framework / "custom"
    staged_custom = staged_framework / "custom"
    if staged_custom.is_symlink():
        verify_custom_link(custom, framework, custom, staged_custom)
        return

    def fail_walk(error):
        raise error

    for directory, directories, files in os.walk(staged_custom, onerror=fail_walk):
        for name in directories + files:
            link = Path(directory) / name
            if link.is_symlink():
                installed_link = custom / link.relative_to(staged_custom)
                verify_custom_link(installed_link, framework, custom, staged_custom)


def main():
    arguments = sys.argv[1:]
    try:
        if len(arguments) == 3 and arguments[0] == "rename":
            rename_exclusive(Path(arguments[1]), Path(arguments[2]))
        elif len(arguments) == 3 and arguments[0] == "verify-custom":
            verify_custom_tree(Path(arguments[1]), Path(arguments[2]))
        else:
            print("Expected 'rename SOURCE DESTINATION' or 'verify-custom FRAMEWORK STAGED_FRAMEWORK'.", file=sys.stderr)
            return 2
    except (OSError, ValueError) as error:
        print(f"Oh My Zsh recovery: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
