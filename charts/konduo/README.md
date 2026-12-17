# Konduo Community

**한국어** · [English](README.en.md) · [설치 및 운영 가이드](https://github.com/pletorco/konduo-charts/blob/main/docs/installation.md)

프런트엔드와 백엔드를 한 Pod에서 실행합니다. Service는 프런트엔드만 노출하고, 프런트엔드가 API와 WebSocket 요청을 백엔드로 전달합니다.

## 새 환경에 설치

이 차트 디렉터리에서 Helm 3.19 이상, kubectl, Python 3.9 이상을 사용합니다. Kubernetes 1.32 이상과 기본 StorageClass가 필요합니다. 먼저 클러스터에 변경을 가하지 않고 렌더링을 검증합니다.

```sh
sh scripts/install.sh --context "$(kubectl config current-context)" \
  --namespace konduo --dry-run
```

`kubectl config current-context`로 대상을 확인한 뒤 다음을 실행합니다. 스크립트는 누락된 네임스페이스와 Secret을 만들고 내장 PostgreSQL(20Gi PVC)과 Konduo를 설치합니다.

```sh
sh scripts/install.sh --context "$(kubectl config current-context)" --namespace konduo
```

설치가 끝나면 출력된 명령으로 포트를 연결합니다. `konduo-initial-admin` Secret의 `password` 값을 안전한 환경에서 확인하고 [관리 화면](http://localhost:8080)에 `admin`으로 로그인해 변경하세요. 다음 업그레이드에서 `bootstrap.enabled=false`로 설정합니다.

옵션을 생략하면 스크립트는 `default` 컨텍스트와 실행 디렉터리 이름에 `-konduo`를 붙인 네임스페이스를 사용합니다. 설치된 릴리스를 덮어쓰지 않습니다. 설치에 실패했거나 릴리스 없이 PVC가 남아 있다면 기존 키와 데이터베이스의 상태부터 확인하세요.

## 주요 설정

| 항목 | 용도 |
| --- | --- |
| `backend.image`, `frontend.image` | 두 이미지를 같은 버전으로 지정합니다. `digest`가 `tag`보다 우선합니다. |
| `database.mode` | `bundled`는 단일 PostgreSQL StatefulSet을 만듭니다. `external`은 기존 DB의 쓰기 주소를 사용합니다. |
| `runtimeSecret.name` | `JWT_SECRET`과 `KONDUO_SECRET_KEY`를 담은 Secret입니다. 업그레이드 시 유지합니다. |
| `database.existingSecret.name` | `password` 키를 참조합니다. 내장 DB에서 필수입니다. |
| `bootstrap.existingSecret.name` | 최초 관리자 생성 Job이 `password` 키를 읽습니다. |
| `selfMonitor.metricsTokenSecret.name` | `/metrics` 접근을 제어하는 32바이트 이상 토큰을 참조합니다. |
| `database.monitor.existingSecret.name` | PostgreSQL 모니터링 전용 계정의 `username` 및 `password`를 참조합니다. |
| `manual.enabled` | 기본값은 `false`입니다. 사용하려면 호환되는 `manual.image`를 지정합니다. |

[전체 설정](values.yaml) · [내장 DB 예제](examples/bundled.yaml) · [외부 DB 추가 설정](examples/external.yaml)
