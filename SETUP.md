# BURHAN: install and run on your Windows laptop

Everything below runs in **PowerShell**, from the folder `C:\Users\abeer\Desktop\burhan-integration`.

## 1. What to install

| Software | Version | Needed for | Check with |
|---|---|---|---|
| Windows 11 | (you have it) | everything | `winver` |
| Git for Windows + Git LFS | Git 2.40+, LFS 3+ | repository tools, large model files | `git --version`, `git lfs version` |
| Python | 3.11 (64-bit) | running the backend without Docker, loading the law corpus | `py -3.11 --version` (you already have it) |
| **Docker Desktop** | latest, WSL 2 backend | PostgreSQL + pgvector, and the API container | `docker version` (must not show an error) |
| Tesseract OCR | 5.x, UB Mannheim Windows build, English language ticked | OCR when the API runs **without** Docker only (Docker already contains it) | `tesseract --version` |
| **Flutter SDK** | stable, 3.22+ (Dart 3.3+) | building and running the mobile app | `flutter doctor` |
| **Android Studio** | latest | Android SDK and emulator (or use a phone with USB debugging) | Android Studio opens |
| VS Code | optional | editing | - |

Hardware: 16 GB RAM is comfortable (8 GB works, slowly). About 15 GB free disk: model files ~1.2 GB, the bge-m3 embedding model ~2.3 GB (downloaded once), Docker images ~4 GB. A GPU is **not** required.

Internet is needed the first time: model downloads, Docker images, and Flutter packages.

Optional: a **Groq API key** (free tier at groq.com). Without it the app works, but the AI explanations, answers and quiz show honest fallbacks instead of generated text.

### Install Flutter (once)
1. Download the Flutter SDK zip from https://docs.flutter.dev/get-started/install/windows and extract it to `C:\src\flutter` (no spaces in the path).
2. Add `C:\src\flutter\bin` to your user PATH (Start, "Edit environment variables for your account").
3. Open a new PowerShell and run `flutter doctor`. Fix what it reports (usually: accept Android licences with `flutter doctor --android-licenses`).

## 2. Start the database and the API (Docker)

```powershell
cd C:\Users\abeer\Desktop\burhan-integration\burhan-backend
Copy-Item .env.example .env
notepad .env        # optional: set GROQ_API_KEY and LLM_PROVIDER=groq, ALLOW_EXTERNAL_LLM=1
docker compose up -d --build
docker compose ps
Invoke-RestMethod http://localhost:8000/health
```

The first `--build` takes 10 to 20 minutes (downloads the CPU build of PyTorch and the Python packages). Later starts are quick.

`/health` should show `"database": true`. Open **http://localhost:8000/docs** in a browser to see every endpoint and try them.

Stop with `docker compose stop`. Start again with `docker compose up -d`. Delete all data with `docker compose down -v`.

## 3. Load the law corpus (when you have the PDFs)

The law PDFs go into `burhan-backend\datasets\`. Until then the app still works, but the clause checks will say that no matching law was found.

```powershell
cd C:\Users\abeer\Desktop\burhan-integration\burhan-backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
docker compose up -d postgres
python scripts/migrate.py
python scripts/run_phase1.py --all
python scripts/run_phase4.py --load --embed
python scripts/build_heading_index.py
docker compose restart api
```

`--embed` is slow on a CPU (hours for the full corpus); it can be stopped and resumed.

## 4. Run the API without Docker (optional)

Use this if you want to develop the backend directly. Docker must still run PostgreSQL.

```powershell
cd C:\Users\abeer\Desktop\burhan-integration\burhan-backend
.\.venv\Scripts\Activate.ps1
docker compose up -d postgres
python scripts/migrate.py
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

## 5. Run the mobile app

```powershell
cd C:\Users\abeer\Desktop\burhan-integration\burhan-mobile-app
flutter create --platforms=android,ios --project-name burhan .
flutter pub get
```

Then apply the permissions and settings listed in `burhan-mobile-app\README.md` (section "Platform setup"). For plain HTTP to your computer during development, add `android:usesCleartextTraffic="true"` to the `<application>` tag in `android\app\src\main\AndroidManifest.xml`.

Start an Android emulator from Android Studio (Device Manager), then:

```powershell
flutter devices
flutter run --dart-define=BURHAN_API_URL=http://10.0.2.2:8000
```

`10.0.2.2` is how the Android emulator reaches your computer's port 8000.

**On a real Android phone** (same Wi-Fi as the laptop):
1. Find your laptop's address: `ipconfig` → "IPv4 Address" (for example 192.168.1.20).
2. Allow port 8000 through Windows Firewall (the first time, Windows asks; or add an inbound rule for TCP 8000).
3. Turn on Developer options and USB debugging on the phone, connect it, then:

```powershell
flutter run --dart-define=BURHAN_API_URL=http://192.168.1.20:8000
```

Check the app with `flutter analyze` and `flutter test` before running.

## 6. Run the tests

```powershell
cd C:\Users\abeer\Desktop\burhan-integration\burhan-backend
.\.venv\Scripts\Activate.ps1
python -m pytest tests -q
```

The backend tests do not need the database or the models. The pipeline test (`tests/integration/test_pipeline_end_to_end.py`) needs Docker, the models and a sample document, and is skipped with a message when they are missing.

## 7. Try the whole flow

1. Open the app, finish onboarding.
2. Tap **Photos** or **File**, pick a page or a PDF, choose the document type, tap **Analyze**.
3. The analysis screen shows progress. When done, you see clauses, risk levels and findings.
4. Open a clause, read the plain text, ask a question in **Ask**, try the **Quiz**.
5. Kill and reopen the app during an analysis: it resumes.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `docker version` shows a pipe error | Start Docker Desktop and wait for "Engine running". |
| App says "Cannot reach the BURHAN server" | The API is not running (`docker compose ps`), or the address in `--dart-define` is wrong (emulator: `10.0.2.2`; phone: your laptop's IP). |
| Android blocks the HTTP call | Add `usesCleartextTraffic="true"` (section 5). |
| `Tesseract not found` (native run) | Install Tesseract, or set `TESSERACT_CMD` to its `tesseract.exe` path. |
| Analysis fails: "No text could be read" | Use a clearer photo, or a text PDF. |
| Analysis fails at `nlp` with a Git LFS message | The model files are not real: run `git lfs pull` in `burhan-backend`. |
| First analysis is very slow | Normal on a CPU: models load once. Later documents are faster. |
| Port 5433 or 8000 already in use | Change `POSTGRES_PORT` / `API_PORT` in `.env`. |
