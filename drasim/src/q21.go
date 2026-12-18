package main

// Diagnostics for open question Q21 (docs/open-questions.md): why the default node score loses its
// first multi-GPU request early. Written only with -q21; both functions only read node state, so a
// run's main CSV row is the same with or without the flag.

import (
	"fmt"
	"sort"
)

const q21FreeHeader = "arrived_pct,gpuidle_nodes8,empty_nodes8,gpuidle_nodes,gpuidle8_cpu_free_med,gpuidle8_claimless_cpu,gpuidle8_cpu_used,gpuidle8_g3,gpuidle8_g2"

// q21Free counts, among nodes with 8 GPUs: those with every GPU idle (gpuidle_nodes8) and those also
// holding no CPU or memory (empty_nodes8); among all GPU nodes, those with every GPU idle. For the
// 8-GPU nodes with every GPU idle: median free CPU (milli; -1 if none), total CPU held by pods without
// a GPU request and by all pods (milli), and how many are of model G3 and G2 (the trace's two 8-GPU
// types with 128 and 96 cores).
func (s *Sim) q21Free() string {
	var idle8, empty8, idleAny, g3, g2 int
	var claimless, used int64
	var free []int64
	for _, n := range s.nodes {
		if n.spec.GPU == 0 || n.idleCount(s.s) != n.spec.GPU {
			continue
		}
		idleAny++
		if n.spec.GPU != 8 {
			continue
		}
		idle8++
		switch n.spec.Model {
		case "G3":
			g3++
		case "G2":
			g2++
		}
		if n.cpuUsed == 0 && n.memUsed == 0 {
			empty8++
		}
		claimless += n.cpuClaimless
		used += n.cpuUsed
		free = append(free, n.freeCPU())
	}
	med := int64(-1)
	if len(free) > 0 {
		sort.Slice(free, func(i, j int) bool { return free[i] < free[j] })
		med = free[len(free)/2]
	}
	return fmt.Sprintf("%d,%d,%d,%d,%d,%d,%d,%d", idle8, empty8, idleAny, med, claimless, used, g3, g2)
}

const q21LostHeader = "arrived_pct,arrived_before_milli,cap_milli,gpus,cpu,mem,n_static,s_gpu,s_gpu_cpu,s_gpu_mem,s_cpu_mem,n_fit,a_gpu,a_disagree,a_fit,s_gpu_claimless_cpu,s_gpu_cpu_used"

// q21Lost describes a lost multi-GPU task (d.K GPUs, d.CPU milli, d.Mem MiB) at the moment it was lost.
// arrived_before_milli: GPU demand arrived before this task (exact). n_static: nodes that could host it
// when empty (enough GPUs, CPU and memory; GPU model). Among those: s_gpu, whose devices can serve it
// now by the mirror; of those, s_gpu_cpu with enough free CPU and s_gpu_mem with enough free memory;
// s_cpu_mem, whose free CPU and memory both suffice, devices ignored. n_fit: nodes passing the mirror's
// full filter (0 for a lost task by construction). The upstream allocator is also asked on every
// n_static node: a_gpu, nodes where it finds devices; a_disagree, nodes where it and the mirror differ;
// a_fit, nodes where it finds devices and CPU, memory and model fit (> 0 would mean the harness dropped
// a task the allocator could place). The allocator's call counters and claim sequence are restored, so
// the run's main row does not change. On the s_gpu nodes: CPU held by pods without a GPU request, and
// by all pods (milli).
func (s *Sim) q21Lost(d *Demand, arrivedBefore int64) (string, error) {
	var nStatic, sGPU, sGPUCPU, sGPUMem, sCPUMem, nFit, aGPU, aDis, aFit int
	var claimless, used int64
	b := s.bridge
	seq, calls, nanos := b.seq, b.Calls, b.Nanos
	defer func() { b.seq, b.Calls, b.Nanos = seq, calls, nanos }()
	for _, n := range s.nodes {
		if n.fits(s.s, d) {
			nFit++
		}
		if n.spec.GPU < d.K || n.spec.CPU < d.CPU || n.spec.Mem < d.Mem || !modelOK(n, d.Spec) {
			continue
		}
		nStatic++
		cpuOK, memOK := d.CPU <= n.freeCPU(), d.Mem <= n.freeMem()
		if cpuOK && memOK {
			sCPUMem++
		}
		mirror := n.gpuFits(s.s, d)
		_, ok, err := b.run(n, d, b.nodes[n.idx].natural)
		if err != nil {
			return "", err
		}
		if ok {
			aGPU++
			if cpuOK && memOK {
				aFit++
			}
		}
		if ok != mirror {
			aDis++
		}
		if !mirror {
			continue
		}
		sGPU++
		if cpuOK {
			sGPUCPU++
		}
		if memOK {
			sGPUMem++
		}
		claimless += n.cpuClaimless
		used += n.cpuUsed
	}
	return fmt.Sprintf("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d", arrivedBefore, s.capM, d.K, d.CPU, d.Mem,
		nStatic, sGPU, sGPUCPU, sGPUMem, sCPUMem, nFit, aGPU, aDis, aFit, claimless, used), nil
}
