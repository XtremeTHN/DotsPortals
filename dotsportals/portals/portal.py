import re
import logging
from collections.abc import Callable

from gi.repository import Gio, GLib, GObject

from ..quickshell import call
from ..service import Service
from ..utils import ret_variant, return_with_error
from .request import Request, RequestFactory

def split_commas(s: str) -> list[str]:
    parts, cur = [], []
    it = iter(s)
    for ch in it:
        if ch == "\\":
            nxt = next(it, "")
            cur.append(nxt)      # keep the escaped char, drop the backslash
        elif ch == ",":
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts

class Portal(Service):
    def __init__(self, conn: Gio.DBusConnection):
        self.rq = RequestFactory(self.NAME, conn)
        super().__init__(conn)

    def call_and_wait(
        self,
        req: Request,
        invocation: Gio.DBusMethodInvocation,
        callback: Callable[..., tuple],
        target: str,
        function: str,
        *args,
    ):
        """
        Calls a quickshell function, waits for its finished signal, and then handles errors, decodes the output and calls the callback with a dismissed argument.
        Finishes request when done calling callback or on an exception.
        """

        def finish_cb(out: GLib.Bytes, error: Exception | None, _):
            if error is not None:
                return return_with_error(invocation, req, error)

            data = out.get_data()

            _in = split_commas(data.decode())
            val = callback(*_in)
            invocation.return_value(ret_variant(invocation, val))

            req.finish()

        call(target, function, *args, callback=finish_cb, cancellable=req.cancellable)


class DotsPortals(GObject.Object):
    def __init__(self):
        super().__init__()

        self.bus_id = None
        self.logger = logging.getLogger("DotsPortals")
        self.portals_types: dict[str, Portal] = {}
        self.portals_instances: dict[str, Portal] = {}

    def add_portal(self, portal: Portal):
        self.portals_types[portal.NAME] = portal

    def get_portal(self, name: str) -> Portal:
        return self.portals_instances[name]

    def unown(self):
        if self.bus_id is None:
            self.logger.warning("bus_id is None")
            return

        Gio.bus_unown_name(self.bus_id)
        self.logger.info("Unowned service")

    def own(self):
        self.bus_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            "org.freedesktop.impl.portal.desktop.dotsportals",
            Gio.BusNameOwnerFlags.NONE,
            self.bus_acquired,
            self.name_acquired,
            self.name_lost,
        )

        self.logger.info("Owned service")

    def bus_acquired(self, conn: Gio.DBusConnection, name: str):
        failed_items = []
        for iface, portal in self.portals_types.items():
            self.logger.info(f'Registering portal "{iface}"...')
            try:
                p: Portal = portal(conn) # pyright: ignore
            except Exception as e:
                self.logger.exception(f"Couldn't register portal \"{iface}\"", exc_info=e)
                continue

            self.portals_instances[iface] = p

            conn.register_object(
                "/org/freedesktop/portal/desktop",
                p.info,
                p.method_handler,
                p.property_get,
                p.property_set,
            )

        for x in failed_items:
            self.portals_types.pop(x)

    def name_acquired(self, conn, name): ...

    def name_lost(self, conn, name): ...
