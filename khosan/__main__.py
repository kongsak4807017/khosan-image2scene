"""Bounded A/B interface; unsupported production actions fail closed."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from . import core


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='KHOSAN Image2Scene Agent Kit A/B — training and onboarding, not production approval')
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('doctor',help='Read-only dependency/revision/owner-asset diagnosis')
    sub.add_parser('docs-check',help='Check active routes and superseded commands')
    t = sub.add_parser('test',help='Explicit portable/all root suite; excluded owner tests remain NOT_RUN')
    t.add_argument('--profile',choices=['portable','all'],default='portable')
    k = sub.add_parser('knowledge',help='Small task routes or tracked reference inventory')
    k.add_argument('--route',choices=['onboarding','owner-r11','curved-wood','fibre-shadows','art-review','research'])
    k.add_argument('--output',help='Optional new JSON below workspace/runs/')
    a = sub.add_parser('assets',help='Check exact owner asset bytes; never downloads private assets')
    a.add_argument('--pack',choices=['joni-r11-owner'],default='joni-r11-owner')
    d = sub.add_parser('demo',help='Build authored portable training lodge with existing R11 shader modules')
    d.add_argument('--run',required=True,help='New directory below workspace/runs/')
    v = sub.add_parser('verify',help='Source-bound native browser training smoke; no hardware benchmark')
    v.add_argument('--run',required=True)
    v.add_argument('--browser',choices=['chromium','chrome','msedge'],default='chromium')
    args = p.parse_args(argv)
    try:
        code = 0
        if args.command == 'doctor':
            result = core.doctor()
            code = 0 if result['starter_build_ready'] else 2
        elif args.command == 'test':
            from .test_profiles import run
            result = run(args.profile)
            code = 0 if result['technical_pass'] else 2
        elif args.command == 'docs-check':
            result = core.check_docs()
            code = 0 if not result['errors'] else 2
        elif args.command == 'knowledge':
            result = core.knowledge(route=args.route)
            if args.output:
                output = core.confined(core.ROOT,args.output)
                if not output.is_relative_to(core.ROOT/'workspace/runs'):
                    raise ValueError('Knowledge output must be below workspace/runs/')
                core.write_json(output,result)
        elif args.command == 'assets':
            result = core.check_assets(core.ROOT,core.read_json(core.ROOT/'assets/packs'/f'{args.pack}.json'))
            code = 0 if result['ready'] else 2
        elif args.command == 'demo':
            from .starter import build
            result = build(args.run)
        else:
            from .verify import verify
            result = verify(args.run,browser=args.browser)
            code = 0 if result['technical_pass'] else 2
        print(json.dumps(result,ensure_ascii=True,indent=2,allow_nan=False))
        return code
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        print(json.dumps({'status':'BLOCKED','error':str(exc),'production_approved':False},ensure_ascii=True))
        return 2

if __name__ == '__main__':
    sys.exit(main())
