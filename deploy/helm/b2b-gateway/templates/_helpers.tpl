{{- define "gw.name" -}}{{ .Release.Name }}{{- end -}}

{{- define "gw.labels" -}}
app.kubernetes.io/name: b2b-gateway
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "gw.selector" -}}
app.kubernetes.io/name: b2b-gateway
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
