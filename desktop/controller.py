"""Shared controller for the VoxDrop desktop interface."""

import json
import os
import subprocess
import sys
from contextlib import nullcontext, suppress
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event
from time import time

from model_storage import data_directory
from file_actions import reveal_in_explorer
from audio_preview import AudioPreview
from transcript_search import path_matches, run_content_search, transcript_path, history_category
from model_inventory import inventory, model_use, remove_model
from voice_tools import VoiceTools
from app_updates import AppUpdates
from command_process import CommandProcesses
from rows_model import StableRows
from network_wait import NetworkPermissionError, retry_network_permission
from download_status import parse_event, present as present_download, merge_servers
import profile_transfer
from shiboken6 import isValid
from PySide6.QtCore import (
    Property,
    QObject,
    QRunnable,
    QSettings,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ENGINE = ROOT / "Engine" if (ROOT / "Engine").is_dir() else ROOT
LOGO = (
    ROOT / "VoxDropLogo.png"
    if sys.platform == "darwin" and (ROOT / "VoxDropLogo.png").is_file()
    else ROOT / "assets/VoxDropLogo.png"
)
if not LOGO.is_file():
    LOGO = ROOT / "macos/VoxDropLogo.png"
NATIVE_PROFILE = (
    Path.home() / "Library/Application Support"
    if sys.platform == "darwin"
    else Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share"))
) / "VoxDrop"
PROFILE = Path(os.environ.get("VOXDROP_PROFILE", NATIVE_PROFILE))
MODEL_DATA = data_directory(PROFILE, ROOT)
CONFIG = PROFILE / "config.json"
DESKTOP_LOG = PROFILE / "service/desktop.log"
GPU = "metal" if sys.platform == "darwin" else "cuda"
GPU_NAME = {"metal": "Apple-GPU (Metal)", "cuda": "NVIDIA-GPU (CUDA)"}
TRAY_CONNECTED = "#199d61"
TRAY_DISCONNECTED = "#e14945"

MODELS = {
    "qwen3-asr-1.7b": "Qwen3-ASR 1.7B",
    "large-v3-turbo": "Whisper Large v3 Turbo",
}
STATES = {
    "active": "Aktiv",
    "paused": "Pausiert",
    "unavailable": "Ordner prüfen",
    "stopped": "Dienst aus",
    "seen": "Erkannt",
    "ready": "Wartet",
    "copying": "Kopiert",
    "transcribing": "Transkribiert",
    "exporting": "Export läuft",
    "done": "Erfolgreich",
    "failed": "Fehler",
    "blocked": "Blockiert",
    "superseded": "Neue Dateiversion",
    "cancelled": "Abgebrochen",
    "existing": "TXT bereits vorhanden",
    "duplicate": "Bereits transkribiert (gleicher Inhalt)",
}
DEFAULTS = {
    "folders": [],
    "folder_options": {},
    "include_subfolders": False,
    "create_output_subfolder": False,
    "output_subfolder": "_FERTIGGESTELLT",
    "interval_seconds": 30,
    "model": "qwen3-asr-1.7b",
    "language": "auto",
    "hardware": GPU,
    "speakers": True,
    "speaker_count": None,
    "dover_lap": False,
    "skip_silence": False,
    "monitoring": False,
    "gpu_budget_percent": 100,
    "windows_cpu_only": sys.platform == "win32",
}


def read_settings():
    if not CONFIG.is_file():
        return DEFAULTS.copy()
    saved = json.loads(CONFIG.read_text(encoding="utf-8"))
    if "folders" not in saved and (path := saved.get("input_dir")):
        saved["folders"] = [path]
    if saved.get("include_subfolders"):
        saved["create_output_subfolder"] = False
    return {**DEFAULTS, **saved}


COMMANDS=CommandProcesses()


def command(*arguments, progress=None, cancel=None):
    if arguments[0]=='start' and '--owner-pid' not in arguments:
        import psutil
        arguments=(*arguments,'--owner-pid',os.getpid(),'--owner-created',psutil.Process().create_time())
    python = Path(sys.executable)
    if python.name.casefold() == "pythonw.exe":
        python = python.with_name("python.exe")
    model_command=arguments[0]=='check-model-server' or (arguments[0]=='setup-models' and progress is not None)
    script=ENGINE/('model_download.py' if model_command else 'watch_service.py')
    def output(line):
        event=parse_event(line)
        if event is not None and progress is not None:progress(event)
    result = COMMANDS.run(
        [
            str(python),
            "-BEs",
            "-Xutf8",
            str(script),
            *([] if model_command else ["--state-dir",str(PROFILE / "service")]),
            *([] if model_command else ["--model-data",str(MODEL_DATA)]),
            *([str(arguments[0]),'--model-data',str(MODEL_DATA),*(str(value) for value in arguments[1:])]
              if model_command else [*(str(value) for value in arguments)]),
        ],
        cwd=ENGINE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        detached_start=arguments[0]=='start',
        allow_stop=arguments[0]=='stop',
        **(dict(on_stdout=output,cancel=cancel) if model_command else {}),
    )
    if result.returncode:
        details = result.stderr.strip() or result.stdout.strip()
        traceback = "Traceback (most recent call last):" in details
        if traceback or arguments[0] == "setup-models":
            with suppress(OSError):
                DESKTOP_LOG.parent.mkdir(parents=True, exist_ok=True)
                with DESKTOP_LOG.open("a", encoding="utf-8") as log:
                    log.write(
                        f"\n{datetime.now().isoformat(timespec='seconds')} · {arguments[0]}\n{details}\n"
                    )
        if arguments[0] == "setup-models" and "WinError 10013" in details:
            raise NetworkPermissionError(
                "Für den Modell-Download wurde die Netzwerkverbindung verweigert (Windows-Fehler 10013)."
            )
        if model_command:
            events=[parse_event(line) for line in result.stdout.splitlines()]
            errors=[event['message'] for event in events if event and event.get('phase')=='error']
            raise RuntimeError(errors[-1] if errors else 'Die Modellaktion konnte nicht abgeschlossen werden. Siehe Protokoll.')
        if traceback:
            if arguments[0] == "setup-models":
                raise RuntimeError("Die Modelle konnten nicht heruntergeladen werden.")
            raise RuntimeError(
                "Der VoxDrop-Dienst konnte die Aktion nicht abschließen."
            )
        raise RuntimeError(details or "VoxDrop-Dienst nicht verfügbar.")
    return result.stdout


def with_settings(settings, callback):
    PROFILE.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=PROFILE,
        prefix="settings-",
        suffix=".json",
        encoding="utf-8",
        mode="w",
        delete=False,
    ) as file:
        json.dump(settings, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
        temporary = Path(file.name)
    try:
        return callback(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def save_settings(settings):
    def apply(path):
        command("validate-settings", path)
        path.replace(CONFIG)

    with_settings(settings, apply)


def windows_login_item(enabled=None):
    if sys.platform != "win32":
        return False
    import winreg

    launcher = os.environ.get("VOXDROP_LAUNCHER")
    startup = r"Software\Microsoft\Windows\CurrentVersion\Run"
    name = "VoxDrop"
    expected = subprocess.list2cmdline([launcher, "--background"]) if launcher else None
    if enabled is None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup) as key:
                value, _ = winreg.QueryValueEx(key, name)
                # Keep the toggle on when VoxDrop is moved to a different folder.
                return bool(value)
        except FileNotFoundError:
            return False
    if enabled and expected is None:
        raise RuntimeError("Öffne VoxDrop.exe, um den Anmeldestart einzurichten.")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, startup) as key:
        if enabled:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, expected)
        else:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


def duration(value, all_units=False):
    if value is None:
        return "—"
    hours, remainder = divmod(max(0, int(value)), 3600)
    minutes, seconds = divmod(remainder, 60)
    parts = []
    if hours or all_units:
        parts.append(f"{hours} Std.")
    if minutes or all_units or hours:
        parts.append(f"{minutes} Min.")
    parts.append(f"{seconds} Sek.")
    return " ".join(parts)


def clock(value, format="%H:%M Uhr"):
    return datetime.fromtimestamp(value).strftime(format) if value is not None else "—"


def total_duration(job):
    start = job.get("transcription_started")
    end = job.get("finished")
    return (
        end - start
        if job["state"] == "done" and start is not None and end is not None
        else None
    )


def job_settings(job):
    return json.loads(job["settings"])


def output_path(job, *, transcript=False):
    if transcript:
        return transcript_path(job)
    source = Path(job["source"])
    archived = Path(job["completed_dir"]) / source.name
    settings = job_settings(job)
    moved = not settings.get("watch_path") or settings.get("move_media")
    return (
        archived
        if moved and job["state"] == "done" and not job.get("origin_job_id")
        else source
    )


def probe_detail_files(job):
    python = Path(sys.executable)
    if python.name.casefold() == "pythonw.exe":
        python = python.with_name("python.exe")
    keys = ("id", "source", "completed_dir", "state", "origin_job_id", "settings", "known_transcript_path")
    request = {key: job.get(key) for key in keys}
    try:
        result = COMMANDS.run(
            [str(python), "-BEs", "-Xutf8", str(HERE / "detail_files.py"), json.dumps(request)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Die Dateien sind derzeit nicht erreichbar. Prüfe Laufwerk oder Netzwerk und öffne die Details erneut.") from error
    if result.returncode:
        raise RuntimeError("Die Dateien dieses Vorgangs konnten nicht geprüft werden.")
    return json.loads(result.stdout)


def waveform(color):
    image = QPixmap(32, 32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 3)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    for index, height in enumerate((7, 15, 23, 15, 7)):
        x = 6 + 5 * index
        painter.drawLine(x, 16 - height // 2, x, 16 + height // 2)
    painter.end()
    return QIcon(image)


class Signals(QObject):
    finished = Signal(object, object)


class Worker(QRunnable):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.signals = Signals()

    def run(self):
        try:
            result = self.operation()
        except Exception as error:  # noqa: BLE001 - send failures to the GUI thread
            self.signals.finished.emit(None, str(error))
        else:
            self.signals.finished.emit(result, None)


class Controller(QObject):
    changed = Signal()
    foldersChanged = Signal()
    historyChanged = Signal()
    queueChanged = Signal()
    contentSearchProgress = Signal(int, str)
    dropConflictOpened = Signal()
    dropResolved = Signal()
    detailsOpened = Signal()
    audioPreviewOpened = Signal()
    audioPreviewClosed = Signal()
    recordDeletionOpened = Signal()
    recordDeletionClosed = Signal()
    recordDeleted = Signal()
    importPreviewOpened = Signal()
    transferProgress = Signal(str)
    windowRequested = Signal()
    networkPermissionChanged = Signal(bool)
    modelDownloadProgress = Signal(int, object)
    modelServerProgress = Signal(int, object)
    logo = Property(QUrl, lambda self: QUrl.fromLocalFile(str(LOGO)), constant=True)
    modelLocation = Property(str, lambda self: str(MODEL_DATA), constant=True)
    gpuName = Property(str, lambda self: GPU_NAME[GPU], constant=True)
    gpuValue = Property(str, lambda self: GPU, constant=True)
    nativePlatform = Property(str, lambda self: sys.platform, constant=True)
    voiceTools = Property(QObject, lambda self: self.voice_tools, constant=True)

    def __init__(self, *, preview=False):
        super().__init__()
        COMMANDS.reset()
        self.voice_tools = VoiceTools(self, PROFILE, MODEL_DATA, ENGINE, COMMANDS)
        self.app_updates = AppUpdates(self, ROOT, PROFILE, command, COMMANDS, enabled=not preview)
        self.quitting=False
        self.shutdown_complete=False
        self.playback_stopping=False
        self.stop_command_pending=False
        self.playback_stop_job=None
        self.preferences = QSettings(
            str(PROFILE / "layout.ini"), QSettings.Format.IniFormat
        )
        self.preview = preview
        self.draft = DEFAULTS.copy()
        self.saved_config = DEFAULTS.copy()
        self.paths = []
        self.snapshot = {}
        self.direct = {}
        self.pending = set()
        self.selected = None
        self.detail_files = {}
        self.detail_file_job = None
        self.detail_file_error = ""
        self.detail_checking = False
        self.detail_generation = 0
        self.delete_plan = {}
        self.delete_preparing = False
        self.deleting_record = False
        self.delete_error = ''
        self.delete_generation = 0
        self.delete_selection_count = 0
        self.audio_generation = 0
        self.audio_requested = False
        self.audio_preview = AudioPreview(self, volume=self.preferences.value("audioPreview/volume", 70, type=float))
        self.audio_preview.volumeChanged.connect(lambda volume: self.preferences.setValue("audioPreview/volume", volume))
        QApplication.instance().aboutToQuit.connect(self.audio_preview.close)
        self.history = []
        self.queue = []
        self.queue_model = StableRows(self)
        self.history_model = StableRows(self)
        self.history_model_scope = None
        self.queue_all = []
        self.queue_query = ''
        self.history_query = ''
        self.history_page = 0
        self.content_token = ''
        self.content_running = False
        self.content_status = ''
        self.content_cancel = Event()
        self.content_done = Event()
        self.content_done.set()
        self.clearing = False
        self.transfer_running = False
        self.transfer_status = ''
        self.transfer_cancel = Event()
        self.transfer_done = Event(); self.transfer_done.set()
        self.export_options = dict(profile_transfer.DEFAULT_OPTIONS)
        self.import_options = dict(profile_transfer.DEFAULT_OPTIONS)
        self.import_preview = {}
        self.import_archive = None
        self.import_identity = None
        self.import_mappings = []
        self.import_media_directory = str(Path.home() / 'Documents/VoxDrop-Migration')
        self.transferProgress.connect(self.set_transfer_progress)
        self.reset_generation = 0
        self.content_generation = 0
        self.contentSearchProgress.connect(self.content_search_progress)
        QApplication.instance().aboutToQuit.connect(self.content_cancel.set)
        self.queue_dragging = False
        self.queue_compact = self.preferences.value("queueCompact", True, type=bool)
        self.order = self.preferences.value("historyOrder", "desc")
        self.filter = "all"
        self.ready = preview
        self.busy = False
        self.downloading = False
        self.model_items = []
        self.model_inventory_loading = False
        self.model_removing = False
        self.model_inventory_error = ""
        self.waiting_for_network = False
        self.network_cancel = Event()
        self.networkPermissionChanged.connect(self.network_permission_changed)
        QApplication.instance().aboutToQuit.connect(self.network_cancel.set)
        self.download_status = {}
        self.download_generation = 0
        self.server_generation = 0
        self.checking_model_server = False
        self.server_cancel = Event()
        self.modelDownloadProgress.connect(self.update_model_download)
        self.modelServerProgress.connect(self.update_model_server)
        QApplication.instance().aboutToQuit.connect(self.server_cancel.set)
        self.message = ""
        self.message_error = False
        self.message_at = 0
        self.drop_message = ""
        self.drop_error = False
        self.drop_plan = {}
        self.drop_backlog = []
        self.drop_timer = QTimer(self, interval=250)
        self.drop_timer.timeout.connect(self.drain_drops)
        self.refreshing = False
        self.checking = False
        self.next_probe = 0
        self.tray = None
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.history_search_timer = QTimer(self, interval=180, singleShot=True)
        self.history_search_timer.timeout.connect(self.refresh)

    settings = Property("QVariantMap", lambda self: self.draft, notify=changed)

    def can_remove_model(self):
        return (
            self.ready and not self.busy and not self.stop_command_pending and not self.quitting
            and not self.snapshot.get("current") and not self.snapshot.get("immediate_count")
        )

    @Property("QVariantMap", notify=changed)
    def modelStore(self):
        return {
            "items": self.model_items, "loading": self.model_inventory_loading,
            "removing": self.model_removing, "error": self.model_inventory_error,
            "processing": bool(self.snapshot.get("current") or self.snapshot.get("immediate_count")),
            "canRemove": bool(self.can_remove_model() and not self.model_inventory_loading),
        }

    @Slot()
    def reloadModelInventory(self):
        if self.model_inventory_loading or self.busy or self.quitting:
            return
        self.model_inventory_loading = True
        self.model_inventory_error = ""
        self.changed.emit()

        def updated(items, error):
            self.model_inventory_loading = False
            self.model_items = items or []
            self.model_inventory_error = error or ""
            self.changed.emit()

        self.submit(lambda: inventory(MODEL_DATA), updated)

    @Slot(str, str)
    def deleteInstalledModel(self, key, token):
        if not self.can_remove_model() or self.model_inventory_loading:
            return
        item = next((row for row in self.model_items
                     if row["id"] == key and row["present"] and row["token"] == token), None)
        if item is None:
            return
        self.busy = self.model_removing = True
        self.changed.emit()

        def finished(_result, error):
            self.model_removing = self.busy = False
            self.notify(error or f"{item['name']} wurde gelöscht.", bool(error))
            self.reloadModelInventory()
            self.refresh()

        self.submit(lambda: remove_model(MODEL_DATA, PROFILE / "service/jobs.sqlite3", key, token), finished)

    @property
    def drop_message(self):
        return self._drop_message

    @drop_message.setter
    def drop_message(self, text):
        self._drop_message = text
        self.drop_message_at = time() if text else 0
    folderPaths = Property(
        "QStringList", lambda self: self.paths, notify=foldersChanged
    )
    historyItems = Property(
        "QVariantList", lambda self: self.history, notify=historyChanged
    )
    queueItems = Property('QVariantList',lambda self:self.queue,notify=queueChanged)
    queueModel = Property(QObject, lambda self:self.queue_model, constant=True)
    historyModel = Property(QObject, lambda self:self.history_model, constant=True)
    audioPlayer = Property(QObject, lambda self: self.audio_preview, constant=True)
    recordDeletion = Property('QVariantMap',lambda self:dict(plan=self.delete_plan,preparing=self.delete_preparing,
        deleting=self.deleting_record,error=self.delete_error,selectionCount=self.delete_selection_count),notify=changed)
    dropPlan = Property('QVariantMap', lambda self: self.drop_plan, notify=changed)
    transfer = Property('QVariantMap', lambda self: dict(running=self.transfer_running, status=self.transfer_status,
        exportOptions=self.export_options, importOptions=self.import_options, preview=self.import_preview,
        mappings=self.import_mappings, mediaDirectory=self.import_media_directory), notify=changed)

    @Slot(str)
    def set_transfer_progress(self, text):
        self.transfer_status = text
        self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        busy = self.busy or self.stop_command_pending
        running = self.snapshot.get("running", False)
        service = self.snapshot.get("service") or {}
        job = self.snapshot.get("current")
        current = {}
        if job:
            settings = job_settings(job)
            hardware = settings.get("execution_hardware", settings.get("hardware", "cpu"))
            current = {
                "id": job['id'],
                "name": Path(job["source"]).name,
                "phase": ('Wird gestoppt …' if self.snapshot.get('queue_paused') else 'Wird abgebrochen …') if job.get('cancel_requested') else job.get("phase") or STATES.get(job["state"], job["state"]),
                "progress": job.get("progress"),
                "elapsed": duration(time() - job["started"])
                if job.get("started")
                else "",
                "model": MODELS.get(settings.get("model"), MODELS["large-v3-turbo"]),
                "hardware": GPU_NAME.get(hardware, "CPU"),
                "hardwareValue": hardware,
                "canCancel": job['state'] in ('copying','transcribing') and not job.get('publication_started') and not job.get('cancel_requested'),
            }
        checked = {path: self.folder_status(path) for path in self.paths}
        saved_paths = list(dict.fromkeys(self.saved_config.get('folders', [])))
        saved_options = self.saved_config.get('folder_options', {})
        enabled_paths = [path for path in saved_paths if not saved_options.get(path, {}).get('paused')]
        saved_checked = [self.folder_status(path) for path in enabled_paths]
        drop_latest = self.drop_message_at > self.message_at
        paused=self.snapshot.get('queue_paused',False)
        count=len(self.snapshot.get('queue',[]))
        finishing=bool(job and (job['state']=='exporting' or job.get('publication_started') or job.get('text_hash')))
        stopping=self.playback_stopping or bool(job and job.get('cancel_requested')) or bool(paused and finishing)
        active=bool(job or self.snapshot.get('immediate_count',0) or (running and not paused))
        if stopping:
            processing_status='Stopp: Das fertige Ergebnis wird noch sicher gespeichert.' if finishing else 'Wird gestoppt. Der Auftrag bleibt in der Warteschlange.'
        elif job:
            processing_status='Verarbeitung läuft. '+('Danach pausiert die Warteschlange.' if paused else f'{count} Dateien warten.')
        elif paused:
            processing_status='Gestoppt. ▶ Starten setzt die Warteschlange fort.'
        elif not running:
            processing_status='Gestoppt. ▶ Starten beginnt die Verarbeitung.'
        elif count:
            processing_status='Automatische Verarbeitung aktiv. Nächster Auftrag wird vorbereitet.'
        else:
            processing_status='Bereit. Neue Aufträge werden automatisch verarbeitet.'
        return {
            "ready": self.ready,
            "busy": busy,
            "downloading": self.downloading,
            "modelDownload": present_download(self.download_status),
            "checkingModelServer": self.checking_model_server,
            "waitingForNetwork": self.waiting_for_network,
            "running": running,
            "service": STATES.get(service.get("state"), "Aktiv")
            if running
            else "Dienst aus",
            "serviceError": service.get("error") or "",
            "graphicsHold": self.snapshot.get("graphics_hold", "") if sys.platform == "win32" else "",
            "windowsCpuOnly": sys.platform == "win32" and bool(self.saved_config.get("windows_cpu_only")),
            "monitoringEnabled": bool(self.saved_config.get('monitoring')),
            "folderCount": len(saved_paths),
            "pausedFolderCount": len(saved_paths) - len(enabled_paths),
            "canRescanFolders": self.ready and not busy and bool(enabled_paths)
                and bool(self.saved_config.get('monitoring')),
            "availableFolderCount": sum(bool(item.get('available') and not item.get('error')) for item in saved_checked),
            "folderWarnings": [item for item in saved_checked if item.get('error')],
            "settingsDirty": self.settings_dirty(),
            "settingsExist": CONFIG.is_file(),
            "current": current,
            "waiting": self.snapshot.get("waiting", 0),
            "queueCount": len(self.snapshot.get('queue',[])),
            "queuePaused": self.snapshot.get('queue_paused',False),
            "processingStatus": processing_status,
            "processingActive": active or stopping,
            "processingStopping": stopping,
            "canStopProcessing": self.ready and not self.quitting and active and not stopping,
            "canStartProcessing": self.ready and not busy and not self.quitting and
                not stopping and (paused or not running or (not job and count>0)),
            "queueImmediateCount": self.snapshot.get('immediate_count', 0),
            "queueCompact": self.queue_compact,
            "queueSearch": self.queue_query,
            "historySearch": self.history_query,
            "contentSearchRunning": self.content_running,
            "contentSearchStopping": self.content_running and self.content_cancel.is_set(),
            "contentSearchActive": bool(self.content_token),
            "contentSearchStatus": self.content_status,
            "dropMessage": self.drop_message,
            "dropError": self.drop_error,
            "checked": checked,
            "warnings": [
                checked[path]
                for path in dict.fromkeys(self.paths)
                if checked[path].get("error")
            ],
            "autostart": windows_login_item()
            if sys.platform == "win32"
            else self.snapshot.get("autostart", False),
            "modelsReady": self.models_present() and not self.downloading and self.download_status.get('phase') not in ('error','cancelled'),
            "message": self.message,
            "messageError": self.message_error,
            "feedbackText": self.drop_message if drop_latest else self.message,
            "feedbackError": self.drop_error if drop_latest else self.message_error,
            "feedbackDetails": '\n\n'.join(text for text in (self.message, self.drop_message) if text),
            "logAvailable": self.message_error and DESKTOP_LOG.is_file(),
            "filter": self.filter,
            "historyCounts": self.history_counts(),
            "globalHistoryCounts": self.snapshot.get('global_history_counts', self.history_counts()),
            "historyTotal": self.history_counts().get(self.filter, 0),
            "historyOffset": self.history_page * 250,
            "historyPage": self.history_page,
            "order": self.order,
            "canClear": bool(self.snapshot.get('has_stored_data',self.snapshot.get('stored_jobs',0)
                or self.snapshot.get('jobs') or self.snapshot.get('queue') or self.history_counts()['all'])) and not job and not busy,
            'quitting': self.quitting,
            'shutdownComplete': self.shutdown_complete,
        }

    @Property("QVariantMap", notify=changed)
    def detail(self):
        if self.selected is None:
            return {}
        job = self.selected
        settings = job_settings(job)
        hardware = settings.get("execution_hardware", settings.get("hardware", "cpu"))
        speakers = settings.get("speakers", True)
        known_result = job.get('result_kind') in ('existing','reused','duplicate')
        pending = job['state'] in ('seen', 'ready') and not known_result
        files = self.detail_files if self.detail_file_job == job["id"] else {}
        memory = job.get("peak_memory_bytes")
        method = {
            "dover-lap": f"DOVER-Lap ({job.get('speaker_passes') or 3} Durchgänge)",
            "single-fallback": "Einzellauf nach DOVER-Lap-Prüfung",
        }.get(job.get("speaker_method"), "Einzellauf")
        return {
            "name": Path(job["source"]).name,
            "path": str(output_path(job)),
            "originalPath": files.get("original", str(output_path(job))),
            "transcriptPath": files.get("transcript", str(output_path(job, transcript=True))),
            "canPlayOriginal": files.get("originalAvailable", False),
            "canDeleteRecord": history_category(job) is not None,
            "canRevealOriginal": files.get("originalAvailable", False),
            "canOpenTranscript": files.get("transcriptAvailable", False),
            "canRevealTranscript": files.get("transcriptAvailable", False),
            "filesChecking": self.detail_checking,
            "fileError": self.detail_file_error,
            "filesMessage": ("Dateien werden geprüft …" if self.detail_checking else
                             "Originaldatei nicht mehr am gespeicherten Ort gefunden." if files and not files.get("originalAvailable") else
                             "Für diesen Vorgang ist kein Transkript vorhanden." if files and not files.get("transcriptAvailable") else ""),
            "status": STATES.get(job["state"], job["state"]),
            "error": job.get("error") or "",
            "note": ({'existing':'Vorhandene TXT-Datei erkannt. Inhalt und Aufnahme wurden nicht durch VoxDrop gegengeprüft.',
                      'reused':f"Identischer Dateiinhalt: Ergebnis aus Auftrag {job.get('prior_job_id')} übernommen; keine erneute KI-Verarbeitung.",
                      'duplicate':f"Identischer Dateiinhalt wurde bereits in Auftrag {job.get('prior_job_id')} verarbeitet. Das frühere TXT ist nicht mehr unverändert verfügbar; bei Bedarf neu transkribieren."}.get(job.get('result_kind')) or job.get("speaker_note") or ""),
            "retry": job["state"] in {"blocked", "failed", "cancelled"},
            "repeat": job["state"] in {"done", "blocked", "failed", "cancelled", "existing", "duplicate"},
            "reveal": job["state"] in {'done','existing'} or bool(job.get('known_transcript_path')),
            "openTranscript": job['state'] in {'done','existing'} or bool(job.get('known_transcript_path')),
            "rows": [
                {"label": label, "value": str(value)}
                for label, value in (
                    (
                        "Gesamtdauer der Audiodatei",
                        duration(job.get("audio_seconds"), all_units=True),
                    ),
                    ("Erkannt", clock(job.get("detected"), "%d.%m.%Y %H:%M")),
                    ("Beginn", clock(job.get("started"), "%d.%m.%Y %H:%M")),
                    ("Ende", clock(job.get("finished"), "%d.%m.%Y %H:%M")),
                    ("Versuche", job.get("attempt", 0)),
                    (
                        "Modell für diesen Auftrag" if pending else "Modell verwendet",
                        ('Nicht bekannt (Bestandsdatei)' if job.get('result_kind')=='existing'
                         else 'Siehe Ursprungsauftrag') if known_result
                        else MODELS.get(settings.get("model"), MODELS["large-v3-turbo"]),
                    ),
                    (
                        "RAM-Auslastung verursacht",
                        f"{memory / 2**30:.2f} GiB Spitze".replace(".", ",")
                        if memory
                        else "—",
                    ),
                    ("Dauer Spracherkennung", 'Nicht erneut ausgeführt' if known_result else duration(job.get("speech_seconds"))),
                    (
                        "Verfahren der Sprecherzuordnung",
                        'Nicht neu bestimmt' if known_result else
                        ('DOVER-Lap geplant' if settings.get('dover_lap') else 'Einzellauf geplant') if pending and speakers else
                        ('Noch nicht ermittelt' if job['state'] in ('copying','transcribing','exporting') and not job.get('speaker_method') else method) if speakers else "Deaktiviert",
                    ),
                    (
                        "Dauer Sprecherzuordnung",
                        'Nicht erneut ausgeführt' if known_result else duration(job.get("speaker_seconds"))
                        if speakers
                        else "Deaktiviert",
                    ),
                    ("Dauer gesamt", duration(total_duration(job))),
                    ("Rechengerät", 'Keine neue Inferenz' if known_result else GPU_NAME.get(hardware, "CPU")),
                )
            ],
        }

    def submit(self, operation, callback, *, shutdown=False):
        if self.quitting and not shutdown:
            return
        task = Worker(operation)
        self.pending.add(task)

        def finish(result, error):
            self.pending.discard(task)
            if not isValid(self):
                return
            if shutdown or not self.quitting:
                callback(result, error)

        task.signals.finished.connect(finish, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    def notify(self, text="", error=False):
        self.message = text
        self.message_error = error
        self.message_at = time() if text else 0
        self.changed.emit()

    @Slot(bool)
    def network_permission_changed(self, waiting):
        if self.quitting:
            return
        self.waiting_for_network = waiting
        if self.downloading:
            if waiting:
                self.download_status.update(phase='waiting',bytesPerSecond=0,
                    message='Netzwerkzugriff verweigert (10013). Automatischer erneuter Versuch in fünf Sekunden.')
                self.changed.emit()
            self.notify(
                "Netzwerkzugriff verweigert (Windows 10013). Falls eine Freigabeanfrage erscheint, "
                "bestätige sie selbst. Ohne sichtbare Anfrage prüfe das Protokoll. "
                "VoxDrop versucht den Download alle fünf Sekunden erneut."
                if waiting else "Modelle werden heruntergeladen und geprüft …"
            )

    @Slot()
    def cancelNetworkWait(self):
        self.network_cancel.set()

    @Slot()
    def cancelModelServerCheck(self):
        self.server_cancel.set()

    def action(self, operation, success, *, downloading=False):
        if self.busy or self.stop_command_pending or not self.ready:
            return
        self.busy = True
        self.downloading = downloading
        if downloading:
            self.network_cancel.clear()
        self.notify(
            "Modelle werden heruntergeladen und geprüft …" if downloading else ""
        )

        def finished(result, error):
            self.busy = False
            self.downloading = False
            if downloading:
                self.download_status.update(phase='cancelled' if self.network_cancel.is_set() else 'error' if error else 'complete',
                    message=error or success,bytesPerSecond=0)
            if not error:
                self.refresh_saved_settings()
            self.notify(error or success, bool(error))
            if downloading and self.model_items:
                self.reloadModelInventory()
            self.refresh()

        self.submit(operation, finished)

    def start(self, background=False):
        if self.preview or self.busy or self.ready:
            return
        self.app_updates.watch_trial()
        self.busy = True
        self.changed.emit()

        def prepare():
            profile_transfer.recover_interrupted(PROFILE)
            resume = (
                sys.platform == "darwin"
                and PROFILE == NATIVE_PROFILE
                and command("prepare-app-data").strip() == "resume"
            )
            receipt = self.app_updates.preparation_receipt()
            settings = read_settings()
            if CONFIG.is_file():
                import psutil
                command('stop')
                command('start',CONFIG,'--owner-pid',os.getpid(),'--owner-created',psutil.Process().create_time())
            return settings, receipt

        def prepared(result, error):
            self.busy = False
            if error:
                self.notify(error, True)
                return
            settings, receipt = result
            self.draft = settings
            self.saved_config = dict(settings)
            self.paths = list(settings.get("folders", []))
            self.ready = True
            try:
                self.app_updates.confirm_startup(receipt)
            except OSError as error:
                self.notify(str(error), True)
            else:
                self.notify()
            self.foldersChanged.emit()
            self.timer.start()
            self.refresh()

        self.submit(prepare, prepared)

    @Slot()
    def retryPreparation(self):
        if self.ready:
            self.refresh()
            self.notify('Laufzeit bereit. Modelle installiert.' if self.models_present()
                        else 'Die gewählten Modelle müssen noch heruntergeladen werden.', not self.models_present())
        else:
            self.start()

    @Slot(str, "QVariant")
    def setSetting(self, key, value):
        if key in DEFAULTS and key != "folders":
            if self.draft.get(key) == value:
                return
            if key in ('model','speakers'):
                if self.downloading:return
                self.server_cancel.set()
                self.server_generation+=1
                self.download_generation+=1
                self.checking_model_server=False
                self.download_status={}
            self.draft[key] = value
            if value and key in ('include_subfolders', 'create_output_subfolder'):
                other = 'create_output_subfolder' if key == 'include_subfolders' else 'include_subfolders'
                self.draft[other] = False
            self.changed.emit()

    @Slot()
    def addFolder(self):
        self.paths.append("")
        self.foldersChanged.emit()
        self.changed.emit()

    @Slot(int)
    def removeFolder(self, index):
        if 0 <= index < len(self.paths):
            self.paths.pop(index)
            self.foldersChanged.emit()
            self.update_status()

    @Slot(int, str)
    def editFolder(self, index, text):
        if 0 <= index < len(self.paths) and self.paths[index] != text:
            self.paths[index] = text
            self.update_status()

    @Slot(int)
    def pickFolder(self, index):
        if 0 <= index < len(self.paths):
            folder = QFileDialog.getExistingDirectory(
                None, "Ordner auswählen", self.paths[index]
            )
            if folder:
                self.editFolder(index, os.path.normpath(folder))
                self.foldersChanged.emit()

    def config(self):
        paths = [path.strip() for path in self.paths if path.strip()]
        options = self.draft['folder_options']
        return {
            **self.draft,
            "folders": paths,
            "folder_options": {path: options[path] for path in paths if path in options},
            "output_subfolder": self.draft["output_subfolder"].strip(),
        }

    @staticmethod
    def folder_options_with(settings, path, key, value):
        options = dict(settings.get('folder_options', {}))
        choice = {'paused': False, 'output': 'global', **options.get(path, {}), key: value}
        if choice == {'paused': False, 'output': 'global'}:
            options.pop(path, None)
        else:
            options[path] = choice
        return options

    @Slot(str, str)
    def setFolderOutput(self, path, mode):
        path = path.strip()
        if path and mode in ('global', 'beside', 'subfolder'):
            self.draft['folder_options'] = self.folder_options_with(self.draft, path, 'output', mode)
            self.changed.emit()

    @Slot(str)
    def toggleFolderPause(self, path):
        path = path.strip()
        if not path or self.busy or self.stop_command_pending or self.quitting:
            return
        if path not in self.saved_config.get('folders', ()):
            paused = not self.draft['folder_options'].get(path, {}).get('paused', False)
            self.draft['folder_options'] = self.folder_options_with(self.draft, path, 'paused', paused)
            self.changed.emit()
            return
        saved = read_settings()
        if path not in saved['folders']:
            self.notify('Der Ordner ist nicht mehr in der gespeicherten Liste.', True)
            return
        paused = not saved['folder_options'].get(path, {}).get('paused', False)
        saved['folder_options'] = self.folder_options_with(saved, path, 'paused', paused)

        def apply():
            save_settings(saved)
            command('reconcile-folders', CONFIG)

        self.draft['folder_options'] = self.folder_options_with(self.draft, path, 'paused', paused)
        self.direct.pop(path, None)
        self.action(apply, 'Ordner pausiert.' if paused else 'Ordnerüberwachung fortgesetzt.')

    def refresh_saved_settings(self):
        # Preview/isolated tests must never read another profile's configuration.
        if not self.preview and CONFIG.parent == PROFILE:
            with suppress(OSError, ValueError):
                self.saved_config = read_settings()

    def settings_dirty(self):
        draft, saved = self.config(), dict(self.saved_config)
        for key in ('gpu_budget_percent', 'monitoring'):
            draft.pop(key, None)
            saved.pop(key, None)
        return draft != saved

    @Slot()
    def discardSettings(self):
        if self.busy:
            return
        self.refresh_saved_settings()
        self.draft = dict(self.saved_config)
        self.paths = list(self.saved_config.get('folders', []))
        self.foldersChanged.emit()
        self.changed.emit()

    @Property(str, notify=changed)
    def workspaceView(self):
        return self.preferences.value('workspace/view', 'auto')

    @Slot(str)
    def setWorkspaceView(self, value):
        if self.transfer_running:
            return
        if value in ('auto', 'focus'):
            self.preferences.setValue('workspace/view', value)
            self.preferences.sync()
            self.changed.emit()

    @Property(int, notify=changed)
    def workspaceHistoryWidth(self):
        return max(340, min(720, self.preferences.value('workspace/historyWidth', 390, type=int)))

    @Slot(int)
    def saveWorkspaceHistoryWidth(self, value):
        if self.transfer_running:
            return
        self.preferences.setValue('workspace/historyWidth', max(340, min(720, value)))
        self.preferences.sync()

    @Slot()
    def pickMedia(self):
        paths, _ = QFileDialog.getOpenFileNames(None, 'Aufnahmen einmalig hinzufügen', '',
            'Audio und Video (*.mp4 *.mkv *.mov *.webm *.avi *.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.wma);;Alle Dateien (*)')
        if paths:
            self.enqueueFolders([QUrl.fromLocalFile(path) for path in paths])

    @Slot()
    def pickDropFolder(self):
        path = QFileDialog.getExistingDirectory(None, 'Ordner einmalig samt Unterordnern hinzufügen')
        if path:
            self.enqueueFolders([QUrl.fromLocalFile(path)])

    @Slot("QVariantList")
    def enqueueFolders(self, urls):
        if not self.ready:
            return
        if self.busy or self.drop_plan:
            self.drop_backlog.extend(urls)
            self.drop_timer.start()
            self.drop_message = 'Weitere abgelegte Dateien/Ordner werden anschließend gemeinsam geprüft.'
            if self.drop_plan:
                self.drop_plan = {**self.drop_plan, 'notice': self.drop_message}
            self.changed.emit()
            return
        files = [url if isinstance(url, QUrl) else QUrl(url) for url in urls]
        paths = [url.toLocalFile() for url in files if url.isLocalFile()]
        if not paths or not self.models_present():
            self.drop_message = (
                "Lade zuerst die Modelle für die gewählte Konfiguration herunter."
                if paths
                else "Lege Dateien oder Ordner aus dem Dateimanager ab."
            )
            self.drop_error = True
            self.changed.emit()
            return

        settings = {
            **self.draft,
            "folders": [],
            "monitoring": False,
            "include_subfolders": True,
            "create_output_subfolder": False,
            "dropped_folders": paths,
        }
        self.busy = True
        self.drop_message = "Dateien und Ordner werden auf bestehende Aufträge geprüft …"
        self.drop_error = False
        self.changed.emit()

        def queue():
            plan = with_settings(
                settings, lambda file: json.loads(command("prepare-drop", file))
            )
            if not plan['has_conflicts']:
                plan['result'] = json.loads(command('resolve-drop', plan['token'], 'queue'))
                self.ensure_drop_service(plan['result'])
            return plan

        def queued(result, error):
            self.busy = False
            if error:
                self.drop_message, self.drop_error = error, True
            else:
                if 'result' in result:
                    self.show_drop_result(result['result'])
                else:
                    self.drop_plan = result
                    self.drop_message = 'Bereits bekannte Aufnahmen oder Probleme gefunden. Bitte im Dialog entscheiden.'
                    self.drop_error = bool(result['warnings'])
                    self.changed.emit()
                    self.dropConflictOpened.emit()
            self.changed.emit()
            self.refresh()

        self.submit(queue, queued)

    def ensure_drop_service(self, result):
        if result['pending']:
            if not CONFIG.exists():
                save_settings(DEFAULTS)
            command('start', CONFIG)

    def drain_drops(self):
        if not self.drop_backlog:
            self.drop_timer.stop()
        elif self.ready and not self.busy and not self.drop_plan:
            urls, self.drop_backlog = self.drop_backlog, []
            self.drop_timer.stop()
            self.enqueueFolders(urls)

    def show_drop_result(self, result):
        self.drop_message = (f"Neu eingereiht: {result['queued']}. Auswahl berücksichtigt: {result['selected']}. "
                             f"Ignoriert: {result['ignored']}. Bereits laufend: {result['active']}.")
        if result.get('interrupted'):
            self.drop_message += ' Der unterbrochene Auftrag wird anschließend erneut verarbeitet.'
        if result.get('export_finishes'):
            self.drop_message += ' Der begonnene Export wird zuerst sicher abgeschlossen.'
        if result.get('queue_remains_paused'):
            self.drop_message += ' Die übrige Warteschlange bleibt pausiert.'
        self.drop_error = bool(result['warnings'])
        if result['warnings']:
            self.drop_plan = dict(resolved=True, items=[], counts={}, warnings=result['warnings'], message=self.drop_message)
            self.changed.emit()
            self.dropConflictOpened.emit()
        else:
            self.drop_plan = {}
            self.dropResolved.emit()

    @Slot(str)
    def resolveDrop(self, action):
        if self.busy or not self.drop_plan or self.drop_plan.get('resolved'):
            return
        token = self.drop_plan['token']
        self.busy = True
        self.changed.emit()
        def apply():
            result = json.loads(command('resolve-drop', token, action))
            self.ensure_drop_service(result)
            return result
        def finished(result, error):
            self.busy = False
            if error:
                self.drop_plan = {**self.drop_plan, 'error': error}
                self.drop_error = True
            else:
                self.show_drop_result(result)
            self.changed.emit()
            self.refresh()
        self.submit(apply, finished)

    @Slot()
    def dismissDrop(self):
        if self.busy:
            return
        if not self.drop_plan.get('resolved'):
            self.drop_message = 'Drop verworfen. Bestehende Aufträge bleiben unverändert.'
            self.drop_error = False
        self.drop_plan = {}
        self.changed.emit()
        self.dropResolved.emit()

    @Slot(bool)
    def save(self, start):
        if start and not self.models_present():
            self.notify(
                "Lade zuerst die Modelle für die gewählte Konfiguration herunter.", True
            )
            return
        settings = self.config()
        folder_paths_changed = settings['folders'] != self.saved_config.get('folders')

        def save_and_start():
            save_settings(settings)
            if folder_paths_changed:
                command('reconcile-folders', CONFIG)
            if start:
                command("start", CONFIG)

        self.direct.clear()
        self.next_probe = 0
        self.action(
            save_and_start,
            "Hintergrunddienst wird gestartet."
            if start
            else "Einstellungen gespeichert.",
        )

    @Slot(int)
    def setGpuBudget(self, percent):
        if self.busy or self.stop_command_pending or self.quitting:
            return
        if not 10 <= percent <= 100:
            self.notify('Das GPU-Arbeitsbudget muss zwischen 10 und 100 % liegen.', True)
            return
        self.draft['gpu_budget_percent'] = percent
        self.changed.emit()
        def persist():
            # Persist only this live resource setting, not other unsaved edits.
            saved = read_settings()
            saved['gpu_budget_percent'] = percent
            save_settings(saved)
        self.action(persist, f'GPU-Arbeitsbudget: {percent} %. Gilt auch für den laufenden Auftrag.')

    @Slot(bool)
    def setAutostart(self, enabled):
        settings = dict(self.saved_config)

        def register():
            if enabled and not CONFIG.exists():
                save_settings(settings)
            if sys.platform == "win32":
                windows_login_item(enabled)
            else:
                command("autostart", "on" if enabled else "off", CONFIG)

        self.action(
            register,
            "Start bei der Anmeldung aktiviert."
            if enabled
            else "Start bei der Anmeldung deaktiviert.",
        )

    @Slot()
    def toggleMonitor(self):
        self.setMonitoring(not self.saved_config.get('monitoring', False))

    @Slot(bool)
    def setMonitoring(self, enabled):
        if self.busy or self.stop_command_pending or not self.ready:
            return
        def apply():
            settings = read_settings()
            settings['monitoring'] = enabled
            save_settings(settings)
            if not self.snapshot.get('running'):
                command('start', CONFIG)
        self.draft['monitoring'] = enabled
        self.action(apply, 'Ordnerüberwachung eingeschaltet.' if enabled else 'Ordnerüberwachung ausgeschaltet. Die Warteschlange wird separat gesteuert.')

    def models_present(self):
        if self.preview:
            return True
        model_root = MODEL_DATA / "models"
        selected = self.draft["model"]
        if selected == "large-v3-turbo":
            present = (model_root / selected / "model.bin").is_file()
        else:
            filename = (
                "qwen-windows-models.json"
                if sys.platform == "win32"
                else "qwen-models.json"
            )
            manifest = json.loads((ENGINE / filename).read_text(encoding="utf-8"))
            present = all(
                (model_root / name / file).is_file()
                for name, entry in manifest.items()
                for file in entry["files"]
            )
        speaker_files = (
            "config.yaml",
            "embedding/pytorch_model.bin",
            "segmentation/pytorch_model.bin",
            "plda/plda.npz",
            "plda/xvec_transform.npz",
        )
        return present and (
            not self.draft["speakers"]
            or all(
                (model_root / "speaker-detection" / file).is_file()
                for file in speaker_files
            )
        )

    @Slot()
    def downloadModels(self):
        selected = self.draft["model"]
        flags = [] if self.draft["speakers"] else ["--no-speakers"]
        if self.busy or self.stop_command_pending or not self.ready:
            return
        self.download_generation += 1
        generation = self.download_generation
        servers=self.download_status.get('servers',[])
        self.download_status=dict(phase='preparing',message='Dateien und Größen werden ermittelt …',servers=servers)

        def download():
            app = ROOT.parent.parent
            if (
                sys.platform == "darwin"
                and PROFILE == NATIVE_PROFILE
                and app.suffix == ".app"
                and app.parent.name != "VoxDrop"
            ):
                raise RuntimeError(
                    "Ziehe den gesamten Ordner „VoxDrop“ aus der DMG in den Programme-Ordner "
                    "und öffne darin VoxDrop.app. Dort werden auch die Modelle gespeichert."
                )
            try:
                MODEL_DATA.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=MODEL_DATA, prefix=".write-check-"):
                    pass
            except OSError as error:
                raise RuntimeError(
                    f"Der Modellspeicher ist nicht beschreibbar: {MODEL_DATA}. "
                    "Installiere den VoxDrop-Ordner in einem beschreibbaren Programme-Ordner."
                ) from error
            return retry_network_permission(
                lambda: command("setup-models", "--model", selected, *flags,
                    progress=lambda event:self.modelDownloadProgress.emit(generation,event),cancel=self.network_cancel),
                self.network_cancel,
                self.networkPermissionChanged.emit,
            )

        self.action(
            download,
            "Modelle sind einsatzbereit.",
            downloading=True,
        )

    @Slot(int,object)
    def update_model_download(self,generation,event):
        if self.quitting or generation!=self.download_generation:return
        servers=merge_servers(self.download_status.get('servers',[]),event.get('servers',[]))
        self.download_status={**event,'servers':servers}
        self.changed.emit()

    @Slot(int,object)
    def update_model_server(self,generation,event):
        if self.quitting or generation!=self.server_generation:return
        self.download_status['servers']=merge_servers(self.download_status.get('servers',[]),event.get('servers',[]))
        self.changed.emit()

    @Slot()
    def checkModelServer(self):
        if not self.ready or self.quitting or self.checking_model_server or (self.busy and not self.downloading):return
        self.server_generation+=1
        generation=self.server_generation
        selected=self.draft['model']
        flags=[] if self.draft['speakers'] else ['--no-speakers']
        self.server_cancel.clear()
        self.checking_model_server=True
        self.changed.emit()
        def check():
            return command('check-model-server','--model',selected,*flags,
                progress=lambda event:self.modelServerProgress.emit(generation,event),cancel=self.server_cancel)
        def finished(result,error):
            if generation!=self.server_generation:return
            self.checking_model_server=False
            if error:
                for server in self.download_status.get('servers',[]):
                    if server.get('state')=='checking':
                        server.update(state='unconfirmed',detail='Prüfung abgebrochen.' if self.server_cancel.is_set()
                                      else 'Prüfung konnte nicht abgeschlossen werden.',checkedAt=time(),latencyMs=None)
                self.notify(error,True)
            self.changed.emit()
        self.submit(check,finished)

    @Slot()
    def openLog(self):
        if DESKTOP_LOG.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(DESKTOP_LOG)))
        else:
            self.notify('Es wurde noch kein Diagnoseprotokoll angelegt.')

    @Slot(str)
    def checkFolders(self, path):
        self.check_folders(path)

    def check_folders(self, path="", *, automatic=False):
        if self.checking:
            return
        self.checking = True
        settings = self.config()
        if path:
            settings["folders"] = [path]
        elif automatic:
            settings["folders"] = [p for p in settings["folders"]
                                  if not settings['folder_options'].get(p, {}).get('paused')]
        if not automatic:
            self.notify("Ordner werden geprüft …")

        def finished(result, error):
            self.checking = False
            if error:
                if not automatic:
                    self.notify(error, True)
                return
            for item in result:
                self.direct[item["path"]] = {**item, "updated": time()}
            if not automatic:
                self.notify("Ordnerprüfung abgeschlossen.")
            self.update_status()

        self.submit(
            lambda: with_settings(
                settings, lambda file: json.loads(command("check", file))
            ),
            finished,
        )

    def refresh(self):
        if self.preview or self.refreshing or not self.ready or self.clearing or self.quitting:
            return
        self.refreshing = True
        order = self.order
        history_filter = self.filter
        query, token = self.history_query, self.content_token
        page = self.history_page
        reset_generation=self.reset_generation

        def finished(result, error):
            self.refreshing = False
            if self.clearing or reset_generation!=self.reset_generation:
                self.refresh()
                return
            if error:
                self.notify(error, True)
                return
            if (order, history_filter, query, token, page) != (self.order, self.filter, self.history_query, self.content_token, self.history_page):
                self.refresh()
                return
            self.snapshot = result
            self.refresh_saved_settings()
            last_page = max(0, (self.history_counts().get(self.filter, 0) - 1) // 250)
            if self.history_page > last_page:
                self.history_page = last_page
                self.refresh()
                return
            if self.playback_stopping and result.get('queue_paused') and (
                    not result.get('current') or result['current']['id'] != self.playback_stop_job):
                self.playback_stopping=False
                self.playback_stop_job=None
            if not result.get("running") and time() >= self.next_probe:
                self.next_probe = time() + self.draft["interval_seconds"]
                if self.paths:
                    self.check_folders(automatic=True)
            self.update_status()
            self.update_history()
            self.update_queue()
        def status():
            arguments = ['status', '--limit', '250', '--order', order, '--filter', history_filter,
                         '--search', query, '--offset', str(page * 250)]
            if token:
                arguments += ['--content-results', str(PROFILE / 'service/content-search-result.json'),
                              '--content-token', token]
            return json.loads(command(*arguments))
        self.submit(status, finished)

    def folder_status(self, path):
        path = path.strip()
        status = next(
            (row for row in self.snapshot.get("folders", []) if row["path"] == path), {}
        )
        direct = self.direct.get(path, {})
        if direct and (status.get("updated") or 0) <= direct["updated"]:
            return direct
        return status or direct

    def init_tray(self):
        if self.preview or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(waveform(TRAY_DISCONNECTED), self)
        self.menu = QMenu()
        self.status_action = self.menu.addAction("VoxDrop")
        self.status_action.setEnabled(False)
        self.menu.addAction("Hauptfenster öffnen", self.windowRequested.emit)
        self.monitor_action = self.menu.addAction("Dienst starten", self.toggleMonitor)
        self.menu.addSeparator()
        self.quit_action=self.menu.addAction('VoxDrop beenden',self.requestQuit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()
        self.update_status()

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.windowRequested.emit()

    @Slot(result=bool)
    def hasTray(self):
        return self.tray is not None and self.tray.isVisible()

    def cancelForegroundWork(self):
        self.app_updates.draining_cancel.set()
        self.voice_tools.shutdown()
        self.closeDetails()
        self.download_generation+=1
        self.server_generation+=1
        self.server_cancel.set()
        self.checking_model_server=False
        self.transfer_cancel.set()
        self.content_cancel.set()
        self.network_cancel.set()
        self.timer.stop()
        self.drop_timer.stop()
        self.history_search_timer.stop()
        COMMANDS.cancel()

    @Slot()
    def requestQuit(self):
        self.closeDetails()
        if self.quitting:
            return
        self.quitting=True
        self.busy=True
        self.cancelForegroundWork()
        self.notify('VoxDrop wird beendet. Überwachung und Verarbeitung werden gestoppt …')
        if self.tray:self.quit_action.setEnabled(False)

        def shutdown():
            if not self.transfer_done.wait(15):
                raise RuntimeError('Die Sicherung oder Wiederherstellung wird noch sicher abgeschlossen. Bitte erneut versuchen.')
            if not self.content_done.wait(6):
                raise RuntimeError('Die Detailsuche wird noch beendet. Bitte erneut versuchen.')
            return command('stop')

        def finished(result,error):
            if error:
                self.quitting=False
                self.busy=False
                self.stop_command_pending=False
                self.playback_stopping=False
                COMMANDS.reset()
                self.app_updates.shutdown_failed()
                if self.tray:self.quit_action.setEnabled(True)
                self.notify('VoxDrop konnte noch nicht vollständig beendet werden: '+error,True)
                self.timer.start()
                return
            self.shutdown_complete=True
            self.changed.emit()
            if self.tray:self.tray.hide()
            QApplication.instance().quit()
        self.submit(shutdown,finished,shutdown=True)

    @Slot()
    def ensureStopped(self):
        """Also cover native Cmd-Q/session quit paths outside the QML close button."""
        if self.shutdown_complete:
            return
        self.quitting=True
        self.cancelForegroundWork()
        self.content_done.wait(6)
        self.transfer_done.wait(15)
        try:
            command('stop')
            self.shutdown_complete=True
        except Exception as error:
            # The registered owner watchdog remains the independent crash fallback.
            print('VoxDrop-Beenden: '+str(error),file=sys.stderr)

    def update_status(self):
        if self.tray:
            options = self.saved_config.get('folder_options', {})
            paths = [self.folder_status(path) for path in self.saved_config.get('folders', [])
                     if path.strip() and not options.get(path, {}).get('paused')]
            available = bool(paths) and all(
                path.get("available") and not path.get("error") for path in paths
            )
            label = (
                "Alle Ordner verfügbar"
                if available
                else ("Ordner prüfen" if paths else "Keine Ordner eingerichtet")
            )
            self.status_action.setText(label)
            self.tray.setToolTip(f"VoxDrop – {label}")
            self.tray.setIcon(waveform(TRAY_CONNECTED if available else TRAY_DISCONNECTED))
            running = self.snapshot.get("running")
            self.monitor_action.setText(
                (
                    "Ordnerüberwachung pausieren"
                    if self.saved_config["monitoring"]
                    else "Ordnerüberwachung fortsetzen"
                )
                if running
                else "Ordnerüberwachung einschalten"
            )
            self.monitor_action.setEnabled(self.ready and not self.busy)
            if running:
                for path in paths:
                    if path.get("error") and (incident := path.get("incident")):
                        key = "incidents/" + path["path"]
                        if self.preferences.value(key) != incident:
                            self.tray.showMessage(
                                "VoxDrop – Ordner nicht verfügbar",
                                f"{path['path']}\n{path['error']}",
                                QSystemTrayIcon.MessageIcon.Warning,
                            )
                            self.preferences.setValue(key, incident)
        self.changed.emit()

    @Slot(str)
    def setFilter(self, value):
        self.history_page = 0
        self.filter = value
        self.changed.emit()
        self.update_history()
        self.refresh()

    @Slot(str)
    def setOrder(self, value):
        if self.transfer_running:
            return
        self.history_page = 0
        self.order = value
        self.preferences.setValue("historyOrder", value)
        self.changed.emit()
        self.update_history()
        self.refresh()

    @Slot(int)
    def setHistoryPage(self, page):
        last_page = max(0, (self.history_counts().get(self.filter, 0) - 1) // 250)
        page = max(0, min(last_page, page))
        if page != self.history_page:
            self.history_page = page
            self.changed.emit()
            self.refresh()

    def history_counts(self):
        counts = self.snapshot.get("history_counts")
        if counts is not None:
            return counts
        jobs = self.snapshot.get("jobs", [])
        counts={key:0 for key in ('all','errors','done','cancelled','existing')}
        for job in jobs:
            category=history_category(job)
            if category:
                counts[category]+=1
                counts['all']+=category!='existing'
        return counts

    def update_history(self):
        jobs = self.snapshot.get("jobs", [])
        jobs=[job for job in jobs if history_category(job) in (
            {'done','errors','cancelled'} if self.filter=='all' else {self.filter})]
        jobs = sorted(
            jobs,
            key=lambda job: (job["updated"], job["id"]),
            reverse=self.order == "desc",
        )
        history = []
        for job in jobs:
            finished = job.get("finished") if job["state"] == "done" else None
            history.append(
                {
                    "id": job["id"],
                    "name": Path(job["source"]).name,
                    "path": str(output_path(job)),
                    "status": 'Ergebnis übernommen' if job.get('result_kind')=='reused' else STATES.get(job["state"], job["state"]),
                    "updated": clock(job["updated"], "%d.%m.%Y"),
                    "audio": duration(job.get("audio_seconds"), all_units=True),
                    "start": clock(job.get("transcription_started")),
                    "elapsed": duration(total_duration(job)),
                    "end": clock(finished),
                    "finished": finished,
                    "repeat": bool(job.get("origin_job_id")),
                    "error": job["state"] in {"blocked", "failed"},
                    "errorText": job.get('error') or '',
                }
            )
        scope = (self.filter, self.order, self.history_query, self.content_token, self.history_page)
        if history != self.history or scope != self.history_model_scope:
            self.history = history
            self.history_model.update(history, reset=scope != self.history_model_scope)
            self.history_model_scope = scope
            self.historyChanged.emit()

    def update_queue(self):
        if self.queue_dragging:
            return
        queue=[]
        cpu_only = sys.platform == "win32" and self.saved_config.get("windows_cpu_only")
        for position, job in enumerate(self.snapshot.get('queue',[]), 1):
            settings=job_settings(job)
            size=job['size']
            queue.append(dict(
                id=job['id'],position=position,name=Path(job['source']).name,path=job['source'],
                status=('Aufnahme läuft / Datei gesperrt' if (job.get('error') or '').startswith('Aufnahme wird noch geschrieben') else 'Wartet auf Wiederholung') if job['state']=='failed' else STATES.get(job['state'],job['state']),
                size=f'{size/2**30:.2f} GiB' if size>=2**30 else f'{size/2**20:.1f} MiB',
                model=MODELS.get(settings.get('model'),settings.get('model','—')),
                language={'auto':'Automatisch','de':'Deutsch','en':'Englisch'}.get(settings.get('language'),'—'),
                hardware='CPU' if cpu_only else GPU_NAME.get(settings.get('hardware'),'CPU'),
                audio=duration(job.get('audio_seconds')),added=clock(job['detected'],'%d.%m. %H:%M'),
                retryAt=clock(job.get('retry_at')) if job.get('retry_at') else '',
                options=' · '.join(name for name,key in [('Stille','skip_silence'),('Sprecher','speakers'),('DOVER','dover_lap')] if settings.get(key)),
            ))
        self.queue_all = queue
        self.apply_queue_search()

    def apply_queue_search(self, *, reset=False):
        queue = [job for job in self.queue_all if path_matches(job['path'], self.queue_query)] if self.queue_query else self.queue_all
        if queue != self.queue:
            self.queue = queue
            self.queue_model.update(queue, reset=reset)
            self.queueChanged.emit()

    @Slot(str)
    def setQueueSearch(self, query):
        if query == self.queue_query:
            return
        self.queue_query = query
        self.apply_queue_search(reset=True)
        self.changed.emit()

    @Slot(str)
    def setHistorySearch(self, query):
        if query == self.history_query:
            return
        self.history_query = query
        self.history_page = 0
        self.content_token = ''
        if self.content_running:
            self.content_cancel.set()
            self.content_status = 'Detailsuche wird beendet …'
        else:
            self.content_status = ''
        self.changed.emit()
        self.history_search_timer.start()

    @Slot(int, str)
    def content_search_progress(self, generation, text):
        if generation == self.content_generation and self.content_running and not self.content_cancel.is_set():
            self.content_status = text
            self.changed.emit()

    @Slot()
    def startContentSearch(self):
        if self.content_running or self.busy or not self.history_query.strip():
            return
        self.content_generation += 1
        generation, query = self.content_generation, self.history_query
        self.content_cancel.clear()
        self.content_done.clear()
        self.content_token = ''
        self.content_running = True
        self.content_status = 'Detailsuche wird vorbereitet …'
        self.changed.emit()

        def search():
            if str(ENGINE) not in sys.path:
                sys.path.append(str(ENGINE))
            from platform_io import child_process
            try:
                return run_content_search(PROFILE / 'service/jobs.sqlite3', PROFILE / 'service/transcript-search.sqlite3',
                    PROFILE / 'service/content-search-result.json', query, self.content_cancel,
                    lambda text: self.contentSearchProgress.emit(generation, text),
                    lambda arguments, **options: child_process(arguments, cancellable=True, **options))
            finally:
                self.content_done.set()

        def finished(result, error):
            if generation != self.content_generation:
                return
            self.content_running = False
            if self.content_cancel.is_set() or query != self.history_query:
                self.content_status = 'Detailsuche gestoppt. Dateiname/Pfad wird weiter gefiltert.'
            elif error:
                self.content_status = error
            else:
                self.content_token = result['token']
                self.content_status = (f"Detailsuche: {result['matches']} Inhaltstreffer · "
                    f"{result['files']} Dateien geprüft · {result['skipped']} übersprungen")
            self.changed.emit()
            self.refresh()
        self.submit(search, finished)

    @Slot()
    def stopContentSearch(self):
        self.content_cancel.set()
        self.content_token = ''
        self.content_status = 'Detailsuche wird beendet …' if self.content_running else ''
        self.changed.emit()
        self.refresh()

    @Slot(bool)
    def setQueueCompact(self, compact):
        if self.transfer_running:
            return
        self.queue_compact = compact
        self.preferences.setValue("queueCompact", compact)
        self.preferences.sync()
        self.changed.emit()

    @Slot(bool)
    def setQueueDragging(self, active):
        self.queue_dragging=active
        if not active:
            self.update_queue()

    @Slot(int,int)
    def moveQueueItem(self, identifier, before):
        self.action(lambda:command('move-queue',identifier,before),'Reihenfolge gespeichert.')

    @Slot(int,str)
    def moveQueueRelative(self, identifier, direction):
        self.action(lambda:command('move-queue-relative',identifier,direction),'Reihenfolge gespeichert.')

    @Slot(int,int,bool)
    def moveQueueDrop(self, identifier, anchor, after):
        arguments = ['move-queue',identifier,anchor] + (['--after'] if after else [])
        self.action(lambda:command(*arguments),'Reihenfolge gespeichert.')

    @Slot(int)
    def cancelJob(self, identifier):
        self.action(lambda:command('cancel-job',identifier),'Auftrag wird abgebrochen; Originaldatei bleibt erhalten.')

    @Slot()
    def cancelQueue(self):
        self.action(lambda:command('cancel-queue'),
                    'Warteschlange geleert und pausiert. Aktive Ordner werden weiter eingelesen.')

    @Slot()
    def rescanFolders(self):
        if not self.state['canRescanFolders']:
            return
        def rescan():
            command('start', CONFIG)
            command('rescan-folders', CONFIG)
        self.action(rescan, 'Neueinlesen angefordert. Gefundene Dateien werden nach der Stabilitätsprüfung eingereiht.')

    @Slot(bool)
    def pauseQueue(self, paused):
        self.action(lambda:command('queue-pause','on' if paused else 'off'),
                    'Warteschlange pausiert; aktueller Auftrag läuft weiter.' if paused else 'Warteschlange fortgesetzt.')

    @Slot()
    def startProcessing(self):
        if not self.ready or self.busy or self.quitting or self.state['processingStopping']:
            return
        def begin():
            command('start',CONFIG)
            return command('start-queue')
        self.action(begin,'Verarbeitung gestartet. Eingereihte Dateien werden automatisch nacheinander bearbeitet.')

    @Slot()
    def stopProcessing(self):
        if not self.state['canStopProcessing']:
            return
        self.playback_stopping=True
        self.playback_stop_job=(self.snapshot.get('current') or {}).get('id')
        self.stop_command_pending=True
        self.notify('Warteschlange und aktuelle Transkription werden gestoppt …')
        def finished(result,error):
            self.stop_command_pending=False
            if error:
                self.playback_stopping=False
                self.playback_stop_job=None
                self.notify(error,True)
            else:
                self.playback_stop_job=result['current_id']
                self.playback_stopping=result['current_id'] is not None
                self.snapshot.update(queue_paused=True,immediate_count=0)
                self.notify('Stopp angefordert. Das fertige Ergebnis wird noch gespeichert.' if result['export_finishes'] else
                            'Gestoppt. Die Warteschlange bleibt erhalten; eine unterbrochene Erkennung beginnt beim Starten neu.')
            self.refresh()
        self.submit(lambda:json.loads(command('stop-queue')),finished)

    @Slot(int)
    def showDetails(self, identifier):
        selected = next(
            (job for job in [*self.snapshot.get("jobs", []),*self.snapshot.get('queue',[]),*([self.snapshot['current']] if self.snapshot.get('current') else [])] if job["id"] == identifier),
            None,
        )
        if selected:
            self.closeDetails()
            self.selected = selected
            self.detail_file_job = identifier
            self.detail_files = {}
            self.detail_file_error = ""
            self.changed.emit()
            self.detailsOpened.emit()
            self.check_detail_files()

    def check_detail_files(self, action=None):
        if self.selected is None:
            return
        generation = self.detail_generation
        job = dict(self.selected)
        self.detail_checking = True
        self.detail_file_error = ""
        self.changed.emit()

        def checked(files, error):
            if generation != self.detail_generation:
                return
            self.detail_checking = False
            self.detail_file_job = job["id"]
            self.detail_files = files or {}
            self.detail_file_error = error or (files or {}).get("error", "")
            self.changed.emit()
            if action is not None and not error:
                action(files)

        self.submit(lambda: probe_detail_files(job), checked)

    @Slot()
    def closeDetails(self):
        self.detail_generation += 1
        self.closeAudioPreview()
        self.cancelRecordDeletion()

    @Slot()
    def closeAudioPreview(self):
        self.audio_generation += 1
        self.audio_preview.close()
        if self.audio_requested:
            self.audio_requested = False
            self.audioPreviewClosed.emit()

    def detail_error(self, message):
        self.detail_file_error = message
        self.changed.emit()
        self.notify(message, True)

    @Slot()
    def playOriginal(self):
        if self.selected is None:
            return
        self.closeAudioPreview()
        generation = self.audio_generation
        self.audio_requested = True
        self.audioPreviewOpened.emit()
        def play(files):
            if generation != self.audio_generation or not self.audio_requested:
                return
            if files["originalAvailable"]:
                self.audio_preview.play_file(files["original"])
            else:
                self.detail_error("Die Originaldatei ist nicht mehr am gespeicherten Ort vorhanden.")
        self.check_detail_files(play)

    @Slot()
    def revealOriginal(self):
        self.reveal_detail_file(False)

    @Slot(bool)
    def retryJob(self, repeat):
        if self.selected is None:
            return
        identifier = self.selected["id"]
        if repeat:
            draft = self.config()
            self.action(
                lambda: with_settings(
                    draft, lambda file: command("retranscribe", identifier, file)
                ),
                "Neutranskription eingereiht.",
            )
        else:
            self.action(
                lambda: command("retry", identifier), "Auftrag erneut eingereiht."
            )

    @Slot()
    def openTranscript(self):
        def opened(files):
            if not files["transcriptAvailable"]:
                self.detail_error("Für diesen Vorgang ist kein Transkript vorhanden.")
            elif not QDesktopServices.openUrl(QUrl.fromLocalFile(files["transcript"])):
                self.detail_error("Das Transkript konnte mit der Standardanwendung nicht geöffnet werden.")
        self.check_detail_files(opened)

    @Slot()
    def revealOutput(self):
        self.reveal_detail_file(True)

    def reveal_detail_file(self, transcript):
        def reveal(files):
            key = "transcript" if transcript else "original"
            if not files[key + "Available"]:
                self.detail_error("Das Transkript ist nicht vorhanden." if transcript else "Die Originaldatei ist nicht mehr am gespeicherten Ort vorhanden.")
                return
            path = Path(files[key])
            if sys.platform == "win32":
                def revealed(result, error):
                    if error:
                        self.detail_error(error)
                self.submit(lambda: reveal_in_explorer(path), revealed)
            elif sys.platform == "darwin":
                subprocess.Popen(["/usr/bin/open", "-R", str(path)])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        self.check_detail_files(reveal)

    @Slot()
    def requestRecordDeletion(self):
        if self.selected and self.detail.get('canDeleteRecord'):
            self._request_record_deletion((self.selected['id'],))

    @Slot('QVariantList')
    def requestHistoryDeletion(self, identifiers):
        if identifiers:
            self._request_record_deletion(tuple(dict.fromkeys(identifiers)))

    def _request_record_deletion(self, identifiers):
        if not self.ready or self.busy or self.stop_command_pending:
            return
        self.closeAudioPreview()
        self.delete_generation+=1;generation=self.delete_generation
        self.delete_selection_count=len(identifiers)
        self.delete_plan={};self.delete_error='';self.delete_preparing=True;self.busy=True
        self.changed.emit();self.recordDeletionOpened.emit()
        def prepared(plan,error):
            if generation!=self.delete_generation:
                if plan and plan.get('token'):
                    self.submit(lambda:command('discard-delete-record',plan['token']),lambda *_:None)
                return
            self.delete_preparing=False;self.busy=False
            self.delete_plan=plan or {};self.delete_error=error or ''
            self.changed.emit()
        self.submit(lambda:json.loads(command('prepare-delete-record',*identifiers)),prepared)

    @Slot()
    def cancelRecordDeletion(self):
        if self.deleting_record or (not self.delete_preparing and not self.delete_plan and not self.delete_error):return
        token=self.delete_plan.get('token')
        self.delete_generation+=1
        if self.delete_preparing:self.busy=False
        self.delete_preparing=False;self.delete_plan={};self.delete_error=''
        self.delete_selection_count=0
        self.changed.emit();self.recordDeletionClosed.emit()
        if token:self.submit(lambda:command('discard-delete-record',token),lambda *_:None)

    @Slot(bool)
    def confirmRecordDeletion(self, keep_original):
        token=self.delete_plan.get('token')
        if not token or self.busy or self.stop_command_pending or self.deleting_record or self.delete_preparing:return
        if self.delete_plan.get('lockedMode') and keep_original!=self.delete_plan['keepOriginal']:return
        self.delete_plan={**self.delete_plan, 'lockedMode':True, 'keepOriginal':keep_original}
        self.busy=True;self.deleting_record=True;self.delete_error='';self.clearing=True
        self.reset_generation+=1;self.history_search_timer.stop();self.content_cancel.set();self.content_token=''
        self.changed.emit()
        def remove():
            if not self.content_done.wait(10):raise RuntimeError('Die Detailsuche konnte noch nicht beendet werden. Bitte erneut versuchen.')
            options=('--keep-original',) if keep_original else ()
            return json.loads(command('delete-record',token,*options))
        def removed(result,error):
            self.busy=False;self.deleting_record=False;self.clearing=False
            if error:
                self.delete_error=error;self.changed.emit();return
            identifiers=set(result['deletedIds'])
            self.delete_plan={};self.delete_error='';self.closeDetails();self.selected=None
            self.delete_selection_count=0
            for section in ('jobs','queue'):
                self.snapshot[section]=[job for job in self.snapshot.get(section,[]) if job['id'] not in identifiers]
            self.history_page=0;self.content_status='';self.drop_plan={};self.drop_backlog=[]
            self.dropResolved.emit();self.update_history();self.update_queue()
            self.recordDeletionClosed.emit();self.recordDeleted.emit()
            message='Datensatz gelöscht.' if len(identifiers)==1 else f'{len(identifiers)} Datensätze gelöscht.'
            self.notify(message + (' Originaldateien bleiben erhalten.' if keep_original else ' Dateien wurden in den Papierkorb verschoben.'))
            self.refresh()
        self.submit(remove,removed)

    @Slot()
    def clearHistory(self):
        if self.busy or self.stop_command_pending or not self.ready or self.snapshot.get('current'):
            return
        self.busy=True
        self.clearing=True
        self.reset_generation+=1
        self.history_search_timer.stop()
        self.content_cancel.set()
        self.content_token=''
        self.history_query=''
        self.notify('Auftragsdaten und Suchindex werden bereinigt …')

        def clear():
            if not self.content_done.wait(10):
                raise RuntimeError('Die Detailsuche konnte noch nicht beendet werden. Bitte erneut versuchen.')
            return command('clear-history')

        def cleared(result,error):
            self.clearing=False
            self.busy=False
            if not error:
                self.filter='all'
                self.history_page=0
                self.selected=None
                self.drop_plan={}
                self.drop_backlog=[]
                self.dropResolved.emit()
                self.content_status=''
                self.snapshot.update(jobs=[],queue=[],stored_jobs=0,has_stored_data=False,
                    history_counts={key:0 for key in ('all','errors','done','cancelled','existing')})
                self.update_history()
                self.update_queue()
            self.notify(error or 'Auftragsdaten und Suchindex geleert. Aktive Ordnerüberwachung liest beim nächsten Intervall neu ein.',bool(error))
            self.refresh()
        self.submit(clear,cleared)

    @Slot(str, str, bool)
    def setTransferOption(self, direction, key, enabled):
        if self.transfer_running or key not in profile_transfer.COMPONENTS:
            return
        if direction == 'export':
            if self.export_options[key] == enabled:
                return
            self.export_options = {**self.export_options, key: enabled}
        elif direction == 'import' and self.import_preview.get('available', {}).get(key):
            if key == 'models' and self.import_preview.get('platform') != sys.platform:
                return
            if self.import_options[key] == enabled:
                return
            self.import_options = {**self.import_options, key: enabled}
        else:
            return
        self.changed.emit()

    @Slot()
    def cancelTransfer(self):
        self.transfer_cancel.set()

    def run_transfer(self, operation, completed, *, restoring=False):
        if self.busy or self.stop_command_pending or not self.ready or self.quitting:
            return
        self.busy = self.transfer_running = True
        self.transfer_cancel.clear(); self.transfer_done.clear()
        self.preferences.sync()
        if restoring:
            self.clearing = True
            self.reset_generation += 1
            self.timer.stop(); self.history_search_timer.stop(); self.drop_timer.stop()
            self.content_cancel.set()
        self.set_transfer_progress('Wiederherstellung wird vorbereitet …' if restoring else 'Sicherung wird vorbereitet …')
        def work():
            try:
                return operation()
            finally:
                self.transfer_done.set()
        def finished(result, error):
            self.busy = self.transfer_running = False
            if restoring:
                self.clearing = False
                if not self.quitting:
                    self.timer.start()
            if error:
                self.set_transfer_progress(str(error))
                self.notify(str(error), True)
            else:
                completed(result)
            self.changed.emit()
            self.refresh()
        self.submit(work, finished)

    @Slot()
    def exportBackup(self):
        if self.busy or not self.ready:
            return
        if self.export_options['settings'] and self.settings_dirty():
            self.notify('Bitte die Einstellungsänderungen vor der Sicherung speichern oder verwerfen.', True)
            return
        filename, _ = QFileDialog.getSaveFileName(None, 'VoxDrop-Sicherung exportieren',
            str(Path.home() / f'VoxDrop-{datetime.now():%Y-%m-%d-%H%M%S}.voxdrop.zip'), 'VoxDrop-Sicherung (*.voxdrop.zip)')
        if not filename:
            return
        if not filename.lower().endswith('.zip'):
            filename += '.voxdrop.zip'
        options = dict(self.export_options)
        def completed(result):
            missing = len(result['missing_folders'])
            text = f'Sicherung gespeichert: {filename}'
            if missing:
                text += f' · {missing} nicht erreichbare Medienordner fehlen; siehe Sicherungsmanifest.'
            self.set_transfer_progress(text); self.notify(text, bool(missing))
        def export():
            with model_use(MODEL_DATA) if options["models"] else nullcontext():
                return profile_transfer.export_backup(PROFILE, MODEL_DATA, filename, options,
                    cancel=self.transfer_cancel, progress=self.transferProgress.emit)
        self.run_transfer(export, completed)

    @Slot()
    def chooseImportBackup(self):
        if self.busy or not self.ready:
            return
        filename, _ = QFileDialog.getOpenFileName(None, 'VoxDrop-Sicherung auswählen', '',
            'VoxDrop-Sicherung (*.voxdrop.zip *.zip)')
        if not filename:
            return
        def inspect():
            path = Path(filename)
            data = profile_transfer.inspect_backup(path)
            metadata = path.stat()
            return data, (metadata.st_size, metadata.st_mtime_ns)
        def inspected(result):
            data, identity = result
            self.import_archive = filename; self.import_identity = identity
            self.import_preview = {key: data[key] for key in ('available', 'options', 'platform', 'created', 'jobs', 'bytes', 'missing_folders')}
            self.import_preview['fileCount'] = len(data['files'])
            self.import_options = {key: bool(data['available'][key] and data['options'][key]) for key in profile_transfer.COMPONENTS}
            if data['platform'] != sys.platform:
                self.import_options['models'] = False
            roots = data.get('folders', []) + [root['source'] for root in data['media_roots']]
            self.import_mappings = [dict(source=p, target=p if Path(p).is_absolute() else '') for p in dict.fromkeys(roots)]
            self.set_transfer_progress('Sicherung ausgewählt. Bestandteile und Zielordner prüfen, anschließend importieren.')
            self.importPreviewOpened.emit()
        self.run_transfer(inspect, inspected)

    @Slot(int, str)
    def setImportMapping(self, index, value):
        if not self.transfer_running and 0 <= index < len(self.import_mappings):
            self.import_mappings[index] = {**self.import_mappings[index], 'target': value}
            self.changed.emit()

    @Slot(int)
    def pickImportMapping(self, index):
        if 0 <= index < len(self.import_mappings):
            folder = QFileDialog.getExistingDirectory(None, 'Ordner auf diesem Gerät zuordnen')
            if folder:
                self.setImportMapping(index, folder)

    @Slot()
    def pickImportMediaDirectory(self):
        folder = QFileDialog.getExistingDirectory(None, 'Ziel für importierte Aufnahmen und TXT', self.import_media_directory)
        if folder:
            self.import_media_directory = folder
            self.changed.emit()

    @Slot()
    def importBackup(self):
        if not self.import_archive or self.busy or self.snapshot.get('current') or self.quitting:
            return
        if self.settings_dirty():
            self.notify('Bitte Einstellungsänderungen vor dem Import speichern oder verwerfen.', True)
            return
        archive, identity = self.import_archive, self.import_identity
        options = dict(self.import_options)
        mappings = {row['source']: row['target'].strip() for row in self.import_mappings}
        media = self.import_media_directory
        was_running = self.snapshot.get('running', False)
        def restore():
            metadata = Path(archive).stat()
            if (metadata.st_size, metadata.st_mtime_ns) != identity:
                raise ValueError('Die Sicherungsdatei wurde geändert. Bitte erneut auswählen.')
            if not self.content_done.wait(15):
                raise RuntimeError('Die Detailsuche wird noch beendet. Bitte erneut versuchen.')
            COMMANDS.wait_idle()
            profile_transfer.check(self.transfer_cancel)
            from watch_service import is_running
            service_was_running = is_running(PROFILE / 'service')
            if service_was_running:
                command('stop')
            try:
                with model_use(MODEL_DATA) if options["models"] else nullcontext():
                    return profile_transfer.restore_backup(PROFILE, MODEL_DATA, archive, options,
                        mappings=mappings, media_destination=media, hardware=GPU, cancel=self.transfer_cancel,
                        progress=self.transferProgress.emit)
            finally:
                if (was_running or service_was_running) and CONFIG.is_file() and not self.quitting:
                    command('start', CONFIG)
        def completed(result):
            self.preferences.sync()
            self.draft = read_settings(); self.saved_config = dict(self.draft)
            self.paths = list(self.draft.get('folders', []))
            self.queue_compact = self.preferences.value('queueCompact', True, type=bool)
            self.order = self.preferences.value('historyOrder', 'desc')
            self.direct = {}; self.snapshot = {}; self.selected = None
            self.filter = 'all'; self.history_page = 0; self.history_query = ''; self.queue_query = ''
            self.content_token = ''; self.content_status = ''; self.drop_plan = {}; self.drop_backlog = []
            self.foldersChanged.emit(); self.dropResolved.emit()
            self.update_queue(); self.update_history()
            text = 'Import abgeschlossen. Verarbeitung und Überwachung sind pausiert. Ordner prüfen und bewusst starten.\nVorheriger Stand: ' + result['backup']
            if result['media_directory']:
                text += '\nAufnahmen und TXT: ' + result['media_directory']
            if result['model_backup']:
                text += '\nVorheriger Modellspeicher: ' + result['model_backup']
            self.set_transfer_progress(text); self.notify(text)
            self.import_preview = {}; self.import_archive = None
        self.run_transfer(restore, completed, restoring=True)

    @Slot(result="QVariantMap")
    def columnWidths(self):
        return {
            "left": self.preferences.value("columns/left", 340, type=int),
            "right": self.preferences.value("columns/right", 424, type=int),
        }

    @Property(QObject, constant=True)
    def appUpdates(self):
        return self.app_updates

    @Property(str, constant=True)
    def buildInformation(self):
        info = {}
        with suppress(OSError, ValueError):
            info = json.loads((ROOT / 'build-info.json').read_text(encoding='utf-8'))
        version = info.get('release_version', info.get('version', 'Entwicklung'))
        code = info.get('code_commit', 'Quellstart')
        return f'VoxDrop {version}\nProgrammcode: {code}\nLokale Audio-/Videotranskription · AGPL-3.0-only'

    @Slot(int, int)
    def saveColumnWidths(self, left, right):
        if self.transfer_running:
            return
        self.preferences.setValue("columns/left", left)
        self.preferences.setValue("columns/right", right)
        self.preferences.sync()
