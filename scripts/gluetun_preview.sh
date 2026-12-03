#!/bin/sh
set -eu
umask 077

handoff=/picker-vpn
candidate=$handoff/candidate.conf
saved=/gluetun/wireguard/wg0.conf
child=
current=

publish() {
    printf '%s\n' "$2" > "$handoff/.$1"
    mv "$handoff/.$1" "$handoff/$1"
}

digest() {
    if [ -s "$1" ]; then sha256sum "$1" | cut -d ' ' -f 1; fi
}

stop_tunnel() {
    if [ -n "$child" ]; then
        kill "$child" 2>/dev/null || true
        for _ in 1 2 3 4 5; do
            if ! kill -0 "$child" 2>/dev/null; then break; fi
            sleep 1
        done
        kill -KILL "$child" 2>/dev/null || true
        wait "$child" 2>/dev/null || true
        child=
    fi
}

trap 'stop_tunnel; exit 0' TERM INT
mkdir -p /gluetun/wireguard
while true; do
    touch "$handoff/ready"
    verified=$(digest "$saved")
    pending=$(digest "$candidate")
    if [ -n "$pending" ] && [ "$pending" = "$current" ] && \
       [ "$pending" = "$(cat "$handoff/commit" 2>/dev/null || true)" ]; then
        # Promotion keeps the running process and copies only the exact profile
        # for which Picker has just verified the real outbound path.
        if cp "$candidate" /gluetun/wireguard/.verified && \
           [ "$pending" = "$(digest /gluetun/wireguard/.verified)" ]; then
            mv /gluetun/wireguard/.verified "$saved"
            verified=$pending
        fi
        rm -f /gluetun/wireguard/.verified
    fi
    publish saved "$verified"

    profile=$candidate
    selected=$pending
    if [ -z "$pending" ]; then
        profile=$saved
        selected=$verified
    fi
    if [ "$selected" != "$current" ] || { [ -n "$child" ] && ! kill -0 "$child" 2>/dev/null; }; then
        publish running ''
        stop_tunnel
        current=$selected
        if [ -n "$current" ]; then
            WIREGUARD_CONF_SECRETFILE="$profile" /gluetun-entrypoint &
            child=$!
            publish running "$current"
        fi
    fi
    sleep 2
done
