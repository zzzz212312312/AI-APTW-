FROM maven:3.9-eclipse-temurin-17

ARG JMETER_VERSION=5.6.3
ARG JMETER_MIRROR=https://mirrors.aliyun.com/apache/jmeter/binaries

RUN set -eux; \
    (curl -fsSL "${JMETER_MIRROR}/apache-jmeter-${JMETER_VERSION}.tgz" -o /tmp/jmeter.tgz \
     || curl -fsSL "https://archive.apache.org/dist/jmeter/binaries/apache-jmeter-${JMETER_VERSION}.tgz" -o /tmp/jmeter.tgz); \
    tar -xzf /tmp/jmeter.tgz -C /opt; \
    rm -f /tmp/jmeter.tgz

ENV JMETER_HOME=/opt/apache-jmeter-${JMETER_VERSION}
ENV PATH=${JMETER_HOME}/bin:${PATH}

# 自研 Listener 与压测脚本内置，保证 Runner 环境一致
COPY listener/target/perfpilot-jmeter-listener.jar ${JMETER_HOME}/lib/ext/
COPY jmeter/target-baseline.jmx /tests/target-baseline.jmx

WORKDIR /tests
ENTRYPOINT ["jmeter", "-n", "-t", "/tests/target-baseline.jmx"]
