package models

import "strings"

const (
	DefaultContainerRuntimeProfile = "flowcase"
	KasmContainerRuntimeProfile    = "kasm"

	DefaultContainerHomePath = "/home/flowcase-user"
	KasmContainerHomePath    = "/home/kasm-user"

	KasmContainerSHMSizeBytes = 512 * 1024 * 1024
)

func NormalizeContainerRuntimeProfile(profile string) string {
	profile = strings.ToLower(strings.TrimSpace(profile))
	switch profile {
	case "", DefaultContainerRuntimeProfile:
		return DefaultContainerRuntimeProfile
	case KasmContainerRuntimeProfile:
		return KasmContainerRuntimeProfile
	default:
		return DefaultContainerRuntimeProfile
	}
}

func IsSupportedContainerRuntimeProfile(profile string) bool {
	profile = strings.ToLower(strings.TrimSpace(profile))
	switch profile {
	case "", DefaultContainerRuntimeProfile, KasmContainerRuntimeProfile:
		return true
	default:
		return false
	}
}

func (d *Droplet) ContainerRuntimeProfileOrDefault() string {
	if d == nil || d.ContainerRuntimeProfile == nil {
		return DefaultContainerRuntimeProfile
	}
	return NormalizeContainerRuntimeProfile(*d.ContainerRuntimeProfile)
}

func (d *Droplet) ContainerHomePath() string {
	if d != nil && d.ContainerHomePathOverride != nil {
		override := strings.TrimSpace(*d.ContainerHomePathOverride)
		if override != "" {
			return override
		}
	}

	switch d.ContainerRuntimeProfileOrDefault() {
	case KasmContainerRuntimeProfile:
		return KasmContainerHomePath
	default:
		return DefaultContainerHomePath
	}
}

func (d *Droplet) ContainerShmSizeBytes() int64 {
	if d.ContainerRuntimeProfileOrDefault() == KasmContainerRuntimeProfile {
		return KasmContainerSHMSizeBytes
	}
	return 0
}
