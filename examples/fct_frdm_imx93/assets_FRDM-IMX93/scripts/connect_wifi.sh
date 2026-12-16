#!/bin/sh
# TEMPLATE - bring up Wi-Fi as a STATION and join the station's access point.
# Copy to your project assets/resources/scripts/ and fill the four AP_PROFILE
# values below by hand - they are project data, never written by the app.
# Idempotent.
#
# TWO deployment profiles, selected by ONE positional argument:
#
#   bash <path>/connect_wifi.sh router    external Wi-Fi router; the Windows
#                                         host PC joins the SAME AP
#   bash <path>/connect_wifi.sh hotspot   no router: the Windows host PC itself
#                                         is the AP (Host PC hotspot)
#
# Both profiles are configured on the Equipment page. For `router`, the GUI
# uses the ACTIVE Router Wi-Fi AP profile (Equipment > Router > Wi-Fi AP) and
# rewrites the two ROUTER lines in a temporary deployment copy; the file on
# disk stays unchanged. This lets an operator store several AP profiles
# (name + SSID + password) and switch between them without editing this file.
#
# SECURITY: credentials are never passed on the command line. The console
# echoes the command, so a credential on the row would end up in the Console
# Log and in the DUT PDF report. There is no WIFI_SSID / WIFI_PASSWORD intake
# and no silent fallback: a missing or unknown profile fails loudly before
# anything is touched.
#
# Success/fail markers (the FCT console step matches these):
#   WIFI_CONNECTED_OK <ip/prefix> profile=<profile> ssid=<ssid>
#   WIFI_CONNECT_FAIL ...

PROFILE="${1:-}"

# Machine-readable profile declaration. Keep the assignment form exactly as
# "<NAME>='<value>'" on one line: one name, one equals sign, one quoted value.
# The tracked values act as a fallback; the GUI's serial deployment rewrites
# the two ROUTER lines from the ACTIVE Equipment AP profile when one is set.
# HOTSPOT stays the in-file copy (Equipment > Host PC > Wi-Fi).
# An empty value is deliberate: the script then fails with
# "profile '<x>' is not configured yet" instead of joining the wrong AP.
AP_PROFILE_ROUTER_SSID='ChinaNet-4zEc-5G'
AP_PROFILE_ROUTER_PASSWORD='dgu3vcgs'
AP_PROFILE_HOTSPOT_SSID=''
AP_PROFILE_HOTSPOT_PASSWORD=''

case "$PROFILE" in
    router)
        SSID="$AP_PROFILE_ROUTER_SSID"
        PASS="$AP_PROFILE_ROUTER_PASSWORD"
        ;;
    hotspot)
        # the Windows host PC runs this AP itself (Equipment page:
        # Wireless mode = "Host PC hotspot (no router)",
        # Host PC AP SSID / Host PC AP password must match these two values)
        SSID="$AP_PROFILE_HOTSPOT_SSID"
        PASS="$AP_PROFILE_HOTSPOT_PASSWORD"
        ;;
    *)
        echo "WIFI_CONNECT_FAIL (unknown profile '$PROFILE'; expected router or hotspot)"
        exit 1
        ;;
esac

if [ -z "$SSID" ] || [ -z "$PASS" ]; then
    echo "WIFI_CONNECT_FAIL (profile '$PROFILE' is not configured yet)"
    exit 1
fi

WIFI_IF="${WIFI_IF:-mlan0}"

echo "Wi-Fi connect: bringing up $WIFI_IF..."

# make sure the RF driver is loaded: the loader lives in drivers/ next to this
# script's scripts/ directory. Probe-only - when the BSP already autoloaded the
# interface this is never reached.
if [ ! -d "/sys/class/net/$WIFI_IF" ]; then
    echo "Interface $WIFI_IF missing, loading RF drivers..."
    sh "$(dirname "$0")/../drivers/load_rf_drivers.sh" 2>/dev/null || true
    sleep 3
    echo "RF driver load attempt finished."
fi

# never run a local AP during the station test
killall -q hostapd 2>/dev/null
ip link set uap0 down 2>/dev/null
ip addr flush dev uap0 2>/dev/null

ip link set "$WIFI_IF" up
echo "Wi-Fi interface up, disabling power-save..."
# disable Wi-Fi power-save (the IW612 dozes and drops the association after
# ~1 min idle; the SFTP / iPerf / RSSI steps run long after the connect step
# and must keep the link alive)
iw dev "$WIFI_IF" set power_save off 2>/dev/null || true
wpa_passphrase "$SSID" "$PASS" > /tmp/wpa.conf
chmod 600 /tmp/wpa.conf
killall -q wpa_supplicant 2>/dev/null
sleep 1
echo "Starting wpa_supplicant..."
setsid sh -c "wpa_supplicant -i$WIFI_IF -c/tmp/wpa.conf -f/tmp/wpa.log" \
    </dev/null >/dev/null 2>&1 &
echo "Waiting for Wi-Fi association..."
sleep 4
echo "Association in progress (4s)..."
sleep 4
echo "Association in progress (8s)..."
sleep 4
echo "Association window complete, requesting DHCP lease..."
udhcpc -i "$WIFI_IF" -n -t 8 >/tmp/udhcpc.log 2>&1 &
UDHCPC_PID=$!
i=0
while kill -0 "$UDHCPC_PID" 2>/dev/null; do
    i=$((i + 1))
    sleep 3
    echo "DHCP in progress (${i}x3s)..."
done
wait "$UDHCPC_PID" 2>/dev/null
echo "DHCP attempt finished, checking default route..."
sleep 1
ip route | grep -q default || \
    { echo "No default route, retrying DHCP..."; \
      udhcpc -i "$WIFI_IF" -n -t 8 2>&1 | tee -a /tmp/udhcpc.log; }

# re-apply power-save OFF AFTER the association: wpa_supplicant / the IW612
# driver can re-enable power management once associated, and the link dozes +
# drops ~1 min later (this silently broke the SFTP / iPerf steps, which run
# long after the connect step)
echo "Re-applying power-save off..."
iw dev "$WIFI_IF" set power_save off 2>/dev/null || true
sleep 1

if ip -4 addr show "$WIFI_IF" | grep -q 'inet 192'; then
    echo "WIFI_CONNECTED_OK $(ip -4 addr show "$WIFI_IF" | awk '/inet/{print $2}') profile=$PROFILE ssid=$SSID"
else
    echo "WIFI_CONNECT_FAIL (profile=$PROFILE ssid=$SSID: no 192.x address from DHCP)"
    exit 1
fi
