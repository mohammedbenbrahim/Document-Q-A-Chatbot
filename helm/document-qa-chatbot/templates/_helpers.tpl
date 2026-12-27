{{- define "document-qa.name" -}}{{ .Chart.Name }}{{- end }}
{{- define "document-qa.labels" -}}
app.kubernetes.io/name: {{ include "document-qa.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}
