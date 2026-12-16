"""HarmoChrono ONNX stereo vocal/beat separation wrapper for VietKara Studio."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import soundfile as sf


def separate_audio(reference, directory, job, model_id='harmochrono-sep-base', data_root=None):
    """Separate vocals and instrumental using HarmoChrono ONNX on CPU."""
    from harmochrono import MusicSeparator
    from model_manager import HARMOCHRONO_MODELS, cached_harmochrono, download_harmochrono

    if model_id not in HARMOCHRONO_MODELS:
        raise ValueError(f'Model HarmoChrono không hợp lệ: {model_id}')
    meta = HARMOCHRONO_MODELS[model_id]
    directory = Path(directory)
    cached = directory / 'vocals.wav'
    inst_path = directory / 'reference_instrumental.wav'
    if cached.is_file() and inst_path.is_file():
        job.record_device('demucs', {'device': 'cache', 'name': 'Vocal đã có'})
        return cached

    root = Path(data_root) if data_root is not None else Path(__file__).resolve().parent / 'data'
    model_path = cached_harmochrono(root, model_id)
    if not model_path:
        job.update(10, f"Chưa có {meta['label']} trên máy, đang tự động tải…")
        model_path = download_harmochrono(root, model_id)

    config_path = model_path.with_name(meta['config'])
    config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.is_file() else None

    job.record_device('demucs', {'device': 'cpu', 'name': f"{meta['label']} · CPU ONNX"})
    job.update(14, f"Đang tách vocal/beat bằng {meta['label']}…")
    job.check()

    wav, sr = sf.read(str(reference), dtype='float32', always_2d=True)
    if wav.size == 0:
        raise RuntimeError('Tệp âm thanh rỗng, không thể tách bằng HarmoChrono.')

    separator = MusicSeparator(model_path, config=config, device='cpu')
    total_frames = len(wav)
    chunk_frames = max(int(sr * 2), 48000)

    def chunks():
        for start in range(0, total_frames, chunk_frames):
            job.check()
            yield wav[start:start + chunk_frames]

    vocal_parts = []
    beat_parts = []
    processed = 0
    for v_chunk, a_chunk in separator._pairs(chunks(), sr):
        job.check()
        vocal_parts.append(np.asarray(v_chunk, dtype=np.float32))
        beat_parts.append(np.asarray(a_chunk, dtype=np.float32))
        processed += len(v_chunk)
        pct = min(99, int(processed * 100 / max(total_frames, 1)))
        job.update(14 + pct * 0.28, f"{meta['label']}: {pct}%…")

    vocals = np.concatenate(vocal_parts, axis=0) if vocal_parts else np.zeros((0, 2), dtype=np.float32)
    beat = np.concatenate(beat_parts, axis=0) if beat_parts else np.zeros((0, 2), dtype=np.float32)

    sf.write(str(cached), vocals, sr, subtype='FLOAT')
    sf.write(str(inst_path), beat, sr, subtype='FLOAT')
    job.update(42, f"Đã tách xong vocal và beat bằng {meta['label']}.")
    return cached
