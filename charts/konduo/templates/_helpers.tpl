{{- define "konduo.name" -}}
{{- default .Release.Name .Values.nameOverride | trunc 45 | trimSuffix "-" -}}
{{- end -}}
{{- define "konduo.labels" -}}
app.kubernetes.io/name: konduo
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}
{{- define "konduo.image" -}}
{{- $repo := required "image.repository is required" .repository -}}
{{- if .digest -}}
{{- printf "%s@%s" $repo .digest -}}
{{- else -}}
{{- printf "%s:%s" $repo (required "image.tag or image.digest is required" .tag) -}}
{{- end -}}
{{- end -}}
{{- define "konduo.security" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: {drop: [ALL]}
{{- end -}}
{{- define "konduo.dbHost" -}}
{{- if eq .Values.database.mode "bundled" -}}
{{- include "konduo.name" . -}}-postgresql
{{- else -}}
{{- required "database.host is required for external databases" .Values.database.host -}}
{{- end -}}
{{- end -}}
{{- define "konduo.selfMonitorEndpoint" -}}
{{- if .Values.selfMonitor.endpoint -}}
{{- .Values.selfMonitor.endpoint -}}
{{- else -}}
{{- printf "http://%s.%s.svc:%v" (include "konduo.name" .) .Release.Namespace .Values.service.port -}}
{{- end -}}
{{- end -}}
{{- define "konduo.backendEnv" -}}
- {name: PORT, value: "8080"}
- {name: ENV_FILE, value: /data/.env}
- {name: PLUGIN_PACKAGE_DIR, value: /app/data/plugins}
- {name: KONDUO_PLUGIN_RUNTIME_ROOT, value: /tmp/konduo/plugin-runtime}
- {name: DB_TYPE, value: postgres}
- {name: DB_HOST, value: {{ include "konduo.dbHost" . | quote }}}
- {name: DB_PORT, value: {{ .Values.database.port | quote }}}
- {name: DB_NAME, value: {{ .Values.database.name | quote }}}
- {name: DB_USER, value: {{ .Values.database.user | quote }}}
- {name: DB_SSLMODE, value: {{ .Values.database.sslMode | quote }}}
{{- if .Values.database.transportPolicy }}
- {name: KONDUO_DB_TRANSPORT_POLICY, value: {{ .Values.database.transportPolicy | quote }}}
{{- end }}
{{- if .Values.database.existingSecret.name }}
- name: DB_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ .Values.database.existingSecret.name }}
      key: {{ .Values.database.existingSecret.passwordKey }}
{{- end }}
- name: JWT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ required "runtimeSecret.name is required" .Values.runtimeSecret.name }}
      key: {{ .Values.runtimeSecret.jwtKey }}
- name: KONDUO_SECRET_KEY
  valueFrom:
    secretKeyRef:
      name: {{ .Values.runtimeSecret.name }}
      key: {{ .Values.runtimeSecret.encryptionKey }}
- name: KONDUO_SECRET_OLD_KEY
  valueFrom:
    secretKeyRef:
      name: {{ .Values.runtimeSecret.name }}
      key: {{ .Values.runtimeSecret.oldEncryptionKey }}
      optional: true
{{- if .Values.database.caSecret.name }}
- {name: PGSSLROOTCERT, value: /run/konduo-db-ca/ca.crt}
{{- end }}
{{- with .Values.backend.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}
{{- /* Self-monitoring inputs belong to the long-running backend only; the one-shot
bootstrap Job must not receive the monitoring account or metrics token. */ -}}
{{- define "konduo.selfMonitorEnv" -}}
{{- $extra := dict }}
{{- range .Values.backend.extraEnv }}{{ $_ := set $extra .name true }}{{ end }}
{{- if not (hasKey $extra "KONDUO_SELF_MONITOR_ENDPOINT") }}
- name: KONDUO_SELF_MONITOR_ENDPOINT
  value: {{ include "konduo.selfMonitorEndpoint" . | quote }}
{{- end }}
{{- if .Values.selfMonitor.metricsTokenSecret.name }}
- name: KONDUO_METRICS_BEARER_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ .Values.selfMonitor.metricsTokenSecret.name }}
      key: {{ .Values.selfMonitor.metricsTokenSecret.key }}
{{- end }}
{{- if .Values.database.monitor.existingSecret.name }}
- name: KONDUO_POSTGRES_MONITOR_USER
  valueFrom:
    secretKeyRef:
      name: {{ .Values.database.monitor.existingSecret.name }}
      key: {{ .Values.database.monitor.existingSecret.userKey }}
- name: KONDUO_POSTGRES_MONITOR_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ .Values.database.monitor.existingSecret.name }}
      key: {{ .Values.database.monitor.existingSecret.passwordKey }}
{{- end }}
{{- end -}}
{{- define "konduo.dbMount" -}}
{{- if .Values.database.caSecret.name }}
- {name: db-ca, mountPath: /run/konduo-db-ca, readOnly: true}
{{- end }}
{{- end -}}
{{- define "konduo.dbVolume" -}}
{{- if .Values.database.caSecret.name }}
- name: db-ca
  secret:
    secretName: {{ .Values.database.caSecret.name }}
    items:
      - {key: {{ .Values.database.caSecret.key }}, path: ca.crt}
{{- end }}
{{- end -}}
