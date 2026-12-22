package main

// Extra output for -lostdetail: what the cluster looks like when a multi-GPU
// task is lost. It only reads state, so the main output row does not change.

import (
	"fmt"
	"sort"
)

const idleNodesHeader = "arrived_pct,gpuidle_nodes8,empty_nodes8,gpuidle_nodes,gpuidle8_cpu_free_med,gpuidle8_claimless_cpu,gpuidle8_cpu_used,gpuidle8_g3,gpuidle8_g2"

// idleNodes counts nodes whose GPUs are all idle, and for the 8-GPU nodes
// among them the free CPU, the CPU in use and the GPU model.
func (s *Sim) idleNodes() string {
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

const lostTasksHeader = "arrived_pct,arrived_before_milli,cap_milli,gpus,cpu,mem,n_static,s_gpu,s_gpu_cpu,s_gpu_mem,s_cpu_mem,n_fit,a_gpu,a_disagree,a_fit,s_gpu_claimless_cpu,s_gpu_cpu_used"

// lostTask describes a multi-GPU task at the moment it is lost.
//
//	n_static    nodes that could host it when empty
//	s_gpu       of those, nodes with enough idle GPUs now
//	s_gpu_cpu   of the s_gpu nodes, those that also have enough free CPU
//	s_gpu_mem   of the s_gpu nodes, those that also have enough free memory
//	s_cpu_mem   of the n_static nodes, those with enough free CPU and memory
//	n_fit       nodes where everything fits (always 0 for a lost task)
//
// a_gpu, a_disagree and a_fit repeat the check with the upstream allocator;
// a_disagree and a_fit must be 0.
func (s *Sim) lostTask(d *Demand, arrivedBefore int64) (string, error) {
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
		ours := n.gpuFits(s.s, d)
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
		if ok != ours {
			aDis++
		}
		if !ours {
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
