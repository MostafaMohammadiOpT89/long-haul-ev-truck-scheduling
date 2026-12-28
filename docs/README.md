# Documentation

Start with the [project README](../README.md) to install the project or run a
scenario. Each implementation has a guide in its own folder.

| Task | Guide |
|---|---|
| Understand labels, resources, activity arcs, charging and traceback | [Functional labeling](../policies/labeling/functional/README.md) |
| Follow the independent continuous search | [Exact labeling](../policies/labeling/exact/README.md) |
| Compare full and overlap-only charging decisions | [Driver heuristic](../policies/heuristics/README.md) |
| Reproduce the 43 routes or generate new instances | [Benchmark and generator](../instances/README.md) |
| Distribute a batch across machines | [Cluster execution](../cluster/README.md) |
| Read schedules, charging metrics and validation fields | [Results](../output/README.md) |
| Rebuild the paper figures and tables | [Analysis](../analysis/README.md) |

## Why the charging rule works

Start with [exactness using ordinary extensions](proofs/ordinary_extension_exactness.md).
It explains when a break at the next station covers a conflicting arrival
interval. The [initial investigation](proofs/functional_exactness_audit.md)
gives the longer derivation, alternative construction and validation evidence.

## Counterexamples

These examples test earlier selection rules. Each note links to its reproduction script.

1. [Why the endpoints and midpoint miss 375 kWh](counterexamples/three_point_charging_counterexample.md)
2. [Why a downstream constraint can require 3 kWh](counterexamples/direct_breakpoint_counterexample.md)
3. [How energy needs beyond a daily rest affect an earlier choice](counterexamples/multistation_breakpoint_counterexample.md)
4. [When splitting an interval at station B works](counterexamples/reactive_split.md)

## Historical records

- [Initial functional tests](archive/functional_labeling_validation.md), [overnight comparison](archive/partial_overnight_validation.md) and [exact labeling validation](archive/exact_labeling_validation.md)
- [Initial charging derivation](archive/exact_labeling_design.md) and [earlier metric definitions](archive/metrics.md)
- [Algorithm companion PDFs and LaTeX sources](algorithm-companions/), which refer to an earlier code revision
- [Original file inventory](migration_manifest.json) and [analysis cleanup record](analysis_cleanup.json), which preserve paths from the time of each change
