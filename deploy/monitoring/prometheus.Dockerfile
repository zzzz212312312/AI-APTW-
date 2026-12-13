FROM prom/prometheus:v2.53.0
COPY deploy/monitoring/prometheus.yml /etc/prometheus/prometheus.yml
COPY deploy/monitoring/rules.yml /etc/prometheus/rules.yml
