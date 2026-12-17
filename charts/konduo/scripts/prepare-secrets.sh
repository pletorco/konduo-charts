#!/bin/sh
# Run on the operator's machine, never as a Helm hook or workload container.
# Python's standard library keeps credentials out of shell variables and argv.
set +x
exec python3 - "$@" <<'PY'
import argparse
import base64
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import string
import subprocess
import sys
import warnings


class PreparationError(Exception):
    pass


def arguments():
    parser = argparse.ArgumentParser(prog="prepare-secrets.sh", description="Prepare existing-Secret inputs for a NEW Konduo installation. Never rotates credentials or creates DB users.")
    parser.add_argument("--context", default="default", help="kubeconfig context (default: default); current-context is not changed")
    parser.add_argument("--namespace", default=os.path.basename(os.environ.get("PWD", os.getcwd()).rstrip("/")) + "-konduo", help="existing namespace (default: basename of invocation directory + -konduo)")
    parser.add_argument("--database-mode", choices=("bundled", "external"), default="bundled")
    parser.add_argument("--database-password-file", type=Path, help="optional owner-only UTF-8 file; external DBs otherwise prompt on a terminal (required without a terminal)")
    parser.add_argument("--skip-database-password", action="store_true", help="external DB only: do not create/check a database password Secret or emit its reference")
    parser.add_argument("--admin-password-file", type=Path, help="optional owner-only UTF-8 file; otherwise generate a password")
    parser.add_argument("--runtime-secret", default="konduo-runtime")
    parser.add_argument("--database-secret", default="konduo-database")
    parser.add_argument("--admin-secret", default="konduo-initial-admin")
    parser.add_argument("--skip-admin", action="store_true", help="do not create/check initial-admin input, e.g. after bootstrap completed")
    args = parser.parse_args()
    names = [args.runtime_secret]
    if not args.skip_database_password:
        names.append(args.database_secret)
    if not args.skip_admin:
        names.append(args.admin_secret)
    if len(set(names)) != len(names):
        parser.error("Secret names must be distinct")
    label = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    if len(args.namespace) > 63 or not re.fullmatch(label, args.namespace):
        parser.error("namespace must be a DNS label of at most 63 characters")
    for name in names:
        if len(name) > 253 or not re.fullmatch(label + r"(?:\." + label + r")*", name):
            parser.error("Secret names must be valid DNS subdomains")
    if not args.context or args.context.startswith("-"):
        parser.error("a non-empty context is required")
    if args.skip_admin and args.admin_password_file:
        parser.error("--skip-admin cannot be combined with --admin-password-file")
    if args.skip_database_password and args.database_mode != "external":
        parser.error("--skip-database-password requires --database-mode external")
    if args.skip_database_password and args.database_password_file:
        parser.error("--skip-database-password cannot be combined with --database-password-file")
    return args


def kubectl(args, command, manifest=None):
    # JSON travels only over stdin; suppress kubectl output even on failure.
    # API errors can include submitted objects, including their Secret data.
    try:
        return subprocess.run(
            ["kubectl", "--context", args.context, "--namespace", args.namespace,
             "--request-timeout=30s", *command],
            input=json.dumps(manifest) if manifest is not None else None,
            capture_output=True, text=True, timeout=40, check=False,
        )
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise PreparationError("kubectl could not complete; check installation, credentials and connectivity") from None


def existing_secret(args, name, keys):
    result = kubectl(args, ["get", "secret", name, "--ignore-not-found", "-o", "json"])
    if result.returncode:
        raise PreparationError("Secret lookup failed; check context, namespace and get permission")
    if not result.stdout.strip():
        return None
    try:
        resource = json.loads(result.stdout)
        if resource.get("kind") != "Secret" or resource.get("metadata", {}).get("name") != name:
            raise ValueError()
        data = resource["data"]
        for key in keys:
            decoded = base64.b64decode(data[key], validate=True)
            if not decoded or (key in ("JWT_SECRET", "KONDUO_SECRET_KEY") and len(decoded) < 32):
                raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError):
        raise PreparationError(f"Existing Secret {name} has missing/invalid required keys; no overwrite attempted") from None
    return resource


def password_file(path):
    # Reject symlinks, devices, and files readable by other users before reading.
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError()
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError()
        # Accept the single line ending produced by an editor or password manager.
        value = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
        if not value or any(character in value for character in "\x00\r\n"):
            raise ValueError()
        return value
    except (OSError, ValueError, UnicodeError):
        raise PreparationError("Password input must be an owner-only regular UTF-8 file (chmod 600), with one non-empty line of at most 4096 bytes") from None


def prompt_database_password():
    try:
        # stdin contains this embedded Python program, not terminal input.
        # Use the controlling terminal explicitly and never fall back to echo.
        with open("/dev/tty", "w", encoding="utf-8") as terminal:
            if not terminal.isatty() or os.tcgetpgrp(terminal.fileno()) != os.getpgrp():
                raise OSError()
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                value = getpass.getpass("Existing external DB password (hidden input): ", stream=terminal)
    except (OSError, EOFError, UnicodeError, getpass.GetPassWarning):
        raise PreparationError("Secure terminal input is unavailable; use --database-password-file in non-interactive environments") from None
    if not value or len(value.encode("utf-8")) > 4096 or any(c in value for c in "\x00\r\n"):
        raise PreparationError("Database password must be one non-empty UTF-8 line of at most 4096 bytes")
    return value


def database_password(args):
    if args.database_password_file:
        return password_file(args.database_password_file)
    if args.database_mode == "external":
        return prompt_database_password()
    return random_password()


def random_password():
    alphabet = string.ascii_letters + string.digits + "-_!"
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(32))
        if (any(c.islower() for c in value) and any(c.isupper() for c in value)
                and any(c.isdigit() for c in value) and any(c in "-_!" for c in value)):
            return value


def create_secret(args, name, data):
    manifest = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                "metadata": {"name": name, "namespace": args.namespace}, "stringData": data}
    result = kubectl(args, ["create", "-f", "-"], manifest)
    if result.returncode:
        # A concurrent installer may have won the create. Read and validate that
        # object instead of applying/patching or retrying with another password.
        if existing_secret(args, name, data) is None:
            raise PreparationError("Secret creation was not confirmed; inspect cluster state before retrying (completed creations are retained)")
        print(f"Kept concurrently created Secret: {name}")
    else:
        print(f"Created Secret: {name}")


def prepare(args):
    print(f"Target context: {args.context}; namespace: {args.namespace}")
    namespace = kubectl(args, ["get", "namespace", args.namespace, "-o", "name"])
    if namespace.returncode:
        raise PreparationError("Namespace is unavailable; create it explicitly in the selected context first")
    specs = [(args.runtime_secret, ("JWT_SECRET", "KONDUO_SECRET_KEY"))]
    if not args.skip_database_password:
        specs.append((args.database_secret, ("password",)))
    if not args.skip_admin:
        specs.append((args.admin_secret, ("password",)))
    # Validate all existing objects and supplied input before any mutations.
    present = {name: existing_secret(args, name, keys) is not None for name, keys in specs}
    pending = {}
    if not present[args.runtime_secret]:
        pending[args.runtime_secret] = {"JWT_SECRET": secrets.token_hex(32), "KONDUO_SECRET_KEY": secrets.token_hex(32)}
    if not args.skip_database_password and not present[args.database_secret]:
        pending[args.database_secret] = {"password": database_password(args)}
    if not args.skip_admin and not present[args.admin_secret]:
        pending[args.admin_secret] = {"password": password_file(args.admin_password_file) if args.admin_password_file else random_password()}
    for name, _ in specs:
        if name in pending:
            create_secret(args, name, pending.pop(name))
        else:
            print(f"Kept existing Secret: {name} (password-file options do not replace it)")
    values = {"runtimeSecret": {"name": args.runtime_secret,
                                "jwtKey": "JWT_SECRET",
                                "encryptionKey": "KONDUO_SECRET_KEY",
                                "oldEncryptionKey": "KONDUO_SECRET_OLD_KEY"},
              "database": {"mode": args.database_mode},
              "bootstrap": {"enabled": not args.skip_admin}}
    if not args.skip_database_password:
        values["database"]["existingSecret"] = {"name": args.database_secret, "passwordKey": "password"}
    if not args.skip_admin:
        values["bootstrap"].update({"username": "admin", "existingSecret": {"name": args.admin_secret, "passwordKey": "password"}})
    print("\nMerge this non-secret JSON (also valid YAML) into your values overlay:")
    print(json.dumps(values, indent=2))
    if not args.skip_admin:
        command = ["kubectl", "--context", args.context, "--namespace", args.namespace,
                   "get", "secret", args.admin_secret, "-o", "jsonpath={.data.password}"]
        print("\nInitial bootstrap INPUT only; this script does not create or reset an account.")
        print("To reveal the input password privately (not in CI/logs):")
        print(shlex.join(command) + " | python3 -c 'import base64,sys; sys.stdout.buffer.write(base64.b64decode(sys.stdin.buffer.read()) + b\"\\n\")'")
        print("After bootstrap, change the password at first login and disable bootstrap. Do not recreate removed initial-admin inputs; use --skip-admin.")
    print("Existing DB/PVC installations require their original database password and runtime keys. This is not a recovery or rotation tool.")
    print("Secret preparation does not verify database connectivity or authenticate the supplied password.")


try:
    prepare(arguments())
except PreparationError as error:
    print(f"ERROR: {error}", file=sys.stderr)
    sys.exit(1)
except KeyboardInterrupt:
    print("Interrupted; any completed Secret creations are retained. Inspect state before retrying.", file=sys.stderr)
    sys.exit(130)
PY
