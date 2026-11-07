import os
import stat
import shutil
import tempfile
from pathlib import Path
from io import IOBase, BufferedReader
from typing import Any, List


class InvalidObjectKey(ValueError):
    pass


def _object_path(bucket: str, key: str, *, allow_root: bool = False) -> str:
    if (not isinstance(key, str) or (not key and not allow_root)
            or key.startswith("/") or "\\" in key or "\x00" in key
            or ".." in key.split("/")):
        raise InvalidObjectKey("Invalid file reference")
    try:
        root = Path(bucket).resolve()
        target = (root / key).resolve()
        if ((target == root and not allow_root)
                or (target != root and root not in target.parents)):
            raise InvalidObjectKey("Invalid file reference")
    except (OSError, RuntimeError, ValueError):
        raise InvalidObjectKey("Invalid file reference")
    # Validate the resolved target but preserve unlink's symlink semantics.
    return os.path.join(str(root), key)


class S3Object:

    def __init__(self, key: str, size: int) -> None:
        self.key = key
        self.size = size


def s3_size(bucket: str, key: str) -> int:
    return os.path.getsize(_object_path(bucket, key))


def s3_list(bucket: str, prefix: str) -> List[S3Object]:
    root = str(Path(bucket).resolve())
    base = _object_path(root, prefix, allow_root=True)
    wanted = os.path.relpath(base, root)
    if wanted == ".":
        wanted = ""
    elif prefix.endswith("/"):
        wanted += "/"
    start = root if not wanted else (base if prefix.endswith("/") else os.path.dirname(base))
    result = []
    for directory, names, files in os.walk(start, followlinks=False):
        kept = []
        for name in names:
            path = os.path.join(directory, name)
            relative = os.path.relpath(path, root) + "/"
            if (not name.startswith(".") and not os.path.islink(path)
                    and (relative.startswith(wanted) or wanted.startswith(relative))):
                kept.append(name)
        names[:] = kept
        for name in files:
            if name.startswith("."):
                continue
            filename = os.path.join(directory, name)
            key = os.path.relpath(filename, root)
            if not key.startswith(wanted):
                continue
            try:
                path = _object_path(root, key)
                info = os.stat(path)
            except (InvalidObjectKey, FileNotFoundError):
                continue
            if stat.S_ISREG(info.st_mode):
                result.append(S3Object(key=key, size=info.st_size))
    return sorted(result, key=lambda item: item.key)


def s3_delete(bucket: str, key: str) -> None:
    os.unlink(_object_path(bucket, key))

    # don't prune empty directories as this causes a race condition when files are written / deleted at the same time
    # path = os.path.dirname(key)
    # while path:
    #    fullpath = os.path.join(bucket, path)
    #    if not len(os.listdir(fullpath)):
    #        os.rmdir(fullpath)
    #    path = os.path.dirname(path)


# These namespaces cross database, Celery and asynchronous MTA boundaries.
# No age or instantaneous database-reference check proves their consumers done.
# Keep them until a separate ownership/completion protocol permits reclamation.
SEND_FILE_NAMESPACES = frozenset({
    "lists", "templates", "sessend", "sphtml", "smtphtml", "elhtml", "mghtml",
})


def s3_delete_all(bucket: str, before_ts: float, *, dry_run: bool = False,
                  limit: int = 10000) -> dict:
    """Bounded legacy age cleanup, excluding every supported send-file namespace.

    Report partial inventories explicitly; protected is not synonymous with
    currently referenced. Direct consumer-owned s3_delete calls are unchanged.
    """
    if not 1 <= limit <= 1000000:
        raise ValueError("limit must be between 1 and 1000000")
    result = {"scanned": 0, "protected": 0, "protected_bytes": 0,
              "old_candidates": 0, "deleted": 0, "errors": 0,
              "truncated": False, "dry_run": dry_run}
    if os.path.islink(bucket) or not os.path.isdir(bucket):
        result["errors"] += 1
        return result
    visited = 0

    def onerror(_error):
        result["errors"] += 1

    for root, _, files in os.walk(bucket, followlinks=False, onerror=onerror):
        visited += 1
        if visited > limit:
            result["truncated"] = True
            break
        for file in files:
            if result["scanned"] >= limit:
                result["truncated"] = True
                return result
            result["scanned"] += 1
            path = os.path.join(root, file)
            namespace = os.path.relpath(path, bucket).split(os.sep)[0]
            try:
                info = os.lstat(path)
                if not stat.S_ISREG(info.st_mode):
                    continue
                if namespace in SEND_FILE_NAMESPACES:
                    result["protected"] += 1
                    result["protected_bytes"] += info.st_size
                    continue
                if info.st_mtime < before_ts:
                    result["old_candidates"] += 1
                    if not dry_run:
                        os.unlink(path)
                        result["deleted"] += 1
            except FileNotFoundError:
                # A consumer may have completed and removed its own file.
                continue
            except OSError:
                result["errors"] += 1
    return result


def s3_write(bucket: str, key: str, data: bytes) -> None:
    topath = _object_path(bucket, key)
    fd, temppath = tempfile.mkstemp()

    f = os.fdopen(fd, "w+b")
    f.write(data)
    f.close()

    os.makedirs(os.path.dirname(topath), exist_ok=True)
    shutil.move(temppath, topath)
    os.chmod(topath, 0o644)


def s3_read(bucket: str, key: str) -> bytes:
    with open(_object_path(bucket, key), "rb") as stream:
        return stream.read()


def s3_open_write(bucket: str, key: str) -> IOBase:
    return open(_object_path(bucket, key), "wb")


def s3_read_range(bucket: str, key: str, start: int, length: int) -> bytes:
    fp = open(_object_path(bucket, key), "rb")
    fp.seek(start, 0)
    data = fp.read(length)
    fp.close()
    return data


def s3_write_stream(bucket: str, key: str, stream: Any) -> None:
    topath = _object_path(bucket, key)
    fd, temppath = tempfile.mkstemp()
    f = os.fdopen(fd, "w+b")
    shutil.copyfileobj(stream, f)
    f.close()

    os.makedirs(os.path.dirname(topath), exist_ok=True)
    shutil.move(temppath, topath)
    os.chmod(topath, 0o644)


def s3_read_stream(bucket: str, key: str) -> BufferedReader:
    return open(_object_path(bucket, key), "rb")


def s3_copy(frombucket: str, fromkey: str, tobucket: str, tokey: str) -> None:
    frompath = _object_path(frombucket, fromkey)
    topath = _object_path(tobucket, tokey)
    os.makedirs(os.path.dirname(topath), exist_ok=True)
    shutil.copy(frompath, topath)
