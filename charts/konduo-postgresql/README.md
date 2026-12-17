# Konduo PostgreSQL

**한국어** · [English](README.en.md)

이 차트는 CloudNativePG의 `Cluster` 리소스 하나를 생성합니다. 오퍼레이터와 CRD는 별도로 설치하고 관리하세요. Konduo 앱에서 내장 PostgreSQL을 사용한다면 이 차트는 필요하지 않습니다.

## 설치 준비

- CloudNativePG 1.30.x 오퍼레이터가 실행 중이고 `postgresql.cnpg.io/v1` API를 사용할 수 있어야 합니다. 기본 이미지는 PostgreSQL `18.4-system-trixie`입니다.
- 기본값은 인스턴스 3개, 인스턴스당 20Gi PVC입니다. 2개 또는 3개로 구성할 수 있습니다. 기본 배치 정책에서는 인스턴스 수만큼 노드가 필요합니다.
- `konduo` 네임스페이스에 `kubernetes.io/basic-auth` 유형의 `konduo-database` Secret을 준비합니다. `username`은 `auth.user`와 일치해야 하고 `password`가 필요합니다.
- 아래 TLS 예제에서는 `ca.crt`와 `ca.key`가 있는 `konduo-server-ca` Secret이 필요합니다. 앱에는 공개 인증서 `ca.crt`만 별도 Secret으로 전달합니다.

클러스터와 네임스페이스를 확인하고, 새로 만들 이름인 `konduo-db-postgresql`이 이미 사용 중이라면 설치를 중단합니다.

```sh
CTX="$(kubectl config current-context)"
kubectl --context "$CTX" get crd clusters.postgresql.cnpg.io
kubectl --context "$CTX" -n konduo get clusters.postgresql.cnpg.io
```

## 설치 및 연결

이 차트의 디렉터리에서 다음 설정을 `db.yaml`로 저장합니다.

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

앱과 구분되는 릴리스 이름을 사용합니다. 데이터베이스가 준비될 때까지 기다립니다.

```sh
helm install konduo-db . --kube-context "$CTX" -n konduo -f db.yaml
kubectl --context "$CTX" -n konduo wait --for=condition=Ready \
  cluster.postgresql.cnpg.io/konduo-db-postgresql --timeout=15m
```

[앱 설치 가이드](https://github.com/pletorco/konduo-charts/blob/main/docs/installation.md)의 외부 DB 절차를 따르세요. 이 예제의 쓰기 주소는 `konduo-db-postgresql-rw.konduo.svc:5432`입니다. 앱과 DB에서 같은 데이터베이스명, 사용자명과 인증 Secret을 사용합니다.

## 운영 시 주의사항

- 기본 동기 복제에서는 대기 인스턴스 하나의 응답이 있어야 커밋됩니다. 모든 대기 인스턴스가 중단되면 쓰기도 멈춥니다. 비동기 복제로 전환하면 장애 시 승인된 데이터가 유실될 수 있습니다.
- 기본 설정인 `lifecycle.keepClusterOnUninstall=true`는 Helm 제거 후에도 클러스터와 PVC를 유지합니다. 기존 클러스터를 재사용하기 전에 소유권과 인증 정보를 확인하세요.
- 업그레이드 전에 백업과 복원 절차를 검증하세요. 복제와 별도로 백업을 구성해야 합니다. 클러스터 이름 변경, PostgreSQL 주 버전 변경 및 데이터 폐기는 별도 작업으로 진행합니다.

[전체 설정](values.yaml)
