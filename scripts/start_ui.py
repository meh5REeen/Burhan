"""Start the test UI with the embedding model already loaded.

  python scripts/start_ui.py                 # loads the model first (about 10-30 s), then starts the page on http://localhost:8501
  python scripts/start_ui.py --port 8600     # another port

The model is loaded BEFORE the web server starts, so the first search is as fast as any other and nothing waits for a question.
(`streamlit run scripts/ui.py` also works; it then loads the model when the first page opens.)
Needs Docker running: `docker compose up -d postgres`.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    a = ap.parse_args()

    import ui_model
    t = time.time()
    print("Loading the embedding model (BAAI/bge-m3) before the page starts ...", flush=True)
    ui_model.preload()
    print(f"Model ready in {time.time() - t:.0f} s. Starting the page on http://localhost:{a.port}", flush=True)

    from streamlit.web import cli as stcli
    ui = str(Path(__file__).resolve().parent / "ui.py")
    sys.argv = ["streamlit", "run", ui, "--server.address", "localhost", "--server.port", str(a.port),
                "--browser.gatherUsageStats", "false"] + (["--server.headless", "true"] if a.no_browser else [])
    return stcli.main() or 0


if __name__ == "__main__":
    raise SystemExit(main())
