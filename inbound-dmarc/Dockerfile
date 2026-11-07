FROM alpine:3.24@sha256:3f4d6b32e26703c6082839234f43769d5046b3ac7c910033911d1e71d8cd630a
RUN apk add --no-cache postfix python3 py3-pip ca-certificates && apk upgrade --no-cache && addgroup -g 1001 edcom && adduser -D -u 1001 -G edcom edcom
COPY inbound-dmarc/requirements.txt /receiver/requirements.txt
RUN python3 -m venv --without-pip /venv && pip --python /venv install --no-cache-dir --require-hashes -r /receiver/requirements.txt && apk del py3-pip
COPY api/dmarc_spool.py /receiver/dmarc_spool.py
COPY inbound-dmarc/receiver.py /receiver/receiver.py
COPY inbound-dmarc/start.py /receiver/start.py
COPY inbound-dmarc/health.py /receiver/health.py
HEALTHCHECK --interval=60s --timeout=10s --start-period=15s --retries=3 CMD ["/venv/bin/python3","/receiver/health.py"]
EXPOSE 25
ENTRYPOINT ["/venv/bin/python3","/receiver/start.py"]
