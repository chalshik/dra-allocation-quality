# Predictions and outcomes

Before each experiment ran, we wrote down what we expected and which result would count against it. This page lists those predictions with their outcomes, including the ones that failed. At the end it lists the rules we changed after we had seen data.

The full study log is not in this repository. An earlier public version of the repository contained a copy of it in which many entries had been reworded; this page replaces that copy.

The dates come from our own commits, so they are not proof by a third party. Every prediction was committed before the output of its experiment, with two exceptions, marked below: four analyses of results we had already read, and the repeated agreement test. For the six marked †, GitHub's push log of our private working repository shows the same order.

**Reading the tables.** Values are points of GPU capacity left unallocated, or, with departures, points of the offered GPU-time lost. "A − B" above zero means A is worse. Brackets give the 95 % interval. *Resolved* means that the interval excludes 0 and the difference is at least 0.3. *Scoped* is the scoped score, blend(2); *extended* is the extended score, blend+avoid(2). Unless stated, GPUs are shared and the cluster is mixed (CPU-only pods run on the GPU nodes).

## 2026-12-05: main_grid, score_mechanism, departures

These three ran twice on the same day. The first runs used a wrong formula for one of the default scores (BalancedAllocation). After the fix we predicted the same outcomes and ran them again with the same seeds, so the second runs were not blind. The first run of main_grid was not fully blind either: we had tried the grid with seeds 1 and 12, and score_mechanism had already shown several of its comparisons on the same seeds. Every prediction below had the same outcome both times. The values are from the second runs; the first are in `results/old_formula/`.

| Prediction | Outcome | Held |
|---|---|---|
| Best fit and first fit do not differ on shared GPUs; on MIG the name order costs at least 1 point; the preferred order equals best fit | −0.05; +1.89; −0.01 | yes |
| The default starts to lose demand earlier than devcount, for all three device models | 83, 79 and 70 points of load earlier | yes |
| With departures the default loses more than devcount (reserved cluster at loads 0.75 and 0.9; MIG at 0.9) | +24.5, +24.4, +22.8 | yes |
| devcount and FGD differ by at most 0.35 in all seven settings | 0.40 in two, both on the reserved cluster | **no** |
| Scoped − default is at least +2 | +5.27 [4.90, 5.64] | yes |
| The same under three other tie-break rules | +5.31, +5.29, +5.21 | yes |
| **The same at every weight (¼, ½, 1)** | ¼: +1.42 [1.30, 1.54]; ½: +2.05; 1: +4.65 | **no** |
| Scoped − default is resolved and positive at weights 1, 2 and 10 (this rule replaced the one above; only weight 10 and MIG were still unknown) | shared +4.65, +5.27, +5.32; MIG +0.32, +0.77, +0.89 | yes |
| No penalty on the reserved cluster | −0.92 [−1.11, −0.72] | yes |
| On the reserved cluster, scoped and devcount do not differ | shared −0.10, MIG +0.26, not resolved | yes |
| Cutting the CPU requests of CPU-only pods to ¼ removes at least half of the penalty | removes 3.83 of 5.27 | yes |
| Extended is better than scoped | −6.80 | yes |
| Extended and devcount do not differ | shared −0.05; MIG +0.34 [0.26, 0.41] | **not on MIG** |
| Scoped leaves at least 3 times as many GPUs idle as the default | 399 against 81 | yes |
| At least half of the extra idle GPUs are on nodes short of CPU only | 236 of 318 | yes |
| More CPU is allocated on GPU nodes under scoped | 3.4 points less | **no**, the opposite |
| When a third of the GPU tasks name a GPU model, devcount is worse than the default | +4.10 | yes |
| Averages are within 0.3 of our earlier runs, which had no common seeds (not included; checked with the first runs) | 134 of 149 | **no** |
| With departures scoped loses less than the default, by about 16 points at load 0.75 and 11 at 0.9 | −16.30, −10.58 | yes |
| With departures, does scoped reject more tasks of one GPU or less than the default? (no stated expectation) | neither rejected any | not testable |

## 2026-12-05: real_scheduler, real_scheduler_checked, all_nodes_scored

| Prediction | Outcome | Held |
|---|---|---|
| On a real kube-scheduler scoped − default is positive, about +5 | +5.24 [5.07, 5.40] | yes |
| Real and simulated capacity agree: interval within ±0.3 in all five configurations | scoped: −0.32 [−0.51, −0.13]; the default was not shown to agree either | **no** |
| After the fix of the formula, the same rule for the same 40 real runs (not blind) | all five within ±0.3 | yes |
| With every node scored, kube-scheduler always picks a node with the simulator's best score | 0 of 188,175 placements differ | yes |

## 2026-12-05: pod_requests, high_load

| Prediction | Outcome | Held |
|---|---|---|
| Cutting the memory requests of CPU-only pods shrinks the penalty by less than 1 point, or not at all | it grows by 1.05 | yes |
| With CPU and memory requests both cut to ¼, no penalty remains | +0.67 [0.43, 0.90] remains, unexplained | **no** |
| With departures scoped is never worse than the default, up to load 2.0 | −10.58 at load 0.9 to −4.78 at 1.1; not resolved from 1.25 | yes |
| With departures scoped is worse than extended at every load | up to load 1.1; not resolved at 1.25, 1.5 and 2.0 | **no** |
| Rough size of scoped − default at loads 0.95, 1.0 and 1.1: −8.7, −6.8, −3.0 | −9.85, −9.72, −4.78 | larger |

## 2026-12-06: device_models

| Prediction | Outcome | Held |
|---|---|---|
| Whole GPUs: scoped − default about −0.3 (80 % range −1.5 to +0.5) | +0.94 [0.78, 1.10] | **no** |
| MIG in the preferred order: about +2.2 (1.0 to 2.8) | +2.67 | yes |
| 10 % CPU-only tasks: about +3.5 (2.0 to 5.0) | +3.70 | yes |

With these we also registered four analyses of results we had already read. We treat them as exploratory. Two of their predictions failed: at loads 1.1 and 1.25 scoped did not lose more GPU-time of smaller tasks than the default, and on the mixed cluster the penalty was not shown to be equal in the simulator and the real scheduler (−0.08 [−0.33, +0.17]).

## 2026-12-07: cpu_only_share †, duration_caps †, cpu_only_placement †, queue †

| Prediction | Outcome | Held |
|---|---|---|
| 5 % CPU-only tasks: scoped − default about +1.2 (0.2 to 2.4) | +1.87 | yes |
| 20 %: about +7.5 (5 to 10) | +9.22 | yes |
| 25 %: about +8.5 (5 to 12) | +10.93 | yes |
| The penalty grows with the share | every step resolved | yes |
| Extended stays within ±0.3 of devcount at 5 %, but not at 25 % | −0.12; +1.86 | yes |
| Durations capped at the 95th or 99.9th percentile: scoped still loses less than the default | −4.64 and −2.34; −13.67 and −13.80 | yes |
| Size of that difference: −9 and −6; −10 and −7 | smaller, then larger | **no** |
| Scoped loses more than extended at both caps: about +4 and +7; +4.5 and +8 | 95th: +7.23, +9.46; 99.9th: 0.00, +0.29, not resolved | **no** |
| The default rejects at least 99.8 % of the GPU-time of 8-GPU tasks | 95th: 100 %; 99.9th: 92 to 97 % | **no** |
| 95th: scoped rejects 15 to 50 % (load 0.75) and 30 to 60 % (0.9) of it | 59 to 65 % and 78 to 84 % | **no** |
| CPU-only pods hold a share of the CPU at least 2 points larger on nodes that strand GPUs than on other GPU nodes | +2.04 [1.26, 2.82] | yes, barely |
| Breaking ties by packing CPU does not help | +2.15; +0.04 | yes |
| Nearly all CPU-only pods land next to an idle GPU, under every policy (a side remark) | 0.1 to 80 %; default 29 %, scoped 56 % | **no** |
| With a queue, the median 8-GPU task waits at least 10 times longer, and at least 1 hour, under the default than under devcount | default: at least 38.1 to 40.4 hours (load 0.75, window 80 hours) and 31.8 to 33.7 (0.9, window 66 hours), still waiting at the end; devcount: 0 | yes |
| Under the default at most 10 % as many 8-GPU tasks start as arrive | 43 to 57 % (load 0.75), 27 to 37 % (0.9) | **no** |
| Scoped cuts that wait to a tenth or less, with at most 5 % still waiting | at most 0.04 hours, 1.5 % | yes |
| With a queue, the average wait of GPU tasks, weighted by GPU-time, differs by less than 0.25 hours between scoped and extended | −0.01; +0.01. The plain average for 8-GPU tasks differs more: −0.38 and −0.34 | yes |

## 2026-12-16: first_loss

| Prediction | Outcome | Held |
|---|---|---|
| No lost task could have been placed (a fault in the simulator) | 0 of 1,069 | yes |
| In 1 to 4 of 10 seeds the first loss needs one of the 39 largest 8-GPU nodes | 8 of 10 | **no** |
| Under the default none of these 39 is idle by 5 % load | 12.5 % | **no** |
| Under the default at most ten 8-GPU nodes are idle by 8 to 20 % load | 30 % | **no** |
| Random placement reaches that point later; devcount at 80 % or never | 49.5 %; 93 % | yes |
| The first loss is caused by too few idle GPUs, or the causes are split | split: CPU or memory 7, GPUs 1, both 2 | yes |
| The same for the first loss of a task that at least 100 nodes could hold | CPU or memory in 8 of 10 | **no** (no separate prediction) |

## 2026-12-30: cpu_supply

Every node's CPU is multiplied by 0.75 to 1.5; memory and GPUs stay as they are. This was not a blind test. A reviewer had given us the values at 0.75 and 1.25, and an early batch without common seeds (not included) had shown the pattern for more CPU. Earlier versions of the paper did not mention that batch.

| Prediction | Outcome | Held |
|---|---|---|
| With 25 % more CPU the penalty falls by at least half, to between 0.6 and 1.5 | falls by 4.20 [3.89, 4.50] to +1.08 | yes |
| With 25 % less CPU it grows, to between 10 and 12 | grows by 5.74 [5.20, 6.27] to +11.01 | yes |
| (Rule for reading the row above, not a prediction) The growth is more than 8-GPU tasks that fit few nodes could add: above 2.4 points, or resolved for requests of one GPU or less | +5.74; +4.85 [4.33, 5.37] for the smaller requests | yes |
| With 50 % more CPU a penalty of 0.3 to 0.7 remains | +0.72 [0.45, 0.99] | remains, but slightly larger |

We had no prediction for the extended score. It beats the default from 0.9 times the CPU upwards and is worse at 0.75 times (+0.43 [0.13, 0.72]).

## Kubernetes versions

Prediction each time: all 1,490 main_grid runs give identical results. It held for v1.38.0-rc.0 (2026-12-05, compared with the first runs), v1.37.3 with the allocator features of a default scheduler (2026-12-13 †), v1.37.4 (2026-12-17) and v1.38.0 with the features of a default scheduler (2026-12-17 †).

## Comparisons planned without a prediction

We fixed these in advance but wrote down no expected result.

| Experiment | Comparison | Result |
|---|---|---|
| main_grid | MIG, reserved cluster: scoped − default | −2.70 [−2.85, −2.55] |
| main_grid | default − devcount when 20, 30, 40 and 50 % of the demand comes from multi-GPU tasks | +6.62, +11.74, +17.12, +22.91 |
| score_mechanism | device-first ranking − default | +5.32 [4.97, 5.68] |
| departures | default − devcount at loads 0.75 and 0.9 | +23.51, +23.39 |
| cpu_only_placement | CPU-only pods' share of the CPU on nodes that strand GPUs, scoped − default | +6.47 [5.12, 7.82] |

## What we changed after seeing data

1. **The weight rule.** We had required a penalty of at least 2 points at every weight. The lowest weight failed in the first run of score_mechanism. We then replaced the rule by "resolved and positive", and main_grid was judged by the weaker rule, at weights 1, 2 and 10. The first rule dates from earlier the same day. A single run at weight ¼ then gave +0.75. A draft of the registration weakened the rule, but we restored it before the experiment.
2. **Real against simulated.** The agreement test failed first. This test had itself replaced an older one (every real run within the simulated range ± 0.1) after we had seen a few early real runs. Looking for the reason, we found the wrong formula, fixed the simulator and judged the same real runs by the same rule again.
3. **The mechanism.** We first wrote that CPU-only pods exhaust the CPU beneath the GPUs. CPU use on GPU nodes in fact fell. The paper now gives this path as a hypothesis with weak support: CPU-only pods hold 26 % of the allocated CPU on the nodes with stranded GPUs.
4. **The scope of the claim.** The penalty is claimed only for clusters that fill without departures. It was extended to MIG after main_grid and to whole GPUs after device_models. For extended, the claim was limited to the trace's own share of CPU-only tasks. After cpu_supply, the size of the penalty is stated together with the CPU supply of the nodes, and extended is no longer said to remove it with 25 % less CPU.
5. **Scoped against extended with departures.** First claimed at every load, then only up to load 1.1, then not for the 99.9th-percentile cap. With a queue the difference disappears.
6. **devcount against FGD.** "Within 0.35" became "within 0.3 on the mixed and 0.4 on the reserved cluster".
7. **"Starved" became "delayed"** for 8-GPU tasks, after the queue experiment.
8. **The 99.9th-percentile cap** is longer than the measured window, so those runs never reach a steady state. We noticed this afterwards.

Some rules were also set after a trial with one or two seeds, but before the experiment itself: the definition of a node short of CPU, the share of extra idle GPUs on such nodes, the loads above 1.1, and all predictions and limits for the queue. The paper calls all other results exploratory, but does not mark every one.
