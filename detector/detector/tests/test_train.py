from train import start_run

COMMIT = "3425d0e" + "0" * 33


def test_start_run_copies_the_commit_into_the_run(tmp_path):
    dataset = tmp_path / "yolo"
    dataset.mkdir()
    (dataset / "r49-commit").write_text(f"{COMMIT}\n")
    run = tmp_path / "runs" / "n16"
    assert start_run(dataset, run) == COMMIT
    assert (run / "r49-commit").read_text() == f"{COMMIT}\n"


def test_start_run_with_no_commit_records_none_and_clears_an_old_one(tmp_path):
    dataset = tmp_path / "yolo"
    dataset.mkdir()
    run = tmp_path / "runs" / "n16"
    run.mkdir(parents=True)
    (run / "r49-commit").write_text(f"{COMMIT}\n")
    assert start_run(dataset, run) is None
    assert not (run / "r49-commit").exists()


def test_start_run_clears_the_predictions_and_figures_of_an_earlier_run(tmp_path):
    dataset = tmp_path / "yolo"
    dataset.mkdir()
    (dataset / "r49-commit").write_text(f"{COMMIT}\n")
    run = tmp_path / "runs" / "n16"
    run.mkdir(parents=True)
    (run / "predictions.json").write_text("{}\n")
    (run / "figures.json").write_text("{}\n")
    start_run(dataset, run)
    assert not (run / "predictions.json").exists()
    assert not (run / "figures.json").exists()
