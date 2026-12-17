# Konduo 설치 및 운영

**한국어** · [English](installation.en.md) · [저장소 안내](../README.md)

## 차트 준비

[빠른 시작](../README.md)에서 저장소를 복제했다면 저장소 루트에서 진행합니다. **이미 설치했다면 3단계로 이동하세요.**

패키지를 사용하려면 아래 명령으로 게시된 버전을 확인한 뒤 빈 디렉터리에서 해당 버전을 풉니다. 저장소와 패키지 중 한 가지 방법만 선택합니다.

```sh
helm repo add konduo https://pletorco.github.io/konduo-charts/
helm repo update konduo
helm search repo konduo --versions
mkdir -p charts
helm pull konduo/konduo --version 0.1.11 --untar --untardir charts
```

## 1. 대상 확인

Helm 3.19 이상, kubectl, Python 3.9 이상, Kubernetes 1.32 이상이 필요합니다. 현재 컨텍스트가 설치 대상인지 확인하고 같은 셸에서 작업하세요.

```sh
CTX="$(kubectl config current-context)"
NS=konduo
kubectl --context "$CTX" get storageclass
```

## 2. 설치 방법 선택

### A. 내장 PostgreSQL로 시작

새 테스트 환경에 적합합니다. `--dry-run`은 로컬에서 차트만 렌더링합니다. 실제 설치에서는 네임스페이스, Secret, 20Gi PVC가 있는 단일 PostgreSQL, 앱과 최초 관리자 생성 Job을 준비합니다. 기본 StorageClass가 없다면 두 명령에 `--storage-class`와 클래스 이름을 추가하세요.

```sh
sh charts/konduo/scripts/install.sh --context "$CTX" --namespace "$NS" --dry-run
sh charts/konduo/scripts/install.sh --context "$CTX" --namespace "$NS"
```

내장 DB는 서버 TLS를 사용하지 않습니다. DB 접근을 네트워크 정책으로 제한하세요. 설치 후 3단계로 이동합니다.

### B. 외부 PostgreSQL 사용

기존 DB의 쓰기 주소, 사용자, 인증서와 네임스페이스를 먼저 준비합니다. [CloudNativePG 차트](../charts/konduo-postgresql/README.md)로 별도 DB를 구축할 수도 있습니다. 비밀번호와 암호화 키는 Secret에만 보관합니다.

아래 명령은 새 설치에 필요한 Secret만 생성합니다. `konduo-database`가 없으면 실제 DB 비밀번호를 화면에 표시하지 않고 입력받습니다. 기존 Secret은 변경하지 않습니다. 기존 데이터를 복구할 때는 최초 키와 비밀번호를 복원하세요.

```sh
sh charts/konduo/scripts/prepare-secrets.sh --context "$CTX" --namespace "$NS" \
  --database-mode external
```

다음 예제를 `site.yaml`로 저장하고 서버 인증서와 일치하는 호스트 이름을 사용하세요. `konduo-database-ca`에는 공개 인증서 `ca.crt`만 넣습니다. 시스템 신뢰 저장소에서 인증서를 검증할 수 있으면 `caSecret` 항목을 생략합니다.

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

기본 Secret 참조를 먼저 적용한 뒤 환경별 설정으로 덮어씁니다. `database.mode: external`이므로 내장 DB는 생성되지 않습니다.

```sh
helm install konduo charts/konduo --kube-context "$CTX" -n "$NS" \
  -f charts/konduo/examples/bundled.yaml -f site.yaml \
  --wait --wait-for-jobs --timeout 15m
```

## 3. 첫 로그인

빠른 시작을 마쳤다면 1단계에서 `CTX`와 `NS`를 설정하세요. 릴리스가 `deployed`이고 앱 Pod가 준비 상태인지 확인합니다. 설치에 실패하면 생성된 리소스를 유지하고 Pod와 Job의 이벤트를 확인합니다. PVC만 남아 있다면 기존 Secret을 복구한 뒤 수동으로 설치합니다.

```sh
helm status konduo --kube-context "$CTX" -n "$NS"
kubectl --context "$CTX" -n "$NS" get pods,jobs,pvc
```

다음 명령은 **초기 비밀번호를 출력합니다.** 화면 공유, 터미널 기록과 CI 로그를 피하고 개인 터미널에서만 실행하세요.

```sh
kubectl --context "$CTX" -n "$NS" get secret konduo-initial-admin \
  -o 'jsonpath={.data.password}' | python3 -c 'import base64,sys; print(base64.b64decode(sys.stdin.read()).decode())'
kubectl --context "$CTX" -n "$NS" port-forward svc/konduo 8080:80
```

[Konduo](http://localhost:8080)에 `admin`으로 로그인해 비밀번호를 변경합니다. 접속이 끝나면 Ctrl+C로 포트 연결을 종료하세요.

## 4. 운영 및 업그레이드

- 운영 환경에서는 백업과 복구를 검증하고 앱과 DB 이미지의 다이제스트를 고정합니다. `JWT_SECRET`, `KONDUO_SECRET_KEY`와 DB 인증 정보를 유지하세요.
- 외부 접근을 허용하기 전 HTTPS와 `/metrics` 보호를 설정합니다. `selfMonitor.metricsTokenSecret.name`으로 32바이트 이상 토큰이 있는 Secret을 지정합니다. `trustedProxyCIDRs`는 직접 연결된 신뢰 프록시 주소로만 제한합니다.
- PostgreSQL 상태를 모니터링하려면 `pg_monitor` 권한의 별도 계정을 만들고 `database.monitor.existingSecret.name`을 설정합니다.
- 업그레이드 전 [변경 이력](../CHANGELOG.md)을 확인하고 이전 설정을 보존합니다. 내장 DB를 기본값으로 설치했다면 아래 명령에서 `-f site.yaml`을 빼고, 저장소 클래스를 지정했다면 기존 `postgresql.storage.storageClass`도 유지하세요. DB의 주 버전이나 스토리지 구조를 동시에 바꾸지 마세요.

```sh
helm upgrade konduo charts/konduo --kube-context "$CTX" -n "$NS" \
  -f charts/konduo/examples/bundled.yaml -f site.yaml \
  --set bootstrap.enabled=false --wait --wait-for-jobs --timeout 15m
```

로그인과 업그레이드를 확인한 후 초기 관리자 Secret을 조직 정책에 따라 정리합니다. 초기 비밀번호 변경 후에는 이 Secret으로 다시 로그인할 수 없습니다.

## 5. 앱 제거

백업을 확인한 후 앱을 제거합니다. 내장 DB의 StatefulSet은 삭제되고 PVC가 남습니다. 별도 CloudNativePG 릴리스와 외부 DB는 영향을 받지 않습니다.

```sh
helm uninstall konduo --kube-context "$CTX" -n "$NS"
kubectl --context "$CTX" -n "$NS" get pvc
```

재설치하려면 네임스페이스, PVC, 원래의 Secret과 릴리스 이름을 유지하세요. 네임스페이스를 삭제하면 보존된 데이터도 잃을 수 있습니다.
