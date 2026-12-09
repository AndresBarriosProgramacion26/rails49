from train import record_corpus

COMMIT = "3425d0e" + "0" * 33


def test_record_corpus_copies_the_commit_into_the_run(tmp_path):
    dataset = tmp_path / "yolo"
    dataset.mkdir()
    (dataset / "r49-commit").write_text(f"{COMMIT}\n")
    run = tmp_path / "runs" / "n16"
    assert record_corpus(dataset / "data.yaml", run) == COMMIT
    assert (run / "r49-commit").read_text() == f"{COMMIT}\n"


def test_record_corpus_with_no_commit_records_none_and_clears_an_old_one(tmp_path):
    dataset = tmp_path / "yolo"
    dataset.mkdir()
    run = tmp_path / "runs" / "n16"
    run.mkdir(parents=True)
    (run / "r49-commit").write_text(f"{COMMIT}\n")
    assert record_corpus(dataset / "data.yaml", run) is None
    assert not (run / "r49-commit").exists()
