"""Compatibility for existing h4d commands and scripts. New code uses the named packages."""

from harness import __path__, __version__

if __name__ == "__main__":
    from harness.entrypoint import main

    raise SystemExit(main())

# Older scripts import h4d.io, h4d.humanoid.actions, etc. Resolve them in place
# without maintaining a second copy of the agent or adding checkout symlinks.
import sys
import humanoid
import self_evolution as evolution
import soft_body as mechanics
import solver_adapters as backends

for _name in ("humanoid", "evolution", "mechanics", "backends"):
    sys.modules[f"{__name__}.{_name}"] = globals()[_name]
