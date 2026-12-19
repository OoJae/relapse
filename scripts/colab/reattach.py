"""Pick up a machine that is still running after its access token ran out (Colab's last one hour).

Run with the Colab CLI's own Python: reattach.py SESSION ENDPOINT. Asks Colab for a fresh token for that
machine and stores it where the CLI looks. Exit code 3 if Colab no longer lists the machine.
"""
import os
import sys

from colab_cli.auth import AuthProvider
from colab_cli.commands.session import spawn_keep_alive
from colab_cli.common import state
from colab_cli.state import SessionState

name, endpoint = sys.argv[1:3]
state.auth_provider = AuthProvider("adc")
found = next((a for a in state.client.list_assignments() if a.endpoint == endpoint), None)
if not found:
    print("GONE")
    raise SystemExit(3)
s = state.store.get(name)
if not s or s.endpoint != endpoint:
    s = SessionState(name=name, token="", url="", endpoint=endpoint, variant=found.variant.name,
                     accelerator=found.accelerator.value)
s.token, s.url = found.runtime_proxy_info.token, found.runtime_proxy_info.url
state.store.add(s)          # before the keep-alive starts: it looks itself up here
try:
    os.kill(s.keep_alive_pid or -999999, 0)
except OSError:
    s.keep_alive_pid = spawn_keep_alive(endpoint, name, auth_provider=state.auth_provider, config_path=state.config_path)
    state.store.add(s)
print("REATTACHED, token good for", found.runtime_proxy_info.token_expires_in_seconds, "seconds")
