import fpathlib.ext.polars as pl


# Read NAMD log file
def read_log(source, drop_etitle=True, **kwargs):
    # Streaming keeps peak memory near the size of the result; the default
    # in-memory engine peaked at ~4x the size of the logs. fpathlib >=0.1.8
    # keeps the scan's row order through its metadata join, so the rows come
    # back in the same order either way.
    return scan_log(source, drop_etitle, **kwargs).collect(engine="streaming")

# Scan NAMD log file
def scan_log(source, drop_etitle=True, **kwargs):
    r"""
    Scan NAMD log file.

    Parameters
    ----------
    source : :obj:`str`
        Name of NAMD log file.
    drop_etitle : :obj:`bool`
        Drop the first column of the log file, which is the title of the energy term. (Default: True).
    **kwargs
        Additional keyword arguments passed to :func:`fpathlib.ext.polars.scan_txt`.

    Returns
    -------
    DataFrame
    """

    # Scan `source`
    lf = pl.scan_txt(
        source,
        separator=r"\s+",
        line_filter=lambda line: line.str.starts_with("ENERGY"),
        **kwargs,
    )

    # Change fields to appropriate header values
    columns = [
            "etitle",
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
    # scan_txt already infers the field count from one representative file,
    # so the glob's own schema is cheap -- no second scan needed here.
    fields = [
        name for name in lf.collect_schema().names()
        if name.startswith("field_")
    ]
    n_fields = len(fields)
    if n_fields == 16:
        columns = columns[:16]
    elif n_fields != 21:
        msg = f"unexpected number of ENERGY fields: {n_fields} (expected 16 or 21)"
        raise ValueError(msg)
    lf = lf.rename(dict(zip(fields, columns)))

    # Drop etitle?
    if drop_etitle:
        lf = lf.drop("etitle")

    # Return
    return lf
