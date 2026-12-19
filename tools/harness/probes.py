"""Finite sensitivity checks in disposable copies of explicitly watched files."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory


def evaluate(project, probes):
    if not isinstance(probes, list) or not probes:
        raise ValueError("expected a nonempty probe list")
    files = project.manifest(project.root)
    ids = set()
    results = []
    for probe in probes:
        fields = {"id", "path", "before", "after", "check", "failure"}
        if (not isinstance(probe, dict) or set(probe) != fields or
                not all(isinstance(v, str) and v.strip() for v in probe.values())):
            raise ValueError("invalid probe")
        name, key, suite = probe["path"], probe["id"], probe["check"]
        if (name not in files or name == "harness.json" or name.startswith("harness/")
                or suite not in project.commands or key in ids or probe["before"] == probe["after"]):
            raise ValueError("unknown or duplicate probe target")
        ids.add(key)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for item in files:
                (root/item).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(project.root/item, root/item)
            path = root/name
            original = path.read_text(encoding="utf-8")
            if original.count(probe["before"]) != 1:
                raise ValueError(f"{key}: probe must match exactly once")
            control = project.run(root, [suite])
            if control.returncode or probe["failure"] in control.stdout or project.manifest(root) != files:
                raise ValueError(f"{key}: invalid control run")
            path.write_text(original.replace(probe["before"], probe["after"]), encoding="utf-8")
            result = project.run(root, [suite])
            status = "survived"
            if result.returncode:
                status = "detected" if result.returncode == 1 and probe["failure"] in result.stdout else "invalid"
            results.append({"id": key, "result": status})
    if project.manifest(project.root) != files:
        raise ValueError("inputs changed during measurement")
    return {"probes": results, "detected": sum(r["result"] == "detected" for r in results),
            "total": len(results)}
