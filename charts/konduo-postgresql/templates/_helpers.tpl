{{- define "konduo-postgresql.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "konduo-postgresql.clusterName" -}}
{{- default (printf "%s-postgresql" .Release.Name) .Values.cluster.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "konduo-postgresql.labels" -}}
app.kubernetes.io/name: {{ include "konduo-postgresql.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end }}
