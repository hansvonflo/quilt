"""Short, cooperative write transactions for one checkout."""

from contextlib import contextmanager, ExitStack
import errno
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
import time

from .core import is_link

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def ignore_private(root: Path, *, create=True):
    """Keep local state private before setup and after a setup rollback."""
    # Windows may expose the name of a concurrent atomic rename just before
    # releasing its sharing lock. Recheck the entire path, never skip validation.
    for attempt in range(5):
        try:
            return _ensure_ignore(root, create)
        except PermissionError:
            if os.name != "nt" or attempt == 4:
                raise
            time.sleep(0.005 * (attempt + 1))


def _ensure_ignore(root, create):
    path = root / ".quilt" / ".gitignore"
    if is_link(path.parent) or is_link(path):
        raise ValueError("Redirected Quilt ignore file")
    if not path.exists():
        if not create:
            return
        # A concurrent reader must never see a partially written ignore rule.
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            stream.write(b"*\n")
        temp = Path(stream.name)
        try:
            if os.name == "nt":
                os.rename(temp, path)
            else:
                os.link(temp, path)
        except FileExistsError:
            pass
        finally:
            temp.unlink(missing_ok=True)
    if (is_link(path) or not path.is_file() or path.stat().st_size > 8192):
        raise ValueError("Invalid Quilt ignore file")
    lines = [s for s in path.read_bytes().splitlines() if s and not s.startswith(b"#")]
    if not lines or lines[-1] not in (b"*", b"/*"):
        raise ValueError("Keep private files out of Git. End .quilt/.gitignore with a * rule.")


def _open_lock(root: Path, stack: ExitStack) -> tuple[Path, int]:
    """Use a stable file. Unlinking it could let two writers lock different inodes."""
    if not root.is_dir() or is_link(root) or root.resolve(strict=True) != root:
        raise ValueError("Invalid project folder or redirected path")
    directory = root
    parent_fd = None
    if os.name != "nt":
        flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
        parent_fd = os.open(root, flags)
        stack.callback(os.close, parent_fd)
    for name in (".quilt", "local"):
        directory /= name
        if is_link(directory):
            raise ValueError("Redirected Quilt lock directory")
        if os.name == "nt":
            directory.mkdir(mode=0o700, exist_ok=True)
            if is_link(directory) or directory.resolve(strict=True) != directory:
                raise ValueError("Redirected Quilt lock directory")
        else:
            try:
                os.mkdir(name, 0o700, dir_fd=parent_fd)
            except FileExistsError:
                pass
            parent_fd = os.open(name, flags, dir_fd=parent_fd)
            stack.callback(os.close, parent_fd)

    ignore_private(root)
    path = directory / "write.lock"
    if is_link(path) or (path.exists() and not path.is_file()):
        raise ValueError("Invalid Quilt lock file")
    if os.name == "nt":
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_BINARY, 0o600)
    else:
        fd = os.open(path.name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=parent_fd)
    stack.callback(os.close, fd)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Invalid Quilt lock file")
    return path, fd


def _acquire(fd: int):
    deadline = time.monotonic() + 2.0
    while True:
        try:
            if os.name == "nt":
                # Windows supports byte-range locks past EOF, including empty files.
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK, errno.EWOULDBLOCK):
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("Another Quilt writer is busy. Please retry.") from exc
            time.sleep(min(0.025, remaining))


@contextmanager
def project_lock(root: Path):
    """Serialize cooperating writers. The OS releases the lock on close or exit."""
    with ExitStack() as stack:
        try:
            path, fd = _open_lock(root.absolute(), stack)
            _acquire(fd)
            if (path.resolve(strict=True) != path or is_link(path)
                    or not os.path.samestat(path.stat(), os.fstat(fd))):
                raise ValueError("Quilt lock path changed while waiting")
        except OSError as exc:
            raise ValueError("Cannot open the local Quilt write lock") from exc
        yield
