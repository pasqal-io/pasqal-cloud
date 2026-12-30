from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class VersionBuildHook(BuildHookInterface):
    """Write the version and its deprecation date, 365 days after the build."""

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:  # noqa: ARG002
        root = Path(self.root)

        # A source distribution already has the file: keep its deprecation date.
        if (root / "PKG-INFO").exists():
            return

        deprecation_date = (datetime.today() + timedelta(days=365)).strftime("%Y-%m-%d")

        (root / "pasqal_cloud" / "_version.py").write_text(
            f'__version__ = "{self.metadata.version}"\n'
            f'deprecation_date = "{deprecation_date}"\n',
            encoding="utf-8",
        )
