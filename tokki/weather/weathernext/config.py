"""Configuration loading and light validation."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Site:
    name: str
    wsta: str
    lat: float
    lon: float
    elev: float | None = None

    def __post_init__(self) -> None:
        if not (-90 <= self.lat <= 90):
            raise ValueError(f"{self.name}: lat {self.lat} out of range")
        if not (-180 <= self.lon <= 180):
            raise ValueError(f"{self.name}: lon {self.lon} out of range")
        if len(self.wsta) != 4:
            raise ValueError(f"{self.name}: wsta must be 4 characters, got {self.wsta!r}")


@dataclass
class Config:
    bigquery: dict[str, Any]
    schema: dict[str, Any]
    run: dict[str, Any]
    srad: dict[str, Any]
    sites: list[Site] = field(default_factory=list)
    seasonal: dict[str, Any] = field(default_factory=dict)

    @property
    def as_of(self) -> date:
        v = self.run.get("as_of")
        return date.fromisoformat(v) if v else date.today()

    @property
    def season_start(self) -> date:
        return date.fromisoformat(self.run["season_start"])

    @property
    def horizon_days(self) -> int:
        return int(self.run.get("forecast_horizon_days", 15))

    @property
    def output_dir(self) -> Path:
        return Path(self.run.get("output_dir", "./out"))


def load_config(path: str | Path) -> Config:
    data = yaml.safe_load(Path(path).read_text())
    sites = [Site(**s) for s in data.get("sites", [])]
    if not sites:
        raise ValueError("config has no sites")
    horizon = int(data.get("run", {}).get("forecast_horizon_days", 15))
    if not (1 <= horizon <= 15):
        raise ValueError("forecast_horizon_days must be within 1..15")
    return Config(
        bigquery=data["bigquery"],
        schema=data["schema"],
        run=data.get("run", {}),
        srad=data.get("srad", {}),
        sites=sites,
        seasonal=data.get("seasonal", {}),
    )
