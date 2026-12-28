"""Units at the engineering boundary: one table, dimension checks, explicit conversions.

Every model in eng/ computes in SI internally. A caller may give a quantity as {"value": x, "unit": "..."}; the
registry converts it here to the unit the model declares for that parameter, after checking the two units have the
same dimension. A bare number is still accepted and read in the declared unit (SI unless the parameter's name says
otherwise, e.g. `kick_angle_deg`), with a compatibility warning from the registry.

Units are case-sensitive, as in SI (`mm` and `Mm`, `mPa` and `MPa` are different). A unit is one symbol or a product
of symbols with integer powers, optionally divided by another such product:

    "kPa"   "N m"   "N*m"   "kg/m^3"   "m/s^2"   "mm^4"   "J/(kg K)"   "deg/s"

Angles carry their own dimension here, so degrees convert to radians but a length is never accepted as an angle.
Temperatures with an offset (degC, degF) are converted as absolute temperatures and may not be combined with other
symbols; a temperature difference must be given in K.
"""
import math
import re
from typing import Dict, NamedTuple, Tuple

from . import EngError

G0 = 9.80665

# Dimension exponents: length, mass, time, temperature, current, amount, angle.
_DIMS = ("L", "M", "T", "Θ", "I", "N", "angle")
Dim = Tuple[int, int, int, int, int, int, int]
NONE: Dim = (0, 0, 0, 0, 0, 0, 0)


def _d(L=0, M=0, T=0, K=0, I=0, N=0, A=0) -> Dim:
    return (L, M, T, K, I, N, A)


class UnitError(EngError):
    """A unit that cannot be read, or two units that cannot be converted. `code` is machine-readable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Unit(NamedTuple):
    factor: float        # value_SI = (value + offset) * factor
    dim: Dim
    offset: float = 0.0


LENGTH, MASS, TIME, TEMP = _d(L=1), _d(M=1), _d(T=1), _d(K=1)
FORCE, PRESSURE, ENERGY, POWER = _d(L=1, M=1, T=-2), _d(L=-1, M=1, T=-2), _d(L=2, M=1, T=-2), _d(L=2, M=1, T=-3)

# One table for the whole package. Symbols are exact (case-sensitive).
SYMBOLS: Dict[str, Unit] = {
    # dimensionless
    "1": Unit(1.0, NONE), "-": Unit(1.0, NONE), "%": Unit(0.01, NONE),
    # length
    "m": Unit(1.0, LENGTH), "km": Unit(1e3, LENGTH), "cm": Unit(1e-2, LENGTH), "mm": Unit(1e-3, LENGTH),
    "um": Unit(1e-6, LENGTH), "µm": Unit(1e-6, LENGTH), "in": Unit(0.0254, LENGTH), "ft": Unit(0.3048, LENGTH),
    "mi": Unit(1609.344, LENGTH), "nmi": Unit(1852.0, LENGTH),
    # mass
    "kg": Unit(1.0, MASS), "g": Unit(1e-3, MASS), "t": Unit(1e3, MASS), "lb": Unit(0.45359237, MASS), "slug": Unit(14.5939029372, MASS),
    # time
    "s": Unit(1.0, TIME), "ms": Unit(1e-3, TIME), "min": Unit(60.0, TIME), "h": Unit(3600.0, TIME),
    # frequency
    "Hz": Unit(1.0, _d(T=-1)),
    # temperature (absolute)
    "K": Unit(1.0, TEMP), "degC": Unit(1.0, TEMP, 273.15), "°C": Unit(1.0, TEMP, 273.15),
    "degF": Unit(5.0 / 9.0, TEMP, 459.67), "°F": Unit(5.0 / 9.0, TEMP, 459.67), "degR": Unit(5.0 / 9.0, TEMP),
    # amount, current
    "mol": Unit(1.0, _d(N=1)), "kmol": Unit(1e3, _d(N=1)), "A": Unit(1.0, _d(I=1)),
    # angle
    "rad": Unit(1.0, _d(A=1)), "deg": Unit(math.pi / 180.0, _d(A=1)), "°": Unit(math.pi / 180.0, _d(A=1)),
    "rev": Unit(2.0 * math.pi, _d(A=1)),
    # force
    "N": Unit(1.0, FORCE), "kN": Unit(1e3, FORCE), "MN": Unit(1e6, FORCE), "lbf": Unit(4.4482216152605, FORCE),
    "kgf": Unit(G0, FORCE),
    # pressure and stress
    "Pa": Unit(1.0, PRESSURE), "kPa": Unit(1e3, PRESSURE), "MPa": Unit(1e6, PRESSURE), "GPa": Unit(1e9, PRESSURE),
    "bar": Unit(1e5, PRESSURE), "mbar": Unit(1e2, PRESSURE), "atm": Unit(101325.0, PRESSURE),
    "psi": Unit(6894.757293168, PRESSURE), "ksi": Unit(6894757.293168, PRESSURE),
    # energy, power
    "J": Unit(1.0, ENERGY), "kJ": Unit(1e3, ENERGY), "MJ": Unit(1e6, ENERGY), "kWh": Unit(3.6e6, ENERGY),
    "W": Unit(1.0, POWER), "kW": Unit(1e3, POWER),
    # speed (convenience; "m/s" and "km/h" also parse)
    "kn": Unit(1852.0 / 3600.0, _d(L=1, T=-1)), "mph": Unit(0.44704, _d(L=1, T=-1)),
}

_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_TOKEN = re.compile(r"^(?P<sym>[^\^\d⁰¹²³⁴⁵⁶⁷⁸⁹⁻-]+|-|1|%)(?:\^?(?P<pow>-?\d+))?$")


def _product(text: str, sign: int) -> Unit:
    factor, dim = 1.0, list(NONE)
    for tok in re.split(r"[\s*·]+", text.strip()):
        if not tok:
            continue
        m = _TOKEN.match(tok.translate(_SUPER))
        if not m or m.group("sym") not in SYMBOLS:
            raise UnitError("unsupported_unit", f"unknown unit '{tok}'")
        u = SYMBOLS[m.group("sym")]
        p = int(m.group("pow") or 1) * sign
        if u.offset:
            raise UnitError("unsupported_unit", f"'{m.group('sym')}' has an offset and cannot be combined with other units; use K")
        factor *= u.factor ** p
        dim = [a + b * p for a, b in zip(dim, u.dim)]
    return Unit(factor, tuple(dim))


def parse(unit: str) -> Unit:
    """Read a unit string. Raises UnitError('unsupported_unit') for anything not in the table."""
    if not isinstance(unit, str) or not unit.strip():
        raise UnitError("unsupported_unit", "a unit must be a non-empty string such as 'm', 'kPa' or 'N m'")
    text = unit.strip()
    if text in SYMBOLS:                                    # single symbols, including the offset temperatures
        return SYMBOLS[text]
    if text.count("/") > 1:
        raise UnitError("unsupported_unit", f"'{unit}': use at most one '/' (e.g. 'J/(kg K)')")
    num, _, den = text.partition("/")
    a = _product(num, 1) if num.strip() not in ("", "1") else Unit(1.0, NONE)
    if not den:
        return a
    b = _product(den.strip().strip("()"), -1)
    return Unit(a.factor * b.factor, tuple(x + y for x, y in zip(a.dim, b.dim)))


QUANTITIES = {
    _d(L=1): "length", _d(M=1): "mass", _d(T=1): "time", _d(K=1): "temperature", _d(N=1): "amount of substance",
    _d(I=1): "electric current", _d(A=1): "angle", _d(L=2): "area", _d(L=3): "volume", _d(L=4): "second moment of area",
    _d(L=1, T=-1): "speed", _d(L=1, T=-2): "acceleration", _d(T=-1): "frequency", _d(A=1, T=-1): "angular speed",
    _d(M=1, L=1, T=-2): "force", _d(M=1, L=-1, T=-2): "pressure or stress", _d(M=1, L=2, T=-2): "energy or torque",
    _d(M=1, L=2, T=-3): "power", _d(M=1, L=-3): "density", _d(M=1, N=-1): "molar mass", _d(M=1, T=-1): "mass flow",
    _d(M=1, L=2): "moment of inertia", _d(M=1, L=-1, T=-1): "dynamic viscosity", _d(M=1, T=-2): "stiffness (force per length)",
}


def dimension_name(dim: Dim) -> str:
    """A readable name for a dimension, e.g. "pressure or stress (L^-1 M T^-2)"."""
    if dim == NONE:
        return "dimensionless"
    parts = " ".join(f"{n}^{p}" if p != 1 else n for n, p in zip(_DIMS, dim) if p)
    return f"{QUANTITIES[dim]} ({parts})" if dim in QUANTITIES else parts


def compatible(a: str, b: str) -> bool:
    return parse(a).dim == parse(b).dim


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert `value` from one unit to another of the same dimension. Raises UnitError on a mismatch."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UnitError("not_a_number", "the value to convert must be a number")
    if not math.isfinite(float(value)):
        raise UnitError("non_finite_input", "the value to convert must be finite")
    a, b = parse(from_unit), parse(to_unit)
    if a.dim != b.dim:
        raise UnitError("incompatible_unit", f"cannot convert '{from_unit}' ({dimension_name(a.dim)}) to '{to_unit}' ({dimension_name(b.dim)})")
    si = (float(value) + a.offset) * a.factor
    if a.dim == TEMP and si < 0:
        raise UnitError("out_of_range", f"{value} {from_unit} is below absolute zero")
    return si / b.factor - b.offset
