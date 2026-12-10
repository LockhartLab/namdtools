import glob
from pathlib import Path

import polars
import pytest

from namdtools import read_log, scan_log

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_16FIELD = FIXTURES / "sample_16field.log"
SAMPLE_21FIELD = FIXTURES / "sample_21field.log"
SAMPLE_BAD_FIELD_COUNT = FIXTURES / "sample_bad_field_count.log"


def test_read_log_drops_etitle_by_default():
    df = read_log(str(SAMPLE_16FIELD))
    assert "etitle" not in df.columns


def test_read_log_keeps_etitle_when_requested():
    df = read_log(str(SAMPLE_16FIELD), drop_etitle=False)
    assert "etitle" in df.columns
    assert set(df["etitle"].to_list()) == {"ENERGY:"}


def test_read_log_columns():
    df = read_log(str(SAMPLE_16FIELD))
    assert set(df.columns) == {
        "ts",
        "bond",
        "angle",
        "dihed",
        "imprp",
        "elect",
        "vdw",
        "boundary",
        "misc",
        "kinetic",
        "total",
        "temp",
        "potential",
        "total3",
        "tempavg",
    }


def test_read_log_include_file_paths_is_opt_in():
    df = read_log(str(SAMPLE_16FIELD))
    assert "fname" not in df.columns

    df = read_log(str(SAMPLE_16FIELD), include_file_paths="fname")
    assert "fname" in df.columns
    assert set(df["fname"].to_list()) == {str(SAMPLE_16FIELD)}


def test_read_log_values():
    df = read_log(str(SAMPLE_16FIELD))
    assert df["ts"].to_list() == [0, 100]
    assert df["bond"].to_list() == pytest.approx([10.0, 11.0])
    assert df["temp"].to_list() == pytest.approx([300.0, 301.0])
    assert df["potential"].to_list() == pytest.approx([-100.0, -99.5])


def test_scan_log_returns_lazyframe():
    lf = scan_log(str(SAMPLE_16FIELD))
    assert lf.collect().equals(read_log(str(SAMPLE_16FIELD)))


def test_read_log_21field_columns():
    df = read_log(str(SAMPLE_21FIELD))
    assert set(df.columns) == {
        "ts",
        "bond",
        "angle",
        "dihed",
        "imprp",
        "elect",
        "vdw",
        "boundary",
        "misc",
        "kinetic",
        "total",
        "temp",
        "potential",
        "total3",
        "tempavg",
        "pressure",
        "gpressure",
        "volume",
        "pressavg",
        "gpressavg",
    }


def test_read_log_21field_values():
    df = read_log(str(SAMPLE_21FIELD))
    assert df["ts"].to_list() == [0, 100]
    assert df["volume"].to_list() == pytest.approx([123456.0, 123457.0])


def test_read_log_rejects_unexpected_field_count():
    with pytest.raises(ValueError, match="unexpected number of ENERGY fields"):
        read_log(str(SAMPLE_BAD_FIELD_COUNT))


# ---------------------------------------------------------------------------
# Multi-file / expandable-pattern coverage.
#
# Everything above exercises a single concrete path, so it never reaches the
# branch scan_log takes for an expandable "{}" pattern -- which is where the
# metadata join, the exclude_path_patterns kwarg and the field ordering all
# live.
# ---------------------------------------------------------------------------

ENERGY_COLUMNS_21 = [
    "ts",
    "bond",
    "angle",
    "dihed",
    "imprp",
    "elect",
    "vdw",
    "boundary",
    "misc",
    "kinetic",
    "total",
    "temp",
    "potential",
    "total3",
    "tempavg",
    "pressure",
    "gpressure",
    "volume",
    "pressavg",
    "gpressavg",
]


def _build_tree(root, fixture=SAMPLE_21FIELD, n_traj=2, n_rep=2, n_job=2, decoys=False):
    """
    Write a tr*/output/*/job*.*.log tree under `root` from `fixture`, and
    return the expandable pattern that matches it. With `decoys`, also write
    the "*.sort.log" siblings that callers filter out via
    exclude_path_patterns.
    """

    contents = fixture.read_text()
    for trajectory in range(1, n_traj + 1):
        for replica in range(n_rep):
            directory = root / f"tr{trajectory}" / "output" / str(replica)
            directory.mkdir(parents=True, exist_ok=True)
            for job in range(n_job):
                (directory / f"job{job}.{replica}.log").write_text(contents)
                if decoys:
                    (directory / f"job{job}.{replica}.sort.log").write_text(contents)

    return str(root) + "/tr{trajectory:d}/output/{replica:d}/job{job:d}.{replica:d}.log"


def test_scan_log_expandable_pattern(tmp_path):
    pattern = _build_tree(tmp_path)
    df = read_log(pattern)

    # 2 trajectories * 2 replicas * 2 jobs * 2 ENERGY rows per file
    assert df.height == 16

    # Captured path variables are joined in alongside the energy terms.
    for column in ("trajectory", "replica", "job"):
        assert column in df.columns
    assert sorted(df["trajectory"].unique().to_list()) == [1, 2]
    assert sorted(df["replica"].unique().to_list()) == [0, 1]
    assert sorted(df["job"].unique().to_list()) == [0, 1]

    # Every file contributes both of the fixture's ENERGY rows.
    assert sorted(df["ts"].unique().to_list()) == [0, 100]


def test_scan_log_excludes_path_patterns(tmp_path):
    pattern = _build_tree(tmp_path, decoys=True)

    # Without the exclusion the "*.sort.log" siblings match the glob but carry
    # no parseable {job:d}/{replica:d} metadata, so expansion fails.
    with pytest.raises(AttributeError, match="metadata not found"):
        read_log(pattern)

    # With it, they are filtered out before expansion and the scan succeeds.
    df = read_log(pattern, exclude_path_patterns="*.sort.log")
    assert df.height == 16
    assert sorted(df["job"].unique().to_list()) == [0, 1]


def test_scan_log_column_order_multifile(tmp_path):
    pattern = _build_tree(tmp_path)
    names = scan_log(pattern).collect_schema().names()

    # Guards the zip(fields, columns) mapping: the field_* columns must come
    # back in numeric order, not sorted as strings (which would put field_10
    # ahead of field_2 and silently mislabel every energy term).
    assert names[-len(ENERGY_COLUMNS_21):] == ENERGY_COLUMNS_21

    # ...and the mapping is correct, not merely well-ordered. Row order across
    # files isn't guaranteed, so compare as a sorted multiset.
    df = read_log(pattern)
    assert sorted(df["volume"].to_list()) == pytest.approx(
        sorted([123456.0, 123457.0] * 8)
    )


def test_scan_log_16field_multifile(tmp_path):
    pattern = _build_tree(tmp_path, fixture=SAMPLE_16FIELD)
    df = read_log(pattern)

    assert df.height == 16
    assert set(df.columns) == set(ENERGY_COLUMNS_21[:15]) | {
        "trajectory",
        "replica",
        "job",
    }
    assert "pressure" not in df.columns


# ---------------------------------------------------------------------------
# Order-dependent behaviour.
#
# fpathlib expands patterns via glob.iglob, whose order is whatever the
# filesystem returns. Which file becomes the schema "sample" -- and, before
# the scan_log fix, which file scan_log probed first -- therefore varies by
# machine. These tests pin the order so they behave the same everywhere.
# ---------------------------------------------------------------------------


@pytest.fixture
def expansion_order(monkeypatch):
    """
    Return a setter that makes fpathlib's expansion yield paths in sorted
    order (or reverse-sorted with `reverse=True`).
    """

    def set_order(reverse=False):
        monkeypatch.setattr(
            "fpathlib.fpath.iglob",
            lambda pattern: iter(sorted(glob.glob(pattern), reverse=reverse)),
        )

    return set_order


def _build_mixed_tree(root, first, second):
    """
    Write job0 from `first` and job1 from `second` under a single
    trajectory/replica, and return the matching expandable pattern.
    """

    directory = root / "tr1" / "output" / "0"
    directory.mkdir(parents=True)
    (directory / "job0.0.log").write_text(first.read_text())
    (directory / "job1.0.log").write_text(second.read_text())
    return str(root) + "/tr{trajectory:d}/output/{replica:d}/job{job:d}.{replica:d}.log"


def test_scan_log_mixed_field_counts_rejected_by_validation(tmp_path, expansion_order):
    # 16-field sample, 21-field sibling: validation catches the extra fields.
    expansion_order()
    pattern = _build_mixed_tree(tmp_path, SAMPLE_16FIELD, SAMPLE_21FIELD)
    with pytest.raises(ValueError, match="field count mismatch"):
        read_log(pattern)


def test_scan_log_forwards_validate_schema(tmp_path, expansion_order):
    # Same tree as above: only passes if scan_log forwards validate_schema to
    # scan_txt, since validation would otherwise raise.
    expansion_order()
    pattern = _build_mixed_tree(tmp_path, SAMPLE_16FIELD, SAMPLE_21FIELD)
    df = read_log(pattern, validate_schema=False)

    # The 21-field file is truncated to the sample's 16 fields. NAMD's
    # 21-field ENERGY line extends the 16-field one, so the kept columns are
    # still labelled correctly -- only the pressure/volume terms are lost.
    assert df.height == 4
    assert "pressure" not in df.columns
    assert sorted(df["tempavg"].to_list()) == pytest.approx([300.0, 300.0, 301.0, 301.0])
    assert sorted(df["potential"].to_list()) == pytest.approx([-100.0, -100.0, -99.5, -99.5])


def test_scan_log_mixed_field_counts_with_21field_sample_errors(tmp_path, expansion_order):
    # 21-field sample, 16-field sibling: fpathlib's validation (>=0.1.8) also
    # catches lines with *fewer* fields, so this fails when scanning, with the
    # range of field counts found, rather than with polars' generic
    # out-of-bounds error at collect time.
    expansion_order()
    pattern = _build_mixed_tree(tmp_path, SAMPLE_21FIELD, SAMPLE_16FIELD)
    with pytest.raises(ValueError, match="between 16 and 21 fields"):
        scan_log(pattern)


def test_scan_log_excluded_decoy_expanded_first(tmp_path, expansion_order):
    # Reverse order puts each "*.sort.log" ahead of its ".log" sibling, so the
    # very first path expansion meets is a decoy. Any lookup that expands the
    # pattern without exclude_path_patterns hits it and raises "metadata not
    # found" -- the exclusion has to apply to every expansion scan_log does.
    expansion_order(reverse=True)
    pattern = _build_tree(tmp_path, decoys=True)
    df = read_log(pattern, exclude_path_patterns="*.sort.log")
    assert df.height == 16


# ---------------------------------------------------------------------------
# read_log collects with polars' streaming engine.
#
# The default (in-memory) engine peaked at ~4.4x the size of the logs when
# loading everything; streaming at ~1.2x, with the same rows. By default the
# rows come back in no particular order; maintain_order="left" (passed through
# to fpathlib's metadata join) keeps file and line order.
# ---------------------------------------------------------------------------


def test_read_log_uses_streaming_engine(monkeypatch):
    engines = []
    collect = polars.LazyFrame.collect

    def spy(self, *args, **kwargs):
        engines.append(kwargs.get("engine", "auto"))
        return collect(self, *args, **kwargs)

    monkeypatch.setattr(polars.LazyFrame, "collect", spy)
    read_log(str(SAMPLE_21FIELD))

    # scan_log itself only reads schemas; the one full collect is read_log's.
    assert engines[-1] == "streaming"


def _build_long_tree(root):
    """
    Write 8 logs of 2000 ENERGY lines each -- large enough that polars'
    streaming engine splits and interleaves the files when no order is kept --
    and return the matching expandable pattern.
    """

    header, energy = SAMPLE_21FIELD.read_text().splitlines()[:2]
    values = energy.split()[2:]
    directory = root / "tr1" / "output" / "0"
    directory.mkdir(parents=True)
    for job in range(8):
        lines = [header] + [
            " ".join(["ENERGY:", str(ts * 100)] + values) for ts in range(2000)
        ]
        (directory / f"job{job}.0.log").write_text("\n".join(lines) + "\n")
    return str(root) + "/tr{trajectory:d}/output/{replica:d}/job{job:d}.{replica:d}.log"


def test_read_log_default_returns_every_row(tmp_path):
    # No order is kept by default, but the rows are the same: sorting by the
    # path captures and ts recovers the in-memory result.
    pattern = _build_long_tree(tmp_path)
    key = ["trajectory", "replica", "job", "ts"]

    df = read_log(pattern)

    assert df.height == 16000
    assert df.sort(key).equals(
        scan_log(pattern).collect(engine="in-memory").sort(key)
    )


def test_read_log_maintain_order_left_keeps_file_and_line_order(tmp_path):
    pattern = _build_long_tree(tmp_path)

    df = read_log(pattern, maintain_order="left")

    assert df.equals(
        scan_log(pattern, maintain_order="left").collect(engine="in-memory")
    )
    # Each file's rows are contiguous and in line (timestep) order.
    assert df["job"].rle().struct.field("len").to_list() == [2000] * 8
    in_line_order = df.group_by("job", maintain_order=True).agg(
        polars.col("ts").diff().drop_nulls().eq(100).all()
    )
    assert in_line_order["ts"].all()


def test_read_log_forwards_maintain_order(tmp_path, monkeypatch):
    # maintain_order reaches fpathlib's metadata join through scan_log's
    # **kwargs, so callers that need file and line order can ask for it.
    pattern = _build_tree(tmp_path)
    orders = []
    join = polars.LazyFrame.join

    def spy(self, *args, **kwargs):
        orders.append(kwargs.get("maintain_order"))
        return join(self, *args, **kwargs)

    monkeypatch.setattr(polars.LazyFrame, "join", spy)
    df = read_log(pattern, maintain_order="left")

    assert orders == ["left"]
    assert df.height == 16
