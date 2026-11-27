#!/usr/bin/env python3
"""Publish a static live preview built by the existing Image2Scene CITY10 emitter.
Does not capture frames, run FFmpeg, create video/GIF, or publish source footage.
"""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from build import build
HERE=Path(__file__).resolve().parent

def build_preview(output: Path):
    if output.exists():
        raise FileExistsError('Refusing to mix preview revisions: output already exists')
    with tempfile.TemporaryDirectory(prefix='city10-preview-') as temp:
        generated=Path(temp)/'engine'
        receipt=build(generated)
        output.mkdir(parents=True)
        for source in (HERE/'preview').iterdir():
            if source.is_file(): shutil.copy2(source,output/source.name)
        html=(generated/'city10.html').read_text(encoding='utf8')
        bridge='<script>window.__CITY10_ERROR__=null;window.addEventListener("error",e=>window.__CITY10_ERROR__=e.message);window.addEventListener("unhandledrejection",e=>window.__CITY10_ERROR__=String(e.reason));</script>\n'
        anchor='<script type="module">'
        if html.count(anchor)!=1: raise ValueError('Unexpected emitter module structure')
        html=html.replace(anchor,bridge+anchor,1)
        (output/'city10.html').write_text(html,encoding='utf8')
        receipt.update({'delivery':'live_browser_preview','video_exported':False,'gif_used':False,
                        'preview_html_sha256':hashlib.sha256(html.encode()).hexdigest()})
        (output/'build_receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf8')
        (output/'robots.txt').write_text('User-agent: *\nDisallow: /\n',encoding='utf8')
        return receipt
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build_preview(args.output.resolve()),indent=2))
