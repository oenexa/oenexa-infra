#!/bin/sh
# Read-only capacity/port inventory: no deployment, changes, passwords, or env dumps.
set -eu
printf '\n== Logical CPUs ==\n'
getconf _NPROCESSORS_ONLN
printf '\n== Load and available memory ==\n'
uptime
free -h
printf '\n== Storage capacity ==\n'
df -hP / /opt/oenexa
if [ -d /opt/oenexa-testnet/storage ]; then
  df -hP /opt/oenexa-testnet/storage
  findmnt -n -o TARGET,FSTYPE --target /opt/oenexa-testnet/storage
fi
printf '\n== Listening TCP ports (no process arguments) ==\n'
ss -lnt
printf '\n== Docker overview ==\n'
if command -v docker >/dev/null 2>&1; then
  if docker --host unix:///var/run/docker.sock info --format 'Cgroup={{.CgroupVersion}} CPUs={{.NCPU}} DockerRoot={{.DockerRootDir}}'; then
    root=$(docker --host unix:///var/run/docker.sock info --format '{{.DockerRootDir}}')
    df -hP "$root"
    docker --host unix:///var/run/docker.sock compose version
    printf '\n== Container names, status, ports ==\n'
    docker --host unix:///var/run/docker.sock ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
    printf '\n== Snapshot of running container utilization ==\n'
    docker --host unix:///var/run/docker.sock stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}'
  else
    printf 'Docker read access unavailable; ask the authorized operator for the audit.\n'
  fi
else
  printf 'Docker CLI not installed or unavailable.\n'
fi
printf '\nAudit is a snapshot, not an authorization to deploy. Review production peak usage separately.\n'
if command -v docker >/dev/null 2>&1 && docker --host unix:///var/run/docker.sock info --format '{{.CgroupVersion}}' >/dev/null 2>&1; then
  printf '\n== Compose project inventory ==\n'
  docker --host unix:///var/run/docker.sock compose ls -a
  docker --host unix:///var/run/docker.sock ps -a --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
  printf '\n== Existing private ONXC project resource policy (targeted fields only) ==\n'
  for id in $(docker --host unix:///var/run/docker.sock ps -a --filter 'label=com.docker.compose.project=oenexa-private-onxc' --format '{{.ID}}'); do
    docker --host unix:///var/run/docker.sock inspect --format '{{.Name}} image={{.Config.Image}} cpu_nanos={{.HostConfig.NanoCpus}} memory_bytes={{.HostConfig.Memory}} memory_swap_bytes={{.HostConfig.MemorySwap}} pids={{.HostConfig.PidsLimit}} restart={{.HostConfig.RestartPolicy.Name}} log_driver={{.HostConfig.LogConfig.Type}} log_size={{index .HostConfig.LogConfig.Config "max-size"}} log_files={{index .HostConfig.LogConfig.Config "max-file"}}' "$id"
  done
fi
