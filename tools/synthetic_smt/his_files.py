# SPDX-License-Identifier: GPL-3.0-or-later
"""Observation stations (FM ``*_his.nc``) sampled from an existing FM map file.

The stations reuse the values of the map output at the face nearest to each
station, so no model run is needed to add them to a simulation.
"""

from __future__ import annotations

from pathlib import Path

import netCDF4
import numpy as np
from mesh import Centreline
from params import TIME_UNITS
from scipy.spatial import cKDTree

# (name, along-centreline distance s [m], across-centreline offset n [m]; n > 0 left)
STATIONS: tuple[tuple[str, float, float], ...] = (
    ("ST_UPSTREAM", 2_000.0, 0.0),
    ("ST_BEND_LEFT", 5_000.0, 30.0),
    ("ST_BEND_RIGHT", 5_000.0, -30.0),
    ("ST_DOWNSTREAM", 8_000.0, 0.0),
)

# Map variable -> HIS variable, as read by d3dplot's FM HIS reader.
_MAP_TO_HIS = {
    "mesh2d_s1": "waterlevel",
    "mesh2d_waterdepth": "waterdepth",
    "mesh2d_ucx": "x_velocity",
    "mesh2d_ucy": "y_velocity",
}


def write_his(map_path: Path, his_path: Path, centreline: Centreline) -> Path:
    """Write the ``STATIONS`` time series from ``map_path`` to ``his_path``."""
    xy = np.array([centreline.xy(s, n) for _, s, n in STATIONS], dtype=float)
    with netCDF4.Dataset(map_path, "r") as src:
        face_xy = np.column_stack([src["mesh2d_face_x"][:], src["mesh2d_face_y"][:]])
        _, faces = cKDTree(face_xy).query(xy)
        times = np.asarray(src["time"][:], dtype=float)
        values = {
            his: np.asarray(src[mapped][:, faces], dtype=float)
            for mapped, his in _MAP_TO_HIS.items()
        }

    names = np.array([name for name, _, _ in STATIONS], dtype="S")
    his_path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(his_path, "w", format="NETCDF4") as ds:
        ds.createDimension("time", None)
        ds.createDimension("stations", len(names))
        ds.createDimension("name_len", names.dtype.itemsize)
        time = ds.createVariable("time", "f8", ("time",))
        time.standard_name = "time"
        time.units = TIME_UNITS
        time[:] = times
        name_var = ds.createVariable("station_name", "S1", ("stations", "name_len"))
        name_var[:] = netCDF4.stringtochar(names)
        ds.createVariable("station_x_coordinate", "f8", ("stations",))[:] = xy[:, 0]
        ds.createVariable("station_y_coordinate", "f8", ("stations",))[:] = xy[:, 1]
        for his, data in values.items():
            variable = ds.createVariable(his, "f8", ("time", "stations"))
            variable[:, :] = data
    return his_path
