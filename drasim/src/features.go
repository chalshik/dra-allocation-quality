package main

import (
	"fmt"

	utilfeature "k8s.io/apiserver/pkg/util/feature"
	"k8s.io/dynamic-resource-allocation/cel"
	"k8s.io/kubernetes/pkg/scheduler/framework/plugins/dynamicresources"
	"k8s.io/kubernetes/pkg/scheduler/framework/plugins/feature"
)

// allocFeatures selects the feature set passed to upstream's structured.NewAllocator, which also
// decides which allocator variant (stable, incubating, experimental) runs:
//   - "model" (default; every batch up to R13): only what the device model uses
//     (PartitionableDevices for MIG, ConsumableCapacity for shared).
//   - "scheduler": what a default kube-scheduler of the linked tree passes, computed by upstream's own
//     dynamicresources.AllocatorFeatures over the tree's default feature gates, with the CEL features
//     set as the DynamicResources plugin sets them (Q18, decisions 2026-12-13).
var allocFeatures = "model"

func (b *Bridge) applyFeatureMode() {
	if allocFeatures != "scheduler" {
		return
	}
	fts := feature.NewSchedulerFeaturesFromGates(utilfeature.DefaultFeatureGate)
	b.features = dynamicresources.AllocatorFeatures(fts)
	b.celCache = cel.NewCache(16, cel.Features{
		EnableConsumableCapacity: fts.EnableDRAConsumableCapacity,
		EnableListTypeAttributes: fts.EnableDRAListTypeAttributes,
	})
}

// variantReport names the allocator implementation NewAllocator picks for node 0 and the features.
func (b *Bridge) variantReport() string {
	return fmt.Sprintf("allocator %T features %+v", b.newAllocatorForReport(), b.features)
}
