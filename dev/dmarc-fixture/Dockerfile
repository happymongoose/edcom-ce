FROM debian:bookworm-slim@sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends dovecot-imapd ca-certificates && rm -rf /var/lib/apt/lists/* && groupadd -g 5000 mailfixture && useradd -u 5000 -g 5000 -d /mail/corpus mailfixture && mkdir -p /mail/corpus && chown -R 5000:5000 /mail
COPY dev/dmarc-fixture/dovecot.conf /etc/dovecot/dovecot.conf
COPY dev/dmarc-fixture/users /etc/dovecot/fixture-users
ENTRYPOINT ["/usr/sbin/dovecot","-F"]
