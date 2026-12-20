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
  window is at most two hours. An endpoint whose comparison is `inconclusive`
  with an undefined relative interval (its noise interval reaches zero) does
  not meet the time rule, so the attempt is `ineligible` and counts as a failed
  attempt; the thresholds are unchanged. Peak RSS is the batch process's
  `VmHWM`, which includes the loaded reference and verification buffers
  ([workers](workers.md#measurement-and-diagnostics)).
- `fixed-pair-discovery/v1`: 5 to 1000 declared pairs, receipts and comparison
  without acceptance, within a one-hour window.

Every design is one sample per fresh process with no warm-up, AB/BA by pair, and
no extra rounds, replacement or outlier removal. The runner refuses a declaration
whose worst case exceeds its window, before anything starts. The worst case is
`timeout_ms` plus a 100 ms harness margin for each process (both sides of every
pair and endpoint), plus a 60 s margin for the session: the harness's own
request, spawn, polling and record work, and its identity, asset-digest, run
record and comparison work, lie outside every worker's timeout. It writes `register.json`, with the
declaration and its digests, and `experiment.json` before the first worker
process, with each endpoint in the shape the harness records (omitted optional
fields filled with their defaults). It then runs the harness and, at the
window's end or on SIGTERM, stops the harness and kills every worker process
group it started. It also measures the output directory every second and stops
the harness the same way once the evidence exceeds the 2 GiB session cap.
SIGTERM is held while that stop runs, so a second SIGTERM
cannot interrupt it and leave the harness stopped with its groups alive; one
arriving then ends the runner with status 143 once every group is killed. `result.json` carries the comparison and the receipts
in the workspace helper's evidence shape: `frozen_register`,
`fixed_pair_design` (the retained runs are exactly the frozen AB/BA sequence)
and `bit_identity` per endpoint, from the `diagnostics.decode_output` digest of
every batch on both sides. An endpoint without a digest in every batch has no
receipt. `incomplete_batches` counts, per side and endpoint, each harness status
other than `ok`, with both sides always present; it is the record the helper
reads as `evidence["incomplete_batches"]`. `headline_verified_differences`
lists each endpoint whose sides both carry `decode_output` records but report
different `headline_verified` values, with each side's distinct values (an
absent value as `null`): one side's headline `decode` succeeded where the
other's was refused, which bit identity of the measured outputs does not show.
It is a report for the caller's retirement test and decides no disposition.
The reasons name a timed-out side apart from a side whose batches failed,
crashed or were otherwise invalid. The
disposition is `eligible_for_review`, `ineligible` (a failed attempt: differing
output, a candidate-side incomplete batch, the time or memory rule not met, or
an undefined interval), `blocked` (not an attempt: missing or invalid evidence,
a baseline-side incomplete batch, which invalidates the session, expired
window, evidence over 2 GiB during or after the run) or `diagnostic`. The
attempt number, `baseline_main_before_retirement`, the retirement test and
review remain the caller's. `scripts/fixed_pair.py assess OUT` re-derives the result
from a retained directory. The closed classic forward-5/3 wrappers keep their
own schemas.

`scripts/retirement_register.py` binds a committed frozen register to one
testdata artefacts root. The committed declaration names each asset by its
store-relative path, so it carries no machine path. `declare --testdata ROOT
OUT` refuses any store file whose SHA-256 differs from the frozen identity and
writes the runnable declaration; `verify OUT` checks that a retained run froze
exactly the committed register. The
[engine-route retirement register](engine-route-retirement.md) is the first and
the default; `--register` selects another: the
[R11 retirement register](engine-route-p5-retirement.md) or the
[HT retirement register](engine-route-p6-retirement.md).
