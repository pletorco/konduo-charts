# Konduo Helm Charts

**한국어** · [English](README.en.md)

Kubernetes에 [Konduo Community](https://github.com/pletorco/konduo)를 설치하고 운영하는 공식 Helm 차트입니다. 처음 사용한다면 내장 PostgreSQL로 시작하세요. 기존 PostgreSQL을 연결하거나 CloudNativePG로 데이터베이스를 별도 운영할 수도 있습니다.

| 차트 | 버전 | 구성 |
| --- | --- | --- |
| [konduo](charts/konduo/README.md) | `0.1.11` | Community `v0.16.0`과 내장 또는 외부 PostgreSQL |
| [konduo-postgresql](charts/konduo-postgresql/README.md) | `0.1.1` | CloudNativePG `1.30.x`용 PostgreSQL 클러스터. 오퍼레이터 별도 설치 필요 |

## 빠른 시작

Kubernetes 1.32 이상, Helm 3.19 이상, kubectl, Python 3.9 이상과 20Gi PVC를 만들 수 있는 기본 StorageClass가 필요합니다. 아래 절차는 새 테스트 환경을 대상으로 합니다.

먼저 차트를 로컬에서 검증하고 설치할 클러스터를 확인합니다.

```sh
git clone https://github.com/pletorco/konduo-charts.git
cd konduo-charts
sh charts/konduo/scripts/install.sh --namespace konduo --dry-run
kubectl config current-context
```

선택된 클러스터가 맞으면 설치합니다. 스크립트가 `konduo` 네임스페이스와 필요한 Secret을 준비하고 최초 관리자 생성이 끝날 때까지 기다립니다.

```sh
sh charts/konduo/scripts/install.sh \
  --context "$(kubectl config current-context)" --namespace konduo
```

설치가 끝나면 출력된 `port-forward` 명령을 실행합니다. [로컬 화면](http://localhost:8080)에서 `admin`으로 접속해 초기 비밀번호를 변경하세요. [설치 가이드](docs/installation.md)에서 비밀번호 확인, 외부 DB 연결, 업그레이드 및 데이터 보존 절차를 확인할 수 있습니다.

## 검증 및 배포

Helm, Python 3, PyYAML, Task를 준비한 뒤 `task lint`로 두 차트와 설치 도구를 검증합니다. `task package:test`로 반복해서 만든 패키지가 동일한지 확인할 수 있습니다. 차트는 각각 독립적으로 버전을 관리합니다.

[릴리스 절차](docs/releasing.md) · [변경 이력](CHANGELOG.md) · [보안 제보](SECURITY.md) · [라이선스 적용 범위](NOTICE.md)

## 관련 링크

[제품 홈페이지](https://pletor.kr/konduo/ko/) · [기술 블로그](https://tech.pletor.kr/ko/) · [Docker Hub](https://hub.docker.com/u/pletorco) · [문제 신고](https://github.com/pletorco/konduo-charts/issues)
