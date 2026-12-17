"""Render the actual chart and check storage, bootstrap and routing contracts."""
import os
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")


def render(*settings, success=True, namespace=None, values=None):
    command = [HELM, "template", "smoke", str(ROOT / "charts/konduo"),
               "-f", str(ROOT / "charts/konduo/examples/bundled.yaml")]
    if namespace:
        command.extend(["--namespace", namespace])
    if values is not None:
        command.extend(["--values", "-"])
    for setting in settings:
        command.extend(["--set", setting])
    result = subprocess.run(command, capture_output=True, text=True, check=False,
                            input=yaml.safe_dump(values) if values is not None else None)
    if success:
        if result.returncode:
            raise AssertionError(result.stderr)
        return [x for x in yaml.safe_load_all(result.stdout) if x]
    if result.returncode == 0:
        raise AssertionError("invalid values unexpectedly rendered")
    return result.stderr


class AppChartTest(unittest.TestCase):
    def test_access_paths_do_not_require_public_url_or_origin_registration(self):
        for settings in [(), ("service.type=NodePort",),
                         ("service.type=NodePort", "service.nodePort=31080"),
                         ("ingress.enabled=true", "ingress.host=console.example.test"),
                         ("publicURL=https://links.example.test",),
                         ("trustedProxyCIDRs=10.20.0.0/24",)]:
            with self.subTest(settings=settings):
                objects = render(*settings)
                app = next(x for x in objects if x["kind"] == "Deployment")
                containers = app["spec"]["template"]["spec"]["containers"]
                env = {x["name"]: x.get("value") for x in containers[0]["env"]}
                frontend_env = {x["name"]: x.get("value") for x in containers[1]["env"]}
                self.assertNotIn("GO_ENV", env)
                self.assertEqual(containers[0]["image"], "pletorco/konduo-backend:v0.16.0")
                self.assertEqual(containers[1]["image"], "pletorco/konduo-frontend:v0.16.0")
                expected_public_url = "https://links.example.test" if settings == ("publicURL=https://links.example.test",) else ""
                self.assertEqual(env["KONDUO_PUBLIC_URL"], expected_public_url)
                self.assertEqual(env["KONDUO_TRUSTED_BROWSER_ORIGINS"], "")
                self.assertEqual(env["KONDUO_TRUSTED_PROXY_CIDRS"], "127.0.0.0/8,::1/128")
                expected_edge_trust = "10.20.0.0/24" if settings == ("trustedProxyCIDRs=10.20.0.0/24",) else ""
                self.assertEqual(frontend_env["KONDUO_EDGE_TRUSTED_PROXY_CIDRS"], expected_edge_trust)
                service = next(x for x in objects if x["kind"] == "Service" and x["metadata"]["name"] == "smoke")
                port = service["spec"]["ports"][0]
                if "service.nodePort=31080" in settings:
                    self.assertEqual(port["nodePort"], 31080)
                else:
                    self.assertNotIn("nodePort", port)

    def test_invalid_nodeport_and_deprecated_mode_fail_render(self):
        for settings in [("service.nodePort=31080",),
                         ("service.type=NodePort", "service.nodePort=65536"),
                         ("service.type=NodePort", "service.nodePort=-1"),
                         ("service.type=NodePort", "service.nodePort=invalid"),
                         ("backend.extraEnv[0].name=GO_ENV", "backend.extraEnv[0].value=development"),
                         ("backend.extraEnv[0].name=KONDUO_SECRET_OLD_KEY", "backend.extraEnv[0].value=bad")]:
            with self.subTest(settings=settings):
                render(*settings, success=False)

    def test_app_and_database_have_independent_pods(self):
        objects = render()
        app = next(x for x in objects if x["kind"] == "Deployment")
        spec = app["spec"]["template"]["spec"]
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertEqual([x["name"] for x in spec["containers"]], ["backend", "frontend"])
        self.assertEqual([x["ports"][0]["containerPort"] for x in spec["containers"]], [8080, 8081])
        frontend_env = {x["name"]: x.get("value") for x in spec["containers"][1]["env"]}
        self.assertEqual(frontend_env["BACKEND_UPSTREAM"], "127.0.0.1:8080")
        backend_env = {x["name"]: x for x in spec["containers"][0]["env"]}
        self.assertNotIn("KONDUO_DB_TRANSPORT_POLICY", backend_env)
        self.assertIn("DB_PASSWORD", backend_env)
        self.assertEqual(backend_env["KONDUO_SECRET_OLD_KEY"]["valueFrom"]["secretKeyRef"], {
            "name": "konduo-runtime", "key": "KONDUO_SECRET_OLD_KEY", "optional": True,
        })
        for container in spec["containers"]:
            self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        db = next(x for x in objects if x["kind"] == "StatefulSet")
        self.assertEqual(db["spec"]["replicas"], 1)
        self.assertEqual(db["spec"]["persistentVolumeClaimRetentionPolicy"],
                         {"whenDeleted": "Retain", "whenScaled": "Retain"})
        self.assertEqual(len(db["spec"]["volumeClaimTemplates"]), 1)
        changed = render("backend.image.tag=next")
        self.assertEqual(db, next(x for x in changed if x["kind"] == "StatefulSet"))
        for ssl_mode in ("allow", "prefer"):
            with self.subTest(ssl_mode=ssl_mode):
                fallback = render("database.sslMode=" + ssl_mode)
                fallback_env = next(x for x in fallback if x["kind"] == "Deployment")["spec"]["template"]["spec"]["containers"][0]["env"]
                self.assertIn({"name": "DB_SSLMODE", "value": ssl_mode}, fallback_env)

    def test_external_db_and_existing_claim(self):
        objects = render("database.mode=external", "database.host=db-rw", "database.sslMode=verify-full",
                         "database.transportPolicy=tls", "database.caSecret.name=db-ca")
        self.assertFalse(any(x["kind"] in ("StatefulSet", "PersistentVolumeClaim", "Secret") for x in objects))
        app = next(x for x in objects if x["kind"] == "Deployment")
        env = app["spec"]["template"]["spec"]["containers"][0]["env"]
        self.assertIn({"name": "PGSSLROOTCERT", "value": "/run/konduo-db-ca/ca.crt"}, env)
        by_name = {item["name"]: item for item in env}
        self.assertEqual(by_name["KONDUO_DB_TRANSPORT_POLICY"]["value"], "tls")
        self.assertIn("DB_PASSWORD", by_name)
        passwordless = render("database.mode=external", "database.host=db-rw",
                              "database.existingSecret.name=", "database.transportPolicy=")
        passwordless_env = next(x for x in passwordless if x["kind"] == "Deployment")["spec"]["template"]["spec"]["containers"][0]["env"]
        self.assertNotIn("DB_PASSWORD", {item["name"] for item in passwordless_env})
        self.assertNotIn("KONDUO_DB_TRANSPORT_POLICY", {item["name"] for item in passwordless_env})
        system_ca = render("database.mode=external", "database.host=db-rw",
                           "database.sslMode=verify-full", "database.transportPolicy=tls",
                           "database.caSecret.name=")
        system_ca_env = next(x for x in system_ca if x["kind"] == "Deployment")["spec"]["template"]["spec"]["containers"][0]["env"]
        self.assertNotIn("PGSSLROOTCERT", {item["name"] for item in system_ca_env})
        objects = render("postgresql.storage.existingClaim=retained-data")
        db = next(x for x in objects if x["kind"] == "StatefulSet")
        self.assertNotIn("volumeClaimTemplates", db["spec"])

    def test_bootstrap_is_shell_free_and_does_not_wait_for_readiness_hook(self):
        job = next(x for x in render() if x["kind"] == "Job")
        self.assertNotIn("helm.sh/hook", job["metadata"].get("annotations", {}))
        spec = job["spec"]["template"]["spec"]
        self.assertNotIn("initContainers", spec)
        self.assertEqual(spec["containers"][0]["args"][0], "admin-bootstrap")
        secret = next(x["secret"] for x in spec["volumes"] if x["name"] == "admin-password")
        self.assertEqual(secret["defaultMode"], 0o440)
        self.assertEqual(spec["securityContext"]["fsGroup"], 10001)
        self.assertGreater(job["spec"]["activeDeadlineSeconds"], 0)

    def test_bootstrap_uses_application_placement_constraints(self):
        objects = render(
            "nodeSelector.pool=restricted",
            "tolerations[0].key=dedicated",
            "tolerations[0].operator=Equal",
            "tolerations[0].value=konduo",
            "tolerations[0].effect=NoSchedule",
            "affinity.nodeAffinity.requiredDuringSchedulingIgnoredDuringExecution."
            "nodeSelectorTerms[0].matchExpressions[0].key=pool",
            "affinity.nodeAffinity.requiredDuringSchedulingIgnoredDuringExecution."
            "nodeSelectorTerms[0].matchExpressions[0].operator=In",
            "affinity.nodeAffinity.requiredDuringSchedulingIgnoredDuringExecution."
            "nodeSelectorTerms[0].matchExpressions[0].values[0]=restricted",
        )
        app_spec = next(x for x in objects if x["kind"] == "Deployment")["spec"]["template"]["spec"]
        job_spec = next(x for x in objects if x["kind"] == "Job")["spec"]["template"]["spec"]
        for field in ("nodeSelector", "tolerations", "affinity"):
            self.assertEqual(job_spec[field], app_spec[field])
        self.assertNotIn("topologySpreadConstraints", job_spec)

    def test_bootstrap_does_not_inherit_application_pod_relationships(self):
        selector = {"matchLabels": {"app.kubernetes.io/instance": "smoke",
                                    "app.kubernetes.io/component": "app"}}
        pod_term = {"labelSelector": selector, "topologyKey": "kubernetes.io/hostname"}
        relationships = {
            "podAffinity": {"preferredDuringSchedulingIgnoredDuringExecution": [
                {"weight": 50, "podAffinityTerm": pod_term}]},
            "podAntiAffinity": {"requiredDuringSchedulingIgnoredDuringExecution": [pod_term]},
        }
        node_affinity = {
            "requiredDuringSchedulingIgnoredDuringExecution": {"nodeSelectorTerms": [
                {"matchExpressions": [{"key": "pool", "operator": "In",
                                       "values": ["restricted"]}]}]},
            "preferredDuringSchedulingIgnoredDuringExecution": [
                {"weight": 20, "preference": {"matchExpressions": [
                    {"key": "disk", "operator": "In", "values": ["ssd"]}]}}],
        }
        for node_constraints in ({}, {"nodeAffinity": node_affinity}):
            with self.subTest(node_constraints=node_constraints):
                affinity = {**relationships, **node_constraints}
                values = {
                    "replicaCount": 3,
                    "affinity": affinity,
                    "nodeSelector": {"pool": "restricted"},
                    "tolerations": [{"key": "dedicated", "operator": "Equal",
                                     "value": "konduo", "effect": "NoSchedule"}],
                    "topologySpreadConstraints": [{"maxSkew": 1,
                        "topologyKey": "kubernetes.io/hostname",
                        "whenUnsatisfiable": "DoNotSchedule", "labelSelector": selector}],
                }
                objects = render(values=values)
                app = next(x for x in objects if x["kind"] == "Deployment")
                app_spec = app["spec"]["template"]["spec"]
                job = next(x for x in objects if x["kind"] == "Job")
                job_spec = job["spec"]["template"]["spec"]
                self.assertEqual(app["spec"]["replicas"], 3)
                self.assertEqual(app_spec["affinity"], affinity)
                self.assertEqual(app_spec["topologySpreadConstraints"],
                                 values["topologySpreadConstraints"])
                self.assertEqual(job_spec["affinity"], node_constraints)
                for field in ("nodeSelector", "tolerations"):
                    self.assertEqual(job_spec[field], values[field])
                self.assertNotIn("topologySpreadConstraints", job_spec)
                self.assertEqual(job["spec"]["backoffLimit"], 3)
                self.assertEqual(job["spec"]["activeDeadlineSeconds"], 600)

    def test_bootstrap_allows_empty_affinity_and_rejects_non_objects(self):
        for affinity in ({}, None):
            with self.subTest(affinity=affinity):
                job = next(x for x in render(values={"affinity": affinity}) if x["kind"] == "Job")
                self.assertEqual(job["spec"]["template"]["spec"]["affinity"], {})
        for affinity in ("invalid", []):
            with self.subTest(affinity=affinity):
                render(values={"affinity": affinity}, success=False)

    def test_invalid_values_fail_before_install(self):
        for settings in [("database.mode=operator",), ("database.mode=external",),
                         ("database.transportPolicy=tls",), ("runtimeSecret.name=",),
                         ("database.existingSecret.name=",),
                         ("database.sslMode=require",),
                         ("database.mode=external", "database.host=db-rw", "database.sslMode=disable", "database.transportPolicy=tls"),
                         ("database.mode=external", "database.host=db-rw", "database.sslMode=verify-full", "database.caSecret.name=db-ca", "database.caSecret.key="),
                         ("bootstrap.existingSecret.name=",), ("backend.image.digest=sha256:bad",),
                         ("replicaCount=2", "persistence.existingClaim=shared"),
                         ("backend.extraEnv[0].name=DB_PASSWORD", "backend.extraEnv[0].value=bad")]:
            with self.subTest(settings=settings):
                render(*settings, success=False)

    def test_optional_manual_and_digest(self):
        objects = render("manual.enabled=true", "manual.image.repository=example/manual",
                         "manual.image.tag=fixed", "backend.image.digest=sha256:" + "a" * 64)
        deployments = [x for x in objects if x["kind"] == "Deployment"]
        self.assertEqual(len(deployments), 2)
        app = next(x for x in deployments if x["metadata"]["name"] == "smoke")
        self.assertTrue(app["spec"]["template"]["spec"]["containers"][0]["image"].endswith("@sha256:" + "a" * 64))

    def backend_env(self, *settings, namespace=None):
        objects = render(*settings, namespace=namespace)
        app = next(x for x in objects if x["kind"] == "Deployment"
                   and any(c["name"] == "backend" for c in x["spec"]["template"]["spec"]["containers"]))
        return next(c for c in app["spec"]["template"]["spec"]["containers"] if c["name"] == "backend")["env"]

    def test_self_monitor_endpoint_defaults_to_the_in_cluster_service(self):
        env = {x["name"]: x for x in self.backend_env(namespace="ops")}
        self.assertEqual(env["KONDUO_SELF_MONITOR_ENDPOINT"]["value"], "http://smoke.ops.svc:80")
        env = {x["name"]: x for x in self.backend_env("service.port=8443", "nameOverride=konduo-app", namespace="ops")}
        self.assertEqual(env["KONDUO_SELF_MONITOR_ENDPOINT"]["value"], "http://konduo-app.ops.svc:8443")
        # Optional secrets stay unset unless referenced.
        for name in ("KONDUO_METRICS_BEARER_TOKEN", "KONDUO_POSTGRES_MONITOR_USER", "KONDUO_POSTGRES_MONITOR_PASSWORD"):
            self.assertNotIn(name, env)

    def test_self_monitor_endpoint_explicit_value_and_extra_env_win(self):
        env = {x["name"]: x for x in self.backend_env("selfMonitor.endpoint=https://konduo.example.test")}
        self.assertEqual(env["KONDUO_SELF_MONITOR_ENDPOINT"]["value"], "https://konduo.example.test")
        # An installation that already sets it through extraEnv keeps working without a duplicate entry.
        entries = self.backend_env("backend.extraEnv[0].name=KONDUO_SELF_MONITOR_ENDPOINT",
                                   "backend.extraEnv[0].value=https://existing.example.test")
        matching = [x for x in entries if x["name"] == "KONDUO_SELF_MONITOR_ENDPOINT"]
        self.assertEqual([x["value"] for x in matching], ["https://existing.example.test"])

    def test_metrics_token_and_monitor_account_are_secret_references(self):
        env = {x["name"]: x for x in self.backend_env(
            "selfMonitor.metricsTokenSecret.name=konduo-metrics",
            "database.monitor.existingSecret.name=konduo-monitor")}
        self.assertEqual(env["KONDUO_METRICS_BEARER_TOKEN"]["valueFrom"]["secretKeyRef"], {"name": "konduo-metrics", "key": "token"})
        self.assertEqual(env["KONDUO_POSTGRES_MONITOR_USER"]["valueFrom"]["secretKeyRef"], {"name": "konduo-monitor", "key": "username"})
        self.assertEqual(env["KONDUO_POSTGRES_MONITOR_PASSWORD"]["valueFrom"]["secretKeyRef"], {"name": "konduo-monitor", "key": "password"})
        for name in ("KONDUO_METRICS_BEARER_TOKEN", "KONDUO_POSTGRES_MONITOR_USER", "KONDUO_POSTGRES_MONITOR_PASSWORD"):
            self.assertNotIn("value", env[name], "credentials must never be rendered as values")
        custom = {x["name"]: x for x in self.backend_env(
            "database.monitor.existingSecret.name=konduo-monitor", "database.monitor.existingSecret.userKey=user",
            "database.monitor.existingSecret.passwordKey=pass")}
        self.assertEqual(custom["KONDUO_POSTGRES_MONITOR_USER"]["valueFrom"]["secretKeyRef"]["key"], "user")
        self.assertEqual(custom["KONDUO_POSTGRES_MONITOR_PASSWORD"]["valueFrom"]["secretKeyRef"]["key"], "pass")

    def test_bootstrap_job_does_not_receive_self_monitor_inputs(self):
        objects = render("selfMonitor.metricsTokenSecret.name=konduo-metrics",
                         "database.monitor.existingSecret.name=konduo-monitor")
        job = next(x for x in objects if x["kind"] == "Job")
        names = {e["name"] for e in job["spec"]["template"]["spec"]["containers"][0]["env"]}
        for name in ("KONDUO_SELF_MONITOR_ENDPOINT", "KONDUO_METRICS_BEARER_TOKEN",
                     "KONDUO_POSTGRES_MONITOR_USER", "KONDUO_POSTGRES_MONITOR_PASSWORD"):
            self.assertNotIn(name, names)
        self.assertIn("DB_HOST", names)

    def test_self_monitor_settings_reject_ambiguous_or_invalid_input(self):
        for settings in [
            ("selfMonitor.endpoint=https://a.example.test", "backend.extraEnv[0].name=KONDUO_SELF_MONITOR_ENDPOINT", "backend.extraEnv[0].value=https://b.example.test"),
            ("selfMonitor.metricsTokenSecret.name=m", "backend.extraEnv[0].name=KONDUO_METRICS_BEARER_TOKEN", "backend.extraEnv[0].value=x"),
            ("database.monitor.existingSecret.name=m", "backend.extraEnv[0].name=KONDUO_POSTGRES_MONITOR_USER", "backend.extraEnv[0].value=x"),
            ("database.monitor.existingSecret.name=m", "backend.extraEnv[0].name=KONDUO_POSTGRES_MONITOR_PASSWORD", "backend.extraEnv[0].value=x"),
            ("selfMonitor.endpoint=not-a-url",), ("selfMonitor.endpoint=ftp://host",),
            ("selfMonitor.metricsTokenSecret.name=m", "selfMonitor.metricsTokenSecret.key="),
            ("database.monitor.existingSecret.name=m", "database.monitor.existingSecret.userKey="),
        ]:
            with self.subTest(settings=settings):
                render(*settings, success=False)


if __name__ == "__main__":
    unittest.main()
