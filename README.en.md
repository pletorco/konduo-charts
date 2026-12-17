# Konduo Helm Charts

[한국어](README.md) · **English**

Official Helm charts for [Konduo Community](https://github.com/pletorco/konduo) on Kubernetes. Start with bundled PostgreSQL, connect an existing database, or run a separate PostgreSQL cluster with CloudNativePG.

| Chart | Version | Deployment |
| --- | --- | --- |
| [konduo](charts/konduo/README.en.md) | `0.1.11` | Community `v0.16.0` with bundled or external PostgreSQL |
| [konduo-postgresql](charts/konduo-postgresql/README.en.md) | `0.1.1` | PostgreSQL cluster for CloudNativePG `1.30.x`. Install the operator separately. |

## Quick start

Use a fresh test environment with Kubernetes 1.32+, Helm 3.19+, kubectl, Python 3.9+ and a default StorageClass that can provision a 20Gi PVC.

Render the chart locally and check your target cluster.

```sh
git clone https://github.com/pletorco/konduo-charts.git
cd konduo-charts
sh charts/konduo/scripts/install.sh --namespace konduo --dry-run
kubectl config current-context
```

Once you have confirmed the target, install the chart. The script prepares the `konduo` namespace and required Secrets, then waits for administrator setup.

```sh
sh charts/konduo/scripts/install.sh \
  --context "$(kubectl config current-context)" --namespace konduo
```

Run the printed `port-forward` command. Sign in to the [local UI](http://localhost:8080) as `admin` and change the initial password. The [installation guide](docs/installation.en.md) covers password retrieval, external databases, upgrades and data retention.

## Validation and releases

With Helm, Python 3, PyYAML and Task installed, run `task lint` to validate the charts and installers. Use `task package:test` to check that repeated builds produce identical archives. Each chart has its own version.

[Release process](docs/releasing.en.md) · [Changelog](CHANGELOG.md) · [Security reports](SECURITY.en.md) · [License scope](NOTICE.en.md)

## Resources

[Product website](https://pletor.kr/konduo/en/) · [Engineering blog](https://tech.pletor.kr/en/) · [Docker Hub](https://hub.docker.com/u/pletorco) · [Report an issue](https://github.com/pletorco/konduo-charts/issues)
