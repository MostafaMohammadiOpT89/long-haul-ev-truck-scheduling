# Main generator and frozen benchmark

`instances/benchmark_v1/` is the authoritative set of 43 paper instances. Its
217 cataloged files retain the original contents; only the two unused routes were removed.

The main generator is `instances/generator/main.py`, formerly `Test_Generator.py`.
Run it from the repository root:

```sh
python -m instances.generator grid --seed 42 --add-unbalanced-variant --out output/generated_instances
```

It retains the original clustered-route design: short routes 800â€“1200 km,
medium routes 1500â€“2500 km, long routes 3000â€“4000 km, and travel speed 60 km/h.
Generated inputs are new datasets, not replacements for the frozen benchmark.
The default grid now omits the two unused short two-customer/two-cluster variants.
Omitting those draws also changes the subsequent seeded random sequence. Use
`instances.materialize` when you need the exact stored paper inputs.

Before the reproducibility fix, a seed-42 grid with unbalanced variants produced
227 files: 187 matched the benchmark byte for byte, including all 45 instance
TXT files and both master matrices. The remaining 40 files were diagnostics,
summaries, distance matrices and time matrices for 10 instances. The spacing
function used global `random.uniform` and `random.random`, ignoring its supplied
seeded RNG. Those calls now use that RNG. This makes new seeded runs repeatable,
but also changes the subsequent random sequence; the original unseeded state
cannot be recovered from seed 42.

For an exact copy of the historical mapped dataset, use its checked catalog:

```sh
python -m instances.materialize benchmark_v1 output/benchmark_copy
```
