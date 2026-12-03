"""Download public datasets D1-D6 (spec 5.2). D5 (gated) and D7 only on explicit flags after the student agrees."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def log(name: str, path: Path, note: str = "") -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    rec = {"dataset": name, "path": str(path), "bytes": path.stat().st_size if path.is_file() else None,
           "sha256": sha256(path) if path.is_file() else None, "note": note}
    with open(RAW / "checksums.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    print(rec)


def d1():
    from huggingface_hub import hf_hub_download
    p = hf_hub_download("cheemasohail/Urdu-Legal_ner_corpora", "urdu_ner.txt", repo_type="dataset",
                        local_dir=RAW / "d1_urdu_legal_ner")
    log("D1", Path(p))


def d2():
    from datasets import load_dataset
    ds = load_dataset("coastalcph/lex_glue", "ledgar")
    out = RAW / "d2_ledgar"
    ds.save_to_disk(str(out))
    names = ds["train"].features["label"].names
    (out / "label_names.json").write_text(json.dumps(names), encoding="utf-8")
    log("D2", out / "label_names.json", f"splits={ {k: len(v) for k, v in ds.items()} }")


def d3():
    from huggingface_hub import snapshot_download
    p = snapshot_download("theatticusproject/cuad", repo_type="dataset", local_dir=RAW / "d3_cuad",
                          allow_patterns=["*.zip", "*.txt", "*.json", "*.md", "CUAD_v1/*"])
    log("D3", Path(p), "snapshot dir")


def d4():
    from datasets import load_dataset
    ds = load_dataset("unimelb-nlp/wikiann", "ur")
    ds.save_to_disk(str(RAW / "d4_wikiann_ur"))
    log("D4", RAW / "d4_wikiann_ur" / "dataset_dict.json", f"splits={ {k: len(v) for k, v in ds.items()} }")


def d5():
    from datasets import load_dataset
    ds = load_dataset("opennyaiorg/InLegalNER")
    ds.save_to_disk(str(RAW / "d5_inlegalner"))
    log("D5", RAW / "d5_inlegalner" / "dataset_dict.json")


def d6():
    from huggingface_hub import list_repo_files, hf_hub_download
    files = [f for f in list_repo_files("rcds/MultiLegalSBD", repo_type="dataset")
             if f.split("/")[-1].startswith("en_") and f.endswith(".jsonl.xz")]
    for f in files:
        log("D6", Path(hf_hub_download("rcds/MultiLegalSBD", f, repo_type="dataset", local_dir=RAW / "d6_multilegalsbd")))


STEPS = {"d1": d1, "d2": d2, "d3": d3, "d4": d4, "d5": d5, "d6": d6}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("datasets", nargs="+", choices=list(STEPS))
    for n in ap.parse_args().datasets:
        STEPS[n]()
