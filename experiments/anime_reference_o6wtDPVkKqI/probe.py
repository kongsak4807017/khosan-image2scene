#!/usr/bin/env python3
"""Bounded, unauthenticated intake of the user-specified YouTube reference.

This is NOT an anime renderer. It never downloads audio, uses cookies, bypasses
login/region restrictions, or claims that extracted frames were visually reviewed.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import platform
import re
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

VIDEO_ID = 'o6wtDPVkKqI'
URL = 'https://www.youtube.com/watch?v=' + VIDEO_ID
SOURCE_URL = 'https://youtu.be/o6wtDPVkKqI?si=48pCGoaxYb152khZ'

def canonical_url(value: str) -> str:
    p = urlsplit(value)
    if p.scheme != 'https' or p.username or p.password or p.port:
        raise ValueError('Only the exact public HTTPS reference is accepted')
    if p.hostname == 'youtu.be':
        found = p.path.removeprefix('/')
    elif p.hostname in ('youtube.com', 'www.youtube.com') and p.path == '/watch':
        values = parse_qs(p.query).get('v', [])
        found = values[0] if len(values) == 1 else ''
    else:
        raise ValueError('Unapproved source host or path')
    if found != VIDEO_ID:
        raise ValueError('This experiment accepts only the supplied video ID')
    return URL

def safe_error(message: str) -> str:
    message = re.sub(r'https?://\S+', '<remote-url>', str(message))
    message = re.sub(r'\x1b\[[0-9;]*m', '', message)
    message = ''.join(c for c in message if c.isprintable() or c == '\n')
    return message[-1400:]

def classify_error(message: str) -> str:
    s = message.lower()
    if any(x in s for x in ('sign in', 'not a bot', 'login', 'private video', 'not available in your country', 'geo-restrict', 'age-restrict')):
        return 'SOURCE_ACCESS_BLOCKED'
    if '429' in s or 'too many requests' in s:
        return 'SOURCE_RATE_LIMITED'
    if 'unavailable' in s or 'removed' in s:
        return 'SOURCE_UNAVAILABLE'
    if 'timed out' in s or 'timeout' in s:
        return 'SOURCE_TIMEOUT'
    return 'SOURCE_PROBE_FAILED'

def initial_report() -> dict:
    return {
        'schema': 'khosan.reference-intake/1', 'source_url': SOURCE_URL,
        'canonical_url': URL, 'video_id': VIDEO_ID, 'status': 'NOT_RUN',
        'target_duration_s': 10, 'probe_range_s': [0,10],
        'selected_source_range_s': None,
        'range_note': 'First ten seconds are an intake sample, NOT an approved scene selection.',
        'rights_status': 'THIRD_PARTY_REFERENCE_NOT_CLEARED_FOR_REPUBLICATION',
        'source_frames_available': False, 'visual_reviewed': False,
        'anime_rendered': False, 'production_ready': False,
        'source_audio_downloaded': False,
        'raw_source_in_artifact': False,
        'policy': 'No cookies, login, proxies or access-control bypass. Stop on access failure.',
        'started_at': datetime.now(timezone.utc).isoformat(),
        'commit': os.environ.get('SOURCE_COMMIT', os.environ.get('GITHUB_SHA')),
        'run_id': os.environ.get('GITHUB_RUN_ID'),
        'runtime': {'python': platform.python_version(), 'os': platform.platform()},
        'errors': [], 'frames': []}

def run(args: list[str], timeout: int = 60) -> str:
    """Kill the entire subprocess group on timeout, including child downloaders."""
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise RuntimeError(f'Command timed out after {timeout}s') from None
    if process.returncode:
        raise RuntimeError(safe_error(stderr or stdout or f'exit code {process.returncode}'))
    return stdout

def base_command(executable: str) -> list[str]:
    return [sys.executable, executable, '--ignore-config', '--no-playlist',
            '--no-progress', '--no-cache-dir', '--socket-timeout', '12',
            '--retries', '0', '--extractor-retries', '0', '--fragment-retries', '0',
            '--js-runtimes', 'node']

def download_command(executable: str, directory: Path) -> list[str]:
    return base_command(executable) + [
        '--format', 'bestvideo[height<=480][ext=mp4]/bestvideo[height<=480]',
        '--max-filesize', '60M', '--output', str(directory/'source.%(ext)s'), URL]

def validate_metadata(raw: dict) -> dict:
    duration = raw.get('duration')
    if raw.get('id') != VIDEO_ID or type(duration) not in (int,float) or not math.isfinite(duration) or not 10 <= duration <= 600 or raw.get('is_live'):
        raise ValueError('Wrong identity, nonfinite duration, live video, or source outside 10..600s bound')
    # Do not persist media tokens, signed URLs, comments, lyrics or descriptions.
    fields = ('id','title','channel','channel_id','uploader','duration','upload_date','availability','license','width','height','fps')
    result = {k: raw[k] for k in fields if k in raw and isinstance(raw[k],(str,int,float,bool,type(None)))}
    return result

def extract_frames(source: Path, directory: Path) -> list[dict]:
    directory.mkdir(parents=True, exist_ok=False)
    run(['ffmpeg','-nostdin','-v','error','-i',str(source),'-t','10','-an','-sn','-dn',
         '-vf','fps=2,scale=640:-2','-frames:v','20','-q:v','3',str(directory/'frame_%03d.jpg')],60)
    paths = sorted(directory.glob('frame_*.jpg'))
    if len(paths) != 20 or any(p.stat().st_size < 100 for p in paths):
        raise RuntimeError('Incomplete source-frame extraction; expected 20 JPEGs')
    return [{'path':'frames/'+p.name, 'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
             'nominal_source_time_s':i/2, 'sample_interval_s':0.5} for i,p in enumerate(paths)]

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--yt-dlp', required=True, help='Path to the SHA256-verified official zipapp')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)  # No accidental reuse of stale output.
    report = initial_report()
    canonical_url(SOURCE_URL)
    try:
        endpoint = 'https://www.youtube.com/oembed?' + urlencode({'url':URL,'format':'json'})
        try:
            with urlopen(Request(endpoint,headers={'User-Agent':'KHOSAN-reference-probe/1'}),timeout=15) as response:
                data = json.loads(response.read(100000))
            report['oembed'] = {k:data[k] for k in ('title','author_name','author_url','provider_name') if k in data}
        except Exception as exc:
            report['errors'].append({'stage':'oembed','message':safe_error(exc)})
        report['yt_dlp_version'] = run([sys.executable,args.yt_dlp,'--version'],15).strip()
        report['stage'] = 'source_metadata'
        raw = json.loads(run(base_command(args.yt_dlp) + ['--skip-download','--dump-single-json',URL],75))
        report['metadata'] = validate_metadata(raw)
        report['stage'] = 'source_video'
        with tempfile.TemporaryDirectory(prefix='khosan-reference-') as tmp:
            directory = Path(tmp)
            run(download_command(args.yt_dlp,directory),120)
            paths = [p for p in directory.glob('source.*') if p.suffix in ('.mp4','.webm','.mkv')]
            if len(paths) != 1 or paths[0].stat().st_size > 60*1024*1024:
                raise RuntimeError('Expected exactly one bounded video-only source')
            source = paths[0]
            report['source_video_sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
            report['stage'] = 'decode_frames'
            report['frames'] = extract_frames(source,out/'frames')
        report['source_frames_available'] = True
        report['status'] = 'SOURCE_FRAMES_READY_PENDING_VISUAL_REVIEW'
        return_code = 0
    except Exception as exc:
        message = safe_error(exc)
        report['status'] = classify_error(message)
        report['errors'].append({'stage':report.get('stage','setup'),'message':message})
        return_code = 2
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    text = json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)
    (out/'report.json').write_text(text+'\n',encoding='utf8')
    # JSON stays escaped in logs, preventing untrusted titles from injecting commands.
    print(json.dumps(report,ensure_ascii=True,allow_nan=False))
    return return_code

if __name__ == '__main__':
    raise SystemExit(main())
