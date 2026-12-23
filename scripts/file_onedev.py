#!/usr/bin/env python3
"""File collected CrewCom tester findings as OneDev issues.

Run after scripts/collect.sh, from the tester repo root:

    ONEDEV_URL=https://onedev.crewcom.app \
    ONEDEV_TOKEN=<personal access token> \
    ONEDEV_PROJECT_ID=2 \
    python3 scripts/file_onedev.py runs/<run_id> [--dry-run] [--limit N]

- Reads runs/<run_id>/*/results/*/findings.json (the layout collect.sh writes).
- Creates one OneDev issue per finding, titled "[Tester] <persona>: <title>",
  with the severity, screen(s), persona and run id in the body.
- Skips findings already filed (the body carries a hidden marker, checked
  against the existing issues of the project).
- Never prints the token. --dry-run only prints what would be filed.
"""
import argparse
import glob
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

SEVERITY_TO_PRIORITY = {
    'blocker': 'Critical',
    'major': 'Major',
    'minor': 'Minor',
    'cosmetic': 'Minor',
}


def api(base, token, method, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        base.rstrip('/') + path,
        data=data,
        method=method,
        headers={
            'Authorization': 'Bearer ' + token,
            'Accept': 'application/json',
            'Content-Type': 'application/json',
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read().decode()
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def marker(persona, title):
    digest = hashlib.sha1((persona + '\n' + title).encode()).hexdigest()[:12]
    return f'<!-- tester-finding:{digest} -->'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', help='runs/<run_id> written by scripts/collect.sh')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--limit', type=int, default=50)
    args = parser.parse_args()

    base = os.environ.get('ONEDEV_URL', '')
    token = os.environ.get('ONEDEV_TOKEN', '')
    project_id = int(os.environ.get('ONEDEV_PROJECT_ID', '2'))
    if not base or not token:
        sys.exit('ONEDEV_URL and ONEDEV_TOKEN must be set')

    files = sorted(glob.glob(os.path.join(args.run_dir, '*', 'results', '*', 'findings.json')))
    if not files:
        sys.exit(f'no findings.json under {args.run_dir}')

    existing = set()
    try:
        issues = api(base, token, 'GET', '/~api/issues?query=&offset=0&count=1000')
        for issue in issues:
            for line in (issue.get('description') or '').splitlines():
                if line.startswith('<!-- tester-finding:'):
                    existing.add(line.strip())
    except Exception as error:  # noqa: BLE001 - a filing run must not fail on the dedupe read
        print(f'warning: could not read existing issues ({error}); duplicates are possible')

    filed = skipped = 0
    run_id = os.path.basename(args.run_dir.rstrip('/'))
    for path in files:
        persona = os.path.relpath(path, args.run_dir).split(os.sep)[0]
        try:
            data = json.load(open(path))
        except Exception as error:  # noqa: BLE001
            print(f'skip unreadable {path}: {error}')
            continue
        for finding in data.get('issues') or []:
            title = (finding.get('title') or 'untitled').strip()
            tag = marker(persona, title)
            if tag in existing:
                skipped += 1
                continue
            if filed >= args.limit:
                print(f'limit of {args.limit} reached')
                break
            severity = (finding.get('severity') or 'minor').lower()
            body = '\n'.join([
                f'**Filed from the CrewCom tester fleet** - persona `{persona}`, run `{run_id}`',
                '',
                f'- Severity: {severity}',
                f'- Screen: {finding.get("screen") or ""}',
                f'- Screens: {", ".join(finding.get("screens") or [])}',
                f'- Tester score for this persona: {data.get("score")}',
                '',
                'The full report and numbered screenshots are in the run folder.',
                '',
                tag,
            ])
            payload = {
                'projectId': project_id,
                'title': f'[Tester] {persona}: {title}',
                'description': body,
                'fields': {
                    'Type': 'Bug',
                    'Priority': SEVERITY_TO_PRIORITY.get(severity, 'Minor'),
                },
            }
            if args.dry_run:
                print('WOULD FILE', payload['title'], '|', severity)
            else:
                result = api(base, token, 'POST', '/~api/issues', payload)
                print('filed', payload['title'], '-> OneDev issue id', result)
            existing.add(tag)
            filed += 1
    print(f'filed={filed} skipped={skipped}')


if __name__ == '__main__':
    main()
