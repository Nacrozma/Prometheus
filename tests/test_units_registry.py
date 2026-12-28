"""P3: one unit registry (eng/units.py) behind every conversion path.

Reference values are typed in here from NIST Special Publication 811 (2008), Appendix B.8/B.9 ("Factors for units listed
alphabetically / by kind of quantity") and from exact definitions. They are not computed from the table under test, so
the canonical table is never validated only against itself.
"""
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engineering  # noqa: E402
from eng import EngError, registry as R, units as U  # noqa: E402

# (unit, SI unit, value of 1 unit in the SI unit, relative tolerance). NIST SP 811 B.8 gives most factors to 7 digits;
# the exact definitions are given in full with a tight tolerance.
NIST = [
    ("in", "m", 2.54e-2, 1e-15), ("ft", "m", 3.048e-1, 1e-15), ("mi", "m", 1.609344e3, 1e-15), ("nmi", "m", 1.852e3, 1e-15),
    ("lb", "kg", 4.5359237e-1, 1e-15), ("slug", "kg", 1.459390e1, 1e-6), ("t", "kg", 1e3, 1e-15),
    ("lbf", "N", 4.448222, 1e-6), ("kgf", "N", 9.80665, 1e-15), ("ozf", "N", 2.780139e-1, 1e-6),
    ("psi", "Pa", 6.894757e3, 1e-6), ("ksi", "Pa", 6.894757e6, 1e-6), ("atm", "Pa", 1.01325e5, 1e-15), ("bar", "Pa", 1e5, 1e-15),
    ("mbar", "Pa", 1e2, 1e-15), ("BTU", "J", 1.055056e3, 1e-6), ("kWh", "J", 3.6e6, 1e-15), ("ft lbf", "J", 1.355818, 1e-6),
    ("lbf in", "N m", 1.129848e-1, 1e-6), ("ozf in", "N m", 7.061552e-3, 1e-6), ("kgf cm", "N m", 9.80665e-2, 1e-15),
    ("kn", "m/s", 5.144444e-1, 1e-6), ("mph", "m/s", 4.4704e-1, 1e-15), ("km/h", "m/s", 2.777778e-1, 1e-6),
    ("ft/s", "m/s", 3.048e-1, 1e-15), ("deg", "rad", 1.745329e-2, 1e-6), ("rev", "rad", 6.283185, 1e-6),
    ("rpm", "rad/s", 1.047198e-1, 1e-6), ("h", "s", 3.6e3, 1e-15), ("min", "s", 60, 1e-15), ("kN", "N", 1e3, 1e-15),
    ("MPa", "Pa", 1e6, 1e-15), ("MPa", "N/mm^2", 1.0, 1e-12), ("GPa", "Pa", 1e9, 1e-15), ("um", "m", 1e-6, 1e-15),
    ("g/cm^3", "kg/m^3", 1e3, 1e-12), ("in^4", "m^4", 4.162314e-7, 1e-6), ("psi", "kPa", 6.894757, 1e-6),
]

# Temperatures: (value, from, to, expected), from the definitions of the scales (ITS-90 / NIST SP 811 B.9).
TEMPERATURES = [
    (0, "degC", "K", 273.15), (100, "degC", "K", 373.15), (32, "degF", "degC", 0.0), (212, "degF", "degC", 100.0),
    (-40, "degF", "degC", -40.0), (-40, "degC", "degF", -40.0), (0, "K", "degF", -459.67), (491.67, "degR", "K", 273.15),
    (0, "K", "degC", -273.15), (300, "K", "degR", 540.0), (20, "°C", "K", 293.15), (68, "°F", "degC", 20.0),
]

# The table engineering.convert_units used before P3 (copied literally from engineering.py at d2d9c8b): every pair of
# its spellings must still give the old number (within 1e-7: the old torque factors were rounded to 10 digits, the new
# ones are the exact definitions).
G0 = 9.80665
OLD_TABLE = {
    "length": {"m": 1.0, "mm": 1e-3, "cm": 1e-2, "km": 1e3, "in": 0.0254, "ft": 0.3048, "mi": 1609.344, "nmi": 1852.0},
    "force": {"n": 1.0, "kn": 1e3, "lbf": 4.4482216152605, "kgf": G0},
    "pressure": {"pa": 1.0, "kpa": 1e3, "mpa": 1e6, "gpa": 1e9, "psi": 6894.757293168, "bar": 1e5, "atm": 101325.0},
    "mass": {"kg": 1.0, "g": 1e-3, "lb": 0.45359237, "slug": 14.593902937},
    "energy": {"j": 1.0, "kj": 1e3, "kwh": 3.6e6, "btu": 1055.05585262, "ftlbf": 1.3558179483},
    "speed": {"m/s": 1.0, "km/h": 1 / 3.6, "mph": 0.44704, "kn": 1852 / 3600, "ft/s": 0.3048},
    "angle": {"rad": 1.0, "deg": math.pi / 180, "rev": 2 * math.pi},
    "torque": {"nm": 1.0, "kgcm": G0 / 100, "ozin": 0.0070615518, "lbfin": 0.1129848290},
}
# Pairs whose behaviour changed on purpose in P3 (documented in docs/validation/UNIT_MIGRATION.md): both spellings are
# canonical symbols now, and canonically "kn" is the knot, so they are refused instead of read as kilonewton.
CHANGED = {("kn", "lbf"), ("kn", "kgf"), ("lbf", "kn"), ("kgf", "kn")}


def conv(v, a, b):
    return engineering.calculate("convert_units", value=v, from_unit=a, to_unit=b)


class RegistryIntegrity(unittest.TestCase):
    def test_every_symbol_has_a_name_and_a_known_quantity(self):
        for sym, (name, unit) in U.UNIT_INFO.items():
            with self.subTest(sym):
                self.assertTrue(name.strip())
                self.assertEqual(len(unit.dim), 7)
                self.assertGreater(unit.factor, 0)
                self.assertTrue(math.isfinite(unit.factor) and math.isfinite(unit.offset))
                self.assertEqual(U.SYMBOLS[sym], unit)

    def test_symbols_are_unique_and_case_collisions_are_only_the_documented_ones(self):
        seen = {}
        for sym in list(U.UNIT_INFO) + list(U.ALIASES):
            seen.setdefault(sym.lower(), []).append(sym)
        collisions = {frozenset(v) for v in seen.values() if len(v) > 1}
        self.assertEqual(collisions, set(U.CASE_DISTINCT))
        self.assertFalse(set(U.ALIASES) & set(U.UNIT_INFO), "an alias must not shadow a symbol")

    def test_aliases_point_at_canonical_units_of_the_same_meaning(self):
        for alias, target in U.ALIASES.items():
            with self.subTest(alias):
                self.assertEqual(U.parse(alias), U.parse(target))

    def test_only_temperatures_are_affine(self):
        affine = {s for s, (_n, u) in U.UNIT_INFO.items() if u.offset}
        self.assertEqual(affine, {"degC", "degF"})

    def test_symbols_table_covers_every_symbol(self):
        self.assertEqual([r["symbol"] for r in U.symbols_table()], list(U.UNIT_INFO))


class NumericalReferences(unittest.TestCase):
    def test_forward_reverse_and_round_trip_against_nist(self):
        for unit, si, want, tol in NIST:
            with self.subTest(unit):
                fwd = U.convert(1.0, unit, si)
                self.assertAlmostEqual(fwd, want, delta=abs(want) * tol)
                self.assertAlmostEqual(U.convert(want, si, unit), 1.0, delta=tol * 2)
                for v in (0.0, 1e-9, 123.456, -7.5, 1e12):
                    self.assertAlmostEqual(U.convert(U.convert(v, unit, si), si, unit), v, delta=abs(v) * 1e-12 + 1e-300)

    def test_temperatures_are_affine_not_scaled(self):
        for v, a, b, want in TEMPERATURES:
            with self.subTest(f"{v} {a} -> {b}"):
                self.assertAlmostEqual(U.convert(v, a, b), want, delta=1e-9)
        # a scaling-only conversion would give 0 degF for 0 degC; affine gives 32
        self.assertAlmostEqual(U.convert(0, "degC", "degF"), 32.0, places=12)

    def test_boundaries(self):
        self.assertEqual(U.convert(0, "degC", "K"), 273.15)
        self.assertEqual(U.convert(-273.15, "degC", "K"), 0.0)
        self.assertEqual(U.convert(-459.67, "degF", "K"), 0.0)
        self.assertAlmostEqual(U.convert(1e300, "mm", "m"), 1e297, delta=1e285)
        self.assertEqual(U.convert(5e-324, "m", "m"), 5e-324)


class Errors(unittest.TestCase):
    def code(self, v, a, b):
        with self.assertRaises(U.UnitError) as cm:
            U.convert(v, a, b)
        self.assertIsInstance(cm.exception, EngError)
        return cm.exception.code

    def test_invalid_units_and_wrong_case(self):
        self.assertEqual(self.code(1, "furlong", "m"), "unsupported_unit")
        self.assertEqual(self.code(1, "knot", "m/s"), "unsupported_unit")
        self.assertEqual(self.code(1, "MPA", "Pa"), "case_mismatch")
        self.assertEqual(self.code(1, "mPa", "Pa"), "case_mismatch")         # millipascal is not in the table; refused, never read as MPa
        self.assertEqual(self.code(1, "Mm", "m"), "case_mismatch")
        self.assertEqual(self.code(1, "KN", "N"), "ambiguous_unit")          # kN or kn: refused, both named
        self.assertIn("kn", str(self._err(1, "KN", "N")))

    def _err(self, v, a, b):
        try:
            U.convert(v, a, b)
        except U.UnitError as e:
            return e
        self.fail("no error")

    def test_dimension_mismatch(self):
        for a, b in [("kn", "kN"), ("kN", "kn"), ("m", "rad"), ("Pa", "N"), ("degC", "m"), ("kg", "lbf")]:
            with self.subTest(f"{a}->{b}"):
                self.assertEqual(self.code(1, a, b), "incompatible_unit")

    def test_energy_and_torque_are_different_quantities(self):
        for a, b in [("J", "N m"), ("Nm", "kJ"), ("BTU", "lbf in"), ("kgf cm", "kWh")]:
            with self.subTest(f"{a}->{b}"):
                self.assertEqual(self.code(1, a, b), "incompatible_quantity")
        self.assertAlmostEqual(U.convert(1, "N m", "lbf in"), 1 / 1.129848e-1, delta=1e-5)
        self.assertEqual(U.convert(1, "kg m^2/s^2", "J"), 1.0)          # spelling does not say: dimension decides

    def test_malformed_and_non_finite_values(self):
        for v, c in [("3", "not_a_number"), (None, "not_a_number"), (True, "not_a_number"), ([1], "not_a_number"),
                     (float("nan"), "non_finite_input"), (float("inf"), "non_finite_input"), (-float("inf"), "non_finite_input")]:
            with self.subTest(repr(v)):
                self.assertEqual(self.code(v, "m", "mm"), c)

    def test_overflow_and_below_absolute_zero(self):
        self.assertEqual(self.code(1e308, "km", "mm"), "overflow")
        self.assertEqual(self.code(-1e308, "GPa", "Pa"), "overflow")
        self.assertEqual(self.code(-274, "degC", "K"), "out_of_range")
        self.assertEqual(self.code(-1, "K", "degC"), "out_of_range")

    def test_offset_temperatures_cannot_be_compounded(self):
        self.assertEqual(self.code(1, "degC/s", "K/s"), "unsupported_unit")


class LegacyCalculator(unittest.TestCase):
    """engineering_calc convert_units: an adapter over eng.units with the old results preserved."""

    def test_every_old_pair_gives_the_old_number(self):
        n = 0
        for kind, table in OLD_TABLE.items():
            for a, fa in table.items():
                for b, fb in table.items():
                    if (a, b) in CHANGED:
                        continue
                    if kind == "force" and "kn" in (a, b) and not ({a, b} - {"kn"}):
                        continue   # kn -> kn: identity either way
                    want = 3.7 * fa / fb
                    r = conv(3.7, a, b)
                    with self.subTest(f"{kind}: {a} -> {b}"):
                        self.assertEqual(r["status"], "success", r)
                        self.assertAlmostEqual(r["results"]["value"], want, delta=abs(want) * 1e-7)
                    n += 1
        self.assertGreater(n, 200)

    def test_old_temperature_spellings(self):
        for v, a, b, want in [(100, "c", "f", 212), (100, "C", "F", 212), (0, "c", "k", 273.15), (-40, "f", "c", -40), (300, "K", "C", 26.85)]:
            r = conv(v, a, b)
            self.assertEqual(r["status"], "success", r)
            self.assertAlmostEqual(r["results"]["value"], want, places=9)
            self.assertEqual(r["results"]["quantity"], "temperature")

    def test_legacy_spellings_say_what_they_were_read_as(self):
        r = conv(1, "mpa", "psi")
        self.assertEqual(r["interpreted_as"], {"from": "MPa", "to": "psi", "legacy": True})
        self.assertTrue(any("legacy unit spelling" in w for w in r["warnings"]))
        canonical = conv(1, "MPa", "psi")
        self.assertEqual(canonical["warnings"], [])
        self.assertNotIn("legacy", canonical["interpreted_as"])
        self.assertAlmostEqual(r["results"]["value"], canonical["results"]["value"], places=12)

    def test_kn_is_never_silently_kilonewton(self):
        legacy = conv(2, "kn", "n")                          # the old force context: still kN, but said loudly
        self.assertAlmostEqual(legacy["results"]["value"], 2000.0)
        self.assertTrue(any("knot" in w for w in legacy["warnings"]))
        self.assertAlmostEqual(conv(2, "kn", "m/s")["results"]["value"], 2 * 1852 / 3600)
        self.assertEqual(conv(2, "kn", "m/s")["warnings"], [])
        for a, b in [("kn", "lbf"), ("kn", "N"), ("kn", "kN"), ("kgf", "kn")]:
            r = conv(2, a, b)
            self.assertEqual(r["status"], "error", (a, b))
            self.assertIn("knot", r["message"])

    def test_old_cross_quantity_defect_is_fixed(self):
        # before P3, "kN" -> "m/s" returned 0.514 (kN lower-cased to the knot): a force converted to a speed.
        for a, b in [("kN", "m/s"), ("kN", "km/h"), ("mph", "kN")]:
            self.assertEqual(conv(1, a, b)["status"], "error", (a, b))

    def test_wrong_case_is_refused_with_a_suggestion(self):
        for a, b, hint in [("MPA", "Pa", "MPa"), ("IN", "mm", "in"), ("KN", "N", "kN")]:
            r = conv(1, a, b)
            self.assertEqual(r["status"], "error")
            self.assertIn(hint, r["message"])

    def test_servo_kg_cm_shorthand(self):
        r = conv(9.4, "kg cm", "Nm")
        self.assertAlmostEqual(r["results"]["value"], 9.4 * 9.80665e-2, places=9)
        self.assertTrue(any("kilogram-force centimetre" in w for w in r["warnings"]))
        self.assertEqual(r["results"]["quantity"], "torque")

    def test_energy_torque_still_refused(self):
        for a, b in [("J", "Nm"), ("btu", "nm"), ("kWh", "N m")]:
            self.assertEqual(conv(1, a, b)["status"], "error", (a, b))

    def test_result_shape_is_unchanged_plus_provenance(self):
        r = conv(1, "in", "mm")
        self.assertEqual(set(r["results"]), {"value", "unit", "quantity"})
        self.assertEqual(r["results"]["unit"], "mm")
        self.assertIn("formula", r)
        self.assertIn("interpreted_as", r)


class Integration(unittest.TestCase):
    def test_registry_boundary_uses_the_same_table(self):
        ex = dict(R.EXAMPLES["bolted_joint"])
        kn = R.run("bolted_joint", **dict(ex, load_per_bolt={"value": 5, "unit": "kN"}))
        si = R.run("bolted_joint", **dict(ex, load_per_bolt=5000))
        self.assertEqual(kn["status"], "success")
        self.assertEqual(kn["units"]["given"]["load_per_bolt"], "kN")
        self.assertAlmostEqual(kn["bolt_load_N"] if "bolt_load_N" in kn else kn["results"]["bolt_load_N"],
                               si["bolt_load_N"] if "bolt_load_N" in si else si["results"]["bolt_load_N"])
        bad = R.run("bolted_joint", **dict(ex, load_per_bolt={"value": 5, "unit": "kn"}))
        self.assertEqual(bad["code"], "incompatible_unit")
        case = R.run("bolted_joint", **dict(ex, load_per_bolt={"value": 5, "unit": "KN"}))
        self.assertEqual(case["code"], "ambiguous_unit")

    def test_generated_units_doc_is_current(self):
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "gen_model_register.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = open(os.path.join(ROOT, U.UNITS_DOC_PATH), encoding="utf-8").read()
        for sym in U.UNIT_INFO:
            self.assertIn(f"`{sym}`", text)


if __name__ == "__main__":
    unittest.main()
