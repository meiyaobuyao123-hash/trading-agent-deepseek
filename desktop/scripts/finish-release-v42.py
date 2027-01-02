"""Desktop launcher. Release selection and authorization live in one implementation."""
import runpy
from pathlib import Path
runpy.run_path(str(Path(__file__).with_name("publish-v42.py")),run_name="__main__")
