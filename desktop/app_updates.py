"""Shared app-update controls and coordinated restart."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from contextlib import suppress
from threading import Event

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot


class AppUpdates(QObject):
    changed = Signal()

    def __init__(self, controller, root, profile, command, processes, *, enabled=True):
        super().__init__(controller)
        self.controller = controller
        self.command = command
        self.processes = processes
        self.profile = profile.absolute()
        self.data = self.profile / "updates"
        self.pending = self.data / "pending.json"
        mac = sys.platform == "darwin"
        self.app = (root.parent.parent if mac else root).resolve()
        self.helper = root / ("Updater/VoxDropUpdater" if mac else "tools/VoxDropUpdater.exe")
        self.version = ""
        if enabled and self.helper.is_file():
            with suppress(OSError):
                self.version = (root / "Desktop/version.txt").read_text(encoding="utf-8").strip()
        self.message = ""
        self.mode = "idle"
        self.offer = {}
        self.stage = None
        self.draining_cancel = Event()
        self.trial_timer = QTimer(self)
        self.trial_timer.timeout.connect(self.check_trial)

    @Property("QVariantMap", notify=changed)
    def state(self):
        return {
            "enabled": bool(self.version),
            "message": self.message,
            "mode": self.mode,
            "version": self.offer.get("version", ""),
        }

    def show(self, mode, text):
        self.mode = mode
        self.message = text
        self.changed.emit()

    def helper_command(self, command, *args, timeout):
        result = self.processes.run(
            [str(self.helper), command, str(self.app), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "Der Update-Helfer meldet einen Fehler.")
        return result.stdout.strip()

    @Slot()
    def check(self):
        if not self.version or self.mode not in ("idle", "available"):
            return
        self.offer = {}
        self.show("checking", "VoxDrop sucht nach einer stabilen Version …")

        def finished(offer, error):
            if error:
                self.show("idle", error)
            elif offer:
                self.offer = offer
                size = round(offer["size"] / 2**20)
                self.show("available", f"VoxDrop {offer['version']} ist verfügbar ({size} MB).")
            else:
                self.show("idle", f"VoxDrop {self.version} ist aktuell.")

        self.controller.submit(
            lambda: json.loads(self.helper_command("check", timeout=40)), finished
        )

    @Slot()
    def download(self):
        if self.mode != "available":
            return
        version = self.offer["version"]
        self.show("downloading", f"VoxDrop {version} wird im Hintergrund heruntergeladen und geprüft …")

        def finished(path, error):
            if error:
                self.show("available", error)
                return
            self.stage = Path(path)
            self.show("downloaded", "Update geprüft. Die laufende Transkription wird vor dem Neustart fertiggestellt.")

        self.controller.submit(
            lambda: self.helper_command("prepare", version, timeout=46 * 60), finished
        )

    def save_pending(self, state):
        self.data.mkdir(parents=True, exist_ok=True)
        temporary = self.pending.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(self.pending)

    def read_pending(self):
        try:
            state = json.loads(self.pending.read_text(encoding="utf-8"))
            stage = Path(state["stage"])
        except (OSError, ValueError, TypeError, KeyError):
            return None
        directory = self.app.parent if sys.platform == "darwin" else self.app
        if stage.parent != directory or not stage.name.startswith(".voxdrop-update-") or stage.is_symlink():
            return None
        if state.get("old") != self.version and state.get("new") != self.version:
            return None
        return stage, state

    def preparation_receipt(self):
        """Restore the pre-update queue mode when the replacement starts."""
        if not self.version or (pending := self.read_pending()) is None:
            return None
        stage, state = pending
        expected = ""
        with suppress(OSError, ValueError):
            expected = json.loads((stage / "launch.json").read_text(encoding="utf-8"))["version"]
        if self.version != (expected or state["old"]):
            return None
        if state["resume"]:
            self.command("queue-pause", "off")
        return stage, bool(expected)

    def watch_trial(self):
        if self.version and self.read_pending() is not None:
            self.trial_timer.start(500)

    def check_trial(self):
        if (pending := self.read_pending()) is None:
            self.trial_timer.stop()
            return
        stage, state = pending
        with suppress(OSError):
            if self.version == state["new"] and (stage / "abort").read_text(encoding="utf-8") == self.version:
                self.trial_timer.stop()
                self.controller.requestQuit()

    def confirm_startup(self, receipt):
        if receipt is None:
            return
        stage, trial = receipt
        self.trial_timer.stop()
        if trial:
            temporary = stage / "ready.tmp"
            temporary.write_text(self.version, encoding="utf-8")
            temporary.replace(stage / "ready")
        self.pending.unlink(missing_ok=True)
        if trial:
            message = f"VoxDrop {self.version} ist bereit."
            with suppress(OSError, ValueError):
                result = json.loads((self.data / "result.json").read_text(encoding="utf-8"))
                message = result.get("error") or message
            self.show("idle", message)

    @Slot()
    def restart(self):
        app = self.controller
        if self.mode != "downloaded" or not app.ready or app.busy or app.quitting:
            return
        if app.state["settingsDirty"]:
            app.notify("Speichere oder verwirf deine offenen Einstellungen vor dem Update.", True)
            return
        app.busy = True
        app.changed.emit()
        self.draining_cancel.clear()
        self.show("waiting", "VoxDrop wartet auf den Abschluss der laufenden Verarbeitung …")

        def drain():
            status = json.loads(self.command("status", "--limit", 1))
            self.save_pending({
                "stage": str(self.stage),
                "old": self.version,
                "new": self.offer["version"],
                "resume": not status["queue_paused"],
            })
            (self.data / "result.json").unlink(missing_ok=True)
            try:
                self.command("queue-pause", "on")
                while not self.draining_cancel.is_set():
                    status = json.loads(self.command("status", "--limit", 1))
                    if not status.get("current") and not status.get("immediate_count"):
                        return
                    self.draining_cancel.wait(1)
                raise RuntimeError("Das Update wurde verschoben.")
            except Exception:
                self.restore_queue()
                raise

        def finished(_, error):
            app.busy = False
            if error:
                self.show("downloaded", error)
                app.changed.emit()
                return
            try:
                filename = self.stage / self.helper.name
                shutil.copy2(self.helper, filename)
                with (self.data / "helper.log").open("w", encoding="utf-8") as log:
                    options = (
                        {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                        if sys.platform == "win32" else {"start_new_session": True}
                    )
                    subprocess.Popen(
                        [str(filename), "apply", str(self.app), str(self.stage), str(self.profile), str(os.getpid())],
                        stdin=subprocess.DEVNULL, stdout=log, stderr=log, **options,
                    )
            except OSError as error:
                app.submit(self.restore_queue, lambda *_: app.changed.emit())
                self.show("downloaded", str(error))
                return
            self.show("restarting", "VoxDrop wird aktualisiert …")
            app.requestQuit()

        app.submit(drain, finished)

    def restore_queue(self):
        if (pending := self.read_pending()) is not None:
            _, state = pending
            if state["resume"]:
                self.command("queue-pause", "off")
            self.pending.unlink(missing_ok=True)

    def shutdown_failed(self):
        if self.mode == "restarting":
            self.controller.submit(self.restore_queue, lambda *_: None)
            self.show("downloaded", "VoxDrop konnte noch nicht beendet werden. Bitte erneut versuchen.")
