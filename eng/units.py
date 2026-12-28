"""Units: the one unit registry for Prometheus (eng models, the registry boundary, engineering_calc and the desktop).

Every model in eng/ computes in SI internally. A caller may give a quantity as {"value": x, "unit": "..."}; the
registry converts it here to the unit the model declares for that parameter, after checking the two units have the
same dimension. A bare number is still accepted and read in the declared unit (SI unless the parameter's name says
otherwise, e.g. `kick_angle_deg`), with a compatibility diagnostic from the registry.

Since P3 this table is also behind the older `engineering.convert_units` (engineering_calc), which used to keep its own
lower-case table; that function is now an adapter over this module (see engineering.py and docs/validation/UNITS.md).

Rules:
* Symbols are case-sensitive, as in SI (`mm` and `Mm`, `mPa` and `MPa`, `kn` and `kN` are different). Input in the wrong
  case is never folded to a symbol: it is refused with the candidates named (`case_mismatch`, or `ambiguous_unit` when
  more than one symbol matches, e.g. `KN` could be `kN` (kilonewton) or `kn` (knot)).
* Each symbol has one descriptive name and one dimension (`UNIT_INFO`). Alternative spellings are explicit `ALIASES`
  (`°C` for `degC`, `µm` for `um`, `Nm` for `N m`); nothing else is accepted.
* A unit is one symbol or a product of symbols with integer powers, optionally divided by another such product:

    "kPa"   "N m"   "N*m"   "kg/m^3"   "m/s^2"   "mm^4"   "J/(kg K)"   "deg/s"

* Angles carry their own dimension, so degrees convert to radians but a length is never accepted as an angle.
* Temperatures with an offset (degC, degF) are converted as absolute temperatures (affine: value_SI = (x + offset) *
  factor) and may not be combined with other symbols; a temperature difference must be given in K (or degR).
* A value must be a finite number; a conversion whose result is not finite is refused (`overflow`).
"""
import math
import re
from typing import Dict, List, NamedTuple, Tuple

from . import EngError

G0 = 9.80665

# Dimension exponents: length, mass, time, temperature, current, amount, angle.
_DIMS = ("L", "M", "T", "Θ", "I", "N", "angle")
Dim = Tuple[int, int, int, int, int, int, int]
NONE: Dim = (0, 0, 0, 0, 0, 0, 0)


def _d(L=0, M=0, T=0, K=0, I=0, N=0, A=0) -> Dim:
    return (L, M, T, K, I, N, A)


class UnitError(EngError):
    """A unit that cannot be read, or two units that cannot be converted. `code` is machine-readable:
    unsupported_unit, case_mismatch, ambiguous_unit, incompatible_unit, incompatible_quantity, temperature_difference (registry), not_a_number, non_finite_input, overflow,
    out_of_range."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Unit(NamedTuple):
    factor: float        # value_SI = (value + offset) * factor
    dim: Dim
    offset: float = 0.0


LENGTH, MASS, TIME, TEMP = _d(L=1), _d(M=1), _d(T=1), _d(K=1)
FORCE, PRESSURE, ENERGY, POWER = _d(L=1, M=1, T=-2), _d(L=-1, M=1, T=-2), _d(L=2, M=1, T=-2), _d(L=2, M=1, T=-3)
SPEED, ANGLE = _d(L=1, T=-1), _d(A=1)
LBF = 4.4482216152605            # pound-force, N (exact by definition: 0.45359237 kg x 9.80665 m/s^2)

# The canonical table: symbol -> (descriptive name, Unit). Symbols are exact (case-sensitive). Factors are exact
# definitions unless noted in docs/validation/UNITS.md.
UNIT_INFO: Dict[str, Tuple[str, Unit]] = {
    # dimensionless
    "1": ("one (dimensionless)", Unit(1.0, NONE)), "-": ("dimensionless", Unit(1.0, NONE)), "%": ("percent", Unit(0.01, NONE)),
    # length
    "m": ("metre", Unit(1.0, LENGTH)), "km": ("kilometre", Unit(1e3, LENGTH)), "cm": ("centimetre", Unit(1e-2, LENGTH)),
    "mm": ("millimetre", Unit(1e-3, LENGTH)), "um": ("micrometre", Unit(1e-6, LENGTH)), "in": ("inch", Unit(0.0254, LENGTH)),
    "ft": ("foot", Unit(0.3048, LENGTH)), "mi": ("statute mile", Unit(1609.344, LENGTH)), "nmi": ("nautical mile", Unit(1852.0, LENGTH)),
    # mass
    "kg": ("kilogram", Unit(1.0, MASS)), "g": ("gram", Unit(1e-3, MASS)), "t": ("tonne", Unit(1e3, MASS)),
    "lb": ("pound (avoirdupois)", Unit(0.45359237, MASS)), "slug": ("slug", Unit(LBF / 0.3048, MASS)),
    # time
    "s": ("second", Unit(1.0, TIME)), "ms": ("millisecond", Unit(1e-3, TIME)), "min": ("minute", Unit(60.0, TIME)),
    "h": ("hour", Unit(3600.0, TIME)),
    # frequency
    "Hz": ("hertz", Unit(1.0, _d(T=-1))), "rpm": ("revolution per minute", Unit(2.0 * math.pi / 60.0, _d(A=1, T=-1))),
    # temperature (absolute; degC and degF are affine)
    "K": ("kelvin", Unit(1.0, TEMP)), "degC": ("degree Celsius", Unit(1.0, TEMP, 273.15)),
    "degF": ("degree Fahrenheit", Unit(5.0 / 9.0, TEMP, 459.67)), "degR": ("degree Rankine", Unit(5.0 / 9.0, TEMP)),
    # amount, current
    "mol": ("mole", Unit(1.0, _d(N=1))), "kmol": ("kilomole", Unit(1e3, _d(N=1))), "A": ("ampere", Unit(1.0, _d(I=1))),
    # angle
    "rad": ("radian", Unit(1.0, ANGLE)), "deg": ("degree (angle)", Unit(math.pi / 180.0, ANGLE)), "rev": ("revolution", Unit(2.0 * math.pi, ANGLE)),
    # force
    "N": ("newton", Unit(1.0, FORCE)), "kN": ("kilonewton", Unit(1e3, FORCE)), "MN": ("meganewton", Unit(1e6, FORCE)),
    "lbf": ("pound-force", Unit(LBF, FORCE)), "kgf": ("kilogram-force", Unit(G0, FORCE)), "ozf": ("ounce-force", Unit(LBF / 16.0, FORCE)),
    # pressure and stress
    "Pa": ("pascal", Unit(1.0, PRESSURE)), "kPa": ("kilopascal", Unit(1e3, PRESSURE)), "MPa": ("megapascal", Unit(1e6, PRESSURE)),
    "GPa": ("gigapascal", Unit(1e9, PRESSURE)), "bar": ("bar", Unit(1e5, PRESSURE)), "mbar": ("millibar", Unit(1e2, PRESSURE)),
    "atm": ("standard atmosphere", Unit(101325.0, PRESSURE)), "psi": ("pound-force per square inch", Unit(LBF / 0.0254 ** 2, PRESSURE)),
    "ksi": ("kilopound-force per square inch", Unit(1e3 * LBF / 0.0254 ** 2, PRESSURE)),
    # energy, power
    "J": ("joule", Unit(1.0, ENERGY)), "kJ": ("kilojoule", Unit(1e3, ENERGY)), "MJ": ("megajoule", Unit(1e6, ENERGY)),
    "kWh": ("kilowatt hour", Unit(3.6e6, ENERGY)), "BTU": ("British thermal unit (International Table)", Unit(1055.05585262, ENERGY)),
    "W": ("watt", Unit(1.0, POWER)), "kW": ("kilowatt", Unit(1e3, POWER)),
    # speed
    "kn": ("knot (nautical mile per hour)", Unit(1852.0 / 3600.0, SPEED)), "mph": ("mile per hour", Unit(0.44704, SPEED)),
}
SYMBOLS: Dict[str, Unit] = {k: u for k, (_n, u) in UNIT_INFO.items()}

# Alternative spellings, each mapped to a canonical expression. Explicit and tested; nothing else is accepted.
ALIASES: Dict[str, str] = {
    "µm": "um", "μm": "um",          # micro sign and Greek small mu
    "°C": "degC", "°F": "degF", "°R": "degR", "°": "deg",
    "Nm": "N m", "N·m": "N m",         # newton metre as engineers often write it (no SI symbol collides with "Nm")
}

# Symbols that differ only by letter case. Each pair is deliberate and documented; a test fails if a new one appears.
CASE_DISTINCT = {frozenset({"kn", "kN"}): "kn is the knot (speed), kN the kilonewton (force)"}


def _suggest(sym: str) -> None:
    """Raise a helpful error for a symbol that is not in the table: never guess, name the candidates."""
    folded = [k for k in list(SYMBOLS) + list(ALIASES) if k.lower() == sym.lower()]
    if len(folded) > 1:
        raise UnitError("ambiguous_unit", f"'{sym}' is not a unit; units are case-sensitive and it could mean "
                        + " or ".join(f"'{k}' ({describe(k)})" for k in sorted(folded)))
    if folded:
        raise UnitError("case_mismatch", f"'{sym}' is not a unit; units are case-sensitive: did you mean '{folded[0]}' ({describe(folded[0])})?")
    by_name = [k for k, (n, _u) in UNIT_INFO.items() if n.split(" (")[0].lower() in (sym.lower(), sym.lower().rstrip("s"))]
    if by_name:
        raise UnitError("unsupported_unit", f"'{sym}' is a unit name, not a symbol: write '{by_name[0]}'")
    raise UnitError("unsupported_unit", f"unknown unit '{sym}'")


def describe(symbol: str) -> str:
    """The descriptive name of a symbol or alias ('kN' -> 'kilonewton')."""
    if symbol in ALIASES:
        return " ".join(describe(t) for t in ALIASES[symbol].split())
    return UNIT_INFO[symbol][0] if symbol in UNIT_INFO else symbol


_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_TOKEN = re.compile(r"^(?P<sym>[^\^\d⁰¹²³⁴⁵⁶⁷⁸⁹⁻-]+|-|1|%)(?:\^?(?P<pow>-?\d+))?$")


def _product(text: str, sign: int) -> Unit:
    factor, dim = 1.0, list(NONE)
    for tok in re.split(r"[\s*·]+", text.strip()):
        if not tok:
            continue
        m = _TOKEN.match(tok.translate(_SUPER))
        if not m:
            raise UnitError("unsupported_unit", f"unknown unit '{tok}'")
        sym = m.group("sym")
        if sym in ALIASES and len(ALIASES[sym].split()) == 1:
            sym = ALIASES[sym]
        if sym not in SYMBOLS:
            _suggest(sym)
        u = SYMBOLS[sym]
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
    if text in ALIASES:
        text = ALIASES[text]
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


_ENERGY_NAMED = {"J", "kJ", "MJ", "kWh", "BTU"}
_FORCE_SYMS = {k for k, (_n, u) in UNIT_INFO.items() if u.dim == FORCE}
_LENGTH_SYMS = {k for k, (_n, u) in UNIT_INFO.items() if u.dim == LENGTH}


def _energy_kind(unit: str) -> str:
    """'energy' for units written with an energy symbol (J, kWh, BTU), 'torque' for a force followed by a length (N m,
    lbf in, kgf cm, ozf in, lbf ft); '' when the spelling does not say (kg m^2/s^2, or ft lbf, the foot-pound-force of
    work). Energy and torque share a dimension, so the spelling is what tells them apart."""
    text = ALIASES.get(unit.strip(), unit.strip())
    toks = [re.sub(r"\^?-?\d+$", "", t) for t in re.split(r"[\s*·()]+", text.translate(_SUPER)) if t]
    if set(toks) & _ENERGY_NAMED:
        return "energy"
    if len(toks) == 2 and toks[0] in _FORCE_SYMS and toks[1] in _LENGTH_SYMS:
        return "torque"
    return ""


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert `value` from one unit to another of the same dimension. Raises UnitError on a mismatch."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UnitError("not_a_number", "the value to convert must be a number")
    if not math.isfinite(float(value)):
        raise UnitError("non_finite_input", "the value to convert must be finite")
    a, b = parse(from_unit), parse(to_unit)
    if a.dim != b.dim:
        raise UnitError("incompatible_unit", f"cannot convert '{from_unit}' ({dimension_name(a.dim)}) to '{to_unit}' ({dimension_name(b.dim)})")
    if a.dim == ENERGY and _energy_kind(from_unit) and _energy_kind(to_unit) and _energy_kind(from_unit) != _energy_kind(to_unit):
        raise UnitError("incompatible_quantity", f"'{from_unit}' is {_energy_kind(from_unit)} and '{to_unit}' is {_energy_kind(to_unit)}: "
                        "they share a dimension (L^2 M T^-2) but are different physical quantities")
    si = (float(value) + a.offset) * a.factor
    if a.dim == TEMP and si < 0:
        raise UnitError("out_of_range", f"{value} {from_unit} is below absolute zero")
    out = si / b.factor - b.offset
    if not (math.isfinite(si) and math.isfinite(out)):
        raise UnitError("overflow", f"{value} {from_unit} in {to_unit} is too large to represent")
    return out


def is_affine(unit: str) -> bool:
    """True for degC / degF (and their aliases): absolute temperatures with an offset, never a temperature difference."""
    try:
        return parse(unit).offset != 0.0
    except UnitError:
        return False


def symbols_table() -> List[dict]:
    """Every canonical symbol with its name, quantity, SI factor and offset (for documentation and the desktop)."""
    return [{"symbol": k, "name": n, "quantity": dimension_name(u.dim), "factor": u.factor, "offset": u.offset}
            for k, (n, u) in UNIT_INFO.items()]


# ------------------------------------------------------------------------------ generated documentation
UNITS_DOC_PATH = "docs/validation/UNITS.md"


def _fmt(x: float) -> str:
    return f"{x:.12g}"


def units_markdown() -> str:
    """The canonical unit table as Markdown (docs/validation/UNITS.md is generated from this and engineering.py)."""
    lines = ["## Canonical symbols", "",
             "Case-sensitive. `SI value = (value + offset) × factor`; the SI unit of each quantity is the coherent SI unit "
             "(m, kg, s, K, A, mol, rad and their products).", "",
             "| Symbol | Name | Quantity | Factor to SI | Offset |", "|---|---|---|---|---|"]
    for row in symbols_table():
        off = _fmt(row["offset"]) if row["offset"] else ""
        lines.append(f"| `{row['symbol']}` | {row['name']} | {row['quantity']} | {_fmt(row['factor'])} | {off} |")
    lines += ["", "## Aliases", "", "Alternative spellings accepted exactly as written; nothing else is folded or guessed.", "",
              "| Alias | Canonical | Meaning |", "|---|---|---|"]
    for k, v in ALIASES.items():
        lines.append(f"| `{k}` | `{v}` | {' '.join(describe(t) for t in v.split())} |")
    lines += ["", "## Symbols that differ only by letter case", "", "| Symbols | Note |", "|---|---|"]
    for pair, note in CASE_DISTINCT.items():
        lines.append(f"| {' / '.join(f'`{s}`' for s in sorted(pair))} | {note} |")
    return "\n".join(lines) + "\n"
