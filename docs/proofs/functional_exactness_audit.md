# Exactness investigation, 9 December 2026

> **Historical station layout.** The numerical checks and examples below use
> per-leg placement. For fixed spacing from the origin, consecutive stations
> are exactly one spacing apart. Add the service times of **all** customers
> between them when checking the elapsed-time limit. Repeat the checks on
> the new routes before using the numerical conclusions.

Follow-up: [exactness using ordinary extensions](ordinary_extension_exactness.md)
now supplies the coverage argument left open below. Under the same route
condition, ordinary extensions and dominance preserve the required alternatives,
so the manuscript no longer needs the explicit break-relocation step. This note
records the initial constructive investigation and its validation.

## Main finding

There is a useful sufficient condition on the input data, and it holds for all
43 base instances. Between each pair of consecutive charging opportunities,
let \(d\) be driving time and \(s\) the sum of customer service times. Require

\[
 d\le 4.5,\qquad d+s\le 6. \tag{G}
\]

An unsupported charging interval can then be replaced by a better or equivalent
family of schedules: move the **last break after the last daily rest** to the
station now reached. Charging can overlap this break, and the existing exact
arrival-energy selection applies. The entire continuous arrival interval is
covered; no midpoint or other sampled energy is needed.

This is a small extension of the functional method, not a change to the charging
rules. A research implementation explicitly constructs the replacement and
reconstructs its physical schedule. The earlier charging options are now confined to the counterexample scripts.

The results from the three investigation directions are:

| Direction | Result |
|---|---|
| Conditional exactness | A proof chain for the functional method when every charging step has a lossless extension; it includes common driving, provisional states, dominance and termination. |
| Input conditions | Condition (G) permits a constructive, lossless extension for the conflicting case. All 43 base instances satisfy it. All 473 planned partial-charging, overnight-enabled configurations also satisfy it; this last check examines inputs, not new solver runs. |
| Certificates for omitted choices | All 17 conflicting intervals encountered across the 43 base runs have continuation lower bounds strictly worse than the incumbent. Separately, 11 base optima have independently checkable **exact rational** certificates. |

The theorem below applies to the method **with the constructive exchange**.
It does not turn the old finite-sampling rule into a generally exact rule.
Known counterexamples to sampling remain valid outside the stated class.

## Model and scope

The argument concerns the fixed prescribed route, constant speed and energy
consumption, one common constant charging power, partial charging, overnight
synchronization enabled, zero charging-station service time, and the four
regulatory limits \((9,4.5,13,6)\) hours. A break lasts at least 0.75 h and a
daily rest at least 11 h. Charging can extend an overlapping interruption, as
in the current scalar REFs. There are no customer time windows or time-dependent
data. The route-time horizon is 168 h.

Moving a break across customer service relies on the absence of customer time
windows. The result has not been extended here to full charging, overnight
charging disabled, varying charging rates, or other regulatory systems.

The station REF is applied at every charging opportunity where future charging
may be needed, including the zero-charge alternative. Consequently its outgoing
driving-resource functions are constant. Copying an unnormalized incoming
family through a station would invalidate the particular slope-history argument
below. The existing partial implementation uses this normalization. Its shortcut
for a family already carrying enough energy to finish is harmless: no later
charging decision is needed for that family.

## 1. Why the conflicting slopes arise

Write the four regulatory resources as \(D_R,D_B,E_R,E_B\). On an affine
arrival-energy interval their slopes belong to \(\{0,\rho\}\).

**Lemma 1.** Between consecutive station extensions,

\[
 \beta^{E_R}\ge \beta^r\quad\text{for every regulatory resource }r,
 \qquad \beta^{D_B}\le\beta^{E_B}. \tag{1}
\]

**Proof.** Immediately after a station extension the driving slopes are zero.
The two elapsed slopes are ordered, with the break-related slope no larger than
the rest-related slope. Starting a leg, driving and service preserve slopes.
A modified break assigns the same residual-driving function to \(D_B,E_B\);
its slope cannot exceed the largest incoming regulatory slope, hence cannot
exceed \(\beta^{E_R}\). A modified rest assigns the same residual-driving
function to all four resources. These observations prove both inequalities by
induction. They also cover the initial scalar label. At a breakpoint, split the
interval before applying the argument. The station selection preserves the
induction assumptions: fixed incoming energy gives constant driving resources;
the variable incoming branch is used only when both driving resources were
already constant. Elapsed slopes either remain ordered or are reset. □

**Lemma 2.** A failure of the charging compatibility condition can only have

\[
 \beta^{D_R}=\rho,\qquad \beta^{E_B}=0,
 \qquad\text{no overlapping interruption at the current station}. \tag{2}
\]

Its history contains a daily rest followed by a break since the preceding
station extension.

**Proof.** With rest overlap both elapsed resources are reset. With break overlap
only \(E_R\) remains to compare, and (1) gives compatibility. Without overlap,
\(E_R\) still satisfies the condition and \(D_B\) cannot violate it against
\(E_B\). Thus (2) is the only remaining possibility. The station extension
started with constant \(D_R\); only a subsequent modified rest can give it a
positive slope. Immediately after the last such rest, \(D_R\) and \(E_B\)
are identical functions. Their current different slopes require a later break.
Rewinding does not cross charging or service, so the order of these physical
interruptions agrees with their order in the history. □

The conclusion is not that conflicts cannot occur on dense networks. They do:
17 intervals were encountered on 11 of the base routes. It identifies the
particular schedule pattern responsible for them.

## 2. A constructive extension under condition (G)

**Lemma 3 (postponing the last break).** Consider a feasible arrival at a station
whose history, since the preceding charging opportunity, includes a daily rest
followed by at least one break. If (G) holds for this gap, moving the last of
those breaks to the current station gives another feasible arrival with

\[
 (T,D_R,D_B,E_R,E_B,x)
 \longmapsto (T,D_R,0,E_R,0,x). \tag{3}
\]

The new break is available for charging overlap.

**Proof.** Leave all other activities in place. Remove the last break from its
old position and insert it immediately before charging at the current station.
There is an earlier reset of both break-related resources within this same gap:
either the last daily rest or another break following that rest. The driving
and service after that reset and before the station are bounded by the driving
and service of the entire gap. Therefore omitting the moved break cannot violate
the 4.5-hour driving limit or the 6-hour elapsed limit before a break.

Daily driving is unchanged. Elapsed time since the daily rest is reduced by
0.75 h between the old and new break positions, and restored to its old value
after the new break. It therefore stays feasible, including during the break
at the station. Energy and route position are unchanged. Service is performed
earlier between the two positions, which is allowed without customer time
windows. At the station the break resets \(D_B,E_B\); total time and \(E_R\)
are the same as before the move. No charging lies inside the gap, so the moved
break had no charging overlap that could be lost. □

Only the **last** break is moved. Removing several breaks and replacing them
by one could reduce a label's already accumulated time. That would require a
different search-bound argument. Keeping earlier breaks makes (3) preserve
prefix time exactly and works even when several breaks follow the last rest.

**Corollary 3a (lossless charging extension).** On a conflicting affine interval
\([L,U]\), apply (3) pointwise and then the existing analytic selection with
break overlap \(h=0.75\). This retains a departure that dominates every
departure from the original interval, possibly with additional free energy.

**Proof.** The relocated family has the same time, \(D_R\), \(E_R\), and
arrival energy, while \(D_B,E_B\) are zero. For the same charging amount,
the new available overlap weakly reduces extra time and all non-reset elapsed
resources. Both reset resources remain zero. If the battery has unused free
charging capacity, filling it cannot hurt under partial charging.

Only \(E_R\) is now non-reset, and (1) gives
\(\beta^{E_R}\ge\beta^{D_R}\). Thus the analytic station proposition applies
to the whole interval. In the conflicting case \(\beta^{D_R}=\rho\), it can
select \(L\), including for the full-battery departure. This is a joint resource
minimum, not independent minima taken from different schedules. □

The replacement still uses one battery-energy argument. Its resources in (3)
have the same functional form as before, and the resulting charged functions
again have constant driving resources. There is no new continuous parameter.

For a provable algorithm, **generate the replacement explicitly**. Merely
discarding the original family in the hope that another search history supplies
the postponed break would need an additional coverage argument. The research
`relocate` variant constructs (3), performs the analytic charge, and records how
to move the physical break during reconstruction.

### A simple parameter check for the paper's instance generator

The station-placement rule gives a useful a priori version of (G). With spacing
\(d_{\rm CS}\) km and speed \(v\), a customer leg with one station places it
at the midpoint; a longer leg places stations every \(d_{\rm CS}/v\) driving
hours. The first and last station are therefore at most \(d_{\rm CS}/v\)
hours from the adjacent customer. A gap across a customer has at most
\(2d_{\rm CS}/v\) driving and contains just that customer's service. Hence

\[
 2d_{\rm CS}/v\le4.5,\qquad
 2d_{\rm CS}/v+s_{\max}\le6 \tag{G'}
\]

is sufficient. In the current paper plans, \(d_{\rm CS}\le100\) km and
\(v=60\) km/h. The largest service in the 43 input files is exactly
\(s_{\max}=0.4938\) h. Thus the two upper bounds in (G') are
**3.333333 h** and **3.827133 h**, respectively. Both are below
the regulatory limits. This supplies an argument from the generator and input
parameters, in addition to enumerating and checking the individual gaps.

## 3. Completing the exactness argument

The charging argument alone is insufficient. The following steps explain the
other reductions needed for the exact-arithmetic algorithm.

### 3.1 Canonical interruption locations on a road leg

From a feasible physical vector, let \(g\) be the smaller of the remaining leg
length and the slack of every regulatory resource. Direct driving to \(g\)
is feasible. There is no service or charging inside the expanded leg.

Consider a feasible continuation that interrupts before reaching \(g\),
stopping this comparison before service or charging at the next route node.
If it takes a daily rest before or at \(g\), replace the interruptions up to
that position by one daily rest at \(g\). If there is no daily rest there,
replace those breaks by one break at \(g\). Paid time cannot increase. After
a rest all four regulatory resources are zero. After a break the break-related
resources are zero, daily driving is unchanged, and elapsed time since rest is
no larger than in the original continuation at this position. All windows are
respected. At a station endpoint a rest also offers at least as much charging
overlap as a break, under the overnight-enabled model.

Repeat this exchange as the route proceeds. Thus it is sufficient to interrupt
at a first binding limit or at a route-node boundary. An interruption immediately
after station charging can instead precede that charging, with at least as good
an overlap and resource vector. The incoming leg represents this choice, so a
station-to-dull start arc is not needed. Customer-boundary interruptions are
available through the incoming leg before service or a zero drive from fit to dull after service. Zero driving also handles coincident nodes and binding limits.

### 3.2 Common driving and provisional resource vectors

For a represented energy value, let \(c\) be its current regulatory vector and
\(\sigma\) the uninterrupted driving suffix available for placing the next
interruption. The useful invariant is

\[
 0\le c_r-\sigma\le \ell_r\quad(r=D_R,D_B,E_R,E_B),\qquad \sigma\ge0. \tag{4}
\]

The physical prefix is feasible at the beginning of that suffix. Driving from
there to the common position may still be provisional. At a route node with
positive service, or after a charging extension, the implementation can use the
current feasible point as a new anchor and set \(\sigma=0\). This is safe even
for a zero-charge transition; the stored suffix need not be the longest possible
physical uninterrupted stretch.

Driving adds the same amount to \(c\) and \(\sigma\), preserving (4). A modified
rest sets every regulatory resource and \(\sigma\) to the residual driving.
A modified break does the same for the break-related pair; its placement tests
ensure that the other two resources, after subtracting the residual, are within
their windows, including the break duration. Visits and charge-window clipping
establish a feasible new anchor whenever the suffix is reset. These prove (4)
by induction.

For a common position \(p\), define

\[
 \omega=\max\{0,\max_r(c_r-\ell_r)\}.
\]

The point \(p-\omega\) is exactly the first binding regulatory position within
the available suffix, or \(p\) itself if no limit binds before it. The guard
\(\omega\le\sigma\) prevents crossing an earlier activity. The other placement
tests ensure that the chosen interruption fits there. Resetting and re-driving
\(\omega\) gives precisely the modified REF.

Because the functions are nondecreasing, the common increment chosen at the
lower energy endpoint reaches at least the pointwise first binding position
for every other represented energy, without passing the next route node.
Consequently the modified interruption places each energy's canonical event
at its own correct position. If several interruptions are needed before the
common position, subsequent zero/common drives and modified interruptions
insert them in order. A feasible visit can occur only once the remaining leg
length is zero and all physical windows, including service, hold.

This establishes representation of the canonical choices from Section 3.1.
**Do not clip provisional intermediate vectors at all regulatory upper
windows:** an excess is precisely what tells the modified REF where to place
the interruption. Battery and route-horizon checks still apply. The production
code makes this distinction; it should remain explicit in the manuscript.

### 3.3 Dominance, including provisional states

The dominance test compares schedules at the same common position and activity
state, with the same synchronization flag. For every energy in label C it
selects a schedule in A with at least that energy, no larger time or regulatory
resources, and \(\sigma_A\ge\sigma_C\).

To see why this also works for provisional vectors, compare both prefixes at
the start of **C's** available driving suffix, \(p-\sigma_C\). This point lies
inside A's suffix. By (4),

\[
 0\le c_A-\sigma_C\le c_C-\sigma_C\le\ell.
\]

Thus A has a feasible physical prefix at this same point with no larger
resources or time and at least as much energy. It can reproduce the driving
and interruptions used to repair C's suffix and then C's future continuation,
with no more charging. Sections 3.1–3.2 supply a canonical representative when
that reproduced continuation does not itself use the preferred locations.

If C has a usable current overlap, its relevant reset resources and suffix
are zero. Resource dominance and (4) force the corresponding resources and
suffix in A to be zero too. Together with the matching flag this preserves
that overlap. A flag by itself is not being mistaken for an available overlap.

All comparisons are joint comparisons with one schedule in A. They do not
combine independent resource minima. Splitting at all function breakpoints
and at the change in \(\max\{s,\underline S_A\}\) makes checking endpoints
sufficient, because the compared differences are affine on every such interval.

### 3.4 Conditional exactness theorem

**Theorem.** In exact arithmetic, the untruncated functional search is exact
for the stated model if each charging interval is handled either by the analytic
joint-minimum selection, by an exact representation of all remaining choices,
or by a proved dominating replacement that is explicitly generated. This uses
the physical placement/window checks and the dominance test just justified.
In particular, replacing conflicting intervals by (3) gives an exact functional
algorithm on instances satisfying (G).

**Proof.** Sections 3.1–3.2 preserve a representative of every potentially
optimal noncharging continuation. The station choices in the premise preserve
a joint dominating continuation, so induction over the station visits preserves
an optimum. Lemmas 1–3 establish the premise under (G). Dominance is safe by
Section 3.3. Every retained completed schedule has a feasible physical
reconstruction.

Each cycle contains a break or rest and adds at least 0.75 h. The 168 h horizon
therefore bounds their number. There are finitely many route nodes and finitely
many affine pieces produced per extension. The additional station exchange
preserves prefix time and occurs only at a forward station transition, so it
introduces no zero-cost cycle. Hence the untruncated search is finite.

Current route time plus unavoidable remaining driving and service is a valid
lower bound. All ordinary future extensions add nonnegative time, and (3)
preserves already accumulated time. The first completed destination selected
by this bound therefore has minimum duration. □

This is a theorem about the specified exact-arithmetic procedure. The Python
implementation uses floating comparisons and tolerances, including rounded
remaining-position buckets. Its tests and comparisons are numerical validation
of that implementation. They are not a rational certificate for every search
decision. The separate certificates below avoid that issue for 11 instances.

## 4. Certifying omitted intervals by a lower bound

Let \(D,V\) be remaining driving and service, \(x\) current physical battery
energy, and \((T,D_R,D_B,E_R,E_B)\) a feasible current vector at a route node.
Necessary numbers of future daily rests and total interruptions are

\[
 R=\max\{0,\lceil(D_R+D)/9\rceil-1,\lceil(E_R+D+V)/13\rceil-1\},
\]
\[
 K=\max\{0,\lceil(D_B+D)/4.5\rceil-1,\lceil(E_B+D+V)/6\rceil-1\},
 \qquad N=\max\{0,K-R\}.
\]

With energy consumption \(\epsilon\) per driving hour and charging power
\(P=1/\rho\), put

\[
 Q=\max\{0,(\epsilon D-x)/P\},\quad
 a=\min\{11,B/P\},\quad b=\min\{0.75,B/P\},\quad c=\min\{h,B/P\}.
\]

Here \(h\) is an already-paid overlap available at the current station,
otherwise zero. A valid continuation lower bound is

\[
 \mathcal L=T+D+V+11R+0.75N+
             \max\{0,Q-c-aR-bN\}. \tag{5}
\]

**Proof.** The four regulatory limits imply the interruption counts. At a
stationary interruption no more than one battery can be filled, so its free
charging time is bounded by \(a\) or \(b\). All physical charging beyond the
available overlap contributes additional route time, including charging that
extends a break/rest. This proves the expression for any actual stop counts.
Adding a break costs 0.75 h and adds at most 0.75 h of free charging. Replacing
a break by a rest costs 10.25 h and adds at most 10.25 h of free charging.
Adding a further rest costs 11 h and adds at most 11 h of free charging.
Thus minimizing over all counts satisfying \(r\ge R\), \(r+n\ge K\) gives
\(r=R,n=N\); additional stops cannot improve the relaxed bound. Station
locations and several feasibility restrictions were relaxed, so the bound
remains optimistic. □

On an affine incoming interval with time slope \(\rho\), (5) is nondecreasing
in arrival energy. The required stop counts are nondecreasing. For fixed
counts, time rises at rate \(\rho\), while required charging falls at a rate
of at most \(\rho\); the sum cannot decrease. The same stop-count monotonicity
handles the jumps. Therefore evaluating (5) at the lower endpoint bounds the
**entire continuous family**, not just the three sampled points.

All 17 encountered conflicting intervals have this bound worse than the saved
incumbent. The smallest margin is **0.581111 h, about 34.87 minutes**, after
deliberately optimistic numerical buffers. The largest is 9.827739 h. No
continuation through any of those families can improve the incumbent under
this audit. The buffers are a numerical robustness check, not a proved
interval-arithmetic enclosure of all prior floating operations.

A general certificate using these bounds must audit the whole relevant search:
when a family is omitted, every one of its continuations must be bounded.
Bounds for retained labels alone, or checking only the final schedule, would
not suffice. An unbounded or unresolved omission is reported as such.

## 5. Independent exact rational certificates

At the origin, (5) matches the saved optimum on 11 base instances, including
both small instances that originally triggered the unsupported charging case.
For each one, a separate verifier does the following:

1. Reads travel times and service durations as exact fractions from their
   original decimal input strings, and recreates the station positions exactly.
2. Computes (5) using exact rational arithmetic, including the ceilings.
3. Uses the saved physical activity order to formulate a feasibility LP.
   Driving amounts and charging amounts remain continuous. Charging and service
   are anchored to their actual route positions. Every battery and regulatory
   window is imposed. Total duration is fixed to the rational lower bound.
4. Uses an ordinary numerical LP only to suggest a basis, solves that basis in
   rational arithmetic, and checks **every** constraint exactly.

A rational feasible schedule attaining a rational lower bound proves the
optimum for those exact input decimals. The verifier does not use functional
dominance, common driving, charging samples, or the polyhedral solver's optimality
flag. A perturbation of just \(10^{-12}\) h in a certified drive is rejected by
the exact checker when it violates a route equality.

The 11 instances are:

- `med_cl2_cu2_Unbalanced`, `med_cl3_cu4_Balanced`, `med_cl3_cu4_Unbalanced`;
- `short_cl2_cu3_Balanced`, `short_cl2_cu4_Balanced`, `short_cl2_cu4_Unbalanced`;
- `short_cl3_cu10_Balanced`, `short_cl3_cu12_Balanced`, `short_cl3_cu12_Unbalanced`;
- `short_cl3_cu4_Unbalanced`, `short_cl3_cu5_Balanced`.

The other 32 do not attain this elementary root bound. That says the bound is
too weak, not that their schedules are suboptimal. Their earlier independent
exact-search results remain numerical certificates; the theorem and the new
exchange tests give a separate algorithmic justification for the applicable
instance class.

## 6. Validation and artifacts

The final constructive `relocate` implementation completed all 43 base runs,
matched every archived objective exactly as a Python float, and independently
replayed every resulting physical schedule. It used **zero sampling fallbacks**.
The 17 exchanges all involved one post-rest break. A targeted test additionally
forces reconstruction with two post-rest breaks and checks that only the last
one moves and prefix time is unchanged.

The 1,609 gaps checked on the base routes have maximum driving time
**1.9735892141 h** and maximum driving plus service **2.4514945461 h**.
Checking the planned partial/overnight configurations at spacings 40, 60, 80
and 100 km gives **473/473** satisfying (G), with maxima **3.3003278794 h**
and **3.7848278794 h**. No sensitivity solver batch was run for that input check.

In 100 additional deterministic generated routes, battery range, charging power,
consumption, driving and service were varied while enforcing (G). All 100
completed and matched the independent exact solver to its tolerance. There were
29 conflicts across 18 routes, all handled by the constructive exchange.
Numerical invariant checks covered 1,464,814 resource/energy points on the base
runs and 109,591 on the generated cases, without a failure. These are checks of
the implementation, not the proofs of the invariant or theorem.

A second set of 100 generated cases tested boundary conditions: 84 cases had
zero-length legs, three had a station gap of exactly 4.5 driving hours, and six
had a gap of exactly 6 hours including service. All 100 also completed and
matched the independent exact solver, with 17 further conflicts handled by the
exchange and 93,434 additional invariant checks. Thus **200/200** generated
cases passed, with no timeout or unreported exception.

The separate bound-only rerun also completed all 43 base instances with unchanged
objectives, discarding all 17 conflicting families by (5), without sampling.

The research files are:

- `analysis/methodology/functional_exactness_audit.py`: input conditions,
  rational lower-bound formula, conflict tracing, bound rejection and the
  constructive exchange prototype;
- `analysis/methodology/functional_exactness_stress.py`: deterministic generated
  comparisons with the independent exact solver;
- `analysis/methodology/rational_schedule_certificate.py`: independent rational
  schedule-certificate generation and verification;
- `tests/test_functional_exactness_audit.py`: exact verification, bound counts,
  exchange reconstruction, multiple-break handling and rejection outside (G).

The study wrote local outputs under `output/executions/functional_exactness_audit_20261209/`.
To replay the original traces, the audit reads
`output/executions/partial_overnight_serial_comparison_20261207/results.json`.
Use `--paper-conditions` to check the planned routes and parameters directly
from the repository without the historical execution files.

The original evidence included
`audit_relocate.json`, `stress_relocate_20261209.json`,
`stress_relocate_boundary_20261210.json`, `audit_bound.json`,
`paper_configuration_conditions.json`, and `rational_certificates/*.json`.
`report.json` consolidates and verifies these results and records hashes of the
reviewed source files.
The earlier `sample` and `structural` traces are development comparisons.
The latter only discards conflicts; use `relocate` for the constructive method
covered by the proof.

Input hashes match the archived run data after CRLF-to-LF normalization where
Windows checkout line endings differ. No numerical input values changed.

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m analysis.methodology.functional_exactness_audit --trace --mode relocate --check-invariants
.\.venv\Scripts\python.exe -m analysis.methodology.functional_exactness_audit --paper-conditions
.\.venv\Scripts\python.exe -m analysis.methodology.functional_exactness_stress --count 100 --seed 20261209 --mode relocate
.\.venv\Scripts\python.exe -m analysis.methodology.functional_exactness_stress --count 100 --seed 20261210 --mode relocate --boundary --limit 15
.\.venv\Scripts\python.exe -m analysis.methodology.rational_schedule_certificate
.\.venv\Scripts\python.exe -m analysis.methodology.rational_schedule_certificate --verify
.\.venv\Scripts\python.exe -m pytest tests/test_functional_exactness_audit.py -q
.\.venv\Scripts\python.exe -m analysis.methodology.functional_exactness_audit --report
```

## Implications for the manuscript

The clearest claim is **conditional exactness under an explicitly stated
station-gap condition**, using the constructive break-postponement extension.
The input checks establish that the condition holds for the paper's current
partial-charging, overnight-enabled configurations. The counterexamples still
explain why a general finite arrival-energy selection is insufficient outside
this class.

Before presenting that claim, Section 4.3.5 should describe (3) and its scope,
the slope result should also include \(\beta^{D_B}\le\beta^{E_B}\), and the
appendix should include the exchange and completeness arguments. Section 4.4
should explicitly distinguish physical route-node feasibility from provisional
intermediate resources. The physical meaning of the available driving suffix
should allow a safe new anchor at a station even when zero energy is charged.

These changes should be made together. Merely deleting the word “heuristic,”
or saying that no conflicting interval was used in the winning schedule, would
not express what has been established here. The manuscript has been left
unchanged during this investigation so the research claim and its required
method change can be reviewed together.
