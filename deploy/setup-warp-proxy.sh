#!/usr/bin/env bash
# Install Cloudflare WARP as a local SOCKS5 proxy on 127.0.0.1:40000, and nothing more.
#
# In its default mode WARP takes over the machine's routes, which cuts off SSH. So this script
# sets proxy mode first, checks that it took, and arms a 5-minute automatic disconnect before
# connecting. Any failed check exits non-zero and disconnects. Ubuntu/Debian, run as root:
#
#   sudo SSH_CHECK_FROM_LAPTOP=1 ./setup-warp-proxy.sh
#
# At the end it waits for you to open a second SSH session and run `touch /run/lucid-warp-ok`.
# Without that file the disconnect goes ahead.
set -euo pipefail

readonly PROXY_PORT=40000
readonly POT_PORT=4416
readonly ROLLBACK_UNIT=lucid-warp-rollback
readonly CONFIRM_FILE=/run/lucid-warp-ok
readonly CONFIRM_SECONDS=240
readonly TRACE_URL=https://www.cloudflare.com/cdn-cgi/trace

say() { printf '%s\n' "$*"; }
die() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root"
[[ ${SSH_CHECK_FROM_LAPTOP:-} == 1 ]] ||
  die "set SSH_CHECK_FROM_LAPTOP=1 once you are ready to open a second SSH session"

warp() { warp-cli --accept-tos "$@"; }

snapshot=$(mktemp -d)
armed=0
connected=0
cleanup() {
  local status=$?
  if [[ $status -ne 0 && $connected -eq 1 ]]; then
    warp-cli --accept-tos disconnect || true
    say "WARP disconnected."
  fi
  # On failure the timer stays armed as a second line of defence.
  [[ $status -eq 0 || $armed -eq 0 ]] || say "The 5-minute disconnect timer is still armed."
  rm -rf "$snapshot"
}
trap cleanup EXIT

# Routes without counters that change by themselves (IPv6 router lifetimes).
take_snapshot() {
  ip route show table all | sed -E 's/ expires [0-9]+sec//' | sort >"$snapshot/route4.$1"
  ip -6 route show table all | sed -E 's/ expires [0-9]+sec//' | sort >"$snapshot/route6.$1"
  cat /etc/resolv.conf >"$snapshot/dns.$1"
}

# Every listener on a port must be on loopback; no listener at all is a failure too.
assert_loopback_only() {
  local port=$1 addresses
  addresses=$(ss -H -ltn "sport = :$port" | awk '{print $4}')
  [[ -n $addresses ]] || die "nothing is listening on port $port"
  while read -r address; do
    [[ $address == "127.0.0.1:$port" || $address == "[::1]:$port" ]] ||
      die "port $port is open on $address, expected loopback only"
  done <<<"$addresses"
}

if ! command -v warp-cli >/dev/null; then
  say "Installing cloudflare-warp"
  apt-get install -y curl gnupg lsb-release >/dev/null
  curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg |
    gpg --dearmor --yes -o /usr/share/keyrings/cloudflare-warp-archive-keyring.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-warp-archive-keyring.gpg] https://pkg.cloudflareclient.com/ $(lsb_release -cs) main" \
    >/etc/apt/sources.list.d/cloudflare-client.list
  apt-get update -qq
  apt-get install -y cloudflare-warp
fi
systemctl enable --now warp-svc
for _ in {1..20}; do warp status >/dev/null 2>&1 && break; sleep 1; done

# Asking for a second registration fails, so look first.
if warp registration show >/dev/null 2>&1; then
  say "Using the existing WARP registration"
else
  warp registration new
fi

take_snapshot before

warp mode proxy
warp proxy port "$PROXY_PORT"
grep -q "WarpProxy on port $PROXY_PORT" <<<"$(warp settings)" ||
  die "WARP is not in proxy mode on port $PROXY_PORT; not connecting"

rm -f "$CONFIRM_FILE"
systemctl stop "$ROLLBACK_UNIT.timer" 2>/dev/null || true
systemctl reset-failed "$ROLLBACK_UNIT.service" 2>/dev/null || true
systemd-run --unit="$ROLLBACK_UNIT" --on-active=5m /usr/bin/warp-cli --accept-tos disconnect
systemctl is-active --quiet "$ROLLBACK_UNIT.timer" || die "the rollback timer did not start"
armed=1

connected=1
warp connect
for _ in {1..30}; do
  trace=$(curl -fsS --max-time 5 -x "socks5h://127.0.0.1:$PROXY_PORT" "$TRACE_URL" 2>/dev/null || true)
  grep -q '^warp=on$' <<<"$trace" && break
  sleep 1
done
grep -q '^warp=on$' <<<"$trace" || die "the proxy answers without warp=on"

take_snapshot after
for part in route4 route6 dns; do
  diff -u "$snapshot/$part.before" "$snapshot/$part.after" || die "$part changed after connecting"
done
grep -q '^warp=off$' <<<"$(curl -fsS --max-time 10 "$TRACE_URL")" ||
  die "ordinary traffic is going through WARP too"

assert_loopback_only "$PROXY_PORT"
if systemctl is-active --quiet bgutil-pot; then assert_loopback_only "$POT_PORT"; fi

say "Checks passed. From your laptop, open a NEW SSH session and run: sudo touch $CONFIRM_FILE"
for ((i = 0; i < CONFIRM_SECONDS; i++)); do
  if [[ -e $CONFIRM_FILE ]]; then
    systemctl stop "$ROLLBACK_UNIT.timer"
    rm -f "$CONFIRM_FILE"
    say "Confirmed. WARP proxy: socks5h://127.0.0.1:$PROXY_PORT"
    exit 0
  fi
  sleep 1
done
die "no confirmation from a second SSH session"
