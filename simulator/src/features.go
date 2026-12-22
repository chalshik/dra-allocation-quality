package main

import (
	"fmt"

	utilfeature "k8s.io/apiserver/pkg/util/feature"
	"k8s.io/dynamic-resource-allocation/cel"
	"k8s.io/kubernetes/pkg/scheduler/framework/plugins/dynamicresources"
	"k8s.io/kubernetes/pkg/scheduler/framework/plugins/feature"
)

// allocFeatures picks the allocator features, and with them the allocator
// implementation (stable, incubating or experimental):
//
//	model      only what the device model needs (the default)
//	scheduler  what a default kube-scheduler of this Kubernetes version passes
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
