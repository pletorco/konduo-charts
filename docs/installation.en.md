# Installing and operating Konduo

[한국어](installation.md) · **English** · [Repository overview](../README.en.md)

## Get the chart

If you cloned the repository in the [quick start](../README.en.md), work from the repository root. **Already installed? Continue with step 3.**

Alternatively, use an empty directory to list published versions and extract a package. Choose either a repository checkout or a package.

```sh
helm repo add konduo https://pletorco.github.io/konduo-charts/
helm repo update konduo
helm search repo konduo --versions
mkdir -p charts
helm pull konduo/konduo --version 0.1.11 --untar --untardir charts
```

## 1. Confirm the target

Use Helm 3.19+, kubectl, Python 3.9+ and Kubernetes 1.32+. Check that your current context points to the intended cluster and continue in the same shell.

```sh
CTX="$(kubectl config current-context)"
NS=konduo
kubectl --context "$CTX" get storageclass
```

## 2. Choose one installation path

### A. Bundled PostgreSQL

Use this option for a fresh evaluation. The dry run renders the chart locally. The actual installation provisions the namespace, Secrets, one PostgreSQL instance with a 20Gi PVC, the application and the initial administrator Job. If the cluster has no default StorageClass, append `--storage-class` and the class name to both commands.

```sh
sh charts/konduo/scripts/install.sh --context "$CTX" --namespace "$NS" --dry-run
sh charts/konduo/scripts/install.sh --context "$CTX" --namespace "$NS"
```

Bundled PostgreSQL has server TLS disabled. Restrict database access with network policies. Continue with step 3.

### B. External PostgreSQL

Prepare the namespace, database write endpoint, user and certificate. You can also deploy a database separately with the [CloudNativePG chart](../charts/konduo-postgresql/README.en.md). Store passwords and encryption keys only in Secrets.

For a fresh installation, the following command creates missing Secrets. If `konduo-database` is missing, it prompts for the real database password with input hidden. It preserves existing Secrets. When recovering data, restore the original keys and password.

```sh
sh charts/konduo/scripts/prepare-secrets.sh --context "$CTX" --namespace "$NS" \
  --database-mode external
```

Save this example as `site.yaml`. Use a hostname covered by the server certificate. Include only the public `ca.crt` in `konduo-database-ca`. Omit `caSecret` if the system trust store can validate the certificate.

```yaml
database:
  mode: external
  host: konduo-db-postgresql-rw.konduo.svc
  name: konduo
  user: konduo
  existingSecret: {name: konduo-database}
  sslMode: verify-full
  transportPolicy: tls
  caSecret: {name: konduo-database-ca, key: ca.crt}
```

Load the standard Secret references first, then apply your settings. With `database.mode: external`, Helm skips the bundled database.

```sh
helm install konduo charts/konduo --kube-context "$CTX" -n "$NS" \
  -f charts/konduo/examples/bundled.yaml -f site.yaml \
  --wait --wait-for-jobs --timeout 15m
```

## 3. First login

If you followed the quick start, set `CTX` and `NS` as shown in step 1. Check that the release is `deployed` and the application Pod is ready. On failure, preserve created resources and inspect Pod and Job events. If PVCs remain without a release, restore the original Secrets and install manually.

```sh
helm status konduo --kube-context "$CTX" -n "$NS"
kubectl --context "$CTX" -n "$NS" get pods,jobs,pvc
```

The following commands **display the initial password**. Use a private terminal without screen sharing, recording or CI logging.

```sh
kubectl --context "$CTX" -n "$NS" get secret konduo-initial-admin \
  -o 'jsonpath={.data.password}' | python3 -c 'import base64,sys; print(base64.b64decode(sys.stdin.read()).decode())'
kubectl --context "$CTX" -n "$NS" port-forward svc/konduo 8080:80
```

Sign in to [Konduo](http://localhost:8080) as `admin` and change the password. Stop port forwarding with Ctrl+C when finished.

## 4. Operations and upgrades

- Before production use, test backup and restore, then pin the app and database images by digest. Preserve `JWT_SECRET`, `KONDUO_SECRET_KEY` and database credentials.
- Before exposing the service, configure HTTPS and protect `/metrics`. Use `selfMonitor.metricsTokenSecret.name` to reference a token of at least 32 bytes. Limit `trustedProxyCIDRs` to the addresses of trusted, directly connected proxies.
- To monitor PostgreSQL, create a dedicated account with `pg_monitor` and set `database.monitor.existingSecret.name`.
- Check the [changelog](../CHANGELOG.md) and preserve previous settings. For the bundled preset, omit `-f site.yaml` below and retain any custom `postgresql.storage.storageClass`. Plan PostgreSQL major upgrades and storage layout changes separately.

```sh
helm upgrade konduo charts/konduo --kube-context "$CTX" -n "$NS" \
  -f charts/konduo/examples/bundled.yaml -f site.yaml \
  --set bootstrap.enabled=false --wait --wait-for-jobs --timeout 15m
```

After verifying login and upgrade, retire the initial administrator Secret according to your policy. It cannot restore access once the initial password has changed.

## 5. Remove the application

Verify your backup first. Uninstalling the app removes the bundled StatefulSet but retains its PVC. It leaves an independent CloudNativePG release or external database untouched.

```sh
helm uninstall konduo --kube-context "$CTX" -n "$NS"
kubectl --context "$CTX" -n "$NS" get pvc
```

For reinstallation, preserve the namespace, PVC, original Secrets and release name. Deleting the namespace can cause data loss.
