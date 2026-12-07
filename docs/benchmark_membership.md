# Paper instance set (n = 43)

`instances/PAPER_INSTANCE_SET_43.txt` defines 13 short, 15 medium and 15 long routes.
The stored benchmark and catalog now contain exactly these routes. The two unused
short two-customer/two-cluster routes have been removed. Retained input files are
unchanged; the catalog contains 217 files including both master matrices.

The plan generator validates membership and input hashes. The authoritative saved
observations remain in `output/runs/details.jsonl`.
