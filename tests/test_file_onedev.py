"""scripts/file_onedev.py: custom fields, dedupe, dry-run and failure safety (offline)."""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import file_onedev  # noqa: E402

TOKEN = "test-operator-token-DO-NOT-PRINT"


class FakeAPI:
    """Stands in for file_onedev.api: records requests and simulates OneDev."""

    def __init__(self, *, drop_fields_on_create=(), reject_field_update=False,
                 fail_issue_list=False):
        self.drop_fields_on_create = set(drop_fields_on_create)
        self.reject_field_update = reject_field_update
        self.fail_issue_list = fail_issue_list
        self.issues = []
        self.calls = []
        self.tokens = []
        self.queries = []
        self.next_id = 1001

    def __call__(self, base, token, method, path, payload=None):
        self.calls.append((method, path, payload))
        self.tokens.append(token)
        if method == 'GET' and path == '/~api/projects/2':
            return {'id': 2, 'path': 'CrewCom/crewcom'}
        if method == 'GET' and path.startswith('/~api/issues?'):
            if self.fail_issue_list:
                raise RuntimeError('HTTP 500 simulated')
            parsed = urllib.parse.urlparse(path)
            params = urllib.parse.parse_qs(parsed.query)
            self.queries.append({k: v[0] for k, v in params.items()})
            offset = int(params.get('offset', ['0'])[0])
            count = int(params.get('count', ['100'])[0])
            return [
                {'id': issue['id'], 'projectId': issue['projectId'],
                 'description': issue.get('description') or ''}
                for issue in self.issues[offset:offset + count]
            ]
        if method == 'POST' and path == '/~api/issues':
            issue_id = self.next_id
            self.next_id += 1
            fields = dict(payload.get('fields') or {})
            for key in self.drop_fields_on_create:
                fields.pop(key, None)
            self.issues.append({
                'id': issue_id,
                'projectId': payload.get('projectId'),
                'title': payload.get('title'),
                'description': payload.get('description'),
                'fields': fields,
            })
            return issue_id
        match = re.fullmatch(r'/~api/issues/(\d+)/fields', path)
        if match:
            issue_id = int(match.group(1))
            issue = next(i for i in self.issues if i['id'] == issue_id)
            if method == 'GET':
                return dict(issue['fields'])
            if method == 'POST':
                if not self.reject_field_update:
                    issue['fields'].update(payload or {})
                return ''
        raise AssertionError(f'unexpected API call: {method} {path} {payload!r}')


def write_run(root, findings, persona='anna'):
    folder = Path(root) / persona / 'results' / persona
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'findings.json').write_text(json.dumps({
        'score': 7,
        'issues': findings,
    }, ensure_ascii=False), encoding='utf-8')


def run_cli(fake, run_dir, args=(), env=None):
    argv = ['file_onedev.py', str(run_dir), *args]
    base_env = {'ONEDEV_URL': 'http://onedev.test', 'ONEDEV_TOKEN': TOKEN,
                'ONEDEV_PROJECT_ID': '2'}
    if env:
        base_env.update(env)
        if 'ONEDEV_TOKEN_FILE' in env:
            base_env.pop('ONEDEV_TOKEN', None)
    out = io.StringIO()
    status = 0
    with mock.patch.object(file_onedev, 'api', fake), \
            mock.patch.object(sys, 'argv', argv), \
            mock.patch.dict(os.environ, base_env, clear=True), \
            contextlib.redirect_stdout(out):
        try:
            file_onedev.main()
        except SystemExit as error:
            status = error.code
            if error.code not in (0, None) and not isinstance(error.code, int):
                out.write(str(error.code))
                status = 1
    return status, out.getvalue()


class FileOneDev(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.tmp.name) / 'run-123'
        write_run(self.run_dir, [
            {'title': 'Crash on save', 'severity': 'blocker', 'screen': 'Editor',
             'screens': ['01', '02']},
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_creates_with_severity_status_and_optional_slice(self):
        fake = FakeAPI()
        status, out = run_cli(fake, self.run_dir, args=['--slice', 'S02'])
        self.assertEqual(status, 0)
        self.assertEqual(len(fake.issues), 1)
        payload = [c[2] for c in fake.calls if c[0] == 'POST' and c[1] == '/~api/issues'][0]
        self.assertEqual(payload['title'], '[Tester] anna: Crash on save')
        self.assertEqual(payload['fields'], {
            'Type': 'Bug', 'Priority': 'Critical', 'Severity': 'Critical',
            'Agent Status': 'ready-for-fix', 'Slice': 'S02',
        })
        self.assertEqual(fake.issues[0]['fields'], {
            'Type': 'Bug', 'Priority': 'Critical', 'Severity': 'Critical',
            'Agent Status': 'ready-for-fix', 'Slice': 'S02',
        })
        self.assertIn('filed=1 skipped=0', out)
        self.assertNotIn(TOKEN, out)

    def test_slice_is_omitted_when_not_supplied(self):
        fake = FakeAPI()
        status, out = run_cli(fake, self.run_dir)
        self.assertEqual(status, 0)
        payload = [c[2] for c in fake.calls if c[0] == 'POST' and c[1] == '/~api/issues'][0]
        self.assertNotIn('Slice', payload['fields'])
        self.assertNotIn('Slice', fake.issues[0]['fields'])
        self.assertNotIn('slice=', out)
        self.assertIn('| Critical | ready-for-fix', out)

    def test_cosmetic_severity_maps_to_cosmetic_field_and_minor_priority(self):
        run_dir = Path(self.tmp.name) / 'run-cosmetic'
        write_run(run_dir, [
            {'title': 'Tiny typo', 'severity': 'cosmetic', 'screen': 'Home'},
        ], persona='ben')
        fake = FakeAPI()
        status, _ = run_cli(fake, run_dir)
        self.assertEqual(status, 0)
        payload = [c[2] for c in fake.calls if c[0] == 'POST' and c[1] == '/~api/issues'][0]
        self.assertEqual(payload['fields']['Severity'], 'Cosmetic')
        self.assertEqual(payload['fields']['Priority'], 'Minor')
        self.assertEqual(payload['fields']['Agent Status'], 'ready-for-fix')

    def test_dedupe_scopes_to_project_and_paginates(self):
        # Put the matching marker on the second page of existing issues.
        fake = FakeAPI()
        marker = file_onedev.marker('anna', 'Crash on save')
        for index in range(100):
            fake.issues.append({'id': 5000 + index, 'projectId': 2,
                                'description': f'filler issue {index}', 'fields': {}})
        fake.issues.append({'id': 6000, 'projectId': 2,
                            'description': f'old finding\n\n{marker}', 'fields': {}})
        status, out = run_cli(fake, self.run_dir)
        self.assertEqual(status, 0)
        self.assertEqual([c for c in fake.calls if c[0] == 'POST'], [])
        self.assertEqual(len(fake.queries), 2)
        self.assertEqual(fake.queries[0]['query'], '"Project" is "CrewCom/crewcom"')
        self.assertEqual(fake.queries[0]['offset'], '0')
        self.assertEqual(fake.queries[1]['offset'], '100')
        self.assertIn('filed=0 skipped=1', out)

    def test_second_run_skips_already_filed_finding(self):
        fake = FakeAPI()
        self.assertEqual(run_cli(fake, self.run_dir)[0], 0)
        self.assertEqual(len(fake.issues), 1)
        status, out = run_cli(fake, self.run_dir)
        self.assertEqual(status, 0)
        self.assertEqual(len(fake.issues), 1)
        self.assertIn('filed=0 skipped=1', out)

    def test_dry_run_does_not_post_or_patch(self):
        fake = FakeAPI()
        status, out = run_cli(fake, self.run_dir, args=['--dry-run', '--slice', 'S02'])
        self.assertEqual(status, 0)
        self.assertEqual([c for c in fake.calls if c[0] == 'POST'], [])
        self.assertEqual(fake.issues, [])
        self.assertIn('WOULD FILE [Tester] anna: Crash on save', out)
        self.assertIn('Critical | ready-for-fix | slice=S02', out)

    def test_limit_is_global_and_reported_once(self):
        write_run(self.run_dir, [
            {'title': 'First', 'severity': 'major', 'screen': 'Home'},
            {'title': 'Second', 'severity': 'minor', 'screen': 'Home'},
            {'title': 'Third', 'severity': 'minor', 'screen': 'Home'},
        ], persona='cara')
        fake = FakeAPI()
        status, out = run_cli(fake, self.run_dir, args=['--limit', '1'])
        self.assertEqual(status, 0)
        self.assertEqual(len(fake.issues), 1)
        self.assertEqual(out.count('limit of 1 reached'), 1)
        self.assertIn('filed=1 skipped=0', out)

    def test_fields_are_set_via_fields_endpoint_when_create_ignores_them(self):
        fake = FakeAPI(drop_fields_on_create={'Severity', 'Agent Status'})
        status, out = run_cli(fake, self.run_dir)
        self.assertEqual(status, 0)
        self.assertEqual(fake.issues[0]['fields']['Severity'], 'Critical')
        self.assertEqual(fake.issues[0]['fields']['Agent Status'], 'ready-for-fix')
        field_posts = [c for c in fake.calls
                       if c[0] == 'POST' and '/fields' in c[1]]
        self.assertEqual(field_posts, [(
            'POST', '/~api/issues/1001/fields',
            {'Severity': 'Critical', 'Agent Status': 'ready-for-fix'},
        )])
        self.assertIn('filed=1 skipped=0', out)

    def test_verification_failure_exits_nonzero(self):
        fake = FakeAPI(drop_fields_on_create={'Severity', 'Agent Status'},
                       reject_field_update=True)
        status, out = run_cli(fake, self.run_dir)
        self.assertEqual(status, 1)
        self.assertIn('custom-field verification failed', out)
        self.assertIn('1001', out)
        self.assertNotIn(TOKEN, out)

    def test_token_file_is_used_and_not_printed(self):
        token_file = Path(self.tmp.name) / 'onedev-token'
        token_file.write_text('secret-from-file\n', encoding='utf-8')
        fake = FakeAPI()
        status, out = run_cli(fake, self.run_dir, env={
            'ONEDEV_TOKEN_FILE': str(token_file),
        })
        self.assertEqual(status, 0)
        self.assertIn('secret-from-file', fake.tokens)
        self.assertNotIn('secret-from-file', out)

    def test_missing_token_exits_before_any_filing(self):
        fake = FakeAPI()
        out = io.StringIO()
        with mock.patch.object(file_onedev, 'api', fake), \
                mock.patch.object(sys, 'argv', ['file_onedev.py', str(self.run_dir)]), \
                mock.patch.dict(os.environ, {
                    'ONEDEV_URL': 'http://onedev.test',
                    'ONEDEV_TOKEN_FILE': str(Path(self.tmp.name) / 'missing-token'),
                }, clear=True), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as raised:
                file_onedev.main()
        self.assertNotEqual(raised.exception.code, 0)
        self.assertEqual(fake.calls, [])

    def test_dedupe_read_failure_fails_closed(self):
        fake = FakeAPI(fail_issue_list=True)
        status, out = run_cli(fake, self.run_dir)
        self.assertEqual(status, 1)
        self.assertEqual(fake.issues, [])
        self.assertIn('no findings filed', out)
        self.assertEqual([c for c in fake.calls if c[0] == 'POST'], [])


if __name__ == '__main__':
    unittest.main()
