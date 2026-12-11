# Conservative timing comparisons

The later [finite scheduling study](classic-parallel-execution-results.md)
rejected its selected 4W policy at fixed confirmation and retained the original
W-batch scheduler. Its complete internal, resource and encode-only external
evidence is separate from the historical results and scopes below.

Compare completed runs only. Schema, protocol, case coverage/order, input and
reference digests/provenance, semantic settings, output geometry, thread budgets,
machine/environment and harness binary identity must match. Worker implementation,
source revision, executable and dependency hashes may differ: those are the
baseline/candidate treatment. Diagnostic runs are excluded. A changed requested
lossy rate point is a different workload, not an ordinary timing comparison.

Each fresh-process batch contributes its mean of measured in-memory repeats.
Within-process samples are retained but are not counted as independent trials.
`pair` keeps matching cases adjacent and alternates baseline/candidate order by
round (AB/BA). It records the shared pair identity and execution ordering. Pairing
reduces simple order drift; inference still uses conservative independent means.

For each side, compute a two-sided 99.5% Student t interval over independent batch
means, using upward-rounded critical values and conservative degrees-of-freedom
buckets. Bonferroni gives at least 99% joint marginal coverage under the model.
Positive bounds give the relative ratio interval `[candidate_low/baseline_high -
1, candidate_high/baseline_low - 1]`. Bounds reaching zero are inconclusive. This
is a per-case model-based interval, with no simultaneous family-wide guarantee,
no outlier removal and no claim that batch independence or normality is universal.
Calibration is required for each consequential deployment of the method.

With practical threshold `t`, a whole interval below `-t` is improved; above `t`
is regressed; wholly inside `[-t,t]` is equivalent; all other intervals are
inconclusive. Five percent is a configurable starting threshold, not a measured
universal noise floor. An unchanged build can remain inconclusive under load.

Failed, crashed, timed-out or invalid batches invalidate that case. Unsupported or unattainable-rate
coverage is not comparable. No successful subset can yield a whole-run speedup.
Overall precedence is invalid, not comparable, regressed, inconclusive, improved,
equivalent. Improvement therefore requires all cases to be equivalent or improved
and at least one improved. Cases are shown by actionable verdict and descending
absolute effect; raw run ordering is unchanged.

Reports call this a **timing verdict**. They also expose mean/range output bytes,
encoded bits per spatial pixel (encode only), aggregate exactness/MSE/PSNR and
observed peak process RSS with observation count. Lossy timing improvements do
not by themselves establish a better rate/distortion trade-off. Static HTML
escapes all dynamic strings and makes no network requests.

[Prospective precision investigation](paired-precision.md) documents a test-only
pair-aware candidate and its calibration requirements; the current method and
protocol remain unchanged.

The bounded [identical-binary precision feasibility study](precision-feasibility-results.md)
retains eighteen real-workload sessions with the unchanged comparator. Its
planning findings do not change the estimator, thresholds or candidate gates.

The [finite forward-5/3 contract](classic-forward53-panels.md#finite-confirmation-closed-before-launch)
adds offline fixed 40/160-pair wrappers around this unchanged owner comparator.
Its candidate decision is separate from the legacy +/-5% timing verdict:
directional critical upper bound at most +1%; sole primary upper strictly below
−5% with at least 10 ms mean saving. Both-way A/A centring is not a candidate
acceptance condition. Fixed counts and conservative degrees-of-freedom buckets
remain unchanged within each route; incomplete blocks never enter inference.
The one finite attempt was declined before launch and supplies no candidate
performance measurements.

## Fixed-pair protocols

`scripts/fixed_pair.py run --benchmark HARNESS PROTOCOL BASELINE CANDIDATE OUT`
runs a declared fixed-pair protocol through the unchanged `pair` command and
comparator. A declaration (`emuella-fixed-pair-protocol/v1`) names the protocol,
its endpoint register (one benchmark case per endpoint), the per-process
`timeout_ms`, a `max_observation_seconds` window and one registered acceptance:

- `route-retirement-policy/v1`: workspace decision 0007. The declaration restates
  20 pairs, `time_upper_bound` 0.05 and `rss_percent` 110 exactly. On every
  endpoint the 99% upper bound must be at most +5%, the candidate's peak RSS at
  most 110% of the baseline's (integer arithmetic) with RSS observed in all 20
  fresh processes per side, and the outputs bit-identical. The observation
  window is at most two hours.
- `fixed-pair-discovery/v1`: 5 to 1000 declared pairs, receipts and comparison
  without acceptance, within a one-hour window.

Every design is one sample per fresh process with no warm-up, AB/BA by pair, and
no extra rounds, replacement or outlier removal. The runner refuses a declaration
whose worst case, `timeout_ms` for both sides of every pair and endpoint, exceeds
its window, before anything starts. It writes `register.json`, with the
declaration and its digests, and `experiment.json` before the first worker
process, with each endpoint in the shape the harness records (omitted optional
fields filled with their defaults). It then runs the harness and, at the
window's end or on SIGTERM, stops the harness and kills every worker process
group it started. SIGTERM is held while that stop runs, so a second SIGTERM
cannot interrupt it and leave the harness stopped with its groups alive; one
arriving then ends the runner with status 143 once every group is killed. `result.json` carries the comparison and the receipts
in the workspace helper's evidence shape: `frozen_register`,
`fixed_pair_design` (the retained runs are exactly the frozen AB/BA sequence)
and `bit_identity` per endpoint, from the `diagnostics.decode_output` digest of
every batch on both sides. An endpoint without a digest in every batch has no
receipt. The disposition is `eligible_for_review`, `ineligible`, `blocked`
(missing or invalid evidence, expired window, evidence over 2 GiB) or
`diagnostic`. `baseline_main_before_retirement`, the retirement test and review
remain the caller's. `scripts/fixed_pair.py assess OUT` re-derives the result
from a retained directory. The closed classic forward-5/3 wrappers keep their
own schemas.
