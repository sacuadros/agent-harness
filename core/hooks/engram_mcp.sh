#!/bin/sh
# Engram MCP for Claude Code on macOS, installed only on a PC with engram_cloud_server.
# Usage: engram_mcp.sh <absolute engram path> <engram arguments>; the path is given so no other engram gets the token.
# The MCP starts `engram serve`, which syncs to Engram cloud with the token it inherits. Claude opened at login can
# start before the LaunchAgent publishes ENGRAM_CLOUD_TOKEN to launchd, so wait for it here (at most 15 seconds).
# The token is never written to a file.
engram=$1
shift
if [ -z "${ENGRAM_CLOUD_TOKEN:-}" ]; then
  tries=0
  while [ "$tries" -lt 15 ]; do
    ENGRAM_CLOUD_TOKEN=$(launchctl getenv ENGRAM_CLOUD_TOKEN 2>/dev/null)
    if [ -n "$ENGRAM_CLOUD_TOKEN" ]; then
      export ENGRAM_CLOUD_TOKEN
      break
    fi
    tries=$((tries + 1))
    sleep 1
  done
fi
exec "$engram" "$@"
