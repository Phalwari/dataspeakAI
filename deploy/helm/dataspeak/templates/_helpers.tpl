{{- define "dataspeak.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "dataspeak.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "dataspeak.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "dataspeak.secretName" -}}
{{- if .Values.existingSecret -}}
{{- .Values.existingSecret -}}
{{- else -}}
{{- printf "%s-secrets" (include "dataspeak.fullname" .) -}}
{{- end -}}
{{- end -}}

{{- define "dataspeak.labels" -}}
app.kubernetes.io/name: {{ include "dataspeak.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}
