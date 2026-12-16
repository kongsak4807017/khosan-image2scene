"""Read-only diagnostics and knowledge routing; no renderer/package imports at startup."""
from __future__ import annotations
import hashlib
import importlib.metadata
import json
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def confined(root: Path, name: str | Path) -> Path:
    raw = str(name)
    win = PureWindowsPath(raw)
    rel = Path(raw.replace('\\', '/'))
    if not raw or rel.is_absolute() or win.drive or '..' in rel.parts:
        raise ValueError('Use a nonempty project-relative path without traversal')
    root = root.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Path or symlink escaped checkout')
    return path


def new_run(root: Path, name: str | Path) -> Path:
    path = confined(root, name)
    parent = confined(root, 'workspace/runs')
    if path == parent or not path.is_relative_to(parent):
        raise ValueError('New output must be below workspace/runs/')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir(exist_ok=False)
    return path


def read_json(path: Path) -> dict:
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON key: '+key)
            result[key] = value
        return result
    def invalid(value):
        raise ValueError('Nonfinite JSON constant: '+value)
    if path.stat().st_size > 16*1024*1024:
        raise ValueError('Manifest exceeds size budget')
    result = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(result, dict):
        raise ValueError('Expected a JSON object')
    return result


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def check_assets(root: Path, manifest: dict) -> dict:
    if manifest.get('schema') != 'khosan.asset-pack/1' or not isinstance(manifest.get('files'), list) or not manifest['files']:
        raise ValueError('Invalid asset manifest or empty file list')
    missing, mismatch, verified, seen = [], [], [], set()
    for item in manifest['files']:
        if not isinstance(item, dict):
            raise ValueError('Invalid manifest entry')
        name, expected = item.get('path'), item.get('sha256')
        if not isinstance(name,str) or not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('Manifest requires a relative path and exact SHA256')
        if name in seen:
            raise ValueError('Duplicate asset path')
        seen.add(name)
        file = confined(root, name)
        if not file.is_file():
            missing.append(name)
        elif file.stat().st_size > 64*1024*1024:
            raise ValueError('Asset exceeds bounded verification size')
        else:
            raw = file.read_bytes()
            if item.get('digest_mode') == 'lf-text':
                raw = raw.replace(b'\r\n', b'\n')
            elif item.get('digest_mode', 'bytes') != 'bytes':
                raise ValueError('Unknown digest mode')
            (verified if digest(raw) == expected else mismatch).append(name)
    return {'pack': manifest.get('id'), 'ready': not missing and not mismatch,
            'status': 'FILES_MATCH_INSPECTION_REQUIRED' if not missing and not mismatch else 'BLOCKED_MISSING_OR_CHANGED_ASSETS',
            'verified': verified, 'missing': missing, 'mismatch': mismatch,
            'scope': manifest.get('scope', 'manifest_files_only'),
            'production_approved': False, 'rights_verified': False}


def installed_versions(root: Path) -> dict:
    result = {}
    for line in (root/'requirements-agentkit.lock').read_text(encoding='utf8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, required = line.strip().split('==',1)
        try:
            actual = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            actual = None
        result[name] = {'required':required, 'installed':actual, 'matches':actual == required}
    return result


def git_revision(root: Path) -> dict:
    if not shutil.which('git'):
        return {'commit':None, 'dirty':None}
    def run(args):
        p = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True,
                           encoding='utf8', errors='replace', timeout=10)
        return p.stdout.strip() if p.returncode == 0 else None
    status = run(['status','--porcelain','--untracked-files=normal'])
    return {'commit':run(['rev-parse','HEAD']), 'branch':run(['branch','--show-current']),
            'dirty': bool(status) if status is not None else None}


def doctor(root: Path = ROOT) -> dict:
    """No installation, downloads, browser launch or owner file modification."""
    versions = installed_versions(root)
    node = shutil.which('node')
    python_ok = sys.version_info[:2] == (3,12)
    owner = check_assets(root, read_json(root/'assets/packs/joni-r11-owner.json'))
    return {'schema':'khosan.doctor/1', 'python':platform.python_version(),
            'python_supported':python_ok, 'system':platform.system(), 'machine':platform.machine(),
            'revision':git_revision(root), 'dependencies':versions,
            'node_path':node, 'starter_build_ready':python_ok and all(v['matches'] for v in versions.values()) and bool(node),
            'browser': 'NOT_PROBED_RUN_VERIFY_TO_TEST_WEBGL', 'hardware_benchmark':'NOT_RUN',
            'owner_assets':owner, 'production_approved':False,
            'next_step':'Follow START_HERE.md; missing owner assets do not block the training demo.'}


def check_docs(root: Path = ROOT) -> dict:
    registry = read_json(root/'knowledge/routes.json')
    errors = []
    for name in registry['active_entrypoints'] + registry['required_files']:
        if not confined(root,name).is_file():
            errors.append('Missing documented file: '+name)
    forbidden = ('tools.weave_r9_harness --mode build', 'call Oriverse', 'invoke Oriverse editor')
    for name in registry['active_entrypoints']:
        file = confined(root,name)
        if not file.is_file():
            continue
        text = file.read_text(encoding='utf8')
        if len(text.encode('utf8')) > 14000:
            errors.append('Entrypoint exceeds 14KB context budget: '+name)
        for token in forbidden:
            if token in text and not ('DO NOT '+token in text):
                errors.append('Superseded operational instruction: '+name+': '+token)
    for name in ('CLAUDE.md','GEMINI.md','.github/copilot-instructions.md'):
        file = root/name
        if file.is_file() and 'AGENTS.md' not in file.read_text(encoding='utf8'):
            errors.append('Adapter must route to AGENTS.md: '+name)
    for route, items in registry['routes'].items():
        for name in items:
            if not confined(root,name).is_file():
                errors.append('Broken route '+route+': '+name)
    return {'schema':'khosan.docs-check/1','status':'PASS' if not errors else 'FAIL', 'errors':errors,
            'scope':'Active routing, paths, explicit retired commands and size; NOT semantic proof of all historical text.'}


def knowledge(root: Path = ROOT, route: str | None = None) -> dict:
    registry = read_json(root/'knowledge/routes.json')
    if route:
        if route not in registry['routes']:
            raise ValueError('Unknown route: '+route)
        return {'route':route,'read':registry['routes'][route], 'authority':'AGENTS.md',
                'do_not_bulk_load':['research/','qa_runs/','generated HTML','owner media']}
    # Git-indexed text only: never read private media, secrets, outputs or arbitrary home files.
    p = subprocess.run(['git','ls-files','-z'],cwd=root,capture_output=True,timeout=15,check=True)
    rows, groups, candidates = [], {}, []
    for name in p.stdout.decode('utf8').split('\0'):
        if not name or not name.endswith(('.md','.txt')):
            continue
        if not (name.startswith(('docs/','.agents/','research/','qa_runs/','rag_library/')) or '/' not in name):
            continue
        file = confined(root,name)
        if not file.is_file() or file.stat().st_size > 1024*1024:
            continue
        raw = file.read_bytes().replace(b'\r\n',b'\n')
        sha = digest(raw)
        active = name in registry['active_entrypoints'] or name.startswith('docs/agentkit/')
        label = 'ACTIVE' if active else 'REFERENCE_ONLY'
        rows.append({'path':name,'sha256_lf':sha,'bytes':len(raw),'authority':label})
        groups.setdefault(sha,[]).append(name)
        text = raw.decode('utf8',errors='replace')
        if not active and any(x in text for x in ('Oriverse Editor','Oriverse editor','tools.weave_r9_harness')):
            candidates.append({'path':name,'finding':'LEGACY_WORKFLOW_MENTION_REVIEW_SCOPE','authority':'REFERENCE_ONLY'})
    return {'schema':'khosan.knowledge-index/1','files':rows,
            'exact_duplicate_groups':[v for v in groups.values() if len(v)>1],
            'legacy_instruction_candidates':candidates, 'files_deleted':0,
            'semantic_conflicts_fully_resolved':False,
            'note':'Deterministic inventory and review queue; historical knowledge is preserved, not automatically promoted to current policy.'}
