#!/bin/sh
set -eu
umask 077
if [ "${1:-}" = gateway ]; then
    exec python -m uvicorn saas.gateway:app --host 0.0.0.0 --port 8000 --workers 1 --no-proxy-headers --no-access-log
fi
# Only mutable state lives in this volume. Upgrades never overwrite user settings.
if [ ! -f config.yaml ]; then cp /opt/jhub/config.example.yaml config.yaml; fi
# Only a random service credential, never the business data, is shared with the gateway.
if [ -n "${JHUB_WORKSPACE:-}" ]; then
    export JHUB_PASSWORD_FILE=/var/lib/jhub-bridge/access-password
else
    export JHUB_PASSWORD_FILE=/var/lib/jhub/access-password
fi
if [ ! -e "$JHUB_PASSWORD_FILE" ]; then
    python -c 'import secrets; print(secrets.token_urlsafe(24))' > "$JHUB_PASSWORD_FILE"
fi
# Docker restart reuses /tmp and often the old X server PID. This display
# belongs exclusively to this container (never bind-mount the host X socket).
export DISPLAY=:99
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99
Xvfb "$DISPLAY" -screen 0 1440x900x24 -nolisten tcp -noreset &
xpid=$!
for _ in $(seq 1 100); do
    kill -0 "$xpid" || exit 1
    if [ -S /tmp/.X11-unix/X99 ]; then break; fi
    sleep 0.1
done
[ -S /tmp/.X11-unix/X99 ] || { echo 'Xvfb did not start' >&2; exit 1; }
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --no-proxy-headers --no-access-log
