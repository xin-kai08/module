"""RGB reconstruction CLI. See docs/staged-reconstruction.md for stage handoffs."""

from recon.workspace import save  # Public helper retained for server.py.
from recon.pipeline import main

if __name__ == "__main__":
    main()
