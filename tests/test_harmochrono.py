import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine
import model_manager


class DummyJob:
    def __init__(self):
        self.devices = []
        self.updates = []

    def record_device(self, key, info):
        self.devices.append((key, info))

    def update(self, progress, message):
        self.updates.append((progress, message))

    def check(self):
        pass


def test_model_manager_includes_harmochrono(tmp_path):
    items = model_manager.status(tmp_path)
    ids = {item['id']: item for item in items}
    assert 'harmochrono-sep-base' in ids
    assert 'harmochrono-sep-pro' in ids
    assert ids['harmochrono-sep-base']['ready'] is False
    assert ids['harmochrono-sep-base']['group'] == 'HarmoChrono'


def test_engine_separate_delegates_to_harmochrono(monkeypatch, tmp_path):
    ref = tmp_path / 'reference.wav'
    sr = 48000
    audio = np.zeros((sr // 2, 2), dtype=np.float32)
    sf.write(str(ref), audio, sr)

    hc_dir = tmp_path / 'models' / 'harmochrono' / 'sep_base_48k'
    hc_dir.mkdir(parents=True)
    (hc_dir / 'model_int8.onnx').write_bytes(b'0' * (1024 * 1024 + 10))
    (hc_dir / 'config.json').write_text('{"sample_rate": 48000}', encoding='utf-8')

    fake_mod = ModuleType('harmochrono')

    class FakeSeparator:
        def __init__(self, model_path, config=None, device='cpu'):
            self.model_path = Path(model_path)
            self.device = device

        def _pairs(self, chunks, rate):
            for chunk in chunks:
                yield chunk * 0.5, chunk * 0.5

    fake_mod.MusicSeparator = FakeSeparator
    monkeypatch.setitem(sys.modules, 'harmochrono', fake_mod)
    monkeypatch.setattr(engine, 'DATA', tmp_path)

    job = DummyJob()
    out_dir = tmp_path / 'out'
    out_dir.mkdir()
    vocals = engine.separate(ref, out_dir, job, inst_model='harmochrono-sep-base')

    assert vocals == out_dir / 'vocals.wav'
    assert (out_dir / 'vocals.wav').is_file()
    assert (out_dir / 'reference_instrumental.wav').is_file()
    assert job.devices and job.devices[0][1]['device'] == 'cpu'
