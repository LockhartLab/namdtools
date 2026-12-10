import fpathlib.ext.polars as pl


# Read NAMD log file
def read_log(source, drop_etitle=True, **kwargs):
    r"""
    Read NAMD log file(s).

    Same as :func:`scan_log`, but collected with polars' streaming engine,
    which keeps peak memory close to the size of the result.

    Parameters
    ----------
    source : :obj:`str`
        A NAMD log file, a glob, or an fpathlib pattern such as
        ``"tr{trajectory:d}/job{job:d}.log"``, whose captured fields become
        columns.
    drop_etitle : :obj:`bool`
        Drop the first column of the log file, which is the title of the energy term. (Default: True).
    **kwargs
        Additional keyword arguments passed to :func:`fpathlib.ext.polars.scan_txt`,
        e.g. ``exclude_path_patterns``, ``validate_schema`` or ``maintain_order``.

    Returns
    -------
    :obj:`polars.DataFrame`

    Notes
    -----
    When `source` matches several files, rows come back in no particular
    order: rows from different files can be mixed together, and lines from
    one file can be out of order. Sort by the captured fields and ``ts`` to
    restore the order, or pass ``maintain_order="left"`` to keep rows file
    by file and line by line.
    """

    return scan_log(source, drop_etitle, **kwargs).collect(engine="streaming")

# Scan NAMD log file
def scan_log(source, drop_etitle=True, **kwargs):
    r"""
    Scan NAMD log file(s).

    Parameters
    ----------
    source : :obj:`str`
        A NAMD log file, a glob, or an fpathlib pattern such as
        ``"tr{trajectory:d}/job{job:d}.log"``, whose captured fields become
        columns.
    drop_etitle : :obj:`bool`
        Drop the first column of the log file, which is the title of the energy term. (Default: True).
    **kwargs
        Additional keyword arguments passed to :func:`fpathlib.ext.polars.scan_txt`,
        e.g. ``exclude_path_patterns``, ``validate_schema`` or ``maintain_order``.

    Returns
    -------
    :obj:`polars.LazyFrame`

    Notes
    -----
    When `source` matches several files, rows come back in no particular
    order: rows from different files can be mixed together, and lines from
    one file can be out of order. Sort by the captured fields and ``ts`` to
    restore the order, or pass ``maintain_order="left"`` to keep rows file
    by file and line by line.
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
