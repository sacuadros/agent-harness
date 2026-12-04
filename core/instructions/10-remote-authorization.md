## Remote operation authorization

Permission to develop locally does not cover remote execution or file transfer. Before remote work, the user has to name the destination, the operation, and the credential or session to use. If any of the three is missing or unclear, ask and stay local; do not probe the destination to find out.

- Without that authorization, do not look for, inspect, or reuse SSH agents, ControlMaster sockets, credentials, or signed-in sessions. Finding one available, or seeing no approval prompt, is not permission.
- The boundary holds whatever the spelling: direct commands, wrappers, interpreters, libraries, and subagents. Pass the authorized scope to subagents; delegating does not widen it.
- Within the authorized scope, remote work is allowed. Keep any stricter user instruction or runtime restriction, and do not change approval settings to get through.
