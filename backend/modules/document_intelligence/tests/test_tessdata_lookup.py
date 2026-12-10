"""The OCR folder needs Tesseract's own English data; it must be found where Linux packages keep it."""
import subprocess

from backend.modules.document_intelligence.ocr import tesseract_engine as te


def _fake_list_langs(folder):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=f'List of available languages in "{folder}/" (2):\neng\nosd\n',
                                           stderr="")
    return run


def test_folder_reported_by_tesseract_comes_first(monkeypatch, tmp_path):
    (tmp_path / "eng.traineddata").write_bytes(b"x")
    monkeypatch.setattr(te.subprocess, "run", _fake_list_langs(tmp_path.as_posix()))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    dirs = te.system_tessdata_dirs("/usr/bin/tesseract")
    assert dirs[0].resolve() == tmp_path.resolve()


def test_english_is_copied_from_the_system_folder(monkeypatch, tmp_path):
    system, repo, project = tmp_path / "system", tmp_path / "repo", tmp_path / "project"
    system.mkdir(), repo.mkdir()
    (system / "eng.traineddata").write_bytes(b"eng")
    (repo / f"{te.FINE_TUNED_MODEL}.traineddata").write_bytes(b"urdu")
    monkeypatch.setattr(te, "REPO_MODELS", repo)
    monkeypatch.setattr(te, "PROJECT_TESSDATA", project)
    monkeypatch.setattr(te.subprocess, "run", _fake_list_langs(system.as_posix()))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    assert te._prepare_project_tessdata("/usr/bin/tesseract")
    assert (project / "eng.traineddata").read_bytes() == b"eng"
    assert (project / f"{te.FINE_TUNED_MODEL}.traineddata").exists()


def test_a_broken_tesseract_does_not_crash_the_lookup(monkeypatch):
    def boom(*a, **kw):
        raise OSError("no tesseract")
    monkeypatch.setattr(te.subprocess, "run", boom)
    assert te.system_tessdata_dirs("/nowhere/tesseract")   # still returns the usual places
