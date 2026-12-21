FROM kalilinux/kali-rolling

ENV DEBIAN_FRONTEND=noninteractive

RUN printf 'deb http://http.kali.org/kali kali-rolling main contrib non-free non-free-firmware\n' > /etc/apt/sources.list && \
    apt-get -o Acquire::Retries=5 update && \
    apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
      ca-certificates \
      curl \
      wget \
      libcap2-bin \
      nmap \
      netcat-traditional \
      python3 \
      python3-requests \
      jq \
      dnsutils \
      iproute2 \
      redis-tools \
      default-mysql-client && \
    # 移除 nmap file capabilities，避免普通 Docker 容器因 capability bounding set 拒绝执行。
    # Remove nmap file capabilities so regular Docker containers do not reject execution via the capability bounding set.
    setcap -r /usr/lib/nmap/nmap 2>/dev/null || true && \
    setcap -r /usr/bin/nmap 2>/dev/null || true && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

CMD ["sleep", "infinity"]
