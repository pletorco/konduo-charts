#!/bin/sh
# Install the packaged CE/bundled preset from any working directory.
set +x
exec python3 - "$0" "$@" <<'PY'
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys


class InstallError(Exception):
    pass


def run(command, message, check=True):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=960)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise InstallError(message) from None
    # Never relay Helm/kubectl output: it can contain credentials.
    if check and result.returncode:
        raise InstallError(message)
    return result


def install():
    chart = Path(sys.argv[1]).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Install the CE/bundled preset. Existing releases are never upgraded.")
    parser.add_argument("--context", default="default")
    parser.add_argument("--namespace", default=os.path.basename(os.environ.get("PWD", os.getcwd()).rstrip("/")) + "-konduo")
    parser.add_argument("--release", default="konduo")
    parser.add_argument("--storage-class", default="")
    parser.add_argument("--dry-run", action="store_true", help="validate locally without cluster access or mutations")
    args = parser.parse_args(sys.argv[2:])
    for name, limit in (("namespace", 63), ("release", 53)):
        value = getattr(args, name)
        if len(value) > limit or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", value):
            parser.error(f"invalid {name}; specify --{name} explicitly")
    if not args.context or args.context.startswith("-"):
        parser.error("context must be non-empty and must not start with '-'")
    helm = os.environ.get("HELM", "helm")
    target = ["--kube-context", args.context, "--namespace", args.namespace]
    kubectl = ["kubectl", "--context", args.context, "--namespace", args.namespace, "--request-timeout=30s"]
    values = ["-f", str(chart / "examples/bundled.yaml")]
    if args.storage_class:
        # Escape Helm's strvals delimiter; the input is a literal class name.
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", args.storage_class):
            parser.error("invalid storage class")
        values += ["--set-string", "postgresql.storage.storageClass=" + args.storage_class]
    print(f"Target context: {args.context}; namespace: {args.namespace}; release: {args.release}")
    print("Using the chart's default Community images. Use Helm directly for upgrades.")
    run([helm, "template", args.release, str(chart), *target, *values], "Preset rendering failed; check Helm and chart configuration")
    if args.dry_run:
        print("Preset render validation passed. No cluster access or changes performed.")
        return
    namespace = run([*kubectl, "get", "namespace", args.namespace, "--ignore-not-found", "-o", "name"], "Namespace lookup failed; check context, connectivity and permissions")
    if namespace.stdout.strip():
        releases = run([helm, "list", *target, "--all", "--filter", "^" + args.release + "$", "-o", "json"], "Helm release lookup failed")
        try:
            existing = json.loads(releases.stdout)
            if not isinstance(existing, list):
                raise ValueError()
        except ValueError:
            raise InstallError("Invalid Helm release lookup response") from None
        if existing:
            status = existing[0].get("status", "unknown")
            if status != "deployed":
                raise InstallError("Existing release is not deployed; inspect Helm status and recover explicitly. Nothing changed.")
            print("Release already deployed; settings and Secrets preserved. Use Helm explicitly for upgrades.")
            return
        claims = run([*kubectl, "get", "pvc", "-o", "json"], "PVC lookup failed")
        try:
            if json.loads(claims.stdout)["items"]:
                raise InstallError("Existing PVCs found without this release; restore original credentials and install explicitly")
        except (ValueError, KeyError, TypeError):
            raise InstallError("Invalid PVC lookup response") from None
    else:
        created = run([*kubectl, "create", "namespace", args.namespace], "Namespace creation failed", check=False)
        if created.returncode:
            # A concurrent installer can create it first; do not patch it.
            run([*kubectl, "get", "namespace", args.namespace, "-o", "name"], "Namespace creation was not confirmed")
        print(f"Namespace available: {args.namespace}")
    run(["sh", str(chart / "scripts/prepare-secrets.sh"), "--context", args.context, "--namespace", args.namespace], "Secret preparation failed; completed creations are retained. Check permissions and existing Secret keys.")
    run([helm, "install", args.release, str(chart), *target, *values, "--wait", "--wait-for-jobs", "--timeout", "15m"], "Installation failed; resources are retained. Inspect Helm status and pod/job events before recovery.")
    print("Installation completed, including initial administrator bootstrap.")
    service = args.release[:45].rstrip('-')
    print("Connect: " + shlex.join([*kubectl, "port-forward", "svc/" + service, "8080:80"]))
    print("Open http://localhost:8080. Retrieve the initial password privately from Secret konduo-initial-admin (key: password).")
    print("Change the password at first login; disable bootstrap in your next explicit Helm upgrade.")


try:
    install()
except InstallError as error:
    print(f"ERROR: {error}", file=sys.stderr)
    sys.exit(1)
except KeyboardInterrupt:
    print("Interrupted; completed resources are retained. Inspect cluster state before retrying.", file=sys.stderr)
    sys.exit(130)
PY
