# 차트 배포

**한국어** · [English](releasing.en.md)

1. 변경한 차트의 `Chart.yaml`에서 `version`을 올리고 [변경 내역](../CHANGELOG.md)을 갱신합니다. 애플리케이션 버전과 차트 버전은 독립적으로 관리합니다.
2. Linux에서 Helm 3.19.0, Python 3와 PyYAML, ripgrep, GNU tar, gzip, Task를 준비하고 `task lint`와 `task package:test`를 실행합니다. 새 환경에서 설치도 확인합니다.
3. 검증된 main 커밋에 `konduo-X.Y.Z` 또는 `konduo-postgresql-X.Y.Z` 형식의 보호된 태그를 푸시합니다. 차트별로 별도 태그를 사용합니다.
4. GitHub Actions의 **Charts**가 해당 패키지와 SHA256SUMS를 GitHub Releases에 올립니다. 같은 버전에 다른 파일을 올리지 않습니다. 수정하려면 새 버전을 배포하세요.
5. **Helm repository**가 공개 릴리스의 체크섬을 확인하고 GitHub Pages 인덱스를 다시 만듭니다. 필요하면 main에서 이 워크플로를 수동 실행합니다. Pages의 배포 소스는 GitHub Actions입니다.

`helm repo update konduo` 후 `helm search repo konduo/ --versions`로 게시 버전을 확인하세요.
