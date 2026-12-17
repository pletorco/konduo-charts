# Konduo PostgreSQL

[한국어](README.md) · **English**

This chart creates one CloudNativePG `Cluster`. Install and manage the operator and CRDs separately. Skip this chart when using the app’s bundled PostgreSQL.

## Prerequisites

- A running CloudNativePG 1.30.x operator serving `postgresql.cnpg.io/v1`. The default PostgreSQL image tag is `18.4-system-trixie`.
- Two or three instances, each with a 20Gi PVC by default. The default placement policy requires a separate eligible node for each instance. The default count is three.
- A `kubernetes.io/basic-auth` Secret named `konduo-database` in the `konduo` namespace. Its `username` must match `auth.user`. Include the `password` key.
- For the TLS example below, a `konduo-server-ca` Secret with `ca.crt` and `ca.key`. Provide only the public certificate `ca.crt` to the application in a separate Secret.

Check the target cluster and namespace. Stop if the proposed name `konduo-db-postgresql` is already in use.

```sh
CTX="$(kubectl config current-context)"
kubectl --context "$CTX" get crd clusters.postgresql.cnpg.io
kubectl --context "$CTX" -n konduo get clusters.postgresql.cnpg.io
```

## Installation and connection

Save the following settings as `db.yaml` in this chart directory.

```yaml
auth:
  existingSecret:
    name: konduo-database
  database: konduo
  user: konduo
cluster:
  instances: 3
  storage:
    size: 20Gi
tls:
  enabled: true
  caSecret:
    name: konduo-server-ca
```

Use a separate release name for the database and wait for readiness.

```sh
helm install konduo-db . --kube-context "$CTX" -n konduo -f db.yaml
kubectl --context "$CTX" -n konduo wait --for=condition=Ready \
  cluster.postgresql.cnpg.io/konduo-db-postgresql --timeout=15m
```

Follow the external database procedure in the [app installation guide](https://github.com/pletorco/konduo-charts/blob/main/docs/installation.en.md). The write endpoint in this example is `konduo-db-postgresql-rw.konduo.svc:5432`. Match the database name, user and authentication Secret on both sides.

## Operations

- Default synchronous replication waits for one standby acknowledgment. Writes block if all standbys become unavailable. Asynchronous replication can lose acknowledged writes on failure.
- The default `lifecycle.keepClusterOnUninstall=true` preserves the Cluster and its PVCs on Helm uninstall. Check ownership and credentials before reusing a retained cluster.
- Configure backups separately from replication and test restoration before upgrades. Treat cluster renaming, PostgreSQL major upgrades and data removal as separate operations.

[All settings](values.yaml)
