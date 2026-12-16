import json
import logging

from gi.repository import Gio, GioUnix, GLib

from ..quickshell import call
from ..service import Property, method
from ..utils import systemd_unescape
from .portal import Portal


class UsbPortal(Portal):
    NAME = "org.freedesktop.impl.portal.Usb"
    version = Property(1)

    def __init__(self, conn: Gio.DBusConnection):
        super().__init__(conn)

        self.logger = logging.getLogger("UsbPortal")

    def get_app_name(self, app_id: str):
        info = GioUnix.DesktopAppInfo.new(f"{app_id}.desktop")
        return info.get_locale_string("Name")

    @method(pass_invocation=True)
    def AcquireDevices(
        self,
        invocation: Gio.DBusMethodInvocation,
        handle: str,
        _parent_window: str,
        app_id: str,
        devices: list[tuple],
        _options,
    ):
        def on_finish(output: str):
            if output.strip() == "dismissed":
                return (1, [])

            new_devices = [
                (id, {"writable": GLib.Variant("b", access["writable"])})
                for id, _, access in devices
            ]
            results = {
                "devices": GLib.Variant("a(sa{sv})", new_devices),
            }

            return (0, results)

        req = self.rq.request(handle)

        stripped_devices = []
        for id, info, access in devices:
            props = info["properties"]
            name = systemd_unescape(props.get("ID_MODEL_ENC", "Unknown"))
            vendor = systemd_unescape(props.get("ID_VENDOR_FROM_DATABASE", "Unknown vendor"))
            writable = access.get("writable", False)

            stripped_devices.append({"name": name, "vendor": vendor, "writable": writable})

        self.call_and_wait(
            req,
            invocation,
            on_finish,
            "usb-portal",
            "show",
            self.get_app_name(app_id),
            json.dumps(stripped_devices)
        )
