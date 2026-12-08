"""WeSpeaker enrollment and open-set identification on the final diarization."""
from bisect import bisect_right
from hashlib import sha256
import json
from pathlib import Path
import sys

from voice_profiles import ENCODER

RATE = 16000
WINDOW = 3 * RATE
MAX_WINDOWS = 24
MIN_SCORE = 0.62
MIN_MARGIN = 0.12


def check_encoder(data):
    path = Path(data) / 'models/speaker-detection/embedding/pytorch_model.bin'
    if not path.is_file():
        raise ValueError('Bitte unter Einstellungen → Transkription die Sprechererkennung herunterladen.')
    with path.open('rb') as handle:
        import hashlib
        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
    if digest != ENCODER.split('/')[1]:
        raise ValueError('Die Gewichte der Sprechererkennung passen nicht zu den Stimmprofilen.')


def segments_for(annotation, speaker):
    # Remove every overlapped interval before pooling fragments of a single voice.
    return annotation.label_timeline(speaker).support().extrude(annotation.get_overlap())


def voice_windows(audio, segments):
    import numpy as np
    # Remove uncertain boundaries and accumulate short turns on the original timeline.
    parts = []
    ends = []
    total = 0
    for segment in segments:
        start = max(0, round(segment.start * RATE) + 1280)
        end = min(len(audio), round(segment.end * RATE) - 1280)
        if end - start >= RATE // 3:
            parts.append(audio[start:end])
            total += end - start
            ends.append(total)
    count = total // WINDOW
    windows = []
    for index in np.linspace(0, count-1, min(count, MAX_WINDOWS), dtype=int):
        pos = int(index) * WINDOW
        part = bisect_right(ends, pos)
        offset = pos - (ends[part-1] if part else 0)
        left = WINDOW
        pieces = []
        while left:
            piece = parts[part][offset:offset+left]
            pieces.append(piece)
            left -= len(piece)
            part += 1
            offset = 0
        wave = np.concatenate(pieces)
        if np.isfinite(wave).all() and np.mean(wave**2) > 4e-6 and np.mean(np.abs(wave) >= .995) < .02:
            windows.append(wave)
    return windows


def embeddings(encoder, windows):
    import numpy as np
    import torch
    if not windows:
        return np.empty((0, 256), dtype='float32')
    batches = []
    for start in range(0, len(windows), 4):
        waveforms = torch.from_numpy(np.stack(windows[start:start+4]))[:, None, :]
        batches.append(encoder(waveforms))
    vectors = np.concatenate(batches).astype('float32')
    norms = np.linalg.norm(vectors, axis=1)
    valid = np.isfinite(norms) & (norms > 1e-8)
    return vectors[valid] / norms[valid, None]


def identify(vectors, people):
    """Require agreement across independent windows, with an explicit reject option."""
    import numpy as np
    if len(vectors) < 2 or not people:
        return None
    scores = vectors @ np.asarray([p['vector'] for p in people], dtype='float32').T
    centers = np.median(scores, axis=0)
    winner = int(np.argmax(centers))
    score = centers[winner]
    others = np.delete(scores, winner, axis=1)
    if score < MIN_SCORE or np.any(scores[:, winner] < .25):
        return None
    votes = scores[:, winner] >= MIN_SCORE
    if others.shape[1]:
        if score - np.delete(centers, winner).max() < MIN_MARGIN:
            return None
        votes &= scores[:, winner] - others.max(axis=1) >= MIN_MARGIN
        if np.any((others.max(axis=1) >= MIN_SCORE) & (others.max(axis=1) > scores[:,winner])):
            return None
    if votes.mean() < .75:
        return None
    return people[winner]['name']


def label_names(pipeline, annotation, audio, people):
    names = {}
    for label in annotation.labels():
        vectors = embeddings(pipeline._embedding, voice_windows(audio, segments_for(annotation, label)))
        if person := identify(vectors, people):
            names[label] = person
    return names


def solo_sample(pipeline, audio, *, testing=False):
    import numpy as np
    import torch
    annotation = pipeline({'waveform': torch.from_numpy(audio[None,:]), 'sample_rate': RATE}).speaker_diarization
    lengths = sorted(((annotation.label_timeline(label).support().duration(), label)
                      for label in annotation.labels()), reverse=True)
    if not lengths:
        raise ValueError('Keine klare Sprache gefunden.')
    if any(duration >= 1.5 for duration, _ in lengths[1:]):
        raise ValueError('Mehrere Stimmen erkannt. Bitte eine Soloaufnahme verwenden.')
    windows = voice_windows(audio, segments_for(annotation, lengths[0][1]))
    vectors = embeddings(pipeline._embedding, windows)
    if len(vectors) < (2 if testing else 3):
        raise ValueError('Zu wenig klare Einzelsprache. Bitte mindestens 15 Sekunden in normaler Lautstärke sprechen.')
    if testing:
        return vectors
    # Use a medoid to reject isolated outliers without making a long session
    # more influential than another when the store averages session centroids.
    agreement = vectors @ vectors.T
    medoid = np.argmax(np.median(agreement, axis=1))
    keep = agreement[medoid] >= .45
    if keep.sum() < 3 or keep.mean() < .75:
        raise ValueError('Die Stimme ist in dieser Probe zu uneinheitlich. Bitte erneut aufnehmen.')
    vector = vectors[keep].mean(axis=0)
    vector /= np.linalg.norm(vector)
    return dict(vector=vector.tolist(), windows=int(keep.sum()), digest=sha256(memoryview(audio)).hexdigest())


def analyze(request, output):
    import torch
    from model_inventory import model_use
    from voxdrop import configure_runtime, decode_media
    data = Path(request['models'])
    configure_runtime(data)
    from aTrain_core import engine
    from aTrain_core.settings import Device
    torch.set_num_threads(min(4, torch.get_num_threads()))
    with model_use(data):
        check_encoder(data)
        pipeline = engine.load_diarizer(Device.CPU, log=lambda _: None)
        samples = []
        for i, filename in enumerate(request['paths'], 1):
            print(f'voice-progress:{i}/{len(request["paths"])}', flush=True)
            audio, _ = decode_media(Path(filename))
            if request['mode'] == 'test':
                match = identify(solo_sample(pipeline, audio, testing=True), request['people'])
                output.write_text(json.dumps({'match': match}), encoding='utf-8')
                return
            samples.append(solo_sample(pipeline, audio))
        output.write_text(json.dumps(samples, allow_nan=False), encoding='utf-8')


if __name__ == '__main__':
    try:
        analyze(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')), Path(sys.argv[2]))
    except Exception as error:
        print('voice-error:' + str(error).replace('\n', ' ')[:500], flush=True)
        raise SystemExit(1)
