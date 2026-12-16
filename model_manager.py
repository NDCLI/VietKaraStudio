"""Explicit model downloads, using the same locations as analysis workers."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import sys
import time
import tempfile
import urllib.request

WHISPER_MODELS = ('small', 'medium', 'large-v3-turbo')
BACKING_MODELS = {'backing-roformer': 'roformer', 'backing-uvr-lite': 'uvr-lite'}
MDX_MODELS = {
    'mdx-inst-hq-1': {
        'label': 'UVR-MDX-NET Inst HQ 1',
        'file': 'UVR-MDX-NET-Inst_HQ_1.onnx',
        'desc': 'Tách instrumental chất lượng cao',
        'pro': 'Tách nhạc nền (instrumental) rất sạch',
        'con': 'Vocal có thể hơi mỏng',
        'use': 'Làm beat/karaoke chất lượng cao',
    },
    'mdx-inst-hq-2': {
        'label': 'UVR-MDX-NET Inst HQ 2',
        'file': 'UVR-MDX-NET-Inst_HQ_2.onnx',
        'desc': 'Bản nâng cấp HQ',
        'pro': 'Tách nhạc nền (instrumental) rất sạch',
        'con': 'Vocal có thể hơi mỏng',
        'use': 'Làm beat/karaoke chất lượng cao',
    },
    'mdx-inst-hq-3': {
        'label': 'UVR-MDX-NET Inst HQ 3',
        'file': 'UVR-MDX-NET-Inst_HQ_3.onnx',
        'desc': 'Bản HQ mới nhất',
        'pro': 'Tách nhạc nền (instrumental) rất sạch',
        'con': 'Vocal có thể hơi mỏng',
        'use': 'Làm beat/karaoke chất lượng cao',
    },
    'mdx-kara-2': {
        'label': 'UVR-MDX-NET Karaoke 2',
        'file': 'UVR_MDXNET_KARA_2.onnx',
        'desc': 'Tối ưu cho karaoke, giữ bè',
        'pro': 'Giữ được bè khi tách',
        'con': 'Không tách main vocal triệt để',
        'use': 'Karaoke có giữ bè',
    },
    'mdx-kim-vocal-2': {
        'label': 'Kim Vocal 2',
        'file': 'Kim_Vocal_2.onnx',
        'desc': 'Tách vocal rất sạch',
        'pro': 'Tách giọng hát sạch, rõ',
        'con': 'Instrumental mất chút hi-hat',
        'use': 'Lấy acapella/giọng hát',
    },
}
HARMOCHRONO_MODELS = {
    'harmochrono-sep-base': {
        'label': 'HarmoChrono Sep Base (48 kHz · Nhanh)',
        'preset': 'sep_base_48k',
        'file': 'model_int8.onnx',
        'config': 'config.json',
        'desc': 'Tách beat/vocal 48 kHz siêu nhanh trên CPU bằng ONNX',
        'pro': 'Chạy rất nhanh trên CPU (~16 MB), không cần GPU rời',
        'con': 'Model streaming nên độ sạch beat có thể kém Demucs/MDX ở bài phối dày',
        'use': 'Tách beat nhanh trên máy không có GPU hoặc kiểm tra nhanh',
    },
    'harmochrono-sep-pro': {
        'label': 'HarmoChrono Sep Pro (48 kHz · Cân bằng)',
        'preset': 'sep_pro_48k',
        'file': 'model_int8.onnx',
        'config': 'config.json',
        'desc': 'Tách beat/vocal 48 kHz bản Pro bằng ONNX trên CPU',
        'pro': 'Chất lượng tách tốt hơn bản Base (~29 MB), vẫn chạy nhanh trên CPU',
        'con': 'Model streaming, nặng hơn bản Base một chút',
        'use': 'Tách beat nhanh trên CPU với độ sạch vocal/beat tốt hơn',
    },
}
MODELS = (*WHISPER_MODELS, 'demucs', *BACKING_MODELS, *MDX_MODELS, *HARMOCHRONO_MODELS)
DEMUCS_FILE = '955717e8-8726e21a.th'
# Pinned upstream HTDemucs checkpoint, also listed in demucs/remote/files.txt.
DEMUCS_URL = 'https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/' + DEMUCS_FILE
DEMUCS_SHA256 = '8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4'


def progress(percent, message):
    print('OBS_PROGRESS ' + json.dumps({'progress': percent, 'message': message}, ensure_ascii=False), flush=True)


@lru_cache(maxsize=32)
def _valid_checkpoint(path, size, mtime, expected):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() == expected


def valid_demucs(path):
    try:
        info = Path(path).stat()
        return _valid_checkpoint(str(Path(path).resolve()), info.st_size, info.st_mtime_ns, DEMUCS_SHA256)
    except OSError:
        return False


def local_whisper(root, name):
    path = Path(root) / 'models' / 'whisper' / name
    return path if all((path / f).is_file() for f in ('model.bin', 'config.json', 'tokenizer.json')) else None


def cached_whisper(root, name):
    from faster_whisper.utils import download_model
    # Read both managed and pre-existing shared caches without moving/deleting either.
    for cache in (str(Path(root) / 'cache/huggingface/hub'), None):
        try:
            path = Path(download_model(name, local_files_only=True, cache_dir=cache))
            if all((path / f).is_file() for f in ('model.bin', 'config.json', 'tokenizer.json')):
                return path
        except (OSError, ValueError):
            pass
    return None


def resolve_whisper(root, name):
    if name not in WHISPER_MODELS:
        raise ValueError('Model không hợp lệ.')
    path = local_whisper(root, name) or cached_whisper(root, name)
    if path:
        return path
    from faster_whisper.utils import download_model
    destination = Path(root) / 'models/whisper' / name
    download_model(name, output_dir=str(destination), cache_dir=str(Path(root) / 'cache/huggingface/hub'))
    path = local_whisper(root, name)
    if not path:
        raise ValueError('Model tải chưa đầy đủ. Hãy tải lại trong Cài đặt model.')
    return path


def cached_demucs(root):
    torch_home = Path(os.environ.get('TORCH_HOME', Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'torch'))
    paths = (
        Path(root) / 'models' / DEMUCS_FILE,
        Path(__file__).resolve().parent.parent / 'VCL_data/models/hub/checkpoints' / DEMUCS_FILE,
        Path(root) / 'cache/torch/hub/checkpoints' / DEMUCS_FILE,
        torch_home / 'hub/checkpoints' / DEMUCS_FILE,
    )
    return next((path for path in paths if valid_demucs(path)), None)


def download_demucs(root, force_download=False):
    """Download the checkpoint without importing Torch or allocating GPU memory."""
    root = Path(root)
    existing = None if force_download else cached_demucs(root)
    if existing:
        progress(100, 'Dùng model Demucs đã có trên máy.')
        return existing

    destination = root / 'models' / DEMUCS_FILE
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix('.th.partial')
    error = None
    for attempt in range(3):
        try:
            offset = partial.stat().st_size if partial.exists() else 0
            headers = {'User-Agent': 'VietKaraStudio/1.1.2'}
            if offset:
                headers['Range'] = f'bytes={offset}-'
            progress(0, 'Đang kết nối máy chủ model Demucs…')
            with urllib.request.urlopen(urllib.request.Request(DEMUCS_URL, headers=headers), timeout=30) as response:
                # A server may ignore Range. Restart instead of appending duplicate bytes.
                if response.status == 206:
                    content_range = response.headers.get('Content-Range', '')
                    if not content_range.startswith(f'bytes {offset}-'):
                        raise OSError('Máy chủ trả vị trí tải tiếp không hợp lệ.')
                else:
                    offset = 0
                length = int(response.headers.get('Content-Length', 0))
                total = offset + length
                received = offset
                last = -1
                with partial.open('ab' if offset else 'wb') as stream:
                    while chunk := response.read(1024 * 1024):
                        stream.write(chunk)
                        received += len(chunk)
                        percent = min(98, int(received * 98 / total)) if total else 0
                        if percent != last:
                            progress(percent, f'Đang tải Demucs: {received / 1048576:.1f}' +
                                      (f' / {total / 1048576:.1f}' if total else '') + ' MB')
                            last = percent
                if total and received != total:
                    raise OSError('Kết nối bị ngắt khi tải model.')
            progress(99, 'Đang kiểm tra model Demucs…')
            if not valid_demucs(partial):
                partial.unlink(missing_ok=True)
                raise OSError('Model tải về bị lỗi kiểm tra SHA-256.')
            os.replace(partial, destination)
            progress(100, 'Model Demucs đã sẵn sàng.')
            return destination
        except (OSError, ValueError, IncompleteRead) as exc:
            error = exc
            # A complete partial file after an interrupted final response is usable.
            if valid_demucs(partial):
                os.replace(partial, destination)
                progress(100, 'Model Demucs đã sẵn sàng.')
                return destination
            if attempt < 2:
                progress(0, f'Kết nối bị gián đoạn, đang thử lại ({attempt + 2}/3)…')
                time.sleep(attempt + 1)
    raise RuntimeError('Không tải được Demucs. Kiểm tra kết nối mạng rồi bấm tải lại; app sẽ tiếp tục file đang tải. Chi tiết: ' + str(error)) from error


def status(root):
    items = []
    for name in WHISPER_MODELS:
        path = local_whisper(root, name) or cached_whisper(root, name)
        target = Path(root) / 'models/whisper' / name
        items.append({'id': name, 'ready': bool(path), 'path': str(path or target),
                      'download_path': str(target),
                      'location': 'app' if path == target else 'cache' if path else 'missing'})
    local = Path(root) / 'models' / DEMUCS_FILE
    ready = cached_demucs(root)
    items.append({'id': 'demucs', 'ready': bool(ready), 'path': str(ready or local),
                  'download_path': str(local),
                  'location': 'app' if ready == local else 'cache' if ready else 'missing'})
    import backing_vocals
    folder = Path(root) / 'models' / 'backing'
    for identifier, model in BACKING_MODELS.items():
        files = backing_vocals.model_files(model)
        ready = all(backing_vocals.fingerprint(folder / filename) == checksum for filename, checksum, _ in files)
        items.append({'id': identifier, 'label': 'Tách bè · ' + ('Chất lượng cao · Mel-RoFormer' if model == 'roformer' else 'Nhẹ · UVR Karaoke'),
                      'ready': ready, 'path': str(folder), 'download_path': str(folder),
                      'location': 'app' if ready else 'missing',
                      'files': [{'name': filename, 'sha256': checksum, 'url': f'https://github.com/{repository}/{filename}'} for filename, checksum, repository in files]})
    mdx_folder = Path(root) / 'models' / 'mdx'
    for identifier, meta in MDX_MODELS.items():
        fname = meta['file']
        furl = f'https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/{fname}'
        ready = (mdx_folder / fname).is_file() and (mdx_folder / fname).stat().st_size > 1024 * 1024
        items.append({
            'id': identifier,
            'group': 'MDX-NET',
            'label': meta['label'],
            'desc': meta['desc'],
            'pro': meta['pro'],
            'con': meta['con'],
            'use': meta['use'],
            'ready': ready,
            'path': str(mdx_folder / fname if ready else mdx_folder),
            'download_path': str(mdx_folder),
            'location': 'app' if ready else 'missing',
            'files': [{'name': fname, 'url': furl}],
        })
    for identifier, meta in HARMOCHRONO_MODELS.items():
        preset = meta['preset']
        hc_folder = Path(root) / 'models' / 'harmochrono' / preset
        model_file = hc_folder / meta['file']
        cfg_file = hc_folder / meta['config']
        ready = model_file.is_file() and model_file.stat().st_size > 1024 * 1024 and cfg_file.is_file()
        base_url = f'https://huggingface.co/VoVanPhuc/HarmoChrono/resolve/main/{preset}'
        items.append({
            'id': identifier,
            'group': 'HarmoChrono',
            'label': meta['label'],
            'desc': meta['desc'],
            'pro': meta['pro'],
            'con': meta['con'],
            'use': meta['use'],
            'ready': ready,
            'path': str(model_file if ready else hc_folder),
            'download_path': str(hc_folder),
            'location': 'app' if ready else 'missing',
            'files': [
                {'name': meta['file'], 'url': f"{base_url}/{meta['file']}"},
                {'name': meta['config'], 'url': f"{base_url}/{meta['config']}"},
            ],
        })
    return items


def cached_harmochrono(root, name):
    meta = HARMOCHRONO_MODELS[name]
    folder = Path(root) / 'models' / 'harmochrono' / meta['preset']
    model_file = folder / meta['file']
    cfg_file = folder / meta['config']
    if model_file.is_file() and model_file.stat().st_size > 1024 * 1024 and cfg_file.is_file():
        return model_file
    return None


def download_harmochrono(root, name):
    meta = HARMOCHRONO_MODELS[name]
    preset = meta['preset']
    folder = Path(root) / 'models' / 'harmochrono' / preset
    folder.mkdir(parents=True, exist_ok=True)
    existing = cached_harmochrono(root, name)
    if existing:
        progress(100, f"Model {meta['label']} đã có sẵn.")
        return existing
    base_url = f'https://huggingface.co/VoVanPhuc/HarmoChrono/resolve/main/{preset}'
    headers = {'User-Agent': 'VietKaraStudio/1.1'}
    cfg_dest = folder / meta['config']
    if not cfg_dest.is_file():
        progress(1, f"Đang tải cấu hình {meta['label']}…")
        with urllib.request.urlopen(urllib.request.Request(f"{base_url}/{meta['config']}", headers=headers), timeout=30) as resp:
            cfg_dest.write_bytes(resp.read())
    dest = folder / meta['file']
    partial = dest.with_suffix('.onnx.partial')
    progress(3, f"Đang tải {meta['label']}…")
    with urllib.request.urlopen(urllib.request.Request(f"{base_url}/{meta['file']}", headers=headers), timeout=60) as resp:
        total = int(resp.headers.get('Content-Length', 0))
        received = 0
        last = -1
        with partial.open('wb') as stream:
            while chunk := resp.read(1024 * 512):
                stream.write(chunk)
                received += len(chunk)
                pct = min(98, int(received * 98 / total)) if total else 50
                if pct != last:
                    progress(pct, f"Đang tải {meta['label']}: {received / 1048576:.1f} MB")
                    last = pct
    os.replace(partial, dest)
    progress(100, f"Model {meta['label']} đã sẵn sàng.")
    return dest


def download_mdx(root, name):
    meta = MDX_MODELS[name]
    folder = Path(root) / 'models' / 'mdx'
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / meta['file']
    if dest.is_file() and dest.stat().st_size > 1024 * 1024:
        progress(100, f"Model {meta['label']} đã có sẵn.")
        return dest
    url = f"https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/{meta['file']}"
    partial = dest.with_suffix('.onnx.partial')
    headers = {'User-Agent': 'VietKaraStudio/1.1'}
    progress(2, f"Đang tải {meta['label']}…")
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as resp:
        total = int(resp.headers.get('Content-Length', 0))
        received = 0
        last = -1
        with partial.open('wb') as stream:
            while chunk := resp.read(1024 * 512):
                stream.write(chunk)
                received += len(chunk)
                pct = min(98, int(received * 98 / total)) if total else 50
                if pct != last:
                    progress(pct, f"Đang tải {meta['label']}: {received / 1048576:.1f} MB")
                    last = pct
    os.replace(partial, dest)
    progress(100, f"Model {meta['label']} đã sẵn sàng.")
    return dest


def download(root, name, force_download=False):
    if name not in MODELS:
        raise ValueError('Model không hợp lệ.')
    print('Đang chuẩn bị model ' + name, flush=True)
    if name == 'demucs':
        path = download_demucs(root, force_download)
    elif name in BACKING_MODELS:
        import backing_vocals
        path = Path(root) / 'models' / 'backing'
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='download-', dir=path) as staging:
            backing_vocals.ensure_model(path, Path(staging), BACKING_MODELS[name], progress)
        progress(100, 'Model tách bè đã sẵn sàng.')
    elif name in MDX_MODELS:
        path = download_mdx(root, name)
    elif name in HARMOCHRONO_MODELS:
        path = download_harmochrono(root, name)
    else:
        path = resolve_whisper(root, name)
    print('Sử dụng model: ' + str(path), flush=True)
    print('Model đã sẵn sàng.', flush=True)


if __name__ == '__main__':
    download(Path(sys.argv[1]), sys.argv[2], force_download='--fresh' in sys.argv[3:])
