"""Injector behaviour on real batches: labels, determinism, and that each defect leaves a mark."""
import numpy as np
import pytest

from datapact import batches, data, injector, profile, schema


@pytest.fixture(scope="module")
def setup():
    df = data.load_adult()
    pools = batches.make_pools(df)
    ref = profile.Reference(batches.reference_sample(pools))
    batch = batches.sample_batch(pools["train"], np.random.default_rng(1), "t0", "train")
    return batch.frame, ref


def test_pools_are_disjoint():
    pools = batches.make_pools(data.load_adult())
    ids = {k: set(v["row_id"]) for k, v in pools.items()}
    assert not ids["train"] & ids["val"]
    assert not ids["train"] & ids["test"]
    assert not ids["val"] & ids["test"]


def test_inject_is_deterministic(setup):
    frame, _ = setup
    a = injector.inject(frame, np.random.default_rng(5), k=3)
    b = injector.inject(frame, np.random.default_rng(5), k=3)
    assert a.labels == b.labels
    assert a.frame.astype(str).equals(b.frame.astype(str))


def test_zero_defects_keeps_everything_clean(setup):
    frame, _ = setup
    out = injector.inject(frame, np.random.default_rng(0), k=0)
    assert set(out.labels.values()) == {injector.CLEAN}
    assert out.frame.equals(frame)


@pytest.mark.parametrize("defect", injector.DEFECTS)
def test_every_defect_type_can_be_planted(setup, defect):
    frame, _ = setup
    rng = np.random.default_rng(3)
    planted = False
    for _ in range(200):
        out = injector.inject(frame, rng, k=3)
        if defect in out.labels.values():
            planted = True
            break
    assert planted, defect


@pytest.mark.parametrize("defect,feature", [
    ("null_burst", "d_null"), ("range_violation", "out_doc"), ("type_drift", "type_mismatch"),
])
def test_obvious_defect_moves_its_feature(setup, defect, feature):
    frame, ref = setup
    col = "age"
    df = frame.copy()
    getattr(injector, defect)(df, col, "obvious", np.random.default_rng(2))
    pos = list(frame.columns).index(col)
    before = profile.column_features(frame, col, pos, ref, 0.0)[feature]
    after = profile.column_features(df, col, pos, ref, 0.0)[feature]
    assert after > before + 0.05


def test_distribution_shift_keeps_nulls_in_place(setup):
    frame, _ = setup
    df = frame.copy()
    col = "occupation"
    injector.distribution_shift(df, col, "obvious", np.random.default_rng(4))
    assert df[col].isna().equals(frame[col].isna())


def test_benign_noise_never_labels(setup):
    frame, _ = setup
    noisy, notes = injector.benign_noise(frame.copy(), np.random.default_rng(9))
    out = injector.inject(noisy, np.random.default_rng(9), k=0)
    assert set(out.labels.values()) == {injector.CLEAN}
    assert list(noisy.columns) == schema.ORDER


def test_defect_rate_is_in_the_required_band():
    from datapact import dataset
    for split in ("train", "val"):
        rate = dataset.load_split(split)["label"].mean()
        assert 0.05 <= rate <= 0.10, (split, rate)
