import os
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('SCAN2CAD_DATA', str(ROOT / 'data')))
DATA.mkdir(parents=True, exist_ok=True)
MAX_BYTES = 300 * 1024 * 1024
IMAGE_EXTS = {'.jpg', '.jpeg', '.png'}
VIDEO_EXTS = {'.mp4', '.mov', '.m4v', '.webm'}
STATUS = {}
app = FastAPI(title='Scan2CAD Prototype')
app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')


def execute(args, log_path):
    with log_path.open('a', encoding='utf-8') as log:
        log.write('$ ' + ' '.join(map(str, args)) + '\n')
        log.flush()
        subprocess.run([str(x) for x in args], check=True, stdout=log, stderr=subprocess.STDOUT, timeout=3600, env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})


def reconstruct(job_id):
    folder = DATA / job_id
    images = folder / 'images'
    sparse = folder / 'sparse'
    log = folder / 'process.log'
    try:
        STATUS[job_id] = {'state': 'processing', 'message': 'Preparing images'}
        for video in folder.glob('input_video.*'):
            execute(['ffmpeg', '-hide_banner', '-y', '-i', video, '-vf', 'fps=2,scale=1280:-2', '-q:v', '3', images / 'frame_%05d.jpg'], log)
        count = len(list(images.iterdir()))
        if count < 8:
            raise ValueError(f'Only {count} images available. Please provide at least 8 overlapping views.')
        if count > 160:
            raise ValueError('Too many images for this prototype (maximum 160).')
        db = folder / 'database.db'
        sparse.mkdir(exist_ok=True)
        steps = [
            ('Finding image features', ['colmap', 'feature_extractor', '--database_path', db, '--image_path', images, '--ImageReader.single_camera', '1', '--SiftExtraction.use_gpu', '0']),
            ('Matching images', ['colmap', 'exhaustive_matcher', '--database_path', db, '--SiftMatching.use_gpu', '0']),
            ('Reconstructing camera positions and points', ['colmap', 'mapper', '--database_path', db, '--image_path', images, '--output_path', sparse]),
        ]
        for message, args in steps:
            STATUS[job_id] = {'state': 'processing', 'message': message}
            execute(args, log)
        models = [p for p in sparse.iterdir() if p.is_dir() and (p / 'points3D.bin').exists()]
        if not models:
            raise ValueError('Reconstruction failed: not enough matching features. Capture a slow orbit with overlapping views and good lighting.')
        model = max(models, key=lambda p: (p / 'points3D.bin').stat().st_size)
        STATUS[job_id] = {'state': 'processing', 'message': 'Exporting PLY point cloud'}
        execute(['colmap', 'model_converter', '--input_path', model, '--output_path', folder / 'model.ply', '--output_type', 'PLY'], log)
        STATUS[job_id] = {'state': 'done', 'message': '3D point cloud ready', 'model_url': f'/api/jobs/{job_id}/model'}
    except Exception as exc:
        with log.open('a', encoding='utf-8') as f:
            f.write('\nERROR: ' + str(exc) + '\n')
        STATUS[job_id] = {'state': 'error', 'message': str(exc)[:400]}


@app.get('/')
def home():
    return FileResponse(ROOT / 'static' / 'index.html')


@app.post('/api/jobs')
async def create_job(files: list[UploadFile] = File(...)):
    if not 1 <= len(files) <= 160:
        raise HTTPException(400, 'Upload 1 video or 8-160 photos.')
    extensions = [Path(f.filename or '').suffix.lower() for f in files]
    if any(ext not in IMAGE_EXTS | VIDEO_EXTS for ext in extensions):
        raise HTTPException(400, 'Supported: JPG, PNG, MP4, MOV, M4V, WEBM.')
    if any(ext in VIDEO_EXTS for ext in extensions) and len(files) != 1:
        raise HTTPException(400, 'Upload either one video or a set of photos.')
    if not any(ext in VIDEO_EXTS for ext in extensions) and len(files) < 8:
        raise HTTPException(400, 'Upload at least 8 photos with overlapping views.')
    job_id = uuid.uuid4().hex
    folder = DATA / job_id
    images = folder / 'images'
    images.mkdir(parents=True)
    try:
        for index, (file, ext) in enumerate(zip(files, extensions)):
            destination = folder / f'input_video{ext}' if ext in VIDEO_EXTS else images / f'image_{index:04d}{ext}'
            size = 0
            with destination.open('wb') as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise HTTPException(413, 'Each file must be under 300 MB.')
                    out.write(chunk)
            await file.close()
        STATUS[job_id] = {'state': 'queued', 'message': 'Waiting to start'}
        threading.Thread(target=reconstruct, args=(job_id,), daemon=True).start()
        return {'job_id': job_id}
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


@app.get('/api/jobs/{job_id}')
def job_status(job_id: str):
    if job_id not in STATUS:
        raise HTTPException(404, 'Unknown job (jobs are not persisted across restarts).')
    return STATUS[job_id]


@app.get('/api/jobs/{job_id}/model')
def model(job_id: str):
    if job_id not in STATUS or STATUS[job_id]['state'] != 'done':
        raise HTTPException(404, 'Model not ready.')
    return FileResponse(DATA / job_id / 'model.ply', media_type='application/octet-stream', filename='scan2cad_pointcloud.ply')
