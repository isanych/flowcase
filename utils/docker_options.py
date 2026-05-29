"""Parse a ``docker run`` style options string into Docker SDK keyword args.

Admins can attach extra container options to a droplet (e.g. ``--privileged``,
``--device /dev/dri:/dev/dri``, ``-e FOO=bar``). Flowcase starts containers with
the Python Docker SDK (``client.containers.run(**kwargs)``), not the CLI, so the
string is parsed here into the matching SDK keyword arguments.

Only an explicit, mapped allow-list of flags is supported; an unknown flag raises
``ValueError`` so the admin gets a clear error instead of a silently ignored
option.
"""

import shlex


class DockerOptionsError(ValueError):
	"""Raised when the extra-options string cannot be parsed."""


def _kv(value, sep="="):
	if sep not in value:
		raise DockerOptionsError(f"expected KEY{sep}VALUE, got '{value}'")
	k, v = value.split(sep, 1)
	return k, v


def parse_docker_run_options(options):
	"""Return a dict of docker-py ``containers.run`` kwargs for ``options``.

	``options`` is a ``docker run`` style flag string. Returns ``{}`` for an
	empty/blank string. Raises :class:`DockerOptionsError` on unknown or
	malformed flags.
	"""
	if not options or not options.strip():
		return {}

	try:
		tokens = shlex.split(options)
	except ValueError as exc:
		raise DockerOptionsError(f"could not tokenize options: {exc}")

	kwargs = {}
	# accumulators for list/dict valued kwargs
	environment = {}
	devices = []
	cap_add = []
	cap_drop = []
	security_opt = []
	volumes = []
	tmpfs = {}
	sysctls = {}
	dns = []
	extra_hosts = {}
	group_add = []
	labels = {}
	ports = {}
	device_requests = []

	i = 0
	n = len(tokens)

	def take_value(flag, inline):
		"""Return the value for a flag, consuming the next token if needed."""
		nonlocal i
		if inline is not None:
			return inline
		i += 1
		if i >= n:
			raise DockerOptionsError(f"flag '{flag}' expects a value")
		return tokens[i]

	while i < n:
		tok = tokens[i]
		if not tok.startswith("-"):
			raise DockerOptionsError(f"unexpected argument '{tok}' (expected a flag)")

		# split --flag=value form
		inline = None
		flag = tok
		if tok.startswith("--") and "=" in tok:
			flag, inline = tok.split("=", 1)

		if flag in ("--privileged",):
			kwargs["privileged"] = True
		elif flag in ("--read-only",):
			kwargs["read_only"] = True
		elif flag in ("--init",):
			kwargs["init"] = True
		elif flag in ("-e", "--env"):
			k, v = _kv(take_value(flag, inline))
			environment[k] = v
		elif flag in ("--device",):
			devices.append(take_value(flag, inline))
		elif flag in ("--cap-add",):
			cap_add.append(take_value(flag, inline))
		elif flag in ("--cap-drop",):
			cap_drop.append(take_value(flag, inline))
		elif flag in ("--security-opt",):
			security_opt.append(take_value(flag, inline))
		elif flag in ("-v", "--volume"):
			volumes.append(take_value(flag, inline))
		elif flag in ("--tmpfs",):
			val = take_value(flag, inline)
			if ":" in val:
				path, opts = val.split(":", 1)
			else:
				path, opts = val, ""
			tmpfs[path] = opts
		elif flag in ("--sysctl",):
			k, v = _kv(take_value(flag, inline))
			sysctls[k] = v
		elif flag in ("--label", "-l"):
			k, v = _kv(take_value(flag, inline))
			labels[k] = v
		elif flag in ("--dns",):
			dns.append(take_value(flag, inline))
		elif flag in ("--add-host",):
			host, ip = _kv(take_value(flag, inline), ":")
			extra_hosts[host] = ip
		elif flag in ("--group-add",):
			group_add.append(take_value(flag, inline))
		elif flag in ("--shm-size",):
			kwargs["shm_size"] = take_value(flag, inline)
		elif flag in ("-m", "--memory"):
			kwargs["mem_limit"] = take_value(flag, inline)
		elif flag in ("--memory-swap",):
			kwargs["memswap_limit"] = take_value(flag, inline)
		elif flag in ("--cpus",):
			try:
				kwargs["nano_cpus"] = int(float(take_value(flag, inline)) * 1e9)
			except ValueError:
				raise DockerOptionsError("--cpus expects a number")
		elif flag in ("--network", "--net"):
			kwargs["network"] = take_value(flag, inline)
		elif flag in ("--hostname", "-h"):
			kwargs["hostname"] = take_value(flag, inline)
		elif flag in ("-u", "--user"):
			kwargs["user"] = take_value(flag, inline)
		elif flag in ("-w", "--workdir"):
			kwargs["working_dir"] = take_value(flag, inline)
		elif flag in ("--entrypoint",):
			kwargs["entrypoint"] = take_value(flag, inline)
		elif flag in ("--restart",):
			kwargs["restart_policy"] = {"Name": take_value(flag, inline)}
		elif flag in ("--pid",):
			kwargs["pid_mode"] = take_value(flag, inline)
		elif flag in ("--ipc",):
			kwargs["ipc_mode"] = take_value(flag, inline)
		elif flag in ("--runtime",):
			kwargs["runtime"] = take_value(flag, inline)
		elif flag in ("-p", "--publish"):
			# host:container[/proto] or container[/proto]
			val = take_value(flag, inline)
			parts = val.split(":")
			if len(parts) == 1:
				container_port, host_port = parts[0], None
			else:
				host_port, container_port = parts[-2], parts[-1]
			ports[container_port] = host_port
		elif flag in ("--gpus",):
			val = take_value(flag, inline)
			count = -1 if val in ("all", "-1") else None
			try:
				import docker
				req = docker.types.DeviceRequest(
					count=count if count is not None else int(val),
					capabilities=[["gpu"]],
				)
				device_requests.append(req)
			except Exception as exc:
				raise DockerOptionsError(f"could not parse --gpus: {exc}")
		else:
			raise DockerOptionsError(f"unsupported docker option '{flag}'")

		i += 1

	if environment:
		kwargs["environment"] = environment
	if devices:
		kwargs["devices"] = devices
	if cap_add:
		kwargs["cap_add"] = cap_add
	if cap_drop:
		kwargs["cap_drop"] = cap_drop
	if security_opt:
		kwargs["security_opt"] = security_opt
	if volumes:
		kwargs["volumes"] = volumes
	if tmpfs:
		kwargs["tmpfs"] = tmpfs
	if sysctls:
		kwargs["sysctls"] = sysctls
	if labels:
		kwargs["labels"] = labels
	if dns:
		kwargs["dns"] = dns
	if extra_hosts:
		kwargs["extra_hosts"] = extra_hosts
	if group_add:
		kwargs["group_add"] = group_add
	if ports:
		kwargs["ports"] = ports
	if device_requests:
		kwargs["device_requests"] = device_requests

	return kwargs


def merge_container_options(base, extra):
	"""Merge parsed ``extra`` options into ``base`` containers.run kwargs.

	Custom options win over Flowcase defaults. ``environment`` is deep-merged so
	Flowcase-set vars (DISPLAY/VNC_PW/VNC_RESOLUTION) survive unless explicitly
	overridden by an ``-e`` flag.
	"""
	for key, value in extra.items():
		if key == "environment" and isinstance(base.get("environment"), dict):
			merged = dict(base["environment"])
			merged.update(value)
			base["environment"] = merged
		else:
			base[key] = value
	return base
