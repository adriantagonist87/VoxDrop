import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock
import wave

import numpy as np
from pyannote.core import Annotation, Segment
from media_history import previously_transcribed
from voice_profiles import VoiceStore, revision
from voice_recognition import identify, segments_for, voice_windows
from voxdrop import format_transcript


def sample(axis, digest='a'):
    vector = [0.] * 256
    vector[axis] = 1.
    return dict(vector=vector, digest=digest*64, windows=4)


class VoiceProfileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = VoiceStore(self.root)

    def test_profile_lifecycle_and_explicit_portable_file(self):
        self.assertEqual(self.store.snapshot(), [])
        self.assertFalse(self.store.path.exists())
        key = self.store.create('Mila')
        self.store.add(key, [sample(5)])
        original = revision(self.store.snapshot())
        self.store.rename(key, 'Míla')
        self.assertNotEqual(revision(self.store.snapshot()), original)
        self.store.enable(key, False)
        self.assertEqual(self.store.snapshot(), [])
        target = self.root/'Export.voxvoice'
        self.store.export_file(key, target)
        self.assertNotIn(str(self.root), target.read_text())
        self.store.remove(key)
        new_key = self.store.import_file(target)
        self.assertEqual(self.store.profiles()[0]['name'], 'Míla')
        self.assertNotEqual(new_key, key)
        self.store.remove(new_key, self.store.samples(new_key)[0]['id'])
        self.assertEqual(self.store.snapshot(), [])
        self.assertEqual(self.store.profiles()[0]['count'], 0)

    def test_invalid_or_duplicate_batch_rolls_back(self):
        key = self.store.create('Alex')
        for probes in ([sample(0), sample(0)], [sample(0), sample(1, 'b')],
                       [sample(0), {**sample(0,'b'), 'vector':[float('nan')]*256}]):
            with self.assertRaises(ValueError):
                self.store.add(key, probes)
            self.assertEqual(self.store.samples(key), [])
        with self.assertRaises(ValueError):
            self.store.create('ALEX')
        with self.assertRaises(ValueError):
            self.store.rename(key, 'A\nB')
        self.store.add(key, [sample(0)])
        target = self.root/'bad.voxvoice'
        self.store.export_file(key, target)
        obj = json.loads(target.read_text())
        obj.update(name='New', encoder='other')
        target.write_text(json.dumps(obj))
        with self.assertRaises(ValueError):
            self.store.import_file(target)
        self.assertEqual(len(self.store.profiles()), 1)

    def test_open_set_match_rejects_guests_ambiguity_and_short_or_mixed_evidence(self):
        known = sample(0)['vector']; guest = sample(1)['vector']
        people = [dict(name='Mila', vector=known)]
        self.assertEqual(identify(np.array([known]*3), people), 'Mila')
        self.assertIsNone(identify(np.array([guest]*3), people))
        self.assertIsNone(identify(np.array([known]), people))
        self.assertIsNone(identify(np.array([known]*3+[guest]), people))
        self.assertIsNone(identify(np.array([known]*2), people+[dict(name='Alex', vector=known)]))
        self.assertIsNone(identify(np.array([known]*3+[guest]), people+[dict(name='Alex', vector=guest)]))

    def test_final_annotation_removes_overlap_and_preserves_distinct_guest_labels(self):
        ann = Annotation()
        ann[Segment(0,12),'a'] = 'S1'
        ann[Segment(3,6),'b'] = 'S2'
        audio = np.full(12*16000, .1, dtype='float32')
        audio[3*16000:6*16000] = .8
        windows = voice_windows(audio, segments_for(ann, 'S1'))
        self.assertEqual(len(windows), 2)
        self.assertTrue(all(w.max() < .2 for w in windows))
        cues = [dict(text='Hallo', start=i, speaker=name) for i,name in enumerate(('S1','S2','S3','S1'))]
        text = format_transcript(cues, speakers=True, names={'S1':'Mila'})
        self.assertEqual(text.count('Mila:'),2)
        self.assertIn('Sprecher 2:',text)
        self.assertIn('Sprecher 3:',text)

    def test_microphone_converts_stereo_float_to_mono_pcm_and_discards_temporary_audio(self):
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtMultimedia import QAudioFormat
        with unittest.mock.patch.object(sys, 'path', [str(Path(__file__).resolve().parents[1]/'desktop'), *sys.path]):
            from voice_capture import VoiceCapture
        capture = VoiceCapture(lambda: self.root)
        fmt = QAudioFormat()
        fmt.setSampleRate(48000)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
        capture.source = Mock()
        capture.source.format.return_value = fmt
        capture.stream = QBuffer()
        stereo = np.tile(np.array([.25, .75], dtype='float32'), (4800, 1))
        capture.stream.setData(stereo.tobytes())
        capture.stream.open(QIODevice.OpenModeFlag.ReadOnly)
        path = capture.path = self.root/'reading.wav'
        capture.writer = wave.open(str(path), 'wb')
        capture.writer.setparams((1, 2, 48000, 0, 'NONE', ''))
        capture.drain()
        self.assertAlmostEqual(capture.seconds, .1)
        self.assertAlmostEqual(capture.peak, .5)
        capture.stop()
        with wave.open(str(path), 'rb') as result:
            self.assertEqual((result.getnchannels(), result.getframerate(), result.getnframes()), (1, 48000, 4800))
            self.assertEqual(int.from_bytes(result.readframes(1), 'little', signed=True), 16383)
        capture.discard()
        self.assertFalse(path.exists())

    def test_reuse_matches_only_current_naming_revision_including_legacy_jobs(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (id INTEGER, state TEXT, media_hash TEXT, finished INT, settings TEXT)')
        for i,settings in enumerate(({}, {'voice_revision':'r1'}, {'voice_revision':'r2'})):
            db.execute("INSERT INTO jobs VALUES (?,'done','audio',?,?)", (i,i,json.dumps(settings)))
        self.assertEqual(previously_transcribed(db,'audio',10)[0],0)
        self.assertEqual(previously_transcribed(db,'audio',10,'r1')[0],1)
        self.assertIsNone(previously_transcribed(db,'audio',10,'r3'))
