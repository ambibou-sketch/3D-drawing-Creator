# Scan2CAD prototype

A local web application that accepts **one phone video** or **8–160 overlapping JPG/PNG photos**, performs real CPU-based COLMAP Structure-from-Motion reconstruction, and previews/downloads a **sparse colored 3D point cloud (PLY)**.

> Important: This first version does **not** produce a solid mesh, STEP file, dimensioned drawing, or engineering-accurate CAD model. Absolute scale is unknown. It is a proof of concept, not a metrology tool.

## Quick start (recommended)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. Download/extract this project, or push the files to a GitHub repository and clone it.
3. Open a terminal in the project folder (the one containing `compose.yaml`).
4. Run:

   ```bash
   docker compose up --build
   ```

5. Open **http://localhost:8000** in a browser on your computer.
6. Upload a set of overlapping photos (recommended for first test), or one short video, and click **Generate 3D model**.
7. Wait for processing, inspect the 3D point cloud, and download its `.ply` file.

**GitHub is for storing your code; GitHub Pages alone cannot run this Python/COLMAP backend.** For public hosting, use a server/VM with Docker, storage, sufficient RAM and CPU, HTTPS and authentication.

## How to capture a good scan

- Start with a small, textured, matte object, not a reflective pipe or featureless wall.
- Walk in a slow circle around it with the object in focus; capture different heights.
- Keep consistent lighting and 60–80% overlap.
- Use 20–60 photos for your first test, or a short 10–30 second video.
- Avoid moving people/objects and motion blur.
- Video frames are extracted at **2 fps**, resized to 1280px width; long videos can exceed the 160-frame limit.

## How it works

1. FastAPI receives uploaded files and creates a local job folder.
2. FFmpeg extracts frames if a video was uploaded.
3. COLMAP runs `feature_extractor` and `exhaustive_matcher` with CPU SIFT.
4. COLMAP `mapper` generates a sparse reconstruction.
5. `model_converter` exports `model.ply`.
6. Three.js PLYLoader previews the result; the original file is downloadable.

The viewer loads Three.js from a public CDN, so the browser needs an internet connection for the 3D viewer.

## Troubleshooting

- **Reconstruction failed:** try more overlapping photos of a textured object, better lighting, and less motion blur.
- **Slow processing:** COLMAP is computationally intensive, especially with 100+ photos. Start with 20–40 photos.
- **Upload fails:** files over 300 MB each are rejected. Total upload size is not separately capped in this prototype.
- **No 3D viewer:** check browser internet access (Three.js CDN) and browser WebGL support.
- **Job lost after restart:** job status is in memory; files remain in `data/` but jobs cannot be resumed.
- **Need details:** inspect `data/<job-id>/process.log`.

## Security / production limitations

**Run locally or on a trusted network only.** No authentication, rate limiting, upload content inspection, disk quota, background worker queue, persistent job database, or automated retention is included. Never expose this prototype publicly without adding those protections. Uploaded imagery may contain confidential industrial information.

## Suggested next milestones

- Persistent queue and job status (Redis/Celery or equivalent).
- GPU-based dense photogrammetry and mesh reconstruction.
- GLB/OBJ/STL export, mesh cleanup, and texture mapping.
- Scale calibration with known markers; dimensional validation.
- CAD conversion/STEP export using specialized reverse-engineering methods.
