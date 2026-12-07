# Paper figures

For a **new batch**, run `python -m analysis.regenerate --results output/executions/BATCH --plots-only`.
This validates complete paper coverage, refreshes numerical tables, and writes
tables/figures inside that batch. Missing or repeated configurations stop the build
with an explicit coverage report. Use `python -m experiments.analyse BATCH --check-only`
to check coverage without plotting. Small test batches use `validate_results.py`.

The commands below regenerate figures from the **saved paper data**, without
executing any scheduling experiments.

From the repository root, install the project with `python -m pip install -e .` and make Tectonic available on your PATH. Run:

```sh
python -m analysis.regenerate
```

The build exports 18 vector PDFs for Figures 1–12 to `output/paper-figures/{conditions,charging_policy,simple_rules}/`, including the individual panels used by LaTeX. The editable diagram and legend sources live in `analysis/paper_figures/`. Set `EV_TRUCK_FIGURES` to build in another folder. Use `--plots-only` when editing statistical plots without a TeX installation.

The inputs are the three sections' checked-in CSV tables, the 43-route membership list and benchmark, and `output/runs/details.jsonl`. The base setting uses a 500 kWh battery, 350 kW charging power, maximum station spacing of 60 km and consumption of 1.49 kWh/km.

To refresh the numeric inputs from the saved runs before building the figures:

```sh
python -m analysis.conditions.run
python -m analysis.charging_policy.run
python -m analysis.simple_rules.run
```
