#!/bin/bash
# Generates named.conf from the environment and starts BIND in the foreground.
#
#   DOMAINS         comma-separated zones to serve (e.g. "ddns.a.com,dyn.b.net").
#                   Falls back to ZONE so the old single-domain .env still works.
#   TSIG_KEY_NAME   key name shared with PyDDNS (DNS_TSIG_KEY_NAME)
#   TSIG_SECRET     base64 secret shared with PyDDNS (DNS_TSIG_SECRET)
#   TSIG_ALGORITHM  default hmac-sha256
#   RECORD_TTL      default TTL of new zone files (default 60)
#   NS_NAME         name server written in new zone files (default localhost.)
#
# Zone files live in /var/cache/bind/<zone>.zone, the same path the
# davd/docker-ddns image used, so existing records carry over.
set -euo pipefail

DOMAINS="${DOMAINS:-${ZONE:-}}"
TSIG_ALGORITHM="${TSIG_ALGORITHM:-hmac-sha256}"
RECORD_TTL="${RECORD_TTL:-60}"
NS_NAME="${NS_NAME:-localhost.}"

[ -z "$DOMAINS" ] && { echo "DOMAINS (or ZONE) is not set" >&2; exit 1; }
[ -z "${TSIG_KEY_NAME:-}" ] && { echo "TSIG_KEY_NAME is not set" >&2; exit 1; }
[ -z "${TSIG_SECRET:-}" ] && { echo "TSIG_SECRET is not set (generate one with: tsig-keygen -a hmac-sha256 pyddns)" >&2; exit 1; }

valid_name='^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$'
for v in "$TSIG_KEY_NAME" "$TSIG_ALGORITHM"; do
  [[ "$v" =~ $valid_name ]] || { echo "invalid value: $v" >&2; exit 1; }
done
[[ "$TSIG_SECRET" =~ ^[A-Za-z0-9+/=]+$ ]] || { echo "TSIG_SECRET must be base64" >&2; exit 1; }

CONF=/etc/bind/named.conf
cat > /etc/bind/pyddns-tsig.key <<KEY
key "${TSIG_KEY_NAME}" {
	algorithm ${TSIG_ALGORITHM};
	secret "${TSIG_SECRET}";
};
KEY
chmod 640 /etc/bind/pyddns-tsig.key
chown root:bind /etc/bind/pyddns-tsig.key

cat > "$CONF" <<CONFEOF
include "/etc/bind/pyddns-tsig.key";

options {
	directory "/var/cache/bind";
	recursion no;
	dnssec-validation no;
	allow-transfer { none; };
	listen-on { any; };
	listen-on-v6 { any; };
	version "PyDDNS";
};
CONFEOF

IFS=',' read -ra ZONES <<< "$DOMAINS"
for raw in "${ZONES[@]}"; do
  zone="$(echo "$raw" | tr -d '[:space:]' | tr 'A-Z' 'a-z')"
  zone="${zone%.}"
  [ -z "$zone" ] && continue
  [[ "$zone" =~ $valid_name ]] || { echo "invalid zone: $zone" >&2; exit 1; }

  cat >> "$CONF" <<ZONEEOF

zone "${zone}" {
	type primary;
	file "${zone}.zone";
	allow-query { any; };
	update-policy { grant ${TSIG_KEY_NAME} zonesub ANY; };
};
ZONEEOF

  if [ ! -f "/var/cache/bind/${zone}.zone" ]; then
    echo "creating zone file for ${zone}"
    cat > "/var/cache/bind/${zone}.zone" <<ZFILE
\$ORIGIN .
\$TTL 86400	; 1 day
${zone}		IN SOA	${NS_NAME} root.${zone}. (
				1          ; serial
				3600       ; refresh (1 hour)
				900        ; retry (15 minutes)
				604800     ; expire (1 week)
				86400      ; minimum (1 day)
				)
			NS	${NS_NAME}
\$ORIGIN ${zone}.
\$TTL ${RECORD_TTL}
ZFILE
  fi
  echo "serving zone ${zone}"
done

chown root:bind /var/cache/bind
chmod 770 /var/cache/bind
find /var/cache/bind -maxdepth 1 -type f -exec chown bind:bind {} +

named-checkconf "$CONF"
exec /usr/sbin/named -g -u bind -c "$CONF"
