"""Task registry: public specs plus private specs when the private repo is cloned into private/."""
import importlib.util
from pathlib import Path

from .specs import TASKS as _PUBLIC

ROOT = Path(__file__).resolve().parents[1]


def all_tasks():
    tasks = dict(_PUBLIC)
    p = ROOT / "private" / "specs_private.py"
    if p.exists():
        spec = importlib.util.spec_from_file_location("specs_private", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for tid, t in mod.TASKS.items():
            tasks[tid] = {**t, "visibility": "private"}
    return tasks
