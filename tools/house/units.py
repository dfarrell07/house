"""Quantities written as `<number> <unit>` ("0.91 m", "36 in", "20 A"), each unit tied to one dimension.

The value stays as written in the files; `to_si` derives SI for checks and exports.
"""

import re
from fractions import Fraction

# unit -> (dimension, factor to the SI base unit as an exact fraction)
UNITS = {
    "mm": ("length", Fraction(1, 1000)),
    "cm": ("length", Fraction(1, 100)),
    "m": ("length", Fraction(1)),
    "in": ("length", Fraction(254, 10000)),
    "ft": ("length", Fraction(3048, 10000)),
    "m2": ("area", Fraction(1)),
    "ft2": ("area", Fraction(3048, 10000) ** 2),
    "A": ("current", Fraction(1)),
    "V": ("voltage", Fraction(1)),
    "W": ("power", Fraction(1)),
    "kW": ("power", Fraction(1000)),
    "L/min": ("flow", Fraction(1, 60000)),
    "gpm": ("flow", Fraction(3785411784, 1000000000000) / 60),
    "deg": ("angle", Fraction(1)),
    "kg": ("mass", Fraction(1)),
    "lb": ("mass", Fraction(45359237, 100000000)),
}

DIMENSIONS = {dim for dim, _ in UNITS.values()}

_QTY = re.compile(r"^(-?[0-9]+(?:\.[0-9]+)?) +([A-Za-z0-9/]+)$")


class UnitError(ValueError):
    pass


def parse(text, dimension=None):
    """Return (value as Fraction in the written unit, unit, dimension). Raise UnitError on anything else."""
    if not isinstance(text, str):
        raise UnitError(f"a quantity must be text with a unit, not {type(text).__name__}: {text!r}")
    m = _QTY.fullmatch(text.strip())
    if not m:
        raise UnitError(f"not a quantity: {text!r}")
    value, unit = Fraction(m.group(1)), m.group(2)
    if unit not in UNITS:
        raise UnitError(f"unknown unit {unit!r} in {text!r}")
    dim = UNITS[unit][0]
    if dimension is not None and dim != dimension:
        raise UnitError(f"{text!r} is a {dim}, expected {dimension}")
    return value, unit, dim


def to_si(text, dimension=None):
    value, unit, _ = parse(text, dimension)
    return value * UNITS[unit][1]
