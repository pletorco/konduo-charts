# Konduo Community

[한국어](README.md) · **English** · [Installation and operations](https://github.com/pletorco/konduo-charts/blob/main/docs/installation.en.md)

The frontend and backend run in the same Pod. The Service exposes only the frontend, which proxies API and WebSocket requests to the backend.

## Fresh installation

From this chart directory, use Helm 3.19+, kubectl and Python 3.9+. The cluster needs Kubernetes 1.32+ and a default StorageClass. First, render the chart locally without cluster changes.

```sh
sh scripts/install.sh --context "$(kubectl config current-context)" \
  --namespace konduo --dry-run
```

Check the target with `kubectl config current-context` and run the following command. The installer creates the namespace and Secrets if missing, then installs bundled PostgreSQL (20Gi PVC) and Konduo.

```sh
sh scripts/install.sh --context "$(kubectl config current-context)" --namespace konduo
```

Run the printed port-forward command. Retrieve the `password` key of the `konduo-initial-admin` Secret in a private session. Sign in to the [UI](http://localhost:8080) as `admin` and change the password. Set `bootstrap.enabled=false` on the next upgrade.

When options are omitted, the script uses the `default` context and the invocation directory’s name followed by `-konduo` as the namespace. It preserves existing releases. If an installation failed or PVCs remain without the release, check the original keys and database state before retrying.

## Key settings

| Setting | Purpose |
| --- | --- |
| `backend.image`, `frontend.image` | Use matching versions. A `digest` takes precedence over a `tag`. |
| `database.mode` | `bundled` creates a single PostgreSQL StatefulSet. `external` uses an existing database’s write endpoint. |
| `runtimeSecret.name` | Secret holding `JWT_SECRET` and `KONDUO_SECRET_KEY`. Preserve it across upgrades. |
| `database.existingSecret.name` | References the `password` key. Required for bundled PostgreSQL. |
| `bootstrap.existingSecret.name` | The initial administrator Job reads the `password` key. |
| `selfMonitor.metricsTokenSecret.name` | References a token of at least 32 bytes to protect `/metrics`. |
| `database.monitor.existingSecret.name` | References the `username` and `password` of a dedicated PostgreSQL monitoring account. |
| `manual.enabled` | Defaults to `false`. Set a compatible `manual.image` when enabling it. |

[All settings](values.yaml) · [Bundled DB example](examples/bundled.yaml) · [External DB overrides](examples/external.yaml)
