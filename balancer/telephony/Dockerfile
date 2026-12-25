FROM ubuntu:24.04
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends asterisk asterisk-moh-opsound-wav \
 && rm -rf /var/lib/apt/lists/*
COPY conf/ /etc/asterisk/
COPY sounds/ /usr/share/asterisk/sounds/en/
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
EXPOSE 8088
ENTRYPOINT ["/entrypoint.sh"]
