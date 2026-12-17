#!/usr/bin/env python3
"""Exercise the shipped CLI against a fake kubectl; never access a cluster."""
import base64
import json
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import tempfile
import termios
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "charts/konduo/scripts/prepare-secrets.sh"
SENSITIVE = "fixture-password-DoNotPrint!42"
FAKE_KUBECTL = r'''#!/usr/bin/env python3
import base64, json, os, pathlib, sys
args = sys.argv[1:]
root = pathlib.Path(os.environ['FAKE_CLUSTER'])
with (root / 'calls').open('a') as log:
    log.write(json.dumps(args) + '\n')
command = args[5:]
state_path = root / 'state'
state = json.loads(state_path.read_text())
if command[:2] == ['get', 'namespace']:
    sys.exit(1 if os.environ.get('FAIL_NAMESPACE') else 0)
if command[:2] == ['get', 'secret']:
    if os.environ.get('FAIL_LOOKUP'):
        print(os.environ['SENSITIVE'], file=sys.stderr)
        sys.exit(1)
    if command[2] in state:
        print(json.dumps(state[command[2]]))
    sys.exit(0)
if command == ['create', '-f', '-']:
    obj = json.load(sys.stdin)
    name = obj['metadata']['name']
    if os.environ.get('FAIL_CREATE') == name:
        print(os.environ['SENSITIVE'], file=sys.stderr)
        sys.exit(1)
    values = obj.pop('stringData')
    racing = os.environ.get('RACE_CREATE') == name
    if racing:
        values = {key: os.environ['SENSITIVE'] * 2 for key in values}
    obj['data'] = {key: base64.b64encode(value.encode()).decode() for key, value in values.items()}
    state[name] = obj
    state_path.write_text(json.dumps(state))
    print(json.dumps(obj))  # Even accidental kubectl credential output is suppressed.
    sys.exit(1 if racing else 0)
raise SystemExit('unsupported fake command')
'''


class PrepareSecretsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'stage'
        self.root.mkdir()
        (self.root / "state").write_text("{}")
        fake = self.root / "kubectl"
        fake.write_text(FAKE_KUBECTL)
        fake.chmod(0o755)
        self.env = {**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
                    "FAKE_CLUSTER": str(self.root), "SENSITIVE": SENSITIVE}

    def run_helper(self, *args, success=True):
        result = subprocess.run(["sh", str(SCRIPT), "--context", "fixture-context", "--namespace", "konduo", *args],
                                env=self.env, capture_output=True, text=True, timeout=10, start_new_session=True)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        self.assertNotIn(SENSITIVE, result.stdout + result.stderr)
        for resource in self.state().values():
            for value in resource.get("data", {}).values():
                if value:
                    self.assertNotIn(base64.b64decode(value).decode(), result.stdout + result.stderr)
        return result

    def state(self):
        return json.loads((self.root / "state").read_text())

    def calls(self):
        path = self.root / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def password(self):
        path = self.root / "password"
        path.write_text(SENSITIVE + "\n")
        path.chmod(0o600)
        return str(path)

    def test_generate_and_reuse_without_exposing_passwords(self):
        result = self.run_helper()
        before = self.state()
        self.assertEqual(set(before), {"konduo-runtime", "konduo-database", "konduo-initial-admin"})
        keys = before["konduo-runtime"]["data"]
        self.assertNotEqual(keys["JWT_SECRET"], keys["KONDUO_SECRET_KEY"])
        self.assertEqual(len(base64.b64decode(keys["JWT_SECRET"])), 64)
        password = base64.b64decode(before["konduo-initial-admin"]["data"]["password"]).decode()
        self.assertEqual(len(password), 32)
        for pattern in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[-_!]"):
            self.assertRegex(password, pattern)
        self.assertIn('"enabled": true', result.stdout)
        self.assertIn('"oldEncryptionKey": "KONDUO_SECRET_OLD_KEY"', result.stdout)
        self.assertIn("jsonpath={.data.password}", result.stdout)
        before["konduo-runtime"]["data"]["KONDUO_SECRET_OLD_KEY"] = base64.b64encode(b"weak-existing-key").decode()
        (self.root / "state").write_text(json.dumps(before))
        self.run_helper("--database-password-file", "/missing", "--admin-password-file", "/missing")
        self.assertEqual(self.state(), before)
        for call in self.calls():
            self.assertEqual(call[:5], ["--context", "fixture-context", "--namespace", "konduo", "--request-timeout=30s"])
            self.assertNotIn(SENSITIVE, json.dumps(call))
            self.assertNotIn("apply", call)
            self.assertNotIn("patch", call)

    def test_external_password_required_before_any_create(self):
        result = self.run_helper("--database-mode", "external", success=False)
        self.assertIn("--database-password-file", result.stderr)
        self.assertEqual(self.state(), {})
        self.assertFalse(any("create" in call for call in self.calls()))

    def test_external_password_can_be_explicitly_skipped(self):
        result = self.run_helper("--database-mode", "external", "--skip-database-password")
        self.assertEqual(set(self.state()), {"konduo-runtime", "konduo-initial-admin"})
        values = json.loads(result.stdout.split("Merge this non-secret JSON (also valid YAML) into your values overlay:\n", 1)[1].split("\n\nInitial bootstrap", 1)[0])
        self.assertEqual(values["database"], {"mode": "external"})
        self.assertNotIn("konduo-database", result.stdout)

    def test_skip_database_password_rejects_bundled_mode_and_password_file(self):
        self.run_helper("--skip-database-password", success=False)
        self.run_helper("--database-mode", "external", "--skip-database-password",
                        "--database-password-file", self.password(), success=False)
        self.assertEqual(self.calls(), [])

    def run_terminal(self, *args, input_bytes=None):
        child, terminal = pty.fork()
        if child == 0:
            os.execvpe("sh", ["sh", str(SCRIPT), "--context", "fixture-context", "--namespace", "konduo", *args], self.env)
        output = bytearray()
        sent = False
        status = None
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:
                if select.select([terminal], [], [], 0.1)[0]:
                    try:
                        chunk = os.read(terminal, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    output.extend(chunk)
                if b"Existing external DB password (hidden input): " in output and not sent:
                    self.assertIsNotNone(input_bytes, "unexpected password prompt")
                    self.assertFalse(termios.tcgetattr(terminal)[3] & termios.ECHO)
                    os.write(terminal, input_bytes)
                    sent = True
            else:
                self.fail("interactive helper did not finish before timeout")
            pid, status = os.waitpid(child, os.WNOHANG)
            if not pid:
                _, status = os.waitpid(child, 0)
            self.assertTrue(termios.tcgetattr(terminal)[3] & termios.ECHO, "terminal echo was not restored")
        finally:
            if status is None:
                os.kill(child, signal.SIGKILL)
                os.waitpid(child, 0)
            os.close(terminal)
        text = output.decode("utf-8")
        self.assertNotIn(SENSITIVE, text)
        self.assertNotIn(SENSITIVE, json.dumps(self.calls()))
        return os.waitstatus_to_exitcode(status), text

    def test_external_password_paste_is_hidden_and_requested_once(self):
        password = "  " + SENSITIVE + "  "
        code, output = self.run_terminal("--database-mode", "external", input_bytes=(password + "\n").encode())
        self.assertEqual(code, 0, output)
        self.assertEqual(output.count("Existing external DB password (hidden input):"), 1)
        stored = self.state()["konduo-database"]["data"]["password"]
        self.assertEqual(base64.b64decode(stored).decode(), password)
        self.assertIn("does not verify database connectivity", output)

    def test_terminal_existing_secret_does_not_prompt_or_replace(self):
        self.run_helper()
        before = self.state()
        code, output = self.run_terminal("--database-mode", "external")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.state(), before)

    def test_terminal_file_input_takes_precedence_without_prompt(self):
        code, output = self.run_terminal("--database-mode", "external", "--database-password-file", self.password())
        self.assertEqual(code, 0, output)
        stored = self.state()["konduo-database"]["data"]["password"]
        self.assertEqual(base64.b64decode(stored).decode(), SENSITIVE)

    def test_terminal_empty_eof_and_interrupt_do_not_create_secrets(self):
        for input_bytes in (b"\n", b"\x04", b"\x03"):
            with self.subTest(input_bytes=input_bytes):
                code, output = self.run_terminal("--database-mode", "external", input_bytes=input_bytes)
                self.assertNotEqual(code, 0, output)
                self.assertEqual(self.state(), {})
                self.assertFalse(any("create" in call for call in self.calls()))

    def test_external_and_admin_password_files_are_passed_only_via_stdin(self):
        password = self.password()
        self.run_helper("--database-mode", "external", "--database-password-file", password,
                        "--admin-password-file", password)
        for name in ("konduo-database", "konduo-initial-admin"):
            self.assertEqual(base64.b64decode(self.state()[name]["data"]["password"]).decode(), SENSITIVE)
        self.assertNotIn(SENSITIVE, json.dumps(self.calls()))

    def test_insecure_file_and_symlink_are_rejected_before_mutation(self):
        password = Path(self.password())
        password.chmod(0o644)
        self.run_helper("--admin-password-file", str(password), success=False)
        password.chmod(0o600)
        link = self.root / "link"
        link.symlink_to(password)
        self.run_helper("--admin-password-file", str(link), success=False)
        self.assertEqual(self.state(), {})

    def test_invalid_existing_secret_prevents_other_creates(self):
        invalid = {"konduo-database": {"kind": "Secret", "metadata": {"name": "konduo-database"}, "data": {}}}
        (self.root / "state").write_text(json.dumps(invalid))
        self.run_helper(success=False)
        self.assertEqual(self.state(), invalid)
        self.assertFalse(any("create" in call for call in self.calls()))

    def test_malformed_password_files_fail_before_mutation(self):
        password = Path(self.password())
        for content in (b"", b"first\nsecond", b"invalid\x00password", b"\xff", b"a" * 4097):
            with self.subTest(content_length=len(content)):
                password.write_bytes(content)
                self.run_helper("--admin-password-file", str(password), success=False)
                self.assertEqual(self.state(), {})

    def test_defaults_use_invocation_directory(self):
        result = subprocess.run(["sh", str(SCRIPT)], env={**self.env, "PWD": str(self.root)}, cwd=self.root,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[0][:4], ["--context", "default", "--namespace", self.root.name + "-konduo"])

    def test_invalid_default_namespace_requires_override(self):
        invalid = self.root / 'INVALID_NAME'
        invalid.mkdir()
        result = subprocess.run(["sh", str(SCRIPT)], env=self.env, cwd=invalid,
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_read_failure_is_not_treated_as_missing_secret(self):
        self.env["FAIL_LOOKUP"] = "1"
        self.run_helper(success=False)
        self.assertEqual(self.state(), {})

    def test_missing_namespace_does_not_create_it_or_any_secret(self):
        self.env["FAIL_NAMESPACE"] = "1"
        self.run_helper(success=False)
        self.assertEqual(len(self.calls()), 1)

    def test_partial_failure_preserves_completed_creations_and_can_resume(self):
        self.env["FAIL_CREATE"] = "konduo-initial-admin"
        self.run_helper(success=False)
        before = self.state()
        self.assertEqual(len(before), 2)
        del self.env["FAIL_CREATE"]
        self.run_helper()
        for name, resource in before.items():
            self.assertEqual(self.state()[name], resource)

    def test_concurrent_creation_reuses_winner(self):
        self.env["RACE_CREATE"] = "konduo-initial-admin"
        self.run_helper()
        actual = self.state()["konduo-initial-admin"]["data"]["password"]
        self.assertEqual(base64.b64decode(actual).decode(), SENSITIVE * 2)

    def test_custom_names_and_skip_admin(self):
        result = self.run_helper("--runtime-secret", "site-runtime", "--database-secret", "site-db", "--skip-admin")
        self.assertEqual(set(self.state()), {"site-runtime", "site-db"})
        self.assertIn('"enabled": false', result.stdout)
        self.assertNotIn("jsonpath", result.stdout)

    def test_duplicate_names_are_rejected_without_cluster_access(self):
        self.run_helper("--runtime-secret", "konduo-database", success=False)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
