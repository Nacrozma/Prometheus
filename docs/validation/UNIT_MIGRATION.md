# Unit conversion: migration to one registry (P3)

Status: implemented in P3 (2026-12-28). The full symbol table is generated in [`UNITS.md`](UNITS.md).

## Before

Prometheus had two unit tables with different rules:

| | `eng/units.py` (P1) | `engineering.convert_units` (engineering_calc) |
|---|---|---|
| Used by | eng registry boundary (`{value, unit}`), project acceptance checks | the `engineering_calc` tool, the desktop Calculation studio, the self-test |
| Case | sensitive (`mm` ≠ `Mm`) | folded to lower case, spaces removed |
| `kn` | knot | kilonewton next to a force, knot next to a speed (whichever table held both units first) |
| Compound units | parsed (`kg/m^3`, `N m`) | only those listed (`m/s`, `km/h`, `ft/s`) |
| Torque / energy | one dimension, not distinguished | separate tables (so J → N m was refused) |

The second table had real defects:

* **A force converted to a speed.** `kN` → `m/s` returned 0.514 (2.5 kN → 1.29 m/s): `kN` was lower-cased to `kn` and then
  found in the speed table. The same applied to `kN` → `km/h`, `mph`, `ft/s` and back.
* `mPa` (millipascal) was silently read as MPa, and `KN`, `MPA`, `Kg`, `IN`, `M` were read as whatever their lower case meant.

## After

`eng/units.py` is the only conversion table. `engineering.convert_units` is a compatibility adapter over it:

1. Both units are read as canonical, case-sensitive symbols. If both are valid symbols, that answer stands, including a
   refusal (`kn` → `kN` is a speed to a force: refused, with "'kn' is the knot; for kilonewton write 'kN'").
2. Only when one unit is not a canonical symbol are the old spellings tried, from an explicit table (`n`, `kpa`,
   `mpa`, `kgcm`, `ozin`, `c`, `f`, ...). Each is mapped to one canonical symbol, the result says what it was read as
   (`interpreted_as`), and a deprecation warning is added. Other casings are refused with the candidates named.
3. `kg cm` next to a torque keeps its servo-rating meaning (kilogram-force centimetre), with a warning.

The result keeps its shape (`results.value`, `results.unit`, `results.quantity`, `formula`) and adds `interpreted_as`
and `warnings`.

## Behaviour changes (deliberate)

| Input | Before | After | Why |
|---|---|---|---|
| `kN` → `m/s` (and other force ↔ speed pairs) | a number | refused (`incompatible_unit`) | it changed the physical quantity |
| `kn` → `lbf`, `kn` → `kgf`, `kn` → `N`, `kn` → `kN` (and back) | kilonewton | refused, with the hint to write `kN` | both are canonical symbols; canonically `kn` is the knot |
| `kn` → `n` (legacy force spelling on the other side) | kilonewton | kilonewton, with a warning | old spelling kept for old callers, said loudly |
| `KN`, `MPA`, `Kg`, `IN`, `M`, `Deg` | folded | refused (`case_mismatch` / `ambiguous_unit`) with the right symbol named | no automatic case folding |
| `J` ↔ `N m`, `BTU` ↔ `Nm` | refused | still refused (`incompatible_quantity`) | energy and torque are different quantities |
| `lbf in`, `ozf in` factors | rounded to 10 digits | exact definitions | differences below 1e-9 relative |
| `km/h`, `ft/s`, `BTU`, `ft lbf`, `kgf cm`, `ozf in`, `lbf in`, `rpm`, `ozf` | engineering_calc only, or missing | in the registry, so models accept them too | one table |

Every other spelling pair the old table accepted gives the same number as before (checked for every pair in
`tests/test_units_registry.py::LegacyCalculator`, from a literal copy of the old table).

## Records and data

* Experiment records are not rewritten. Their stored `units` blocks name canonical symbols already (the registry
  produced them); re-running an old record gives the same numbers.
* Project acceptance criteria were validated with `eng.units` since P2, so every stored criterion still parses. One
  narrow change: a criterion in J checked against an output in N m (or the reverse) is now `inconclusive` with the
  reason, where before it was compared.
* No data migration is needed or performed.

## Deprecations

* The legacy lower-case spellings in `engineering_calc` `convert_units` are deprecated; they still work with a warning.
  They will not be removed without a separate decision and notice.
* `kn` as kilonewton is deprecated everywhere; it remains only in the legacy pairing above.
