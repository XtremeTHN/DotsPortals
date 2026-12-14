import logging

from gi.repository import Gio, GLib

from ..quickshell import call
from ..service import method
from ..utils import exec_with_output
from .errors import Failed, InvalidArgument
from .portal import Portal, split_commas


class WallpaperPortal(Portal):
    NAME = "org.freedesktop.impl.portal.Wallpaper"

    def __init__(self, conn: Gio.DBusConnection):
        super().__init__(conn)

        self.logger = logging.getLogger("WallpaperPortal")

    @method(pass_invocation=True)
    def SetWallpaperURI(
        self,
        invocation: Gio.DBusMethodInvocation,
        handle: str,
        app_id: str,
        parent_window: str,
        uri: str,
        options: dict,
    ):
        """
        0: Success, the request is carried out
        1: The user cancelled the interaction
        2: The user interaction was ended in some other way
        """
        file = Gio.File.new_for_uri(uri)
        path = file.get_path() if file.is_native() and file.query_exists() else None
        if path is None:
            raise InvalidArgument("Currently not native files are not supported")

        req = self.rq.request(handle)
        completed = False

        def finish_with_result(result: int):
            nonlocal completed
            if completed:
                return
            completed = True

            try:
                invocation.return_value(GLib.Variant("(u)", (result,)))
            finally:
                req.finish()

        def finish_with_error(error: Exception):
            nonlocal completed
            if completed:
                return
            completed = True

            try:
                invocation.return_dbus_error(Failed.name, " ".join(error.args))
            finally:
                req.finish()

        def on_matugen_finished(out: GLib.Bytes, error, _):
            if error is not None:
                finish_with_error(error)
                return

            finish_with_result(0)

        def on_finished(out: GLib.Bytes, error, cancellable):
            if error is not None:
                finish_with_error(error)
                return

            # TODO: use set_on
            self.logger.info(out.get_data())
            operation, _set_on, color_scheme  = split_commas(out.get_data().decode().strip())
            dismissed = operation != "apply"

            if dismissed:
                finish_with_result(1)
                return

            exec_with_output(
                self.logger,
                ["matugen", "image", path, "--prefer", "lightness", "--type", color_scheme],
                on_matugen_finished,
                cancellable=cancellable,
            )

        try:
            call(
                "wallpaper-portal",
                "show",
                app_id,
                options.get("set-on", "background"),
                path,
                callback=on_finished,
                cancellable=req.cancellable,
            )
        except Exception:
            req.finish()
            raise
