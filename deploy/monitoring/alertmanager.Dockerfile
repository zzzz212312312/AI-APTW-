FROM prom/alertmanager:v0.27.0
COPY deploy/monitoring/alertmanager.yml /etc/alertmanager/alertmanager.yml
