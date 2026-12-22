package main

import (
	"encoding/csv"
	"os"
	"strconv"
	"strings"
)

// NodeSpec is one row of the Alibaba openb node list.
type NodeSpec struct {
	Name  string
	CPU   int64 // milli
	Mem   int64 // MiB
	GPU   int
	Model string
}

// TaskSpec is one row of an Alibaba openb pod list.
type TaskSpec struct {
	CPU    int64 // milli
	Mem    int64 // MiB
	NumGPU int   // 0..8
	Milli  int   // per-GPU request in milli; <1000 only when NumGPU==1
	Spec   []string
	Create int64
	Delete int64
}

func readCSV(path string) ([][]string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.FieldsPerRecord = -1
	rows, err := r.ReadAll()
	if err != nil {
		return nil, err
	}
	return rows[1:], nil
}

func atoi64(s string) int64 {
	s = strings.TrimSpace(s)
	if s == "" {
		return 0
	}
	if v, err := strconv.ParseInt(s, 10, 64); err == nil {
		return v
	}
	f, _ := strconv.ParseFloat(s, 64)
	return int64(f)
}

// keepCPUNodes keeps nodes without GPUs in the cluster (flag -allnodes).
var keepCPUNodes bool

func loadNodes(path string) ([]NodeSpec, error) {
	rows, err := readCSV(path)
	if err != nil {
		return nil, err
	}
	var out []NodeSpec
	for _, r := range rows {
		n := NodeSpec{Name: r[0], CPU: atoi64(r[1]), Mem: atoi64(r[2]), GPU: int(atoi64(r[3])), Model: strings.TrimSpace(r[4])}
		if n.GPU > 0 || keepCPUNodes {
			out = append(out, n)
		}
	}
	return out, nil
}

func loadTasks(path string) ([]TaskSpec, error) {
	rows, err := readCSV(path)
	if err != nil {
		return nil, err
	}
	var out []TaskSpec
	for _, r := range rows {
		// Some variants of the pod list (multigpu*) carry only the first five columns.
		t := TaskSpec{CPU: atoi64(r[1]), Mem: atoi64(r[2]), NumGPU: int(atoi64(r[3])), Milli: int(atoi64(r[4]))}
		if len(r) > 9 {
			t.Create, t.Delete = atoi64(r[8]), atoi64(r[9])
		}
		if len(r) > 5 {
			if s := strings.TrimSpace(r[5]); s != "" && s != "nan" {
				t.Spec = strings.Split(s, "|")
			}
		}
		if t.NumGPU == 0 {
			t.Milli = 0
		} else if t.NumGPU > 1 || t.Milli <= 0 || t.Milli > 1000 {
			t.Milli = 1000
		}
		out = append(out, t)
	}
	return out, nil
}
