# PyBI Studio — rebuild

Local-first data science and BI workspace built with **FastAPI** and a plain HTML/CSS/JavaScript frontend. Dataset merging is intentionally out of scope.

## Run

Activate `work313`, then from this folder:

```powershell
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. Persistent project and dataset files are stored under `storage/` and are excluded from Git.
