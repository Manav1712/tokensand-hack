FROM alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f
RUN apk add --no-cache dnsmasq python3
COPY entrypoint.sh /entrypoint.sh
COPY http_catchall.py /http_catchall.py
RUN chmod +x /entrypoint.sh /http_catchall.py
ENTRYPOINT ["/entrypoint.sh"]
