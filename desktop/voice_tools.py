"""Desktop actions for private speaker profiles and guided enrollment."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Event

from PySide6.QtCore import QObject, Property, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from audio_preview import AudioPreview
from voice_capture import VoiceCapture
from voice_profiles import VoiceStore, MAX_SAMPLES


def clean_voice_work(profile):
    # Called only by the single-instance GUI after acquiring its profile socket.
    root = Path(profile) / 'voices' / 'work'
    if root.is_dir() and not root.is_symlink():
        for path in root.glob('session-*'):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)


class VoiceTools(QObject):
    changed = Signal()
    listsChanged = Signal()
    devicesChanged = Signal()
    progress = Signal(str)

    def __init__(self, parent, profile, models, engine, commands):
        super().__init__(parent)
        self.store = VoiceStore(profile)
        self.models, self.engine, self.commands = models, engine, commands
        self.submit = parent.submit
        self.people, self.sessions, self.pending_samples = [], [], []
        self.selected = self.message = ''
        self.busy = self.analyzing = False
        self.cancel = Event()
        self.scratch = None
        self.capture = VoiceCapture(self.work_directory, self)
        self.capture.changed.connect(self.changed)
        self.capture.problem.connect(self.status)
        self.preview = AudioPreview(self)
        self.preview.changed.connect(self.changed)
        self.progress.connect(self.status)

    def work_directory(self):
        if self.scratch is None:
            base = self.store.path.parent / 'work'
            base.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.scratch = tempfile.TemporaryDirectory(dir=base, prefix='session-')
        return Path(self.scratch.name)

    @Property('QVariantMap', notify=changed)
    def state(self):
        cap = self.capture
        return dict(selected=self.selected, busy=self.busy, analyzing=self.analyzing,
                    pending=len(self.pending_samples), usedSeconds=sum(s['windows']*3 for s in self.pending_samples),
                    status=self.message,
                    recording=cap.source is not None, waiting=cap.pending, paused=cap.paused,
                    recorded=bool(cap.path and not cap.source), seconds=int(cap.seconds), peak=cap.peak,
                    playing=self.preview.state['playing'])

    profiles = Property('QVariantList', lambda self: self.people, notify=listsChanged)
    samples = Property('QVariantList', lambda self: self.sessions, notify=listsChanged)
    devices = Property('QStringList', lambda self: [d.description() for d in self.capture.devices], notify=devicesChanged)

    @Slot(str)
    def status(self, value):
        self.message = value
        self.changed.emit()

    def reload(self, select=None):
        self.people = self.store.profiles()
        ids = [row['id'] for row in self.people]
        wanted = self.selected if select is None else select
        self.selected = wanted if wanted in ids else next(iter(ids), '')
        self.sessions = self.store.samples(self.selected) if self.selected else []
        self.listsChanged.emit()
        self.changed.emit()

    def edit(self, operation, message, *, select_result=False):
        if self.busy:
            return
        try:
            result = operation()
            self.reload(result if select_result else None)
            self.status(message)
        except Exception as error:
            self.status(str(error))

    @Slot()
    def open(self):
        try:
            self.reload()
        except Exception as error:
            self.status(str(error))

    @Slot(str)
    def select(self, identifier):
        if self.busy or identifier == self.selected:
            return
        self.discard()
        self.reload(identifier)
        self.status('')

    @Slot(str)
    def create(self, name):
        self.edit(lambda: self.store.create(name), 'Profil angelegt. Jetzt eine Soloaufnahme hinzufügen.', select_result=True)

    @Slot(str)
    def rename(self, name):
        self.edit(lambda: self.store.rename(self.selected, name), 'Anzeigename gespeichert.')

    @Slot(bool)
    def enable(self, enabled):
        self.edit(lambda: self.store.enable(self.selected, enabled), 'Verwendung für neue Transkriptionen gespeichert.')

    @Slot(str)
    def remove(self, sample_id):
        if self.busy:
            return
        self.discard()
        self.edit(lambda: self.store.remove(self.selected, sample_id or None), 'Stimmprobe entfernt.' if sample_id else 'Profil gelöscht.')

    @Slot()
    def importProfile(self):
        path, _ = QFileDialog.getOpenFileName(None, 'Stimmprofil importieren', '', 'VoxDrop-Stimmprofil (*.voxvoice)')
        if path:
            self.transfer(lambda: self.store.import_file(path), 'Stimmprofil importiert.')

    @Slot()
    def exportProfile(self):
        path, _ = QFileDialog.getSaveFileName(None, 'Stimmprofil exportieren', 'Stimmprofil.voxvoice', 'VoxDrop-Stimmprofil (*.voxvoice)')
        if path:
            if not Path(path).suffix:
                path += '.voxvoice'
            identifier = self.selected
            self.transfer(lambda: self.store.export_file(identifier, path), 'Stimmprofil exportiert.')

    def transfer(self, operation, message):
        if self.busy:
            return
        self.busy = True
        self.status('Profildatei wird verarbeitet …')
        def finished(identifier, error):
            self.busy = False
            if not error:
                self.reload(identifier)
            self.status(error or message)
        self.submit(operation, finished)

    @Slot(bool)
    def chooseAudio(self, testing):
        if testing:
            path, _ = QFileDialog.getOpenFileName(None, 'Separate Soloaufnahme prüfen')
            paths = [path] if path else []
        else:
            paths, _ = QFileDialog.getOpenFileNames(None, 'Soloaufnahmen anlernen')
        if paths:
            self.analyze(paths, testing)

    def analyze(self, paths, testing):
        if self.busy or not self.selected or self.pending_samples:
            return
        try:
            people = self.store.snapshot() if testing else []
            if testing and not people:
                raise ValueError('Zum Prüfen bitte ein angelerntes Profil aktivieren.')
            if len(paths) > MAX_SAMPLES:
                raise ValueError('Bitte weniger Aufnahmen gleichzeitig wählen.')
            scratch = self.work_directory()
        except Exception as error:
            self.status(str(error))
            return
        self.busy = self.analyzing = True
        self.cancel = cancel = Event()
        self.preview.close()
        self.status('WeSpeaker wird lokal geladen …')
        def work():
            with tempfile.TemporaryDirectory(dir=scratch) as temporary:
                req, out = (Path(temporary)/n for n in ('request.json','result.json'))
                req.write_text(json.dumps(dict(mode='test' if testing else 'learn', models=str(self.models),
                                               paths=list(map(str, paths)), people=people)), encoding='utf-8')
                def progress(line):
                    if line.startswith('voice-progress:'):
                        self.progress.emit('Sprachprobe ' + line.partition(':')[2].strip() + ' wird ausgewertet …')
                result = self.commands.run(
                    [sys.executable, '-BEs', '-Xutf8', str(self.engine/'voice_recognition.py'), str(req), str(out)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8',
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), on_stdout=progress, cancel=cancel)
                if result.returncode:
                    errors = [s.partition(':')[2] for s in result.stdout.splitlines() if s.startswith('voice-error:')]
                    raise ValueError(errors[-1] if errors else 'Die Auswertung konnte nicht abgeschlossen werden.')
                return json.loads(out.read_text(encoding='utf-8'))
        def done(result, error):
            self.busy = self.analyzing = False
            if cancel.is_set():
                self.status('Auswertung abgebrochen.')
            elif error:
                self.status(error)
            elif testing:
                self.status('Erkannte Stimme: ' + result['match'] if result['match'] else 'Keine eindeutige Übereinstimmung mit einem aktiven Profil.')
            else:
                self.pending_samples = result
                self.status('Sprachprobe ausgewertet. Zum Anlernen bitte speichern.')
        self.submit(work, done)

    @Slot()
    def save(self):
        if not self.pending_samples or self.busy:
            return
        try:
            self.store.add(self.selected, self.pending_samples)
            self.discard()
            self.reload()
            self.status('Stimmprofil angelernt.')
        except Exception as error:
            self.status(str(error))

    @Slot()
    def discard(self):
        self.pending_samples = []
        self.preview.close()
        self.capture.discard()
        self.status('')

    @Slot()
    def cancelAnalysis(self):
        self.cancel.set()

    @Slot()
    def microphones(self):
        self.capture.discover()
        self.devicesChanged.emit()

    @Slot()
    def leave(self):
        self.preview.close()
        if self.capture.source or self.capture.pending:
            self.capture.stop()

    @Slot(int)
    def record(self, device):
        try:
            self.capture.start(device)
        except Exception as error:
            self.status(str(error))

    @Slot()
    def pause(self):
        self.capture.pause()

    @Slot()
    def stop(self):
        self.capture.stop()

    @Slot()
    def listen(self):
        if self.capture.path and not self.capture.source:
            if self.preview.state['playing']:
                self.preview.close()
            else:
                self.preview.play_file(self.capture.path)

    @Slot()
    def learnRecording(self):
        if self.capture.path and not self.capture.source:
            self.analyze([self.capture.path], False)

    def shutdown(self):
        self.cancel.set()
        self.preview.close()
        # A Windows decoder may still hold the reading file until its process exits.
        # The single-instance startup removes abandoned session directories.
        if self.analyzing:
            self.capture.stop()
        else:
            self.capture.discard()
