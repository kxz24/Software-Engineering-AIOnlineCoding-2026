FROM aicoding-project-judge:latest
RUN python3 -m pip install --no-cache-dir pyftpdlib==2.0.0 \
    && mkdir -p /sandbox/ftp-scratch && chmod 1777 /sandbox/ftp-scratch
