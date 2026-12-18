package main

import (
	"math"
	"math/rand/v2"
)

// chooseDevice picks devices on node n under the within-node policy.
//   ff    first fit in driver order (what the upstream allocator does)
//   pref  first fit with partitions listed in nvidia-smi's preferred order
//   bf    best fit: the tightest GPU that can host the request
//   fgd   minimum fragmentation increase (Weng et al.)
func chooseDevice(s Scenario, n *Node, d *Demand, pol string, w *Workload) (Choice, bool) {
	if d.Kind != 1 || pol == "ff" {
		return n.firstFit(s, d, false)
	}
	if pol == "pref" {
		return n.firstFit(s, d, true)
	}
	opts := n.options(s, d, true)
	if len(opts) == 0 {
		return Choice{}, false
	}
	best, bestScore := -1, math.Inf(1)
	for i, c := range opts {
		var sc float64
		switch pol {
		case "bf":
			sc = float64(n.gpuFree(s, c.gpus[0]))
			if s == MIG { // within a GPU keep the preferred placement order
				p := profiles[d.Prof]
				for r, st := range p.pref {
					if st == c.start {
						sc += float64(r) * 0.001
					}
				}
			}
		case "fgd":
			sc = w.delta(s, n, d, c)
		default:
			panic("unknown device policy " + pol)
		}
		if sc < bestScore-1e-9 {
			best, bestScore = i, sc
		}
	}
	return opts[best], true
}

func leastAllocated(capacity, req int64) int64 {
	if capacity == 0 || req > capacity {
		return 0
	}
	return (capacity - req) * 100 / capacity
}

func mostAllocated(capacity, req int64) int64 {
	if capacity == 0 {
		return 0
	}
	if req > capacity {
		req = capacity
	}
	return req * 100 / capacity
}

// balancedMode selects the BalancedAllocation formula: "v1373" is kube-scheduler v1.37.3's
// (balanced_allocation.go:balancedResourceScorer: the balance improvement from adding the pod,
// mapped to [50, 100]); "legacy" is the score after adding the pod only, which drasim used up to
// and including batch R1 ([CORR] 2026-12-05).
var balancedMode = "v1373"

// balanceScore is balancedResourceScore for cpu and memory: 100 * (1 - |f_cpu - f_mem| / 2),
// fractions capped at 1.
func balanceScore(cpuReq, cpuCap, memReq, memCap int64) int64 {
	f1 := math.Min(1, float64(cpuReq)/float64(cpuCap))
	f2 := math.Min(1, float64(memReq)/float64(memCap))
	return int64((1 - math.Abs((f1-f2)/2)) * 100)
}

func balanced(n *Node, d *Demand) int64 {
	if balancedMode == "legacy" {
		f1 := math.Min(1, float64(n.cpuUsed+d.CPU)/float64(n.spec.CPU))
		f2 := math.Min(1, float64(n.memUsed+d.Mem)/float64(n.spec.Mem))
		return int64((1 - math.Abs(f1-f2)/2) * 100)
	}
	with := balanceScore(n.cpuUsed+d.CPU, n.spec.CPU, n.memUsed+d.Mem, n.spec.Mem)
	without := balanceScore(n.cpuUsed, n.spec.CPU, n.memUsed, n.spec.Mem)
	return 50 + (50+with-without)/2
}

// nodeScore is the score pickNode maximises for node policy nodePol (not fgd).
// Split out of pickNode unchanged, so the real-scheduler replay can check its choices.
func nodeScore(s Scenario, n *Node, d *Demand, nodePol string) int64 {
	var sc int64
	switch nodePol {
	case "default":
		sc = (leastAllocated(n.spec.CPU, n.cpuUsed+d.CPU)+leastAllocated(n.spec.Mem, n.memUsed+d.Mem))/2 + balanced(n, d)
	case "cpupack":
		sc = (mostAllocated(n.spec.CPU, n.cpuUsed+d.CPU)+mostAllocated(n.spec.Mem, n.memUsed+d.Mem))/2 + balanced(n, d)
	case "devcount":
		req := 0
		if d.Kind == 1 {
			req = 1
		} else if d.Kind == 2 {
			req = d.K
		}
		sc = mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)+req))
	case "devcap":
		total := int64(len(n.used)) * 1000
		sc = mostAllocated(total, total-int64(n.freeAll(s))+int64(d.Orig))
	case "blend", "blendall":
		// The default plugins (NodeResourcesFit LeastAllocated over cpu and
		// memory, weight 1; BalancedAllocation, weight 1) plus a device
		// MostAllocated score with weight blendW, summed as kube-scheduler
		// sums weighted plugin scores. A pod without a claim gets a
		// constant device score, so the default plugins decide.
		sc = (leastAllocated(n.spec.CPU, n.cpuUsed+d.CPU)+leastAllocated(n.spec.Mem, n.memUsed+d.Mem))/2 + balanced(n, d)
		if d.Kind != 0 {
			req := 1
			if d.Kind == 2 {
				req = d.K
			}
			sc += blendW * mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)+req)) / wDiv
		} else if nodePol == "blendall" {
			// Device-avoidance for pods without a claim: prefer nodes with
			// no devices, then nodes whose devices are already in use.
			if len(n.used) == 0 {
				sc += blendW * 100
			} else {
				sc += blendW * mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)))
			}
		}
	case "lexpack", "lexpackall":
		// R12 (Q14): as lex / lexall, but a pod with a claim breaks device-score ties by
		// MostAllocated over cpu and memory (plus BalancedAllocation), as cpupack, instead of
		// LeastAllocated. Pods without a claim are scored exactly as under lex / lexall.
		def := (leastAllocated(n.spec.CPU, n.cpuUsed+d.CPU)+leastAllocated(n.spec.Mem, n.memUsed+d.Mem))/2 + balanced(n, d)
		var dev int64
		if d.Kind != 0 {
			req := 1
			if d.Kind == 2 {
				req = d.K
			}
			dev = mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)+req))
			def = (mostAllocated(n.spec.CPU, n.cpuUsed+d.CPU)+mostAllocated(n.spec.Mem, n.memUsed+d.Mem))/2 + balanced(n, d)
		} else if nodePol == "lexpackall" {
			if len(n.used) == 0 {
				dev = 100
			} else {
				dev = mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)))
			}
		}
		sc = dev*1000 + def
	case "lex", "lexall":
		// Device score first (scaled by 1000, above the default plugins' maximum of 200),
		// the default plugins only break ties (wojtek-t's decision-tree proposal, #4970).
		def := (leastAllocated(n.spec.CPU, n.cpuUsed+d.CPU)+leastAllocated(n.spec.Mem, n.memUsed+d.Mem))/2 + balanced(n, d)
		var dev int64
		if d.Kind != 0 {
			req := 1
			if d.Kind == 2 {
				req = d.K
			}
			dev = mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)+req))
		} else if nodePol == "lexall" {
			if len(n.used) == 0 {
				dev = 100
			} else {
				dev = mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)))
			}
		}
		sc = dev*1000 + def
	case "fitmost":
		// NodeResourcesFit with the MostAllocated strategy over cpu:1,
		// memory:1 and devices:blendW, plus BalancedAllocation. A resource
		// the pod does not request is left out of the weighted mean, as in
		// kube-scheduler's resource allocation scorer.
		ma := mostAllocated(n.spec.CPU, n.cpuUsed+d.CPU) + mostAllocated(n.spec.Mem, n.memUsed+d.Mem)
		if d.Kind == 0 {
			sc = ma/2 + balanced(n, d)
		} else {
			req := 1
			if d.Kind == 2 {
				req = d.K
			}
			sc = (ma+blendW*mostAllocated(int64(len(n.used)), int64(n.touchedCount(s)+req)))/(2+blendW) + balanced(n, d)
		}
	case "bestfit":
		// tightest node by free GPU capacity; free CPU breaks ties
		sc = -(int64(n.freeAll(s))*1_000_000 + n.freeCPU()/1000)
	case "random":
		sc = 0
	default:
		panic("unknown node policy " + nodePol)
	}
	return sc
}

// pickNode selects among feasible candidates under the across-node policy and
// returns the node with the device choice made on it.
//   default   kube-scheduler defaults: NodeResourcesFit LeastAllocated over
//             cpu and memory plus NodeResourcesBalancedAllocation; device-blind
//   random    uniform among candidates
//   cpupack   MostAllocated over cpu and memory; device-blind
//   devcount  MostAllocated over the count of devices in use on the node
//   devcap    MostAllocated over the GPU capacity in use on the node
//   bestfit   least free GPU capacity on the node
//   fgd       minimum fragmentation increase over nodes and devices
//   blend     default plugins + blendW/wDiv x device MostAllocated (pods with a claim)
//   blendall  blend + device-avoidance for pods without a claim
//   lex       lexicographic: device MostAllocated first, default plugins break ties
//             (pods without a claim: default plugins only)
//   lexall    lex + device-avoidance first for pods without a claim
//   lexpack   lex, but pods with a claim break device-score ties by MostAllocated cpu/memory (R12)
//   lexpackall lexall with the same tie-break for pods with a claim (R12)
// Ties are broken by tieBreak: random (policy stream), first or last candidate in the
// (rotating) sampling window, or lowidx (lowest node index).
func pickNode(s Scenario, cands []*Node, d *Demand, nodePol, devPol string, w *Workload, rng *rand.Rand) (*Node, Choice) {
	if nodePol == "fgd" {
		var bn *Node
		var bc Choice
		best := math.Inf(1)
		for _, n := range cands {
			for _, c := range n.options(s, d, true) {
				if dl := w.delta(s, n, d, c); dl < best-1e-9 {
					best, bn, bc = dl, n, c
				}
			}
		}
		return bn, bc
	}
	var bn *Node
	bestI := int64(math.MinInt64)
	ties := 0
	for _, n := range cands {
		sc := nodeScore(s, n, d, nodePol)
		switch {
		case sc > bestI:
			bestI, bn, ties = sc, n, 1
		case sc == bestI:
			ties++
			switch tieBreak {
			case "first":
			case "last":
				bn = n
			case "lowidx": // plan R4(b): lowest node index wins, independent of the sampling window
				if n.idx < bn.idx {
					bn = n
				}
			default:
				if rng.IntN(ties) == 0 {
					bn = n
				}
			}
		}
	}
	c, _ := chooseDevice(s, bn, d, devPol, w)
	return bn, c
}

// blendW is the device-score weight of the blend and fitmost node policies.
var blendW int64 = 1

// R4 knobs (KT3): device-score divisor for blend, tie-break rule, CPU scale of pods without a claim.
var (
	wDiv        int64   = 1
	tieBreak            = "random"
	cpuPodScale float64 = 1
	memPodScale float64 = 1 // R7: memory analogue of cpuPodScale
)

// numToFind mirrors kube-scheduler's numFeasibleNodesToFind with the default
// percentageOfNodesToScore (adaptive).
func numToFind(numNodes, pct int) int {
	if numNodes < 100 || pct >= 100 {
		return numNodes
	}
	if pct <= 0 {
		pct = 50 - numNodes/125
		if pct < 5 {
			pct = 5
		}
	}
	n := numNodes * pct / 100
	if n < 100 {
		n = 100
	}
	return n
}
