# Authoritative BIND for PyDDNS with any number of zones, updated by PyDDNS
# through RFC 2136 dynamic updates signed with a TSIG key (DNS_BACKEND=rfc2136).
FROM debian:bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends bind9 bind9-dnsutils \
 && rm -rf /var/lib/apt/lists/*

COPY entrypoint.sh /usr/local/bin/pyddns-bind-entrypoint
RUN chmod 755 /usr/local/bin/pyddns-bind-entrypoint

EXPOSE 53/udp 53/tcp
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD dig +short +time=2 +tries=1 @127.0.0.1 version.bind chaos txt >/dev/null || exit 1

ENTRYPOINT ["/usr/local/bin/pyddns-bind-entrypoint"]
