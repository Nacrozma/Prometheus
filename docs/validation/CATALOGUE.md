# One engineering catalogue (P3)

Status: implemented in P3 (2026-12-28). Audit finding T-2 / N-4 ("two engineering catalogues with overlapping models and
different conventions") is resolved.

## Before

* `engineering_calc` (`engineering.py`, 31 entries): 18 native calculators plus 13 eng models re-exported. The natives
  had no metadata, versions or validation entries, and two of them duplicated eng models with their own numerics
  (`isa_atmosphere` vs `standard_atmosphere_1976`, `truss` (method of joints) vs `truss_stiffness`).
* `engineering_lab` (`eng/registry.py`, 24 models): metadata, versions, validation, `{value, unit}` inputs, experiments.

## After

`eng/registry.py` is the one catalogue (41 models). Each engineering_calc name is a registered model with metadata,
version, units, valid ranges, assumptions, limitations and a validation class; `engineering_calc` keeps every tool name
and result shape, and both entry points call the same function (one implementation).

| engineering_calc entry | Decision | Registered as | Implementation |
|---|---|---|---|
| section_properties, beam, bending_stress, safety_factor, torsion_shear, euler_buckling, plane_stress, thermal_expansion, lift, stall_speed, reynolds_number, circular_orbit, vis_viva, hohmann, rocket_equation | **registered** | same id, v1.0.0, analytically verified (tests/test_engineering.py) | engineering.py (unchanged numerics) |
| isa_atmosphere | **migrated** (duplicate retired) | same id, v1.1.0, deprecated, replaced_by standard_atmosphere_1976 | eng.atmosphere; agrees with the old code to 1.2e-6 relative |
| truss | **migrated** (duplicate retired) | same id, v1.1.0, deprecated, replaced_by truss_stiffness | eng.structures direct stiffness; still refuses indeterminate trusses; old reaction keys (`A.Rx`) kept |
| convert_units | **adapter** | not a model | eng.units (see [UNIT_MIGRATION.md](UNIT_MIGRATION.md)) |
| the 13 eng models re-exported by engineering_calc | unchanged | already registered | eng/ |

`eng.optimize` keeps using `engineering.beam` and `engineering.section_properties`, so the closed-form beam has one copy.
The direct-stiffness `frame` model is a different method (any support, combinations, continuous beams) and is cross-checked
against `beam` in tests/test_eng_structures_machine.py; it is not a duplicate implementation of the closed form.

## Unit safety added on the way

Registering the calculators exposed `thermal_expansion.delta_T`, a temperature *difference*. An affine conversion would
read 10 degC as 283.15 K. Parameters can now be marked `difference=True`; the registry refuses degC/degF for them
(`temperature_difference`) and asks for K or degR.

Checked by tests/test_eng_catalogue.py.
