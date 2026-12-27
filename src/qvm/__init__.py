"""Quantum Virtual Machine (QVM) core package.

Kept intentionally lightweight: submodules are imported explicitly so bare
installs stay fast and optional extras degrade cleanly via MissingBackendError.
"""

__version__ = "0.5.2"
__all__ = ["__version__"]
