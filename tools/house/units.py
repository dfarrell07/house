"""Quantities written as `<number> <unit>` ("0.91 m", "36 in", "20 A"), each unit tied to one dimension.

The value stays as written in the files; `to_si` derives SI for checks and exports. The number is a decimal (`0.91`), a
fraction (`1/2`) or a mixed number (`3 1/2`), as US trades write inches. The number and the unit are separated by a space.
Feet and inches may stand together, as a US tape reads: `12 ft 3 1/2 in` is a number of inches.
Angle is the one exception to SI: its base is the degree, because radians would need pi and values stay exact fractions.
"""

import functools
import re
from fractions import Fraction

from .redact import shown_value

LBF = Fraction(44482216152605, 10**13)  # the weight of a pound, in N
# dimension -> the unit of a value in SI
DIMENSIONS = {"length": "m", "area": "m2", "volume": "m3", "current": "A", "voltage": "V", "power": "W", "apparent_power": "VA",
              "flow": "m3/s", "pressure": "Pa", "force": "N", "stiffness": "N/m", "angle": "deg", "speed": "m/s", "density": "kg/m3"}
# unit -> (dimension, factor to that unit as an exact fraction)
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
    "VA": ("apparent_power", Fraction(1)),
    "kVA": ("apparent_power", Fraction(1000)),
    "Pa": ("pressure", Fraction(1)),
    "kPa": ("pressure", Fraction(1000)),
    "bar": ("pressure", Fraction(100000)),
    "MPa": ("pressure", Fraction(10**6)),
    "GPa": ("pressure", Fraction(10**9)),
    "psi": ("pressure", LBF / Fraction(254, 10000) ** 2),
    "psf": ("pressure", LBF / Fraction(3048, 10000) ** 2),
    "N": ("force", Fraction(1)),
    "kN": ("force", Fraction(1000)),
    "lbf": ("force", LBF),
    "kN/m": ("stiffness", Fraction(1000)),  # force for each length that something gives
    "kN/mm": ("stiffness", Fraction(10**6)),
    "lbf/in": ("stiffness", LBF / Fraction(254, 10000)),
    "L": ("volume", Fraction(1, 1000)),
    "m3": ("volume", Fraction(1)),
    "gal": ("volume", Fraction(3785411784, 10**12)),
    "deg": ("angle", Fraction(1)),  # base unit of angle is the degree, not the radian (see the module docstring)
    "m/s": ("speed", Fraction(1)),
    "km/h": ("speed", Fraction(1000, 3600)),
    "mph": ("speed", Fraction(1609344, 3600000)),
    "kg/m3": ("density", Fraction(1)),
    "lb/ft3": ("density", Fraction(45359237, 100000000) / Fraction(3048, 10000) ** 3),
}

_QTY = re.compile(r"(-?)(?:([0-9]+) +ft +)?([0-9]+ [0-9]+/[0-9]+|[0-9]+/[0-9]+|[0-9]+(?:\.[0-9]+)?) +([A-Za-z][A-Za-z0-9/]*)")


MAX_CHARS = 24  # bounds the digits, so that what is worked out from a size stays quick, and within what a float holds


class UnitError(ValueError):
    pass


def parse(text, dimension=None):
    """Return (value as Fraction in the written unit, unit, dimension). Raise UnitError on anything else."""
    if not isinstance(text, str):
        raise UnitError(f"a quantity must be text with a unit, not {type(text).__name__}")
    m = _QTY.fullmatch(text.strip())
    if not m:
        raise UnitError(f"not a quantity: {shown_value(text)}; write a number, a space and a unit, such as `2.4 m`, or `6 ft 8 in`")
    if len(text) > MAX_CHARS:
        raise UnitError(f"too many digits: {shown_value(text)}, and a size has at most {MAX_CHARS}")
    sign, feet, number, unit = m.groups()
    try:
        feet, *parts = map(Fraction, (feet or "0", *number.split()))
    except ZeroDivisionError:  # 1/0
        raise UnitError(f"not a quantity: {shown_value(text)}") from None
    if len(parts) == 2 and parts[1] >= 1:
        raise UnitError("the fraction after a whole number is below 1, as in `3 1/2 in`")
    if m[2] and (unit != "in" or sum(parts) >= 12):
        raise UnitError("after feet come inches, fewer than 12, as in `6 ft 8 in`")
    value = (feet * 12 + sum(parts)) * (-1 if sign else 1)
    if unit not in UNITS:
        raise UnitError("unknown unit (known: " + ", ".join(sorted(UNITS)) + ")")
    dim = UNITS[unit][0]
    if dimension is not None and dim != dimension:
        raise UnitError(f"the value is a {dim}, expected {dimension}")
    return value, unit, dim


def to_si(text, dimension=None):
    return _to_si(text, dimension) if isinstance(text, str) else parse(text, dimension)  # which raises: only text is a quantity


@functools.lru_cache(maxsize=65536)
def _to_si(text, dimension):
    """One spec holds the same few hundred sizes, and every check reads them again."""
    value, unit, _ = parse(text, dimension)
    return value * UNITS[unit][1]


def size(item, key, dim="length"):
    """The field `key` of an element in SI, exact, or None when it is left out, or has a problem of its own (`spec.Check.element`)."""
    return to_si(item[key], dim) if item.get(key) is not None else None


def metres(item, key):
    """The same of a length, as a float for what is drawn and modelled."""
    return None if (found := size(item, key)) is None else float(found)
