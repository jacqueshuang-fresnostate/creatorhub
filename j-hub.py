"""J-hub CLI. Share the installer with the legacy creatorhub.py entry point."""
from creatorhub import main

if __name__ == "__main__":
    raise SystemExit(main())
