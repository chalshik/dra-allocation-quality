# Batches

A batch is one job list run by one binary into `runs/<batch>/`. The name ends with the date it ran. Batch names follow the order in which the experiments were planned; numbers missing here (R0, R3, R4) belong to exploratory or planned batches that the paper does not use. A job list's first line names the generator that wrote it, so the copies (R6a, R6k, R6c, KT2rc, R16) carry the header of the list they copy.
Every run in every batch below is valid (`checks.csv`). `python3 -m analysis.paper_v2` reads all of them
and prints every number the paper uses; the modules below print each batch's own contrasts.

Builds (sha256 prefix, from each batch's `build.txt`):

- `93dfa000`: drasim with BalancedAllocation as in kube-scheduler v1.37.3. Built from the same source as
  `af6fe0fb` minus the `-mempodscale` flag.
- `af6fe0fb` (R7): adds `-mempodscale` and is otherwise run-for-run identical to `93dfa000`.
- `10e46b90` (R12): adds five output columns and the `lexpack`/`lexpackall` node policies.
- `a480943e` (R13): adds the `-queue` mode and its columns.
- `085e79a5`, `e91458bb`: earlier builds that computed BalancedAllocation with an older formula (now
  `-balanced legacy`). Their batches are kept only as the reference for the v1.38 check.
- `b84638f3`: the `085e79a5` source built against Kubernetes v1.38.0-rc.0 (`tools/setup_build.sh` with
  `OVERLAY=drasim/src-k8s138`) with Go 1.27.4. That source is not shipped, so this binary cannot be
  rebuilt from this repository; the same recipe applied to `drasim/src/` gives a v1.38 build of the current source.
- `e5b9e93d` (R14): adds `-features` (the allocator's feature set: `model`, the default and what every
  earlier batch used, or `scheduler`) and `-variant`.
- `4baca51b` (R15): the source in `drasim/src/` (source tree `9eb563d3`). Adds the read-only `-q21`
  diagnostics; with it the output row and curve are unchanged.
- `8ecbcad6` (R16): the source in `drasim/src/` built against Kubernetes v1.37.4 (commit `f1f5c455`) with
  Go 1.26.6. In v1.37.4 the allocator no longer marks devices taken with admin access as in use; drasim never
  requests admin access.
- `1856d24f` (KT2): the source in `drasim/src/` with the overlay `drasim/src-k8s138/` built against Kubernetes
  v1.38.0 (commit `bc998a1c`) with Go 1.27.4. With `-features scheduler` it runs the *incubating* allocator for
  every device model, with DRAFractionalCapacityRange, DRAListTypeAttributes and DRAOptionalNodeOperations on.
- `a4716d7b`, `b7830351`: real-scheduler replay binaries (`drasim/real/build_real.sh`).

## Paper batches

Times are wall-clock on an Apple M4 with 8 workers (3 for the real-scheduler batches).

| Batch | Runs | Time | Build | Job list (generator) | Analysis | Content |
|---|---|---|---|---|---|---|
| `R6a-2026-12-05` | 1,490 | 17 min | `93dfa000` | `jobs/R6a.txt` (`make_jobs_r1.py`) | `r1`, `curves`, `loadscope`, `figures` | Core grid, seeds 2–11. Fill-up: device order × node policy × device model (E1), pod-list variants (E2), every node scored (E3), and blend(w) with w ∈ {1, 2, 10}, blend+avoid(w) with w ∈ {2, 10} and fitmost(3) on mixed, reserved and all-nodes clusters (E4). Churn at ρ 0.75 and 0.9. |
| `R6k-2026-12-05` | 210 | 8 s | `93dfa000` | `jobs/R6k.txt` (`make_jobs_kt3.py`) | `kt3` | Backfire mechanism, shared devices: tie-break rules, device-score weights ¼, ½ and 1, lexicographic score, reserved cluster, avoidance, CPU requests of CPU-only pods scaled by ¼ and ½. |
| `R6c-2026-12-05` | 70 | 5 min | `93dfa000` | `jobs/R6c.txt` (`make_jobs_r2.py`) | `r2` (paired with R6a) | Churn on mixed and all-nodes clusters, where CPU-only pods share GPU nodes. |
| `R6p-2026-12-05` | 24 | 1 s | `93dfa000` | `jobs/R6p.txt` (`make_jobs_r5b.py sim`) | `r5b` | Mixed shared cluster with every node scored (`-pct 100`), seeds 2–9, paired with R5b. |
| `R5-2026-12-05` | 40 | 34 min | `a4716d7b` | `jobs/R5.txt` (`make_jobs_r5.py`) | `r5`, `r5b` | Real kube-scheduler: default and blend(2) on mixed and reserved clusters, blend+avoid(2) on mixed; seeds 2–9. |
| `R5b-2026-12-05` | 48 | 41 min | `b7830351` | `jobs/R5b.txt` (`make_jobs_r5b.py real`) | `r5b` | Real kube-scheduler with a check of every node choice against drasim's score: default, blend(2), blend+avoid(2), adaptive sampling and every node scored; seeds 2–9. |
| `R7-2026-12-05` | 80 | 3 s | `af6fe0fb` | `jobs/R7.txt` (`make_jobs_r7.py`) | `r7` | CPU and memory requests of CPU-only pods scaled by ¼, separately and together; default vs blend(2). |
| `R8-2026-12-05` | 280 | 18 min | `93dfa000` | `jobs/R8.txt` (`make_jobs_r8.py`) | `r8`, `r9` | Churn at ρ 0.9 to 2.0; default, devcount, blend(2), blend+avoid(2). |
| `R9-2026-12-06` | 120 | 26 s | `93dfa000` | `jobs/R9.txt` (`make_jobs_r9.py`) | `r9` | Fill-up with whole devices, with MIG in the preferred order, and with the pod list that has 10 % CPU-only tasks. |
| `R13-2026-12-07` | 100 | 6 min | `a480943e` | `jobs/R13.txt` (`make_jobs_r13.py`) | `r13` | Churn with a queue of pending tasks, ρ 0.75 and 0.9, four policies; plus two R8 loss-model cells as a replication check. |
| `R12-2026-12-07` | 80 | 4 s | `10e46b90` | `jobs/R12.txt` (`make_jobs_r12.py`) | `r12` | Where CPU-only pods land (new output columns) and the lexpack/lexpack-all node policies, mixed cluster, shared devices; replicates six R6k labels. |
| `R11-2026-12-07` | 260 | 15 min | `93dfa000` | `jobs/R11.txt` (`make_jobs_r11.py`) | `r11` | Churn with durations capped at the 95th and 99.9th percentile and uncapped, ρ 0.75 and 0.9, plus a replication of two R8 cells. |
| `R14-2026-12-13` | 1,490 | 53 min | `e5b9e93d` | `jobs/R14.txt` (`make_jobs_r14.py`) | `r14` (paired with R6a) | The R6a job list with `-features scheduler`: the allocator gets the feature set, and runs the allocator variant, of a default kube-scheduler v1.37.3. Identical to R6a in all 1,490 runs. |
| `R15-2026-12-16` | 40 | 9 s | `4baca51b` | `jobs/R15.txt` (`make_jobs_r15.py`) | `r15` (paired with R6a) | Four R6a cells (mixed shared default, devcount and random; reserved shared default), seeds 2–11, with `-q21`: per lost multi-GPU task, which nodes could hold it when empty and what they lack; per arrived percent, the 8-GPU nodes with every GPU idle. Main rows identical to R6a. |
| `R16-2026-12-17` | 1,490 | 37 min | `8ecbcad6` | `jobs/R16.txt` (copy of `jobs/R6a.txt`) | `r16` (paired with R6a) | The R6a job list on Kubernetes v1.37.4. Identical to R6a in all 1,490 runs. Not used in the paper. |
| `KT2-2026-12-17` | 1,490 | 33 min | `1856d24f` | `jobs/KT2.txt` (copy of `jobs/R14.txt`) | `kt2v138` (paired with R6a) | The R14 job list (R6a with `-features scheduler`) on Kubernetes v1.38.0: the allocator features a default v1.38 kube-scheduler passes. Identical to R6a in all 1,490 runs. |
| `R10-2026-12-07` | 140 | 10 s | `93dfa000` | `jobs/R10.txt` (`make_jobs_r10.py`) | `r10` | Pod lists with 5 %, 20 % and 25 % CPU-only tasks (same GPU tasks), plus a replication of two R9 cells. |

## Version check and its reference

| Batch | Runs | Time | Build | Job list | Analysis | Content |
|---|---|---|---|---|---|---|
| `KT2rc-2026-12-05` | 1,490 | 18 min | `b84638f3` | `jobs/KT2rc.txt` | `kt2` | R1's job list on Kubernetes v1.38.0-rc.0; identical to R1 in every run. Superseded in the paper by KT2. |
| `R1-2026-12-05` | 1,490 | 18 min | `085e79a5` | `jobs/R1.txt` (`make_jobs_r1.py`) | `r1` | The R6a job list on the older BalancedAllocation formula. |
| `KT3-2026-12-05` | 210 | 11 s | `e91458bb` | `jobs/KT3.txt` (`make_jobs_kt3.py`) | `kt3` | The R6k job list on the older formula. |
| `R2-2026-12-05` | 70 | 7 min | `085e79a5` | `jobs/R2.txt` (`make_jobs_r2.py`) | `r2` | The R6c job list on the older formula. |

`python3 -m analysis.paper_v2` uses the R6 batches. With `DRA_PAPER_SET=legacy-bal` it uses R1, KT3 and
R2 instead, which shows how much the formula change moved each number.

## Reading `paper/numbers.txt`

Each line is `key = value`. A paired difference is `(mean, lower, upper, n)`: the mean over n seeds and
its 95 % interval, in percentage points of GPU capacity (fill-up) or of offered GPU-time (churn). Keys
start with the batch or the question they belong to:

| Prefix | Meaning |
|---|---|
| `D1` | device choice within a node (first fit vs other device orders) |
| `D2` | device-blind node choice: when multi-GPU demand is first lost, and lost GPU-time under churn |
| `D3` | devcount against FGD |
| `D4` | the device score scoped to pods with claims (blend) against the default |
| `D5` | pod-list variants (more multi-GPU tasks, model-constrained tasks) |
| `D6` | real kube-scheduler minus simulator, per configuration |
| `E1`–`E4` (in cell names) | the R6a cell families listed above |
| `X` | exploratory contrasts on the R6 batches |
| `KT3 K…`, `R9 B…`, `R10 …`, `R11 …`, `R12 …`, `R13 …`, `R7 …`, `R8 …` | the contrasts of that batch's module (`kt3`, `r9`, `r10`, `r11`, `r12`, `r13`, `r7`, `r8`); each module's docstrings define its rules |
| `level`, `onset` | cell means: unallocated capacity at full load, and the arrived load at which loss starts |
| `allocator placements`, `failed …`, `baselines E1 …`, `idle nodes …`, `8gpu share durcap …`, `legacy …` | `analysis.robust`: placements through the allocator, tasks turned away, all node policies' levels, idle-node counts, the 8-GPU share of offered GPU-time per duration cap (from the trace), and R1 contrasts under the older BalancedAllocation formula |

Main results and their keys:

| Paper result | Key |
|---|---|
| First fit with shared GPUs costs nothing measurable | `D1 shared default bf-ff` |
| First fit with MIG in name order costs 1.9 points | `D1 mig default ff-pref` |
| Device-blind node choice: 1.5 (shared), 3.7 (MIG), 1.0 (whole) points | `X E1 shared default-devcount`, `X E1 mig …`, `X E1 whole …` |
| Full load, shared GPUs: blend(2) 12.5 %, default 7.2 %, blend+avoid(2) 5.7 % unallocated | `level shared blend2`, `level shared default`, `level shared blendall2` |
| Backfire of blend(2) over the default, +5.27 | `D4 mixed shared blend w2-default` |
| Not a tie-break or weight artifact | `KT3 K2`, `K3`, `K3b`, `K8`, `Kw1`, `K6`, `K7` |
| Real kube-scheduler reproduces it: +5.24, +5.43, +5.35 | `real R5 blend2-default`, `R5b real blend2-default p0 (R5b)`, `… p100 (R5b)` |
| Scaling CPU-only pods' CPU by ¼ removes 3.83 points | `R7 dd(cps0.25)` |
| Churn, blend(2) minus blend+avoid(2): 4.4 to 12.7 points at ρ 0.75–1.1 | `X churn mixed shared r0.75 blend2-blendall2`, `R8 r0.9 … r1.1 blend2-blendall2` |
| Whole devices, MIG preferred order, 10 % CPU-only tasks | `R9 whole blend2-default`, `R9 migpref …`, `R9 cpu100 …` |
| Backfire against the share of CPU-only tasks | `R10 dose …` |
| Churn under other duration caps | `R11 c0.95 …`, `R11 c0.999 …`, `R11 horizon …` |
| Churn with a queue (pending time) | `R13 level …`, `R13 r0.9 default-devcount …`, `R13 verdict` |
| Where CPU-only pods land; packing tie-break | `R12 J2 …`, `R12 J3 …`, `R12 level …`, `R12 blend2-default cpupod_place_idlegpu_pct` |
| Kubernetes v1.38.0, with a default scheduler's allocator features, gives identical runs | output of `python3 -m analysis.kt2v138 KT2-2026-12-17` |
| Kubernetes v1.38.0-rc.0 gives identical runs (no longer in the paper) | output of `python3 -m analysis.kt2 KT2rc-2026-12-05` |
| A default scheduler's allocator feature set gives identical runs | output of `python3 -m analysis.r14 R14-2026-12-13` |
| Kubernetes v1.37.4 gives identical runs (not in the paper) | output of `python3 -m analysis.r16 R16-2026-12-17` |
| The early first multi-GPU loss: 8 of 10 seeds a G3-only task; other tasks from 22–46 %; idle GPUs short of CPU or memory | output of `python3 -m analysis.r15 R15-2026-12-16` (`verdict`); the CPU-vs-memory count is `analysis.r15.short_resource` |

## Commands

    python3 -m analysis.r1 R6a-2026-12-05
    python3 -m analysis.kt3 R6k-2026-12-05
    python3 -m analysis.r2 R6c-2026-12-05 R6a-2026-12-05
    python3 -m analysis.r5 R5-2026-12-05
    python3 -m analysis.r5b
    python3 -m analysis.r7 R7-2026-12-05
    python3 -m analysis.r8 R8-2026-12-05
    python3 -m analysis.r9
    python3 -m analysis.r10 R10-2026-12-07
    python3 -m analysis.r11 R11-2026-12-07
    python3 -m analysis.r12 R12-2026-12-07
    python3 -m analysis.r13 R13-2026-12-07
    python3 -m analysis.kt2 KT2rc-2026-12-05
    python3 -m analysis.r14 R14-2026-12-13
    python3 -m analysis.r15 R15-2026-12-16
    python3 -m analysis.r16 R16-2026-12-17
    python3 -m analysis.kt2v138 KT2-2026-12-17
    python3 -m analysis.loadscope R6a-2026-12-05 E4mixed_shared_blend_ff_w2 E4mixed_shared_default_ff_w1

`jobs/R0c.txt` is not a batch here. It is the job list of an earlier exploratory batch, which is not shipped;
`tools/make_jobs_r1.py` reads it to generate the R1 and R6a lists.
