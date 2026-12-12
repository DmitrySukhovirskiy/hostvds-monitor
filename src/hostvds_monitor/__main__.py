"""Run the read-only CLI as a package module."""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
