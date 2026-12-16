"""Post-freeze task receipts. Trust the observer's original fingerprints and clock."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import subprocess
import unicodedata

from .core import ROOT, digest, git_revision, write_json
from .evidence import _loads, canonical
from .scene_contract import project_path
from .task_contract import load_task, validate_task


def utc_stamp(value: str) -> datetime:
    if not isinstance(value, str) or not value.endswith(('Z', '+00:00')):
        raise ValueError('Explicit UTC timestamp required')
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError('UTC timestamp required')
    return stamp


def _release_path(root, name):
    path = project_path(root, name, allow_absolute=True)
    folder = project_path(root, 'workspace/trial')
    if path == folder or not path.is_relative_to(folder) or path.suffix != '.json':
        raise ValueError('Release receipts must be JSON files under workspace/trial/')
    return path


def _git(root, *args):
    try:
        return subprocess.run(['git', '--no-replace-objects', *args], cwd=root, check=True,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Cannot inspect pinned engine commit and task tree') from exc


def _brief(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def _check_tree(root, engine, task, task_sha):
    """Read immutable Git objects, even if the controller has since checked out another revision."""
    if not isinstance(engine, str) or not re.fullmatch('[a-f0-9]{40}', engine):
        raise ValueError('Full pinned engine commit required')
    if _git(root, 'cat-file', '-t', engine).strip() != b'commit':
        raise ValueError('Engine must identify a Git commit')
    committed = datetime.fromtimestamp(int(_git(root, 'show', '-s', '--format=%ct', engine)), timezone.utc)
    tree = _git(root, 'ls-tree', '-rlz', engine, '--', 'benchmarks/tasks/')
    for entry in tree.split(b'\0'):
        if not entry:
            continue
        header, path = entry.split(b'\t', 1)
        mode, kind, oid, size = header.split()
        if kind != b'blob' or mode not in (b'100644', b'100755'):
            raise ValueError('Unexpected alias or submodule in frozen task tree')
        if not path.lower().endswith(b'.json'):
            continue
        if int(size) > 16*1024*1024:
            raise ValueError('Oversized frozen task')
        raw = _git(root, 'cat-file', 'blob', oid.decode('ascii'))
        known = _loads(raw)
        if not isinstance(known.get('brief'), str) or not isinstance(known.get('id'), str):
            raise ValueError('Unrecognizable frozen task')
        if (digest(raw.replace(b'\r\n', b'\n')) == task_sha or task['id'] == known['id']
                or _brief(task['brief']) == _brief(known['brief'])):
            raise ValueError('Task or canonical brief already known to frozen engine')
    return committed


def _record(root, task_data, task_sha, engine, released_utc, not_after_utc):
    task = validate_task(task_data)
    if task['kind'] != 'new_scene' or task['id'] == 'ci_known_wayfinding_composition':
        raise ValueError('Only a new, non-CI composition can be released')
    if not isinstance(task_sha, str) or not re.fullmatch('[a-f0-9]{64}', task_sha):
        raise ValueError('Expected LF-normalized task SHA256')
    committed = _check_tree(root, engine, task, task_sha)
    released = utc_stamp(released_utc)
    if not committed < released <= datetime.now(timezone.utc):
        raise ValueError('Release must follow the frozen commit and cannot be in the future')
    if not_after_utc is not None and released >= utc_stamp(not_after_utc):
        raise ValueError('Release must precede session start')
    return {'schema': 'khosan.heldout-release/1', 'scored': False, 'production_approved': False,
            'engine_commit': engine, 'engine_committed_utc': committed.isoformat(),
            'task_id': task['id'], 'task_sha256': task_sha, 'canonical_task_sha256': digest(canonical(task)),
            'released_utc': released_utc}


def release_task(task: str, engine: str, output: str, root: Path = ROOT) -> dict:
    """Create one unscored receipt from a clean checkout of the requested commit."""
    root = root.resolve(strict=True)
    dest = _release_path(root, output)
    if dest.exists():
        raise FileExistsError('Release receipts are immutable')
    revision = git_revision(root)
    if revision['dirty'] is not False or revision['commit'] != engine:
        raise ValueError('Release requires a clean checkout at the pinned engine commit')
    source = project_path(root, task)
    data = load_task(source, root)
    raw = source.read_bytes()
    if canonical(_loads(raw)) != canonical(data):
        raise ValueError('Task changed during release')
    sha = digest(raw.replace(b'\r\n', b'\n'))
    record = _record(root, data, sha, engine, datetime.now(timezone.utc).isoformat(), None)
    if git_revision(root) != revision or source.read_bytes() != raw:
        raise ValueError('Checkout or task changed during release')
    write_json(dest, record)
    return verify_release(dest, data, sha, engine, root)


def verify_release(path: str | Path, task_data: dict, task_sha: str, engine: str,
                   root: Path = ROOT, not_after_utc: str | None = None) -> dict:
    """Recheck a receipt against caller-observed bytes, parsed task and pinned Git tree."""
    root = root.resolve(strict=True)
    source = _release_path(root, path)
    if not source.is_file() or not 0 < source.stat().st_size <= 16384:
        raise ValueError('Missing or oversized release receipt')
    raw = source.read_bytes()
    record = _loads(raw)
    expected = _record(root, task_data, task_sha, engine, record.get('released_utc'), not_after_utc)
    if canonical(record) != canonical(expected):
        raise ValueError('Release does not match the pinned engine and task')
    return {'release_sha256': digest(raw), 'released_utc': expected['released_utc'],
            'engine_commit': engine, 'task_sha256': task_sha, 'independently_rechecked': True}
