DEFAULT_CONTAINER_RUNTIME_PROFILE = "flowcase"
KASM_CONTAINER_RUNTIME_PROFILE = "kasm"

SUPPORTED_CONTAINER_RUNTIME_PROFILES = {
	DEFAULT_CONTAINER_RUNTIME_PROFILE,
	KASM_CONTAINER_RUNTIME_PROFILE,
}

DEFAULT_CONTAINER_HOME_PATHS = {
	DEFAULT_CONTAINER_RUNTIME_PROFILE: "/home/flowcase-user",
	KASM_CONTAINER_RUNTIME_PROFILE: "/home/kasm-user",
}

KASM_CONTAINER_SHM_SIZE = "512m"
DEFAULT_PROXY_USERNAME = "flowcase_user"
KASM_PROXY_USERNAME = "kasm_user"
KASM_CONTAINER_STARTUP_COMMAND = (
	"if [ -f /etc/kasmvnc/kasmvnc.yaml ]; then "
	"sed -i '/allow_environment_variables_to_override_config_settings/d;"
	"/^\\s*videoCodec\\s*:/d' /etc/kasmvnc/kasmvnc.yaml; "
	"fi; "
	"mkdir -p /home/kasm-user/.vnc; "
	"if [ -n \"$VNC_RESOLUTION\" ]; then "
	"W=\"${VNC_RESOLUTION%x*}\"; "
	"H=\"${VNC_RESOLUTION#*x}\"; "
	"printf 'desktop:\\n  resolution:\\n    width: %s\\n    height: %s\\n"
	"encoding:\\n  compare_framebuffer: off\\n' "
	"\"$W\" \"$H\" > /home/kasm-user/.vnc/kasmvnc.yaml; "
	"else "
	"printf 'encoding:\\n  compare_framebuffer: off\\n' "
	"> /home/kasm-user/.vnc/kasmvnc.yaml; "
	"fi; "
	"chown -R kasm-user:kasm-user /home/kasm-user/.vnc; "
	"su -s /bin/bash -c 'sleep 5; DISPLAY=:1 xrefresh -root' kasm-user & "
	"exec su -s /bin/bash -c "
	"'/dockerstartup/kasm_default_profile.sh "
	"/dockerstartup/vnc_startup.sh "
	"/dockerstartup/kasm_startup.sh --wait' "
	"kasm-user"
)


def normalize_container_runtime_profile(profile):
	"""Return a supported runtime profile, defaulting to Flowcase."""
	if not profile:
		return DEFAULT_CONTAINER_RUNTIME_PROFILE

	profile = str(profile).strip().lower()
	if profile in SUPPORTED_CONTAINER_RUNTIME_PROFILES:
		return profile

	return DEFAULT_CONTAINER_RUNTIME_PROFILE


def get_container_runtime_profile(droplet):
	return normalize_container_runtime_profile(
		getattr(droplet, "container_runtime_profile", None)
	)


def get_container_home_path(droplet):
	override = getattr(droplet, "container_home_path", None)
	if override:
		override = override.strip()
		if override:
			return override

	return DEFAULT_CONTAINER_HOME_PATHS[get_container_runtime_profile(droplet)]


def get_container_shm_size(droplet):
	if get_container_runtime_profile(droplet) == KASM_CONTAINER_RUNTIME_PROFILE:
		return KASM_CONTAINER_SHM_SIZE

	return None


def get_container_startup_options(droplet):
	if get_container_runtime_profile(droplet) != KASM_CONTAINER_RUNTIME_PROFILE:
		return {}

	return {
		"user": "root",
		"entrypoint": ["/bin/sh", "-lc"],
		"command": [KASM_CONTAINER_STARTUP_COMMAND],
	}


def get_container_proxy_username(droplet):
	if get_container_runtime_profile(droplet) == KASM_CONTAINER_RUNTIME_PROFILE:
		return KASM_PROXY_USERNAME

	return DEFAULT_PROXY_USERNAME
