FROM grafana/grafana:11.1.0
COPY deploy/monitoring/grafana/provisioning /etc/grafana/provisioning
COPY deploy/monitoring/grafana/dashboards /etc/grafana/dashboards
