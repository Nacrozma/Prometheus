# Engineering model register

Generated from `eng/metadata.py` by `python tools/gen_model_register.py`; do not edit by hand. The registry (`eng/registry.py`) checks every input against this metadata at run time.

Inputs: a number is read in the unit shown (SI unless the name says otherwise); `{"value": x, "unit": "..."}` is converted and checked (incompatible dimensions and unknown units are refused). Ranges are the model's stated validity: a value outside gives an `outside_valid_range` warning. Validation classes are defined in [`docs/VALIDATION.md`](../VALIDATION.md); no model is hardware tested.

44 models.

## `circular_orbit` — Circular orbit

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `altitude_m` | m | yes |  | 0 …  | altitude above the mean radius (number) |
| `body` | — |  | "earth" | earth, moon, mars | central body (text) |

| Output | Unit | Description |
|---|---|---|
| `radius_m` | m | orbit radius |
| `speed_m_s` | m/s | circular speed |
| `period_s` | s | orbital period |
| `escape_speed_m_s` | m/s | escape speed at that radius |

Assumptions: two-body, point-mass gravity.

Limitations: no J2, drag or third bodies.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `expansion_fan` — Prandtl-Meyer expansion

* Version **1.0.0** · category aerospace · validation **analytically verified** (textbook values)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `M1` | - | yes |  | 1 …  | upstream Mach number (number) |
| `turn_deg` | deg | yes |  | 0 …  | turning angle (number) |
| `gamma` | - |  | 1.4 | 1.0001 … 1.7 | ratio of specific heats (number) |

| Output | Unit | Description |
|---|---|---|
| `M1` | - | upstream Mach |
| `M2` | - | downstream Mach |
| `nu1_deg` | deg | upstream Prandtl-Meyer angle |
| `nu2_deg` | deg | downstream Prandtl-Meyer angle |
| `p2_over_p1` | - | pressure ratio |
| `T2_over_T1` | - | temperature ratio |
| `rho2_over_rho1` | - | density ratio |
| `mu1_deg` | deg | upstream Mach angle |
| `mu2_deg` | deg | downstream Mach angle |

Assumptions: steady, adiabatic, inviscid; calorically perfect gas (constant gamma); isentropic expansion.

Limitations: no real-gas effects: results in air become unreliable above about Mach 5.

Versions: 1.0.0 first registered version.

## `hohmann` — Hohmann transfer

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `altitude_1_m` | m | yes |  | 0 …  | initial circular-orbit altitude (number) |
| `altitude_2_m` | m | yes |  | 0 …  | final circular-orbit altitude (number) |
| `body` | — |  | "earth" | earth, moon, mars | central body (text) |

| Output | Unit | Description |
|---|---|---|
| `delta_v1_m_s` | m/s | first burn |
| `delta_v2_m_s` | m/s | second burn |
| `total_delta_v_m_s` | m/s | sum of the burns |
| `transfer_time_s` | s | half the transfer-orbit period |
| `transfer_semi_major_axis_m` | m | transfer-orbit semi-major axis |

Assumptions: coplanar circular orbits; impulsive burns; two-body gravity.

Limitations: no plane change, finite burns or losses.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `isa_atmosphere` — International Standard Atmosphere to 20 km (adapter)

* Version **1.1.0** · category aerospace · validation **analytically verified** (ISA table values; identical to standard_atmosphere_1976 below 20 km)
* Evidence: `tests/test_engineering.py`, `tests/test_eng_aerospace.py`
* **Deprecated**: use `standard_atmosphere_1976`. computed by standard_atmosphere_1976 since P3; kept for engineering_calc callers

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `altitude_m` | m | yes |  | 0 … 20000 | altitude (geopotential unless altitude_type says geometric) (number) |
| `altitude_type` | — |  | "geopotential" | geopotential, geometric | how altitude_m is read (text) |

| Output | Unit | Description |
|---|---|---|
| `temperature_K` | K | temperature |
| `pressure_Pa` | Pa | pressure |
| `density_kg_m3` | kg/m^3 | density |
| `speed_of_sound_m_s` | m/s | speed of sound |
| `dynamic_viscosity_Pa_s` | Pa s | dynamic viscosity (Sutherland) |
| `altitude_type` | — | how altitude_m was read |
| `geopotential_altitude_m` | m | geopotential altitude used |

Assumptions: standard day; dry air.

Limitations: 0 to 20 km only.

Versions: 1.0.0 own ISA implementation in engineering.py; 1.1.0 computed by standard_atmosphere_1976 (P3); results agree with 1.0.0 to 1.2e-6 relative.

## `isentropic` — Isentropic flow ratios

* Version **1.0.0** · category aerospace · validation **analytically verified** (NACA 1135 / textbook values)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `M` | - | yes |  | 0 …  | Mach number (number) |
| `gamma` | - |  | 1.4 | 1.0001 … 1.7 | ratio of specific heats (number) |

| Output | Unit | Description |
|---|---|---|
| `M` | - | Mach number |
| `T0_over_T` | - | stagnation to static temperature |
| `p0_over_p` | - | stagnation to static pressure |
| `rho0_over_rho` | - | stagnation to static density |
| `A_over_Astar` | - | area ratio to the sonic throat |
| `mach_angle_deg` | deg | Mach angle (supersonic) |

Assumptions: steady, adiabatic, inviscid; calorically perfect gas (constant gamma).

Limitations: no real-gas effects: results in air become unreliable above about Mach 5.

Versions: 1.0.0 first registered version.

## `lift` — Aerodynamic lift

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `density` | kg/m^3 | yes |  | 0 …  | air density (number) |
| `speed` | m/s | yes |  | 0 …  | airspeed (number) |
| `area` | m^2 | yes |  | 0 …  | reference (wing) area (number) |
| `cl` | - | yes |  |  | lift coefficient (number) |

| Output | Unit | Description |
|---|---|---|
| `lift_N` | N | lift q S CL |
| `dynamic_pressure_Pa` | Pa | dynamic pressure 0.5 rho V^2 |

Assumptions: incompressible dynamic pressure.

Limitations: CL must come from data for the configuration and Reynolds number.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `mach_sweep` — Normal-shock properties against Mach (plots)

* Version **1.0.0** · category aerospace · validation **simulation tested** (a sweep of normal_shock (analytically verified); the sweep itself is only run end to end)
* Evidence: `tests/test_eng_lab.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `M_max` | - |  | 5.0 | 1.01 …  | largest upstream Mach number (number) |
| `gamma` | - |  | 1.4 | 1.0001 … 1.7 | ratio of specific heats (number) |

| Output | Unit | Description |
|---|---|---|
| `gamma` | - | ratio of specific heats |
| `points` | - | number of Mach points |

Assumptions: steady, adiabatic, inviscid; calorically perfect gas (constant gamma).

Limitations: no real-gas effects: results in air become unreliable above about Mach 5.

Versions: 1.0.0 first registered version.

## `normal_shock` — Normal shock

* Version **1.0.0** · category aerospace · validation **analytically verified** (NACA 1135 / textbook values)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `M1` | - | yes |  | 1 …  | upstream Mach number (number) |
| `gamma` | - |  | 1.4 | 1.0001 … 1.7 | ratio of specific heats (number) |

| Output | Unit | Description |
|---|---|---|
| `M1` | - | upstream Mach |
| `M2` | - | downstream Mach |
| `p2_over_p1` | - | static pressure ratio |
| `rho2_over_rho1` | - | density ratio |
| `T2_over_T1` | - | temperature ratio |
| `p02_over_p01` | - | stagnation pressure ratio |
| `entropy_rise_over_R` | - | entropy rise divided by the gas constant |

Assumptions: steady, adiabatic, inviscid; calorically perfect gas (constant gamma).

Limitations: no real-gas effects: results in air become unreliable above about Mach 5.

Versions: 1.0.0 first registered version.

## `nozzle` — Ideal rocket nozzle

* Version **1.0.0** · category aerospace · validation **analytically verified** (thrust-coefficient limits and internal consistency)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `pc` | Pa | yes |  | 0 …  | chamber pressure (number) |
| `Tc` | K | yes |  | 0 …  | chamber temperature (number) |
| `gamma` | - | yes |  | 1.0001 … 1.7 | ratio of specific heats of the exhaust (number) |
| `molar_mass` | kg/mol | yes |  | 0 …  | exhaust molar mass (number) |
| `throat_area` | m^2 | yes |  | 0 …  | throat area (number) |
| `expansion_ratio` | - | yes |  | 1 …  | exit to throat area ratio (number) |
| `pa` | Pa |  | 101325.0 | 0 …  | ambient pressure (number) |
| `eta_cstar` | - |  | 1.0 | 0 … 1 | c* (combustion) efficiency (number) |
| `eta_cf` | - |  | 1.0 | 0 … 1 | thrust-coefficient (nozzle) efficiency (number) |

| Output | Unit | Description |
|---|---|---|
| `cstar_ideal_m_s` | m/s | ideal characteristic velocity |
| `cstar_m_s` | m/s | characteristic velocity with eta_cstar |
| `exit_mach` | - | exit Mach number |
| `exit_pressure_Pa` | Pa | exit pressure |
| `pc_over_pe` | - | chamber to exit pressure |
| `exhaust_velocity_ideal_m_s` | m/s | ideal exhaust velocity |
| `mass_flow_kg_s` | kg/s | mass flow |
| `CF_ambient` | - | thrust coefficient at pa |
| `thrust_ambient_N` | N | thrust at pa |
| `isp_ambient_s` | s | Isp at pa |
| `CF_sea_level` | - | thrust coefficient at sea level |
| `thrust_sea_level_N` | N | sea-level thrust |
| `isp_sea_level_s` | s | sea-level Isp |
| `CF_vacuum` | - | vacuum thrust coefficient |
| `thrust_vacuum_N` | N | vacuum thrust |
| `isp_vacuum_s` | s | vacuum Isp |
| `optimum_expansion_for_ambient` | — | true when pe matches pa |

Assumptions: quasi-one-dimensional isentropic flow; frozen composition, one gamma and molar mass; no divergence or boundary-layer loss.

Limitations: not a measured engine; flow separation (pe < 0.4 pa) makes the ideal thrust invalid (warned).

Versions: 1.0.0 first registered version.

## `nozzle_sweep` — Isp against expansion ratio (plots)

* Version **1.0.0** · category aerospace · validation **simulation tested** (a sweep of nozzle (analytically verified); the sweep itself is only run end to end)
* Evidence: `tests/test_eng_lab.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `pc` | Pa | yes |  | 0 …  | chamber pressure (number) |
| `Tc` | K | yes |  | 0 …  | chamber temperature (number) |
| `gamma` | - | yes |  | 1.0001 … 1.7 | ratio of specific heats (number) |
| `molar_mass` | kg/mol | yes |  | 0 …  | exhaust molar mass (number) |
| `throat_area` | m^2 | yes |  | 0 …  | throat area (number) |
| `pa` | Pa |  | 101325.0 | 0 …  | ambient pressure (number) |
| `eps_max` | - |  | 100.0 | 2 …  | largest expansion ratio (number) |

| Output | Unit | Description |
|---|---|---|
| `base` | — | the fixed nozzle inputs (SI) |

Assumptions: ideal rocket (see nozzle).

Limitations: not a measured engine.

Versions: 1.0.0 first registered version.

## `oblique_shock` — Oblique shock

* Version **1.0.0** · category aerospace · validation **analytically verified** (NACA 1135 / textbook values)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `M1` | - | yes |  | 1 …  | upstream Mach number (number) |
| `theta_deg` | deg | yes |  | 0 … 90 | flow deflection angle (number) |
| `strong` | — |  | false |  | strong-shock solution instead of weak (flag) |
| `gamma` | - |  | 1.4 | 1.0001 … 1.7 | ratio of specific heats (number) |

| Output | Unit | Description |
|---|---|---|
| `M1` | - | upstream Mach |
| `theta_deg` | deg | deflection |
| `beta_deg` | deg | shock angle |
| `solution` | — | weak / strong |
| `M2` | - | downstream Mach |
| `Mn1` | - | upstream normal Mach |
| `p2_over_p1` | - | pressure ratio |
| `rho2_over_rho1` | - | density ratio |
| `T2_over_T1` | - | temperature ratio |
| `p02_over_p01` | - | stagnation pressure ratio |
| `theta_max_deg` | deg | maximum deflection for an attached shock |

Assumptions: steady, adiabatic, inviscid; calorically perfect gas (constant gamma); two-dimensional planar.

Limitations: no real-gas effects: results in air become unreliable above about Mach 5; detached shock above theta_max (reported as an error).

Versions: 1.0.0 first registered version.

## `reynolds_number` — Reynolds number

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `density` | kg/m^3 | yes |  | 0 …  | fluid density (number) |
| `speed` | m/s | yes |  | 0 …  | flow speed (number) |
| `length` | m | yes |  | 0 …  | characteristic length (number) |
| `viscosity` | Pa s | yes |  | 0 …  | dynamic viscosity (number) |

| Output | Unit | Description |
|---|---|---|
| `reynolds` | - | rho V L / mu |

Assumptions: Newtonian fluid.

Limitations: the characteristic length must match the correlation it is used with.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `rocket_equation` — Ideal rocket equation

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `isp_s` | s | yes |  | 0 …  | specific impulse (number) |
| `mass_initial_kg` | kg |  |  | 0 …  | initial mass (number) |
| `mass_final_kg` | kg |  |  | 0 …  | final (burn-out) mass (number) |
| `delta_v_m_s` | m/s |  |  | 0 …  | required delta-v (instead of the masses) (number) |

| Output | Unit | Description |
|---|---|---|
| `delta_v_m_s` | m/s | ideal delta-v Isp g0 ln(m0/mf) (when masses are given) |
| `mass_ratio` | - | m0 / mf |
| `propellant_fraction` | - | 1 - mf / m0 |
| `exhaust_velocity_m_s` | m/s | Isp g0 |

Assumptions: no gravity or drag losses; constant Isp.

Limitations: an upper bound on real delta-v; use trajectory for losses.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `stall_speed` — Stall speed

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `weight_N` | N | yes |  | 0 …  | aircraft weight (number) |
| `density` | kg/m^3 | yes |  | 0 …  | air density (number) |
| `area` | m^2 | yes |  | 0 …  | wing area (number) |
| `cl_max` | - | yes |  | 0 …  | maximum lift coefficient (number) |

| Output | Unit | Description |
|---|---|---|
| `stall_speed_m_s` | m/s | level-flight stall speed sqrt(2 W / (rho S CLmax)) |

Assumptions: level, unaccelerated flight; lift = weight.

Limitations: no load factor, power or ground effect.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `standard_atmosphere_1976` — U.S. Standard Atmosphere 1976 (0-86 km)

* Version **1.1.0** · category aerospace · validation **analytically verified** (published layer and table values)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `altitude_m` | m | yes |  | 0 … 86000 | altitude; geometric unless altitude_type says geopotential (number) |
| `altitude_type` | — |  | "geometric" | geometric, geopotential | how altitude_m is measured: geometric (height above sea level) or geopotential (text) |

| Output | Unit | Description |
|---|---|---|
| `altitude_m` | m | altitude as given |
| `altitude_type` | — | geometric or geopotential (as interpreted) |
| `geometric_altitude_m` | m | geometric altitude |
| `geopotential_altitude_m` | m | geopotential altitude |
| `temperature_K` | K | molecular-scale temperature |
| `pressure_Pa` | Pa | pressure |
| `density_kg_m3` | kg/m^3 | density |
| `speed_of_sound_m_s` | m/s | speed of sound |
| `dynamic_viscosity_Pa_s` | Pa s | dynamic viscosity (Sutherland) |
| `gravity_m_s2` | m/s^2 | gravity at the geometric altitude |
| `layer` | - | atmosphere layer index (0-6) |

Assumptions: dry air, constant molecular weight; mid-latitude annual mean (a standard, not a forecast).

Limitations: 0 to 86 km geometric (0 to 84,852 m geopotential) only.

Versions: 1.0.0 first registered version; 1.1.0 altitude_type (geometric \| geopotential, default geometric as before) and both altitudes in the results.

## `trajectory` — 3-DOF point-mass trajectory (RK4)

* Version **1.0.0** · category aerospace · validation **analytically verified** (projectile, rocket equation, energy; 4th-order convergence (numerically verified))
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `mass_initial_kg` | kg | yes |  | 0 …  | lift-off mass (number) |
| `propellant_kg` | kg |  | 0.0 | 0 …  | propellant mass (number) |
| `thrust_vac_N` | N |  | 0.0 | 0 …  | vacuum thrust (number) |
| `isp_vac_s` | s |  | 250.0 | 0 … 500 | vacuum specific impulse (number) |
| `exit_area_m2` | m^2 |  | 0.0 | 0 …  | nozzle exit area (thrust drops with ambient pressure) (number) |
| `ref_area_m2` | m^2 |  | 0.0 | 0 …  | aerodynamic reference area (number) |
| `cd0` | - |  | 0.4 | 0 … 2 | zero-lift drag coefficient (number) |
| `k_induced` | - |  | 0.0 | 0 …  | induced-drag factor (CD = CD0 + k CL^2) (number) |
| `cl` | - |  | 0.0 |  | lift coefficient (number) |
| `cd0_mach` | — |  |  |  | drag table [[Mach, CD0], ...] (replaces cd0) (structure) |
| `kind` | — |  | "gravity_turn" | gravity_turn, ballistic, constant_alpha | steering programme (text) |
| `kick_time_s` | s |  | 5.0 | 0 …  | time of the pitch kick (number) |
| `kick_angle_deg` | deg |  | 5.0 | 0 … 90 | pitch kick angle (number) |
| `gamma0_deg` | deg |  | 90.0 | -90 … 90 | initial flight-path angle (number) |
| `V0_m_s` | m/s |  | 0.0 | 0 …  | initial speed (number) |
| `alpha_deg` | deg |  | 0.0 | -30 … 30 | angle of attack (constant_alpha) (number) |
| `dt` | s |  | 0.05 | 0 … 1 | time step (number) |
| `t_max` | s |  | 2000.0 | 0 …  | maximum simulated time (number) |
| `flat` | — |  | false |  | flat Earth with constant gravity (flag) |
| `aero` | — |  | true |  | aerodynamic forces on (flag) |

| Output | Unit | Description |
|---|---|---|
| `apogee_m` | m | apogee altitude |
| `apogee_time_s` | s | time of apogee |
| `apogee_downrange_m` | m | downrange at apogee |
| `max_speed_m_s` | m/s | maximum speed |
| `max_mach` | - | maximum Mach number |
| `max_q_Pa` | Pa | maximum dynamic pressure |
| `max_q_time_s` | s | time of maximum dynamic pressure |
| `max_accel_m_s2` | m/s^2 | maximum tangential acceleration |
| `burnout_s` | s | burnout time |
| `burnout_altitude_m` | m | altitude at burnout |
| `burnout_speed_m_s` | m/s | speed at burnout |
| `impact` | — | impact time (s), downrange (m) and speed (m/s), when reached |
| `steps` | - | integration steps |
| `dt_s` | s | time step used |

Assumptions: planar point mass over a spherical, non-rotating Earth (or flat with flat=true); U.S. Standard Atmosphere 1976 for density and pressure.

Limitations: no wind, no Earth rotation, no attitude dynamics.

Versions: 1.0.0 first registered version.

## `trajectory_convergence` — Time-step refinement study (RK4)

* Version **1.0.0** · category aerospace · validation **numerically verified** (RK4 shows 4th-order convergence)
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `mass_initial_kg` | kg | yes |  | 0 …  | lift-off mass (number) |
| `propellant_kg` | kg |  | 0.0 | 0 …  | propellant mass (number) |
| `thrust_vac_N` | N |  | 0.0 | 0 …  | vacuum thrust (number) |
| `isp_vac_s` | s |  | 250.0 | 0 … 500 | vacuum specific impulse (number) |
| `exit_area_m2` | m^2 |  | 0.0 | 0 …  | nozzle exit area (thrust drops with ambient pressure) (number) |
| `ref_area_m2` | m^2 |  | 0.0 | 0 …  | aerodynamic reference area (number) |
| `cd0` | - |  | 0.4 | 0 … 2 | zero-lift drag coefficient (number) |
| `k_induced` | - |  | 0.0 | 0 …  | induced-drag factor (CD = CD0 + k CL^2) (number) |
| `cl` | - |  | 0.0 |  | lift coefficient (number) |
| `kind` | — |  | "gravity_turn" | gravity_turn, ballistic, constant_alpha | steering programme (text) |
| `kick_time_s` | s |  | 5.0 | 0 …  | time of the pitch kick (number) |
| `kick_angle_deg` | deg |  | 5.0 | 0 … 90 | pitch kick angle (number) |
| `gamma0_deg` | deg |  | 90.0 | -90 … 90 | initial flight-path angle (number) |
| `V0_m_s` | m/s |  | 0.0 | 0 …  | initial speed (number) |
| `alpha_deg` | deg |  | 0.0 | -30 … 30 | angle of attack (constant_alpha) (number) |
| `dts` | s |  | [0.4, 0.2, 0.1, 0.05] | 0 … 1 | time steps, largest first (number_list) |
| `quantity` | — |  | "apogee_m" |  | summary quantity to study (a trajectory output) (text) |
| `flat` | — |  | false |  | flat Earth with constant gravity (flag) |
| `aero` | — |  | true |  | aerodynamic forces on (flag) |

| Output | Unit | Description |
|---|---|---|
| `dt` | s | time steps |
| `apogee_m` | m | the studied quantity per time step (the key is the `quantity` name) |
| `differences` | — | successive differences (unit of the quantity) |
| `observed_order` | - | observed order of accuracy |
| `richardson_estimate` | — | Richardson-extrapolated value (unit of the quantity) |
| `note` | — | interpretation |

Assumptions: planar point mass over a spherical, non-rotating Earth (or flat with flat=true); U.S. Standard Atmosphere 1976 for density and pressure; successive halving.

Limitations: numerical error only; model error is not estimated.

Versions: 1.0.0 first registered version.

## `vis_viva` — Orbital speed (vis-viva)

* Version **1.0.0** · category aerospace · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `radius_m` | m | yes |  | 0 …  | distance from the body's centre (number) |
| `semi_major_axis_m` | m | yes |  |  | orbit semi-major axis (number) |
| `body` | — |  | "earth" | earth, moon, mars | central body (text) |

| Output | Unit | Description |
|---|---|---|
| `speed_m_s` | m/s | speed sqrt(mu (2/r - 1/a)) |

Assumptions: two-body, point-mass gravity.

Limitations: no perturbations.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `arm_trajectory` — Robot-arm joint torques along a move

* Version **1.0.0** · category arm · validation **analytically verified** (static case and pendulum; energy balance (numerically verified); physical validation awaiting)
* Evidence: `tests/test_eng_arm_dynamics.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `q_start_deg` | deg | yes |  |  | start joint angles [yaw, shoulder, elbow, wrist] (number_list) |
| `q_end_deg` | deg | yes |  |  | end joint angles [yaw, shoulder, elbow, wrist] (number_list) |
| `kind` | — |  | "trapezoid" | trapezoid, cubic, quintic | trajectory profile (text) |
| `duration` | s |  |  | 0 …  | move duration (default: from max_speed_dps) (number) |
| `max_speed_dps` | deg/s |  | 60.0 | 0 …  | maximum joint speed (number) |
| `accel_fraction` | - |  | 0.25 | 0 … 0.5 | fraction of the move spent accelerating (trapezoid) (number) |
| `dt` | s |  | 0.01 | 0 … 0.1 | time step (number) |
| `payload_kg` | kg |  | 0.0 | 0 …  | payload mass (number) |
| `servo` | — |  | "MG996R" | SG90, MG90S, MG996R, DS3218 | servo model for every joint (text) |
| `servos` | — |  |  |  | servo model per joint {joint: model} (overrides servo) (structure) |

| Output | Unit | Description |
|---|---|---|
| `joints` | — | per joint: peak and RMS torque (N m), speed (rad/s), servo margins |
| `feasible` | — | every joint within its servo limits |
| `flags` | — | limit violations |
| `duration_s` | s | move duration |
| `assumptions` | — | assumptions of the evaluation |

Assumptions: recursive Newton-Euler dynamics; rigid links with estimated masses.

Limitations: physical parameters are provisional until measured; no hardware is involved.

Versions: 1.0.0 first registered version.

## `control` — Closed-loop control sandbox (PID / state feedback)

* Version **1.0.0** · category control · validation **analytically verified** (second-order overshoot; discrete eigenvalues against Routh-Hurwitz (numerically verified))
* Evidence: `tests/test_eng_aerospace.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `kind` | — |  | "attitude" | attitude, altitude | plant: attitude (rigid body, torque) or altitude (point mass, thrust) (text) |
| `inertia` | attitude: kg m^2; altitude: kg (by kind) |  | 0.05 | 0 …  | inertia J (attitude) or mass (altitude) (number) |
| `u_max` | attitude: N m; altitude: N (by kind) |  | 0.5 | 0 …  | actuator limit: torque (attitude) or total thrust (altitude) (number) |
| `rate_limit` | attitude: N m/s; altitude: N/s (by kind) |  |  | 0 …  | actuator rate limit (number) |
| `c_kind` | — |  | "pid" | pid, state | controller (text) |
| `c_Kp` | attitude: N m/rad; altitude: N/m (by kind) |  | 1.0 | 0 …  | proportional gain (number) |
| `c_Ki` | attitude: N m/(rad s); altitude: N/(m s) (by kind) |  | 0.0 | 0 …  | integral gain (number) |
| `c_Kd` | attitude: N m s/rad; altitude: N s/m (by kind) |  | 0.2 | 0 …  | derivative (rate) gain (number) |
| `c_Tf` | s |  | 0.02 | 0 …  | derivative filter time constant (number) |
| `c_Ts` | s |  | 0.01 | 0 … 1 | sample period (number) |
| `reference` | attitude: rad; altitude: m (by kind) |  | 0.2 |  | step reference (number) |
| `duration` | s |  | 5.0 | 0 …  | simulated time (number) |
| `noise_std` | attitude: rad; altitude: m (by kind) |  | 0.0 | 0 …  | measurement noise standard deviation (number) |
| `rate_noise_std` | attitude: rad/s; altitude: m/s (by kind) |  | 0.0 | 0 …  | rate-sensor noise standard deviation (number) |
| `delay_samples` | - |  | 0 | 0 … 1000 | measurement delay in samples (integer) |
| `disturbance` | attitude: N m; altitude: N (by kind) |  | 0.0 |  | step disturbance (number) |
| `disturbance_time` | s |  | 3.0 | 0 …  | time of the step disturbance (number) |
| `seed` | - |  | 1 |  | random seed for the noise (integer) |

| Output | Unit | Description |
|---|---|---|
| `metrics` | — | rise and settling time (s), overshoot (%), steady-state error, control effort, peaks |
| `discrete_stable` | — | every closed-loop eigenvalue inside the unit circle |
| `spectral_radius` | - | largest closed-loop eigenvalue magnitude |
| `routh_hurwitz` | — | continuous-time Routh-Hurwitz check (PID on J s^2) |

Assumptions: linear plants integrated exactly per sample (zero-order hold); seeded Gaussian noise.

Limitations: simulation only; stability analysis ignores saturation, rate limits and noise.

Versions: 1.0.0 first registered version.

## `cantilever_optimisation` — Cantilever section sweep with Pareto front

* Version **1.1.0** · category design · validation **numerically verified** (non-domination of the Pareto front and monotonicity checks)
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `length` | m | yes |  | 0 …  | cantilever length (number) |
| `load` | N | yes |  | 0 …  | tip load (number) |
| `material` | — |  | "aluminium_6061_t6" | steel_s275, aluminium_6061_t6, pla_printed, petg_printed | material (text) |
| `shape` | — |  | "rectangle" | rectangle, circle, tube | section shape (text) |
| `sizes` | — |  |  |  | candidate dimensions {dimension: [values in m]} (default grid per shape) (structure) |
| `min_safety_factor` | - |  | 2.0 | 1 …  | minimum safety factor against yield (number) |
| `max_deflection` | m |  |  | 0 …  | maximum tip deflection (number) |

| Output | Unit | Description |
|---|---|---|
| `problem` | — | problem statement |
| `inputs` | — | inputs used (SI) |
| `material_properties` | — | density (kg/m^3), E (Pa), yield (Pa) |
| `feasible` | — | candidates meeting the constraints |
| `best` | — | lightest feasible candidate |
| `pareto_front` | — | mass / safety-factor Pareto front |
| `assumptions` | — | assumptions of the evaluator |
| `solver` | — | how the search was done: method, objective, grid, evaluator, candidate counts |
| `constraints` | — | each constraint: name, comparator, limit, unit |
| `infeasible` | — | every rejected candidate with the reasons (invalid geometry included) |

Assumptions: each candidate evaluated with the cantilever beam formulas (small deflection, linear elastic).

Limitations: material properties are typical handbook values, not certificates; only the candidates in the grid are searched.

Versions: 1.0.0 first registered version; 1.1.0 results record the solver settings, the constraints and every infeasible candidate, including invalid tube geometries that were skipped silently before (P3); numbers unchanged.

## `truss_sizing` — Truss member-area sweep

* Version **1.2.0** · category design · validation **numerically verified** (non-domination of the Pareto front)
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `nodes` | — | yes |  |  | node coordinates {name: [x, y]} in m (structure) |
| `members` | — | yes |  |  | members as [node, node] pairs (structure) |
| `supports` | — | yes |  |  | supports {node: 'pin' \| 'roller' \| 'roller_x' \| 'fixed' \| 'free' or a list of 'x', 'y'} (structure) |
| `loads` | — | yes |  |  | nodal loads {node: [Fx, Fy]} in N (structure) |
| `areas` | m^2 | yes |  | 0 …  | candidate member areas (number_list) |
| `material` | — |  | "steel_s275" | steel_s275, aluminium_6061_t6, pla_printed, petg_printed | material (text) |
| `min_safety_factor` | - |  | 2.0 | 1 …  | minimum safety factor (number) |
| `max_displacement` | m |  |  | 0 …  | maximum nodal displacement (number) |

| Output | Unit | Description |
|---|---|---|
| `problem` | — | problem statement |
| `feasible` | — | candidates meeting the constraints |
| `best` | — | lightest feasible candidate |
| `pareto_front` | — | mass / safety-factor Pareto front |
| `material_properties` | — | density (kg/m^3), E (Pa), yield (Pa) |
| `solver` | — | how the search was done: method, objective, grid, evaluator, candidate counts |
| `constraints` | — | each constraint: name, comparator, limit, unit |
| `infeasible` | — | every rejected candidate with the reasons (invalid geometry included) |

Assumptions: each candidate evaluated with truss_stiffness; Euler buckling of a solid round bar of the same area for compressed members.

Limitations: one area per member group; only the listed areas are searched.

Versions: 1.0.0 first registered version; 1.1.0 results now hold the sweep (before, they were returned beside an empty results object, so experiment records stored no outputs); numbers unchanged; 1.2.0 results record the solver settings, the constraints and every infeasible candidate (P3); numbers unchanged.

## `bolted_joint` — Bolted tension joint

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `d` | m | yes |  | 0 …  | nominal bolt diameter (number) |
| `pitch` | m | yes |  | 0 …  | thread pitch (number) |
| `grip` | m | yes |  | 0 …  | clamped thickness (number) |
| `load_per_bolt` | N | yes |  | 0 …  | external separating load per bolt (number) |
| `property_class` | — |  | "8.8" | 4.6, 4.8, 5.8, 8.8, 9.8, 10.9, 12.9 | ISO 898-1 property class (text) |
| `E_bolt` | Pa |  | 207000000000.0 | 0 …  | bolt Young's modulus (number) |
| `E_member` | Pa |  | 207000000000.0 | 0 …  | member Young's modulus (number) |
| `preload_fraction` | - |  | 0.75 | 0 … 1 | preload as a fraction of proof load (number) |
| `thread_length` | m |  |  | 0 …  | threaded length in the grip (number) |
| `shear_per_bolt` | N |  | 0.0 | 0 …  | shear load per bolt (number) |

| Output | Unit | Description |
|---|---|---|
| `tensile_stress_area_m2` | m^2 | tensile stress area |
| `proof_strength_Pa` | Pa | proof strength |
| `preload_N` | N | preload |
| `bolt_stiffness_N_m` | N/m | bolt stiffness |
| `member_stiffness_N_m` | N/m | member stiffness (Wileman) |
| `joint_constant_C` | - | joint constant |
| `bolt_load_N` | N | bolt load |
| `member_load_N` | N | member load |
| `n_proof_yield` | - | yield factor |
| `n_load` | - | load factor |
| `n_separation` | - | separation factor |
| `n_fatigue_goodman` | - | fatigue factor (Goodman) |
| `thread_endurance_Se_Pa` | Pa | thread endurance limit |

Assumptions: one bolt or the share per bolt; steel members (Wileman) unless E_member changes.

Limitations: no prying, gasket or thermal loads.

Versions: 1.0.0 first registered version.

## `fatigue` — Fluctuating-stress fatigue factors (Goodman, Soderberg, Gerber, Langer)

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `sigma_a` | Pa | yes |  | 0 …  | alternating stress (including Kf) (number) |
| `sigma_m` | Pa | yes |  |  | mean stress (including Kf) (number) |
| `Se` | Pa | yes |  | 0 …  | corrected endurance limit (number) |
| `Sut` | Pa | yes |  | 0 …  | ultimate tensile strength (number) |
| `Sy` | Pa | yes |  | 0 …  | yield strength (number) |

| Output | Unit | Description |
|---|---|---|
| `n_goodman` | - | Goodman safety factor |
| `n_soderberg` | - | Soderberg safety factor |
| `n_gerber` | - | Gerber safety factor |
| `n_yield_langer` | - | first-cycle yield factor |
| `equivalent_reversed_stress_Pa` | Pa | equivalent completely reversed stress |
| `cycles_to_failure` | - | estimated life (or 'infinite') |
| `life_regime` | — | infinite / finite life |

Assumptions: uniaxial stress; Shigley's criteria.

Limitations: no multiaxial or variable-amplitude loading.

Versions: 1.0.0 first registered version.

## `fatigue_kf` — Notch sensitivity and fatigue stress-concentration factor

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `Kt` | - | yes |  | 1 …  | theoretical stress concentration factor (number) |
| `r` | m | yes |  | 0 …  | notch root radius (number) |
| `Sut` | Pa | yes |  | 0 … 2000000000.0 | ultimate tensile strength (number) |
| `loading` | — |  | "bending" | bending, axial, torsion | loading type (text) |

| Output | Unit | Description |
|---|---|---|
| `q` | - | notch sensitivity (Neuber) |
| `Kf` | - | fatigue stress-concentration factor |
| `Kt` | - | Kt used |

Assumptions: steel; Neuber notch sensitivity, Shigley eq. 6-35.

Limitations: the Neuber constant fit is for steels.

Versions: 1.0.0 first registered version.

## `finite_life` — Cycles to failure (Basquin)

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `sigma_rev` | Pa | yes |  | 0 …  | completely reversed stress amplitude (number) |
| `Se` | Pa | yes |  | 0 …  | endurance limit (number) |
| `Sut` | Pa | yes |  | 0 …  | ultimate tensile strength (number) |
| `f` | - |  |  | 0 … 1 | fatigue strength fraction at 10^3 cycles (default: SAE approximation) (number) |

| Output | Unit | Description |
|---|---|---|
| `sigma_rev_Pa` | Pa | stress used |
| `f` | - | fatigue strength fraction |
| `a_Pa` | Pa | Basquin coefficient |
| `b` | - | Basquin exponent |
| `cycles` | - | cycles to failure |
| `regime` | — | low-cycle / finite / infinite |

Assumptions: Basquin line between 10^3 and 10^6 cycles; steel.

Limitations: outside 10^3 to 10^6 cycles the line does not apply.

Versions: 1.0.0 first registered version.

## `kt_elliptical_hole` — Stress concentration of an elliptical hole (Inglis)

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `a` | m | yes |  | 0 …  | semi-axis perpendicular to the load (number) |
| `b` | m | yes |  | 0 …  | semi-axis parallel to the load (number) |

| Output | Unit | Description |
|---|---|---|
| `Kt` | - | theoretical stress concentration factor 1 + 2a/b |

Assumptions: infinite plate; uniaxial tension perpendicular to a; linear elastic.

Limitations: finite-width effects are not included.

Versions: 1.0.0 first registered version.

## `marin` — Corrected endurance limit (Marin factors)

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `Sut` | Pa | yes |  | 0 … 2000000000.0 | ultimate tensile strength (number) |
| `surface` | — |  | "machined" | ground, machined, cold_drawn, hot_rolled, as_forged | surface finish (text) |
| `d` | m |  |  | 0 … 0.254 | diameter for the size factor (rotating round bar) (number) |
| `loading` | — |  | "bending" | bending, axial, torsion | loading type (text) |
| `temperature_C` | degC |  |  | -273.15 … 600 | operating temperature (number) |
| `reliability` | % |  | 50 | 50, 90, 95, 99, 99.9, 99.99, 99.999, 99.9999 | reliability (number) |
| `kf_misc` | - |  | 1.0 | 0 … 1 | miscellaneous-effects factor (number) |

| Output | Unit | Description |
|---|---|---|
| `Se_prime_Pa` | Pa | uncorrected endurance limit |
| `ka` | - | surface factor |
| `kb` | - | size factor |
| `kc` | - | load factor |
| `kd` | - | temperature factor |
| `ke` | - | reliability factor |
| `Se_Pa` | Pa | corrected endurance limit |

Assumptions: steel; Se' = 0.5 Sut up to 1400 MPa; Shigley's Marin factors.

Limitations: estimates; use test data for design.

Versions: 1.0.0 first registered version.

## `plane_stress` — Plane stress: principal stresses and von Mises

* Version **1.0.0** · category machine · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `sigma_x` | Pa | yes |  |  | normal stress x (number) |
| `sigma_y` | Pa | yes |  |  | normal stress y (number) |
| `tau_xy` | Pa | yes |  |  | shear stress (number) |

| Output | Unit | Description |
|---|---|---|
| `sigma_1_Pa` | Pa | largest principal stress |
| `sigma_2_Pa` | Pa | smallest principal stress |
| `tau_max_Pa` | Pa | largest in-plane shear stress |
| `principal_angle_deg` | deg | angle to the first principal axis |
| `von_mises_Pa` | Pa | von Mises equivalent stress |

Assumptions: plane stress (sigma_z = 0); linear elastic.

Limitations: in-plane maximum shear only.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `safety_factor` — Factor of safety

* Version **1.0.0** · category machine · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `strength` | Pa | yes |  | 0 …  | allowable strength (same unit as the stress) (number) |
| `stress` | Pa | yes |  |  | working stress (number) |

| Output | Unit | Description |
|---|---|---|
| `factor_of_safety` | - | strength / stress |

Assumptions: strength and stress of the same kind (e.g. yield vs von Mises).

Limitations: deterministic; no scatter or reliability.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `shaft` — Shaft sizing or check (DE-Goodman)

* Version **1.0.0** · category machine · validation **analytically verified**
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `Ma` | N m | yes |  | 0 …  | alternating bending moment (number) |
| `Mm` | N m | yes |  | 0 …  | mean bending moment (number) |
| `Ta` | N m | yes |  | 0 …  | alternating torque (number) |
| `Tm` | N m | yes |  | 0 …  | mean torque (number) |
| `Sut` | Pa | yes |  | 0 …  | ultimate tensile strength (number) |
| `Sy` | Pa | yes |  | 0 …  | yield strength (number) |
| `n` | - |  | 2.0 | 1 …  | design safety factor (sizing) (number) |
| `Kf` | - |  | 1.0 | 1 …  | bending fatigue stress-concentration factor (number) |
| `Kfs` | - |  | 1.0 | 1 …  | torsion fatigue stress-concentration factor (number) |
| `surface` | — |  | "machined" | ground, machined, cold_drawn, hot_rolled, as_forged | surface finish (text) |
| `reliability` | % |  | 50 | 50, 90, 95, 99, 99.9, 99.99, 99.999, 99.9999 | reliability (number) |
| `d` | m |  |  | 0 …  | diameter to check (omit to size) (number) |

| Output | Unit | Description |
|---|---|---|
| `diameter_m` | m | required or checked diameter |
| `mode` | — | size / check |
| `Se_Pa` | Pa | endurance limit used |
| `n_fatigue_DE_Goodman` | - | fatigue safety factor |
| `n_yield` | - | first-cycle yield factor |
| `von_mises_max_Pa` | Pa | maximum von Mises stress |

Assumptions: solid round shaft; DE-Goodman, Shigley eq. 7-7 and 7-8.

Limitations: stress-concentration factors must be supplied.

Versions: 1.0.0 first registered version.

## `torsion_shear` — Shaft torsional shear stress

* Version **1.0.0** · category machine · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `torque` | N m | yes |  |  | applied torque (number) |
| `d` | m | yes |  | 0 …  | outer diameter (number) |
| `d_inner` | m |  | 0.0 | 0 …  | inner diameter (0 for a solid shaft) (number) |

| Output | Unit | Description |
|---|---|---|
| `tau_max_Pa` | Pa | largest shear stress T r / J |
| `J_m4` | m^4 | polar moment of area |

Assumptions: circular shaft; linear elastic.

Limitations: no stress concentration at keyways or shoulders.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `model_uncertainty` — Uncertainty through a registered model (GUM and Monte Carlo)

* Version **1.0.0** · category method · validation **analytically verified** (linear model: both methods against the closed-form standard uncertainty)
* Evidence: `tests/test_eng_studies.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `model` | — | yes |  |  | the registered model to study (text) |
| `base` | — |  |  |  | the model's inputs, as for a normal run ({"value", "unit"} allowed); defaults otherwise (structure) |
| `output` | — | yes |  |  | output whose uncertainty is wanted (text) |
| `uncertainties` | — | yes |  |  | standard uncertainty per input {input: u}, in the input's declared unit (structure) |
| `samples` | - |  | 2000 | 100 … 5000 | Monte Carlo samples (integer) |
| `seed` | - |  | 0 |  | random seed (same seed, same result) (integer) |
| `distribution` | — |  |  |  | per input 'normal' (default) or 'uniform' (structure) |

| Output | Unit | Description |
|---|---|---|
| `model` | — | the model that was run |
| `model_version` | — | its version |
| `model_validation` | — | validation class of the model that produced every number |
| `output` | — | the output studied |
| `output_unit` | — | its unit |
| `inputs` | — | each uncertain input: value, standard uncertainty, unit |
| `linear` | — | GUM first order: value, standard uncertainty, sensitivities, contributions (unit: output_unit) |
| `monte_carlo` | — | Monte Carlo mean, standard deviation and 95 % interval (unit: output_unit) |
| `agreement` | - | relative difference between the two standard uncertainties |

Assumptions: uncorrelated inputs; normal input distributions unless stated.

Limitations: only as good as the model it runs; its assumptions and limitations apply; inputs that are not numbers cannot be varied; model-form error is not estimated; only the stated input uncertainties are propagated.

Versions: 1.0.0 first registered version.

## `parameter_sweep` — Parameter sweep with Pareto front

* Version **1.0.0** · category method · validation **analytically verified** (sweep of a closed-form model against its formula; Pareto front against a hand-worked set)
* Evidence: `tests/test_eng_studies.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `model` | — | yes |  |  | the registered model to study (text) |
| `base` | — |  |  |  | the model's inputs, as for a normal run ({"value", "unit"} allowed); defaults otherwise (structure) |
| `parameter` | — | yes |  |  | numeric input to vary (text) |
| `values` | - |  |  |  | values to run, in the parameter's declared unit (number_list) |
| `start` | - |  |  |  | first value (with stop and points), in the parameter's declared unit (number) |
| `stop` | - |  |  |  | last value, in the parameter's declared unit (number) |
| `points` | - |  | 11 | 2 … 200 | number of values between start and stop (integer) |
| `scale` | — |  | "linear" | linear, log | spacing between start and stop (text) |
| `outputs` | — |  |  |  | output names to keep (default: every numeric output, up to 12) (structure) |
| `pareto` | — |  |  |  | objectives for a Pareto front {output: 'min' \| 'max'} (two or more) (structure) |

| Output | Unit | Description |
|---|---|---|
| `model` | — | the model that was run |
| `model_version` | — | its version |
| `model_validation` | — | validation class of the model that produced every number |
| `parameter` | — | the varied input |
| `parameter_unit` | — | its unit |
| `points` | - | values requested |
| `evaluated` | - | values the model ran |
| `outputs` | — | the outputs kept, with their units |
| `table` | — | one row per value: the value and each chosen output (units: parameter_unit, outputs) |
| `failed` | — | values the model refused, with its reason |
| `pareto_objectives` | — | the Pareto objectives (output, min \| max) |
| `pareto_front` | — | values on the Pareto front of the chosen objectives |

Assumptions: only the swept parameter changes; every other input is held.

Limitations: only as good as the model it runs; its assumptions and limitations apply; inputs that are not numbers cannot be varied; a sweep samples the values given; it does not find an optimum between them.

Versions: 1.0.0 first registered version.

## `sensitivity` — Local sensitivity (one at a time)

* Version **1.0.0** · category method · validation **analytically verified** (power-law model: normalised sensitivities equal the exponents)
* Evidence: `tests/test_eng_studies.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `model` | — | yes |  |  | the registered model to study (text) |
| `base` | — |  |  |  | the model's inputs, as for a normal run ({"value", "unit"} allowed); defaults otherwise (structure) |
| `parameters` | — |  |  |  | numeric inputs to perturb (default: every numeric input with a value) (structure) |
| `outputs` | — |  |  |  | output names (default: every numeric output, up to 12) (structure) |
| `rel_step` | - |  | 0.001 | 1e-08 … 0.1 | relative step for the central difference (number) |

| Output | Unit | Description |
|---|---|---|
| `model` | — | the model that was run |
| `model_version` | — | its version |
| `model_validation` | — | validation class of the model that produced every number |
| `sensitivities` | — | per input and output: derivative (output unit per input unit) and normalised sensitivity (-), ranked |
| `base_outputs` | — | the outputs at the base point |
| `rel_step` | - | relative step used |
| `method` | — | how the derivatives were taken |
| `runs` | - | model runs made |

Assumptions: local, linear behaviour around the base point.

Limitations: only as good as the model it runs; its assumptions and limitations apply; inputs that are not numbers cannot be varied; interactions between inputs are not captured (one input at a time).

Versions: 1.0.0 first registered version.

## `uncertainty` — Uncertainty propagation (GUM and Monte Carlo)

* Version **1.0.0** · category method · validation **analytically verified** (power-law propagation; Monte Carlo against linear (numerically verified))
* Evidence: `tests/test_eng_lab.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `expression` | — |  | "cantilever_tip_deflection" | cantilever_tip_deflection, bending_stress, dynamic_pressure | registered closed-form quantity (text) |
| `values` | — | yes |  |  | input values {symbol: value} in SI (P N, L m, E Pa, I m^4, M N m, c m, rho kg/m^3, V m/s) (structure) |
| `uncertainties` | — |  |  |  | standard uncertainties {symbol: u}, same units as the values (structure) |
| `samples` | - |  | 20000 | 100 … 10000000 | Monte Carlo samples (integer) |
| `seed` | - |  | 0 |  | random seed (integer) |

| Output | Unit | Description |
|---|---|---|
| `linear` | — | GUM first-order result: value, combined and expanded uncertainty, sensitivities (unit of the expression) |
| `monte_carlo` | — | Monte Carlo mean, standard deviation and 95 % interval (unit of the expression) |

Assumptions: uncorrelated inputs; normal input distributions (Monte Carlo).

Limitations: measurement and propagation uncertainty only; model-form error is not estimated.

Versions: 1.0.0 first registered version.

## `beam` — Beam reactions, moment and deflection (closed form)

* Version **1.0.0** · category structures · validation **analytically verified** (known-answer tests against textbook formulas worked by hand; cross-checked against frame)
* Evidence: `tests/test_engineering.py`, `tests/test_eng_structures_machine.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `support` | — | yes |  | simply_supported, cantilever | support case (text) |
| `load` | — | yes |  | point, udl | load case (text) |
| `length` | m | yes |  | 0 …  | span (number) |
| `magnitude` | point: N; udl: N/m (by load) | yes |  |  | point load (N) or distributed load (N/m) (number) |
| `E` | Pa | yes |  | 0 …  | Young's modulus (number) |
| `I` | m^4 | yes |  | 0 …  | second moment of area (number) |
| `position` | m |  |  | 0 …  | point-load position from the left support (default: midspan / free end) (number) |

| Output | Unit | Description |
|---|---|---|
| `reaction_left_N` | N | left (or fixed-end) reaction |
| `reaction_right_N` | N | right reaction |
| `max_moment_Nm` | N m | largest bending moment |
| `deflection_under_load_m` | m | deflection at the load point |
| `max_deflection_m` | m | largest deflection |
| `span_to_deflection_ratio` | - | length / max deflection |

Assumptions: linear elastic; small deflections; Euler-Bernoulli bending; prismatic beam.

Limitations: single load case; use frame for combinations, continuous beams or other supports.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `bending_stress` — Bending stress

* Version **1.0.0** · category structures · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `moment` | N m | yes |  |  | bending moment (number) |
| `I` | m^4 | yes |  | 0 …  | second moment of area (number) |
| `c` | m | yes |  | 0 …  | distance from the neutral axis (number) |

| Output | Unit | Description |
|---|---|---|
| `sigma_Pa` | Pa | bending stress M c / I |

Assumptions: linear elastic; plane sections remain plane.

Limitations: no stress concentration.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `euler_buckling` — Euler column buckling

* Version **1.0.0** · category structures · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `E` | Pa | yes |  | 0 …  | Young's modulus (number) |
| `I` | m^4 | yes |  | 0 …  | smallest second moment of area (number) |
| `length` | m | yes |  | 0 …  | column length (number) |
| `end_condition` | — |  | "pinned_pinned" | pinned_pinned, fixed_free, fixed_pinned, fixed_fixed | end conditions (text) |

| Output | Unit | Description |
|---|---|---|
| `critical_load_N` | N | critical load pi^2 E I / (K L)^2 |
| `effective_length_factor_K` | - | effective-length factor |

Assumptions: slender, initially straight column; linear elastic; concentric load.

Limitations: no inelastic (Johnson) buckling: unsafe for short columns; theoretical K values.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `frame` — 2-D rigid frame / continuous beam (direct stiffness)

* Version **1.0.0** · category structures · validation **analytically verified** (reproduces closed-form beam and portal-frame results)
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `nodes` | — | yes |  |  | node coordinates {name: [x, y]} in m (structure) |
| `members` | — | yes |  |  | members: [node, node] or {nodes, E (Pa), A (m^2), I (m^4), w (N/m, local), c (m, extreme-fibre distance)} (structure) |
| `supports` | — | yes |  |  | supports {node: 'pin' \| 'roller' \| 'roller_x' \| 'fixed' \| 'free' or a list of 'x', 'y', 'r'} (structure) |
| `loads` | — |  |  |  | nodal loads {node: [Fx (N), Fy (N), M (N m)]} (structure) |
| `E` | Pa |  | 200000000000.0 | 0 …  | Young's modulus (default for members) (number) |
| `A` | m^2 |  | 0.001 | 0 …  | cross-section area (default for members) (number) |
| `I` | m^4 |  | 1e-06 | 0 …  | second moment of area (default for members) (number) |
| `settlements` | — |  |  |  | prescribed support displacements {node: [dx (m), dy (m), rotation (rad)]} (structure) |

| Output | Unit | Description |
|---|---|---|
| `displacements` | — | nodal displacements {node: [dx (m), dy (m), rotation (rad)]} |
| `reactions` | — | support reactions {node: [Rx (N), Ry (N), M (N m)]} |
| `members` | — | member end forces (N, N m) and stresses (Pa) |
| `max_normal_stress_Pa` | Pa | largest \|axial + bending\| stress |
| `degree_of_indeterminacy` | - | degree of static indeterminacy (0 = determinate) |
| `equilibrium_residual` | — | sum of forces (N) and moments (N m) of loads plus reactions; ~0 when solved |
| `condition_number` | - | condition number of the free stiffness matrix K_ff |

Assumptions: linear elastic; small displacements; Euler-Bernoulli bending; uniform member loads through consistent nodal loads.

Limitations: no shear deformation; no P-delta or buckling; no hinges inside members.

Versions: 1.0.0 first registered version.

## `section_properties` — Cross-section properties

* Version **1.0.0** · category structures · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `shape` | — | yes |  | rectangle, circle, hollow_circle | section shape (text) |
| `b` | m |  |  | 0 …  | width (rectangle) (number) |
| `h` | m |  |  | 0 …  | height (rectangle) (number) |
| `d` | m |  |  | 0 …  | diameter (circle) (number) |
| `d_outer` | m |  |  | 0 …  | outer diameter (hollow circle) (number) |
| `d_inner` | m |  |  | 0 …  | inner diameter (hollow circle) (number) |

| Output | Unit | Description |
|---|---|---|
| `area_m2` | m^2 | cross-section area |
| `I_m4` | m^4 | second moment of area about the bending axis |
| `J_m4` | m^4 | polar moment of area (exact for circles; Ix + Iy for a rectangle) |
| `c_m` | m | distance from the neutral axis to the extreme fibre |
| `section_modulus_m3` | m^3 | elastic section modulus I / c |

Assumptions: homogeneous section; bending about the horizontal centroidal axis.

Limitations: J of a rectangle is Ix + Iy, not the torsion constant.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `thermal_expansion` — Linear thermal expansion

* Version **1.0.0** · category structures · validation **analytically verified** (known-answer tests against textbook formulas worked by hand)
* Evidence: `tests/test_engineering.py`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `length` | m | yes |  | 0 …  | original length (number) |
| `alpha` | 1/K | yes |  |  | coefficient of thermal expansion (number) |
| `delta_T` | K | yes |  |  | temperature change (a difference: K or degR) (number) |

| Output | Unit | Description |
|---|---|---|
| `delta_L_m` | m | change in length alpha L dT |

Assumptions: constant alpha over the range; free expansion.

Limitations: no thermal stress when restrained.

Versions: 1.0.0 registered in the eng catalogue (P3); the engineering_calc calculator is unchanged.

## `truss` — Determinate 2-D truss (adapter)

* Version **1.1.0** · category structures · validation **analytically verified** (hand solutions by the method of joints)
* Evidence: `tests/test_engineering.py`, `tests/test_eng_structures_machine.py`
* **Deprecated**: use `truss_stiffness`. solved by truss_stiffness since P3; kept for engineering_calc callers

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `nodes` | — | yes |  |  | node coordinates {name: [x, y]} in m (structure) |
| `members` | — | yes |  |  | members as [node, node] pairs (structure) |
| `supports` | — | yes |  |  | supports {node: 'pin' \| 'roller' \| 'roller_x'} (structure) |
| `loads` | — | yes |  |  | nodal loads {node: [Fx, Fy]} in N (structure) |

| Output | Unit | Description |
|---|---|---|
| `member_forces_N` | N | axial force per member (tension positive) |
| `member_state` | — | tension / compression / zero-force |
| `reactions_N` | N | support reactions {'A.Rx': ..., 'A.Ry': ...} |

Assumptions: pin joints; loads at joints only; statically determinate.

Limitations: refuses indeterminate trusses; use truss_stiffness for those.

Versions: 1.0.0 method of joints in engineering.py; 1.1.0 solved by truss_stiffness (P3); same forces and reactions to 1e-12 relative.

## `truss_stiffness` — 2-D truss (direct stiffness)

* Version **1.0.0** · category structures · validation **analytically verified** (reproduces hand solutions of determinate and indeterminate trusses)
* Evidence: `tests/test_eng_structures_machine.py`, `docs/VALIDATION.md`

| Parameter | Unit | Required | Default | Valid range / choices | Description |
|---|---|---|---|---|---|
| `nodes` | — | yes |  |  | node coordinates {name: [x, y]} in m (structure) |
| `members` | — | yes |  |  | members as [node, node] pairs (structure) |
| `supports` | — | yes |  |  | supports {node: 'pin' \| 'roller' \| 'roller_x' \| 'fixed' \| 'free' or a list of 'x', 'y'} (structure) |
| `loads` | — |  |  |  | nodal loads {node: [Fx, Fy]} in N (structure) |
| `E` | Pa |  | 200000000000.0 | 0 …  | Young's modulus (number) |
| `A` | m^2 |  | 0.0001 | 0 …  | member cross-section area (number) |
| `settlements` | — |  |  |  | prescribed support displacements {node: [dx, dy]} in m (structure) |

| Output | Unit | Description |
|---|---|---|
| `displacements_m` | m | nodal displacements {node: [dx, dy]} |
| `member_forces_N` | N | axial force per member (tension positive) |
| `member_stress_Pa` | Pa | axial stress per member |
| `member_state` | — | tension / compression / zero per member |
| `reactions_N` | N | support reactions {node: [Rx, Ry]} |
| `degree_of_indeterminacy` | - | degree of static indeterminacy (0 = determinate) |
| `equilibrium_residual` | — | sum of forces (N) and moments (N m) of loads plus reactions; ~0 when solved |
| `condition_number` | - | condition number of the free stiffness matrix K_ff |

Assumptions: linear elastic; small displacements; pin-jointed members, axial force only; loads at nodes only.

Limitations: no buckling check; no member self-weight.

Versions: 1.0.0 first registered version.
