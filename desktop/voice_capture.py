"""Microphone capture for one explicitly started reading session."""
import ctypes
from pathlib import Path
import sys
import tempfile
import wave

from PySide6.QtCore import QObject, QTimer, Signal


class VoiceCapture(QObject):
    changed = Signal()
    problem = Signal(str)

    def __init__(self, work_directory, parent=None):
        super().__init__(parent)
        self.work_directory = work_directory
        self.devices = []
        self.pending = False
        self.source = self.stream = self.writer = self.path = None
        self.seconds = self.peak = 0.
        self.paused = False
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.tick)

    def discover(self):
        from PySide6.QtMultimedia import QMediaDevices
        self.devices = list(QMediaDevices.audioInputs())
        default = QMediaDevices.defaultAudioInput().id()
        self.devices.sort(key=lambda d: d.id() != default)
        self.changed.emit()

    def permission(self, request=False):
        if sys.platform != 'darwin':
            return 1
        bridge = Path(__file__).with_name('Microphone.dylib')
        if not bridge.is_file():
            raise ValueError('Für Mikrofonaufnahmen bitte das gebaute VoxDrop-App-Paket öffnen.')
        return ctypes.CDLL(str(bridge)).voxdrop_microphone_permission(int(request))

    def start(self, index):
        if self.pending or self.source or self.path:
            return
        if not 0 <= index < len(self.devices):
            raise ValueError('Kein Mikrofon gewählt. Bitte ein Eingabegerät anschließen.')
        self.device = self.devices[index]
        status = self.permission(request=True)
        if status == 0:
            self.pending = True
            self.timer.start()
        else:
            self.open_source(status)
        self.changed.emit()

    def open_source(self, status):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QtAudio
        if status < 0:
            raise ValueError('Mikrofonzugriff verweigert. Bitte VoxDrop in den Datenschutzeinstellungen des Systems freigeben.')
        fmt = QAudioFormat()
        fmt.setSampleRate(16000)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not self.device.isFormatSupported(fmt):
            fmt = self.device.preferredFormat()
        root = self.work_directory()
        with tempfile.NamedTemporaryFile(dir=root, suffix='.wav', delete=False) as out:
            self.path = Path(out.name)
        try:
            self.writer = wave.open(str(self.path), 'wb')
            self.writer.setparams((1, 2, fmt.sampleRate(), 0, 'NONE', ''))
            self.source = QAudioSource(self.device, fmt, self)
            self.stream = self.source.start()
            if self.stream is None or self.source.error() != QtAudio.Error.NoError:
                raise ValueError('Das Mikrofon konnte nicht geöffnet werden. Bitte Gerät und Mikrofonfreigabe prüfen.')
            self.timer.start()
        except Exception:
            self.discard()
            raise

    def tick(self):
        from PySide6.QtMultimedia import QtAudio
        try:
            if self.pending:
                status = self.permission()
                if status:
                    self.pending = False
                    self.timer.stop()
                    self.open_source(status)
            elif self.source:
                if self.source.error() != QtAudio.Error.NoError:
                    raise ValueError('Die Aufnahme wurde durch einen Mikrofonfehler unterbrochen.')
                self.drain()
                if self.seconds >= 600:
                    self.stop()
            self.changed.emit()
        except (ValueError, RuntimeError, OSError, wave.Error) as error:
            self.discard()
            self.problem.emit(str(error))

    def drain(self):
        from PySide6.QtMultimedia import QAudioFormat
        if not self.stream or not self.writer:
            return
        fmt = self.source.format()
        length = self.stream.bytesAvailable()
        length -= length % fmt.bytesPerFrame()
        if not length:
            return
        import numpy as np
        kind = fmt.sampleFormat()
        formats = QAudioFormat.SampleFormat
        dtype, scale, offset = {formats.Int16: ('=i2', 32768, 0), formats.Int32: ('=i4', 2147483648, 0),
                                formats.Float: ('=f4', 1, 0), formats.UInt8: ('u1', 128, 128)}[kind]
        samples = np.frombuffer(bytes(self.stream.read(length)), dtype=dtype)
        mono = (samples.reshape(-1, fmt.channelCount()).mean(axis=1) - offset) / scale
        if len(mono):
            self.peak = min(1., float(np.max(np.abs(mono))))
            self.writer.writeframesraw((np.clip(mono, -1, 1)*32767).astype('<i2').tobytes())
            self.seconds += len(mono)/fmt.sampleRate()

    def pause(self):
        if self.source:
            if self.paused:
                self.source.resume()
            else:
                self.source.suspend()
            self.paused = not self.paused
            self.changed.emit()

    def stop(self, *, flush=True):
        self.timer.stop()
        self.pending = False
        try:
            if self.source and flush:
                self.drain()
        finally:
            if self.source:
                self.source.stop()
                self.source.deleteLater()
            self.source = self.stream = None
            if self.writer:
                self.writer.close()
            self.writer = None
            self.peak = 0
            self.paused = False
            self.changed.emit()

    def discard(self):
        try:
            self.stop(flush=False)
        finally:
            if self.path:
                self.path.unlink(missing_ok=True)
            self.path = None
            self.seconds = 0
            self.changed.emit()
