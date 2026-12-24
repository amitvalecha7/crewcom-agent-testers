#!/usr/bin/env python3
"""File collected CrewCom tester findings as OneDev issues.

Run after scripts/collect.sh, from the tester repo root:

    ONEDEV_URL=https://onedev.crewcom.app \
    ONEDEV_TOKEN_FILE=~/.mobile-agent-testers/onedev-token \
    ONEDEV_PROJECT_ID=2 \
    python3 scripts/file_onedev.py runs/<run_id> [--dry-run] [--limit N] [--slice S02]

- Reads runs/<run_id>/*/results/*/findings.json (the layout collect.sh writes).
- Creates one OneDev issue per finding, titled "[Tester] <persona>: <title>",
  with the severity, screen(s), persona and run id in the body and in the
  OneDev custom fields `Severity` and `Agent Status=ready-for-fix`.
- `--slice` (or ONEDEV_SLICE) optionally sets the `Slice` custom field; leave
  it blank when the slice is not unambiguous.
- Verifies the custom fields on each created issue, fixing them via the fields
  endpoint if creation ignored them, and aborts if they still do not stick.
- Skips findings already filed: the body carries a hidden marker, checked
  against the project's existing issues (paginated). If the dedupe read fails,
  no findings are filed.
- The token can come from ONEDEV_TOKEN or a root/operator-only token file
  (ONEDEV_TOKEN_FILE, default ~/.mobile-agent-testers/onedev-token). The token
  is never printed. --dry-run prints what would be filed without network POSTs.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

SEVERITY_TO_ONEDEV = {
    'blocker': 'Critical',
    'critical': 'Critical',
    'sev1': 'Critical',
    'major': 'Major',
    'high': 'Major',
    'sev2': 'Major',
    'minor': 'Minor',
    'medium': 'Minor',
    'low': 'Minor',
    'sev3': 'Minor',
    'cosmetic': 'Cosmetic',
    'trivial': 'Cosmetic',
}
SEVERITY_TO_PRIORITY = {
    'Critical': 'Critical',
    'Major': 'Major',
    'Minor': 'Minor',
    'Cosmetic': 'Minor',
}
READY_FOR_FIX = 'ready-for-fix'
MARKER_RE = re.compile(r'<!-- tester-finding:[0-9a-f]{12} -->')


def onedev_severity(value):
    key = str(value or 'minor').strip().lower()
    return SEVERITY_TO_ONEDEV.get(key, 'Minor')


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
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read().decode()
    except urllib.error.HTTPError as error:
        body = error.read().decode(errors='replace')[:300]
        raise RuntimeError(f'{method} {path} failed: HTTP {error.code} {body}') from None
    except urllib.error.URLError as error:
        raise RuntimeError(f'{method} {path} failed: {error.reason}') from None
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def marker(persona, title):
    digest = hashlib.sha1((persona + '\n' + title).encode()).hexdigest()[:12]
    return f'<!-- tester-finding:{digest} -->'


def load_token():
    token = os.environ.get('ONEDEV_TOKEN', '').strip()
    if token:
        return token
    token_file = os.environ.get('ONEDEV_TOKEN_FILE') or os.path.join(
        os.path.expanduser('~'), '.mobile-agent-testers', 'onedev-token')
    try:
        with open(token_file, encoding='utf-8') as handle:
            token = handle.read().strip()
    except OSError:
        token = ''
    if not token:
        sys.exit('ONEDEV_TOKEN or ONEDEV_TOKEN_FILE must be set (and the token file non-empty)')
    return token


def project_path(base, token, project_id):
    try:
        project = api(base, token, 'GET', f'/~api/projects/{project_id}')
        if isinstance(project, dict) and project.get('path'):
            return str(project['path'])
    except Exception as error:  # noqa: BLE001 - fall back to an unscoped dedupe read with a warning
        print(f'warning: could not read OneDev project {project_id} ({error}); dedupe query is unscoped')
    return None


def fetch_existing_markers(base, token, project_id):
    markers = set()
    path = project_path(base, token, project_id)
    query = f'"Project" is "{path}"' if path else ''
    offset = 0
    count = 100
    while True:
        params = urllib.parse.urlencode({'query': query, 'offset': offset, 'count': count})
        page = api(base, token, 'GET', '/~api/issues?' + params)
        if not isinstance(page, list):
            raise RuntimeError('OneDev issue query did not return a list')
        for issue in page:
            if path and issue.get('projectId') not in (None, project_id):
                continue
            markers.update(MARKER_RE.findall(issue.get('description') or ''))
        if len(page) < count:
            break
        offset += count
    return markers


def ensure_fields(base, token, issue_id, expected):
    fields = api(base, token, 'GET', f'/~api/issues/{issue_id}/fields')
    if not isinstance(fields, dict):
        fields = {}
    missing = {key: value for key, value in expected.items() if fields.get(key) != value}
    if missing:
        api(base, token, 'POST', f'/~api/issues/{issue_id}/fields', missing)
        fields = api(base, token, 'GET', f'/~api/issues/{issue_id}/fields')
        if not isinstance(fields, dict):
            fields = {}
    bad = {key: {'expected': value, 'actual': fields.get(key)}
           for key, value in expected.items() if fields.get(key) != value}
    if bad:
        raise RuntimeError(f'OneDev issue {issue_id} custom fields did not stick: {bad}')
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', help='runs/<run_id> written by scripts/collect.sh')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--limit', type=int, default=50)
    parser.add_argument('--slice', default=os.environ.get('ONEDEV_SLICE') or None,
                        help='optional Slice field value (e.g. S02); omit if unknown')
    args = parser.parse_args()

    base = os.environ.get('ONEDEV_URL', '')
    token = load_token()
    project_id = int(os.environ.get('ONEDEV_PROJECT_ID', '2'))
    if not base:
        sys.exit('ONEDEV_URL must be set')

    files = sorted(glob.glob(os.path.join(args.run_dir, '*', 'results', '*', 'findings.json')))
    if not files:
        sys.exit(f'no findings.json under {args.run_dir}')

    # Fail closed on a dedupe read failure: never risk filing duplicates blindly.
    try:
        existing = fetch_existing_markers(base, token, project_id)
    except Exception as error:  # noqa: BLE001
        sys.exit(f'could not read existing OneDev issues for dedupe ({error}); no findings filed')

    filed = skipped = 0
    limit_reached = False
    run_id = os.path.basename(args.run_dir.rstrip('/'))
    slice_value = (args.slice or '').strip() or None
    for path in files:
        persona = os.path.relpath(path, args.run_dir).split(os.sep)[0]
        try:
            with open(path, encoding='utf-8') as handle:
                data = json.load(handle)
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
                if not limit_reached:
                    print(f'limit of {args.limit} reached')
                    limit_reached = True
                break
            severity = str(finding.get('severity') or 'minor').strip().lower()
            field_severity = onedev_severity(severity)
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
            fields = {
                'Type': 'Bug',
                'Priority': SEVERITY_TO_PRIORITY.get(field_severity, 'Minor'),
                'Severity': field_severity,
                'Agent Status': READY_FOR_FIX,
            }
            if slice_value:
                fields['Slice'] = slice_value
            payload = {
                'projectId': project_id,
                'title': f'[Tester] {persona}: {title}',
                'description': body,
                'fields': fields,
            }
            if args.dry_run:
                print('WOULD FILE', payload['title'], '|', severity, '|', field_severity,
                      '|', READY_FOR_FIX, '| slice=' + (slice_value or '-'))
            else:
                result = api(base, token, 'POST', '/~api/issues', payload)
                issue_id = result.get('id') if isinstance(result, dict) else result
                expected = {
                    'Severity': field_severity,
                    'Agent Status': READY_FOR_FIX,
                }
                if slice_value:
                    expected['Slice'] = slice_value
                try:
                    ensure_fields(base, token, issue_id, expected)
                except Exception as error:  # noqa: BLE001
                    sys.exit(f'filed issue {issue_id} but custom-field verification failed: {error}')
                suffix = f' | slice={slice_value}' if slice_value else ''
                print('filed', payload['title'], '-> OneDev issue id', issue_id,
                      '|', field_severity, '|', READY_FOR_FIX + suffix)
            existing.add(tag)
            filed += 1
        if limit_reached:
            break
    print(f'filed={filed} skipped={skipped}')


if __name__ == '__main__':
    main()
