# Exact labeling: initial local derivation

This records the initial local derivation, before the complete solver was added.
The implemented continuous algorithm and its correctness arguments are in
[the exact labeling guide](../../policies/labeling/exact/README.md). The three-choice
rule examined below was used in an earlier implementation.

## Result established for one charging extension

On one incoming affine interval, let `x` be incoming SOC, `y` outgoing SOC,
`T_r(x)=a_r+beta_r*x`, and `rho=1/P`. Fix the actual synchronization regime and
let its duration be `h` (0, 0.75 or 11 hours). Keep **both x and y**.

The nonsaturated region is

```text
L <= x <= U
x + h/rho <= y <= B
tau = rho*(y-x) - h
```

Resource extensions on that region are affine:

```text
time'               = a_time - h + (beta_time-rho)*x + rho*y
driving resource'   = a_drive + beta_drive*x
nonreset elapsed'   = a_elapsed - h + (beta_elapsed-rho)*x + rho*y
reset elapsed'      = 0
SOC'                = y
```

There is a separate saturated free-charging region:

```text
y = B
max(L, B-h/rho) <= x <= U
tau = 0
```

Here time and nonreset resources retain their incoming affine values; reset
elapsed resources are zero. Empty regions are discarded. Apply the temporal and
regulatory windows as additional linear inequalities, preserving the joint
dependence of all resources on the same `(x,y)`.

These two regions cover exactly the scalar charging REF's allowed pairs on the
chosen incoming interval and synchronization regime: either `y-x >= h/rho` and
the uncovered time is linear, or the battery saturates within the free window.
They do not need slope compatibility (36)/(49). No incoming choices are sampled
or minimized away. This is an exact representation of this **single extension**.

The experimental implementation is
[`analysis/methodology/exact_charging.py`](../../analysis/methodology/exact_charging.py).
It represents resources as affine functions of `(x,y)` and domains as linear
inequalities. For a fixed outgoing SOC, it computes the complete feasible incoming
interval analytically, including additional joint resource caps. It has no LP
dependency and is not called by the production solver.

## Why three choices cannot establish exactness

In the recorded unsupported case, at fixed outgoing SOC, daily driving increases
with `x` while elapsed time since break decreases with `x`. The three-choice
fallback retains the two endpoints and their midpoint. The prototype retains
the entire trade-off between them.

A test adds synthetic resource caps that leave only an incoming interval of
width 0.2 kWh around the quarter point of the recorded interval. The continuous
representation retains that interval; all three sampled choices miss it. These
are deliberately constructed caps, not an assertion that this continuation
occurs in a benchmark route. They demonstrate why three successful choices
cannot serve as a general completeness proof.

The prototype also agrees with independently evaluated scalar charging equations
for unsynchronized charging, break/rest overlap, and the battery-saturation
boundary. These checks validate the local implementation, not global optimality.

## Initial development plan (superseded by current-resource projection)

1. Represent a label by a union of polyhedral domains and affine resource maps.
   Add an incoming charging parameter only when it cannot be eliminated safely.
   More than two retained parameters may be necessary after further stations;
   there is currently no proof of a constant dimension bound.
2. Extend driving and service by affine updates. For modified breaks/rests,
   partition each domain by the active term of
   `omega=max(0, max_r(T_r-limit_r))`. Within each region omega is affine,
   so Table 5 and the physical rewind guards become affine updates and linear
   inequalities. Synchronization boundaries need explicit handling as well.
3. Begin with conservative pruning whose safety can be proved, even if slow.
   Comparing independent minima of different clocks is invalid: they may arise
   from different choices. Stronger dominance must cover whole jointly feasible
   resource sets, with position, SOC and synchronization availability preserved.
4. Minimize time over terminal regions, using an appropriate LP method and
   predecessor selections to reconstruct schedules. Use the current heuristic
   schedule as an upper bound. Develop valid lower bounds for pruning and
   certificates; a good feasible solution alone is not a certificate.
5. Prove completeness of the activity graph and extensions, closure of the
   representation, safe pruning, and finite termination under the finite horizon.
   Positive break/rest durations bound the number of regulatory events, but this
   alone does not prove all the preceding properties. Then compare against an
   independent exact small-instance model.

The initially proposed next implementation milestone was propagation of one continuous
charging region through a customer visit, a modified break/rest, and another
charging station. This directly targets the sequence that currently breaks the
one-parameter selection rule. The implemented solver instead projects onto seven
current joint resources after each extension, preserving predecessor witnesses.
See the current algorithm note for closure, dominance and completeness arguments.

## Relevant literature and its limits here

The general resource-constrained shortest-path framework supports representing
sets of feasible resource vectors and requires safe dominance of extensions:
[Irnich and Desaulniers, Shortest Path Problems with Resource Constraints](https://www2.imm.dtu.dk/courses/02735/rcsppchapter.pdf).

Functional charging labels also appear in
[Nafstad, Desaulniers and Stålhane (2025)](https://pubsonline.informs.org/doi/10.1287/trsc.2024.0725).
Their method explicitly tracks continuous time/SOC trade-offs. That is useful
background for representation and dominance, but it does not resolve this
model's extra driver-clock correlations or prove the proposed extension.
