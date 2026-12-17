"""Compare the invoking plugin's on-disk manifest with a local Maigo checkout."""

import argparse
import json
import sys
from pathlib import Path


def manifest(root: Path, host: str) -> dict:
    path = root / f".{host}-plugin/plugin.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("name") != "maigo"
        or not isinstance(data.get("version"), str)
        or not data["version"]
    ):
        raise ValueError(f"Invalid Maigo manifest: {path}")
    return data


def diagnose(root: Path, host: str, checkout: Path | None) -> dict:
    loaded = manifest(root, host)
    version = loaded["version"]
    candidate = None
    if checkout is not None:
        candidate = manifest(checkout, host)["version"]
    if candidate is None:
        comparison = "unavailable"
    elif candidate == version:
        comparison = "same_version"
    elif candidate.partition("+")[0] == version.partition("+")[0]:
        comparison = "different_build"
    else:
        comparison = "different_version"
    hooks = loaded.get("hooks")
    if hooks is None:
        path = root / "hooks/hooks.json"
        hooks = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(hooks, dict) or not isinstance(hooks.get("hooks", {}), dict):
        raise ValueError("Invalid hook configuration")
    return {
        "host": host,
        "plugin_root": str(root),
        "version": version,
        "checkout": str(checkout) if checkout else None,
        "checkout_version": candidate,
        "comparison": comparison,
        "python": sys.executable,
        "python_version": sys.version.split()[0],
        "configured_events": sorted(k for k, v in hooks.get("hooks", {}).items() if v),
        "explicit_verification": (root / "scripts/verify_task.py").is_file(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, choices=["claude", "codex"])
    parser.add_argument("--checkout", type=Path)
    args = parser.parse_args()
    checkout = args.checkout
    if (
        checkout is None
        and (Path.cwd() / "scripts/validate_plugin.py").is_file()
        and (Path.cwd() / f".{args.host}-plugin/plugin.json").is_file()
    ):
        checkout = Path.cwd()
    try:
        result = diagnose(
            Path(__file__).resolve().parents[1],
            args.host,
            checkout.resolve() if checkout else None,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
