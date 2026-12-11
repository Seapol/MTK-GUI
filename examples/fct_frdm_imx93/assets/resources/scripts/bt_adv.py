#!/usr/bin/env python3
"""Register a BLE advertisement for the FRDM-IMX93 DUT.

BlueZ 5.x D-Bus API. Keeps the advertisement registered for TTL seconds,
then unregisters it and exits. The stdout markers are consumed by the FCT
step ``BT discoverable``:

    ADV_REGISTERED   advertisement accepted by BlueZ
    ADV_EXPIRED      TTL elapsed and advertisement removed
    ADV_ERROR ...    registration failed
"""

import os
import sys

import dbus
import dbus.service
import dbus.mainloop.glib
from gi.repository import GLib

ADAPTER = os.environ.get("BT_ADAPTER", "hci0")
LOCAL_NAME = os.environ.get("BT_LOCAL_NAME", "FRDM-IMX93-DUT")
TTL = int(sys.argv[1]) if len(sys.argv) > 1 else 150


class Advertisement(dbus.service.Object):
    PATH = "/org/bluez/%s/advertisement0" % ADAPTER

    def __init__(self, bus):
        super().__init__(bus, self.PATH)
        self.props = {
            "Type": dbus.String("peripheral"),
            "LocalName": dbus.String(LOCAL_NAME),
            "ServiceUUIDs": dbus.Array([], signature="s"),
        }

    @dbus.service.method(
        "org.freedesktop.DBus.Properties",
        in_signature="ss",
        out_signature="v",
    )
    def Get(self, interface, prop):
        return self.props.get(prop, dbus.String(""))

    @dbus.service.method(
        "org.freedesktop.DBus.Properties",
        in_signature="s",
        out_signature="a{sv}",
    )
    def GetAll(self, interface):
        return self.props

    @dbus.service.method(
        "org.bluez.LEAdvertisement1",
        in_signature="",
        out_signature="",
    )
    def Release(self):
        print("ADV_RELEASED", flush=True)


def main():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    manager = dbus.Interface(
        bus.get_object("org.bluez", "/org/bluez/%s" % ADAPTER),
        "org.bluez.LEAdvertisingManager1",
    )
    props = dbus.Interface(
        bus.get_object("org.bluez", "/org/bluez/%s" % ADAPTER),
        "org.freedesktop.DBus.Properties",
    )
    try:
        if not bool(props.Get("org.bluez.Adapter1", "Powered")):
            props.Set("org.bluez.Adapter1", "Powered", dbus.Boolean(True))
    except Exception as exc:  # transient controller state; advertise anyway
        print("ADV_POWER_WARN %s" % exc, flush=True)

    ad = Advertisement(bus)
    loop = GLib.MainLoop()
    stopped = {"value": False}

    def stop():
        if stopped["value"]:
            return False
        stopped["value"] = True
        try:
            manager.UnregisterAdvertisement(dbus.ObjectPath(ad.PATH))
        except Exception as exc:
            print("ADV_UNREGISTER_WARN %s" % exc, flush=True)
        print("ADV_EXPIRED", flush=True)
        loop.quit()
        return False

    def registered():
        print("ADV_REGISTERED", flush=True)
        GLib.timeout_add_seconds(TTL, stop)

    def failed(exc):
        print("ADV_ERROR %s" % exc, flush=True)
        loop.quit()

    manager.RegisterAdvertisement(
        dbus.ObjectPath(ad.PATH),
        dbus.Dictionary({}, signature="sv"),
        reply_handler=registered,
        error_handler=failed,
    )
    # Safety net if BlueZ never calls the reply handler.
    GLib.timeout_add_seconds(TTL + 5, stop)
    loop.run()


if __name__ == "__main__":
    main()
