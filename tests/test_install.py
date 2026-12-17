#!/usr/bin/env python3
"""Run the packaged installer against fake CLIs, with the real Secret helper."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "charts/konduo/scripts/install.sh"
FAKE = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
root = pathlib.Path(os.environ['FAKE_CLUSTER'])
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with (root / 'calls').open('a') as log:
    log.write(json.dumps([tool, *args]) + '\n')
def fail():
    print('PRIVATE-DO-NOT-PRINT', file=sys.stderr)
    sys.exit(1)
if tool == 'helm':
    if os.environ.get('FAIL') == args[0]: fail()
    if args[0] == 'list':
        print(json.dumps([{'status': os.environ.get('STATUS', 'deployed')}] if (root / 'release').exists() else []))
    if args[0] == 'install': (root / 'release').touch()
    sys.exit(0)
cmd = args[5:]
if cmd[:2] == ['get', 'namespace']:
    if os.environ.get('FAIL') == 'namespace-lookup': fail()
    if (root / 'namespace').exists(): print('namespace/fixture')
    elif '--ignore-not-found' not in cmd: fail()
elif cmd[:2] == ['create', 'namespace']:
    if os.environ.get('FAIL') == 'namespace-create': fail()
    (root / 'namespace').touch()
    if os.environ.get('RACE'): fail()
elif cmd[:2] == ['get', 'pvc']:
    print(json.dumps({'items': [{}] if os.environ.get('PVC') else []}))
elif cmd[:2] == ['get', 'secret']:
    if os.environ.get('FAIL') == 'secret': fail()
elif cmd == ['create', '-f', '-']:
    obj = json.load(sys.stdin)
    assert obj['kind'] == 'Secret'
else: fail()
'''


class InstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="konduo-install-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'stage'
        self.root.mkdir()
        for tool in ("helm", "kubectl"):
            path = self.root / tool
            path.write_text(FAKE)
            path.chmod(0o755)
        self.env = {**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
                    "HELM": str(self.root / "helm"), "FAKE_CLUSTER": str(self.root), "PWD": str(self.root)}

    def run_install(self, *args, success=True):
        result = subprocess.run(["sh", str(SCRIPT), *args], env=self.env, cwd=self.root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        self.assertNotIn("PRIVATE-DO-NOT-PRINT", result.stdout + result.stderr)
        return result

    def calls(self):
        path = self.root / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_missing_namespace_created_before_secrets_and_install(self):
        self.run_install()
        calls = self.calls()
        create = next(i for i, c in enumerate(calls) if c[6:8] == ['create', 'namespace'])
        secret = next(i for i, c in enumerate(calls) if c[6:9] == ['create', '-f', '-'])
        install = next(i for i, c in enumerate(calls) if c[:2] == ['helm', 'install'])
        self.assertLess(create, secret)
        self.assertLess(secret, install)
        self.assertIn('--wait-for-jobs', calls[install])
        for call in calls:
            self.assertIn('default', call)
            self.assertIn(self.root.name + '-konduo', call)

    def test_existing_namespace_not_created_and_explicit_target_used(self):
        (self.root / 'namespace').touch()
        self.run_install('--context', 'stage', '--namespace', 'chosen', '--release', 'sample')
        for call in self.calls():
            self.assertIn('stage', call)
            self.assertIn('chosen', call)
            self.assertNotEqual(call[6:8], ['create', 'namespace'])

    def test_reexecution_preserves_release_and_secrets(self):
        self.run_install()
        (self.root / 'calls').unlink()
        self.run_install()
        self.assertFalse(any('create' in c or 'install' in c for c in self.calls()))

    def test_dry_run_only_renders(self):
        result = self.run_install('--dry-run')
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.calls()[0][:2], ['helm', 'template'])
        self.assertIn("Using the chart's default Community images", result.stdout)
        self.assertIn('Use Helm directly for upgrades', result.stdout)

    def test_namespace_lookup_failure_does_not_create(self):
        self.env['FAIL'] = 'namespace-lookup'
        self.run_install(success=False)
        self.assertFalse(any('create' in c for c in self.calls()))

    def test_namespace_creation_failure_stops_before_secrets(self):
        self.env['FAIL'] = 'namespace-create'
        self.run_install(success=False)
        self.assertFalse(any('secret' in c or 'install' in c for c in self.calls()))

    def test_concurrent_namespace_creation_is_reused(self):
        self.env['RACE'] = '1'
        self.run_install()
        self.assertTrue((self.root / 'release').exists())

    def test_existing_pvc_without_release_stops_before_secret_generation(self):
        (self.root / 'namespace').touch()
        self.env['PVC'] = '1'
        self.run_install(success=False)
        self.assertFalse(any('create' in c for c in self.calls()))

    def test_failed_existing_release_is_not_overwritten(self):
        (self.root / 'namespace').touch()
        (self.root / 'release').touch()
        self.env['STATUS'] = 'failed'
        self.run_install(success=False)
        self.assertFalse(any('create' in c or 'install' in c for c in self.calls()))

    def test_render_failure_has_no_cluster_access(self):
        self.env['FAIL'] = 'template'
        self.run_install(success=False)
        self.assertEqual(len(self.calls()), 1)

    def test_secret_failure_prevents_helm_install(self):
        self.env['FAIL'] = 'secret'
        self.run_install(success=False)
        self.assertFalse(any(c[:2] == ['helm', 'install'] for c in self.calls()))

    def test_install_failure_retains_namespace(self):
        self.env['FAIL'] = 'install'
        self.run_install(success=False)
        self.assertTrue((self.root / 'namespace').exists())
        self.assertFalse(any('delete' in c or 'uninstall' in c for c in self.calls()))

    def test_invalid_target_rejected_before_commands(self):
        self.run_install('--namespace', 'Bad_Name', success=False)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
