# Exact continuous labeling

Set `LABELING_ALGORITHM = "exact"` in the [shared settings](../../../main_parameter_settings.py)
or select the algorithm for a single run from the repository root.

```powershell
.\.venv\Scripts\python.exe main.py --instance short_cl1_cu2 --method partial --labeling-algorithm exact
```

[solver.py](solver.py) extends labels, [geometry.py](geometry.py) handles the
feasible sets, and [schedule.py](schedule.py) reconstructs the chosen activities.
SciPy supplies convex hulls and linear programming.

## When arrival energy affects several clocks

One arrival energy can leave more daily driving time while another leaves
more elapsed time before a break. The exact algorithm retains **continuous
joint sets** of feasible clocks and battery levels, preserving which values
can occur together. See the [arrival energy example](../../../docs/counterexamples/three_point_charging_counterexample.md).

This is a separate continuous labeling algorithm for the same physical model.
It uses pointwise maximal driving (and immediate interruptions) followed by
physical breaks/rests. The driving limit varies continuously over each joint
resource set. There is no rewind or charging slope-compatibility assumption. Each leg starts in fit. A zero-duration drive permits a regulatory
activity at the current position. An activity before station charging occurs
at the end of the incoming leg.

The model uses a fixed route, prescribed service times without customer time
windows, constant speed, energy consumption and charging power, four driver
limits and a 168-hour planning horizon. Synchronized charging beyond the
minimum break or rest duration extends the interruption.

## Labels and closure

A label has a discrete route node, activity state and available synchronization
kind, plus a convex polytope of seven **joint** resources:

```text
(time, driving_since_rest, driving_since_break,
 elapsed_since_rest, elapsed_since_break, reserved_SOC, remaining_leg_driving)
```

Each polytope belongs to one discrete activity history. Polytopes from different
histories are never convexified together. Every vertex retains convex weights
in its predecessor polytope, allowing reconstruction of interior choices too.

All required extensions are affine maps of polytopes or finite unions of them:

* Start reserves the entire next leg's energy.
* Driving retains zero and `g=min(remaining driving, five clock slacks)`.
  Partitioning the incoming set by which affine term attains g gives a finite
  union of polytopes. Each map adds g to the clocks and subtracts g from
  remaining driving. Interior SOC choices and correlations are preserved.
* A break adds 0.75 hours, resets both break clocks and increases elapsed time
  since rest. A rest adds 11 hours and resets all four driver clocks.
* Visits require remaining driving to be zero. Service adds its duration to
  time and the two elapsed clocks.
* Charging retains incoming SOC and charging duration jointly. For overlap h,
  one region has `h <= charging_duration <= (B-SOC)/P`, with uncovered time
  `charging_duration-h`. A second region covers filling the battery within h.
  Affine maps give the Table-4 clocks and outgoing SOC. Full charging restricts
  outgoing SOC to B; passing is retained separately.

Projecting these augmented sets back onto the seven current resources loses
no information needed by future transitions. Earlier choices remain available
through predecessor witnesses. This bounds the resource dimension even when
many successive charging decisions are correlated.

Synchronization requires the actual last break/rest and a zero elapsed-clock
face at that station. Customer service or positive intervening activity removes
availability. A charging action consumes it; passing does not. An unsynchronized
branch is also retained at boundary points. Whenever overlap is available, that
branch is dominated by overlapping the same energy, or by free additional
energy, with no larger clocks. Thus it does not improve the optimal objective
beyond the specified synchronization model.

## Why the search is complete

Take a feasible physical schedule and divide it at route nodes and regulatory
activities. Initially allow every continuous driving increment up to its
resource limits. Its breaks, rests, customer visits and charging choices then
follow the affine extensions above. A regulatory activity at a station before charging can be placed at the
end of its incoming leg, before visiting the station. A regulatory activity
after customer service can be placed at the start of the outgoing leg. A zero
driving piece handles an activity at an endpoint. No station-to-dull start arc
is needed.

The following exchange argument permits retaining only zero and pointwise g.
Inside an expanded road leg there are no customer services or charging nodes.
Starting from any one feasible resource vector, direct driving to position g
respects all its clock windows. If an original continuation interrupts earlier
at a positive position x<g, inspect that continuation just before g and before
any event situated exactly at g:

* If it takes a daily rest before g, replace all interruptions before g by one
  rest at g. Paid time is no larger; after that rest all four clocks are zero,
  no larger than in the original continuation. SOC and position agree.
* Otherwise, replace its breaks before g by one break at g. Paid time and
  elapsed time since rest are no larger; daily driving is unchanged and both
  break clocks become zero. The daily windows therefore remain feasible.

Continue with the original suffix, preserving any event originally at g and
its synchronization type. Nothing moves across a service or charging node.
When there was no original event exactly at g, intervening driving had already
consumed the old synchronization window; the new extra availability cannot
hurt, since an unsynchronized charging branch remains available. This includes
overnight-disabled cases. Immediate interruptions are retained explicitly.
Repeating the exchange gives a no-worse representative using zero or g at
every drive extension. Thus the restriction preserves an optimum, although it
does not retain every dominated physical prefix. The argument is pointwise in
the **joint** resources; taking separate minimum clocks would not be valid.

Extra waiting outside charging can be removed without harming feasibility:
there are no time windows or time-dependent data. Longer breaks/rests are only
needed to contain charging; the charging extension includes that duration.
Likewise, any unused free charging capacity can be filled without increasing
time or clocks. Therefore an optimum has a representative in this search.

Conversely, an extension maps a jointly feasible prefix to physically feasible
prefixes: driver windows, energy bounds, service order and route position are
enforced. Convex combinations only interpolate continuous decisions along the
same discrete history. Backward witness reconstruction recovers one such
decision sequence, which is independently replayed before a result is accepted.

## Safe dominance

Compare labels only at the same node, activity state and synchronization kind.
A covers B if **each vertex of B** is dominated by a convex combination of
vertices of the **same A**. The combination must have exactly the same remaining
driving, no greater time or driver clocks, and at least as much reserved SOC.
A linear program tests this joint condition; its solution is checked again.

The set consisting of A plus the dominance cone is convex. Coverage of every
B vertex therefore covers all of B, not just its endpoints. Smaller clocks,
earlier time and more energy at the same position can reproduce a dominated
state's continuation, using no more charging time and preserving synchronization
availability. Removing B is safe; the exchange above gives a canonical
representative of the reproduced continuation when needed. Coverage by different unrelated labels is
deliberately not used as a proof.

At an intermediate state with strictly positive remaining driving throughout
the polytope, its current synchronization flag may be forgotten: charging
requires positive driving first, which consumes that window. A later break or
rest supplies its own flag. Flags on remaining=0 faces and original station
nodes are retained. This enables dominance across redundant interruption
histories without removing a usable charging opportunity.

## Lower bounds and termination

At a label let D be remaining driving and S remaining service. The minimum of
`time+D`, plus S, is unavoidable. Necessary numbers of future rests R and total
regulatory interruptions K follow from the 9/13-hour daily and 4.5/6-hour break
limits. For example, `R >= ceil(min(driving_since_rest+D)/9)-1`; analogous
inequalities apply to the other clocks. The minimums are taken over the joint
polytope; separate optimistic bounds may safely be combined as lower bounds.

Let `Bcount=max(0,K-R)`. Future regulatory duration is at least
`11*R + .75*Bcount`. Let Q be a lower bound on required future physical charging
hours, obtained from the remaining energy deficit divided by power. One rest
can provide at most `a=min(11,battery/power)` free charging hours, or zero when
overnight synchronization is disabled; one break can provide at most
`b=min(.75,battery/power)`. Let c be an optimistic allowance for an already-paid,
still-unused interruption window. A stopped-time lower bound is

```text
11*R + .75*Bcount + max(0, Q - c - a*R - b*Bcount).
```

This does not assume that the schedule uses only the minimum number of stops.
For arbitrary actual counts r and n, adding a break increases paid time by .75
and free charging by at most b<=.75. Replacing a break by a rest increases time
by 10.25 and free charging by at most a-b<=10.25. Thus the relaxed expression is
nondecreasing as counts increase from r=R, n=max(0,K-R). Minimizing over all
allowed counts gives the stated bound. In particular, an eleven-hour rest is
not treated as an opportunity to charge eleven hours of energy into a small
battery. Station position and other restrictions are relaxed, so the bound
remains optimistic. It is added to unavoidable driving and service.

A validated functional schedule supplies an optional upper
bound. Labels whose lower bound cannot improve it are discarded. Every cycle
contains a positive break/rest; the finite 168-hour horizon bounds their count.
The fixed route has finitely many nodes, and each history has finitely many
polyhedral pieces. Thus the untruncated search terminates. Exhausting the search
certifies the incumbent; a time limit leaves an explicit lower bound and gap.

These are exact-arithmetic algorithm arguments. The implementation uses
double-precision geometry/LP, as ordinary optimization software does, and reports
a nominal objective tolerance of `1e-6` hours. This is numerical certification,
not an interval-arithmetic or rational-arithmetic proof. Convex hulls use an
invertible rescaling within the retained affine span to improve conditioning;
points are not randomly perturbed and facets are not relaxed.

If Qhull cannot construct a hull, the solver retains **every input point** and
uses **every pair** as a possible clipping edge. This is a redundant, exact
V-representation fallback, not an approximation. Every true hull edge is among
these pairs, so every new intersection vertex is retained. Extra intersections
on diagonals lie within the same convex hull and halfspace, and cannot enlarge
the feasible set. Reduction may therefore keep unnecessary points without
losing any feasible choice. `solver_details.convex_hull_fallbacks` and
`maximum_hull_fallback_points` report its use. Other unhandled geometry errors
still fail the run rather than claim a certificate.

## Validation and interpretation

`optimality_proven=true` means the exact search completed to its numerical
tolerance. `incumbent_source="functional"` merely identifies where the
winning schedule originated; the exact search independently supplies its bound.
A timeout has `optimality_proven=false`, retains any validated incumbent, and
reports `best_bound_hours` and `optimality_gap_hours`.

Tests include the actual unsupported charging interval, interior choices missed
by the three-point fallback, convex witness reconstruction, correlated dominance,
known regulatory optima and an independent exhaustive whole-route LP oracle.
The oracle enumerates all break patterns under a validated cost bound on small
routes whose interruption budget excludes daily rests. It uses no production
labels, hull operations, dominance or lower-bound logic. Agreement is validation,
not a replacement for the completeness arguments above.

The archive contains the [initial charging derivation](../../../docs/archive/exact_labeling_design.md)
and the [43-route validation study](../../../docs/archive/exact_labeling_validation.md).
See the [functional labeling guide](../functional/README.md) for the default
algorithm and its station-section conditions.
