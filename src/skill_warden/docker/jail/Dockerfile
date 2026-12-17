FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        strace=6.1-0.1 \
        curl=7.88.1-10+deb12u15 \
        python3=3.11.2-1+b1 \
        nodejs=18.20.4+dfsg-1~deb12u3 \
        libfaketime=0.9.10-2.1 \
        tar=1.34+dfsg-1.2+deb12u1 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 agent
COPY run-phase.sh /warden/run-phase.sh
RUN chmod 0755 /warden/run-phase.sh
CMD ["sleep", "infinity"]
