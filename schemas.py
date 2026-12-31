import json
from datetime import date
from pathlib import Path
from typing import Literal, Optional, Any
from pydantic import BaseModel, Field, model_validator

BASE_DIR = Path(__file__).parent

with open(BASE_DIR / "variant_config.json", encoding="utf-8") as f:
    VARIANT_CONFIG = json.load(f)

with open(BASE_DIR / "defaults_config.json", encoding="utf-8") as f:
    DEFAULTS_CONFIG = json.load(f)

VALID_REGIONS = set(DEFAULTS_CONFIG["ui_choices"]["RegionCode"])

ALL_SPEC_COLS = {
    f"col{i}" for i in range(1, 31) if i not in (2, 17, 26)
} | {"CabinType", "Forks", "DrivetrainType"}


class EquipmentInput(BaseModel):
    FunctionalClassification: str
    ManufactureYear: int = Field(..., ge=1990)
    OperationalHoursMeter: Optional[float] = Field(default=None, ge=0,
                                                   allow_inf_nan=False)
    UtilizationTier: Optional[Literal['High','Medium','Low']] = None
    RegionCode: Optional[str] = None
    TransactionDate: date = Field(default_factory=date.today)
    specs: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_variant_and_specs(self) -> "EquipmentInput":
        # 1. Confirm the machine variant exists
        cfg = VARIANT_CONFIG.get(self.FunctionalClassification)
        if cfg is None:
            raise ValueError(
                f"Unknown FunctionalClassification: '{self.FunctionalClassification}'"
            )

        # 2. Confirm RegionCode (only if the user provided one)
        if self.RegionCode is not None and self.RegionCode not in VALID_REGIONS:
            raise ValueError(f"Unknown RegionCode: '{self.RegionCode}'")

        # 3. Check year bounds dynamically on each request
        if self.ManufactureYear > date.today().year:
            raise ValueError(
                f"ManufactureYear cannot be in the future (got {self.ManufactureYear})"
            )
        if self.ManufactureYear > self.TransactionDate.year:
            raise ValueError(
                f"ManufactureYear ({self.ManufactureYear}) cannot be after "
                f"TransactionDate year ({self.TransactionDate.year})"
            )

        defaults = cfg["defaults"]
        options = cfg["options"]

        for col, val in self.specs.items():
            if col not in ALL_SPEC_COLS:
                raise ValueError(f"Unknown spec field: '{col}'")
            if col not in defaults:
                raise ValueError(
                    f"Spec '{col}' does not apply to '{self.FunctionalClassification}'"
                )
            if col in options:
                if val not in options[col]:
                    raise ValueError(
                        f"Invalid value '{val}' for '{col}'. Allowed: {options[col]}"
                    )
            elif val != defaults[col]:
                raise ValueError(
                    f"Spec '{col}' is fixed to '{defaults[col]}' for "
                    f"'{self.FunctionalClassification}'"
                )

        return self

class ModelBreakdown(BaseModel):
    xgboost: float = Field(..., ge=0)
    lightgbm: float = Field(..., ge=0)
    hist_gradient_boost: float = Field(..., ge=0)

class PredictionResponse(BaseModel):
    variant: str = Field(..., min_length=1)
    predicted_price: float = Field(..., ge=0)
    breakdown: ModelBreakdown
    weights: dict[str, float]

class VariantOptionsResponse(BaseModel):
    variant: str
    options: dict[str, list[Any]]
    defaults: dict[str, Any]