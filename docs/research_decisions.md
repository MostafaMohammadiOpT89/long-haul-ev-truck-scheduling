# Research decisions

Authoritative scope: the supplied Synchronization_TRSC paper and
`instances/PAPER_INSTANCE_SET_43.txt` (13 short, 15 medium, 15 long routes).
Base EV: 500 kWh, 350 kW, 60 km maximum station spacing, 1.49 kWh/km.
750 kWh is a sensitivity only. Parameter sensitivities change one parameter at a time.

The paper plan contains 989 unique configurations. The 60-minute overlap heuristic
belongs to both the base and horizon families but executes once per batch.
All effective settings are explicit in generated JSON. Algorithms and charging
policies remain separate from physical scenario parameters.

Paper values are centralized in `main_parameter_settings.py`, including the base,
sensitivity alternatives, heuristic horizons and diesel reference capacity.
`define_experiments.py` generates whole experiment families in Sections 5.1-5.3
order. Shared references retain their first position and are not run twice.

Fresh batches are the default: no automatic reuse, overwrite or implicit mixing
with old observations. Explicit merge preserves repeated attempts. Full paper
analyses require complete, unambiguous coverage; small batches support reproduction
comparisons without being presented as paper-wide results.

Full charging uses
the partial network/REFs with charging restricted to full battery at departure,
retaining interval resource fields. Both use zero charging-station service time.
The daily-rest switch disables only rest/charging overlap, including the possible
fallback through a reset break clock. Extra charging consumes working time.

The colleague's exact archived solver source is unavailable. Initial validation
on short_cl1_cu2 and short_cl2_cu3_Balanced matched all 12 route durations: diesel,
partial, full, both heuristic policies, and partial with rest charging disabled.
Physical timelines and battery balances were checked. This is evidence for those
cases, not proof of equivalence for every instance or sensitivity. No full paper
experiment suite has been rerun. Archive code/input provenance cannot be inferred
from matching outcomes alone.

The original archive remains unchanged. New batches store source and input hashes,
resolved settings, execution environment, completion status and operational details.
