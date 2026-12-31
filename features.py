import pandas as pd
import numpy as np

from sklearn.model_selection import KFold
from sklearn.preprocessing import TargetEncoder
from sklearn.impute import SimpleImputer


class FeatureProcessor:

    def __init__(
        self,
        target_col="TargetValue",
        n_folds=5,
        random_state=42,
        min_cardinality_ratio_for_interaction=0.5,
        winsorize_pct=99,
        smoothing=20
    ):
        self.target_col = target_col
        self.n_folds = n_folds
        self.random_state = random_state
        self.cardinality_ratio = min_cardinality_ratio_for_interaction
        self.winsorize_pct = winsorize_pct
        self.smoothing = smoothing

        self.interactions = [
            ("Spec_BaseClass", "Spec_SubClass", "Base_Sub"),
            ("Spec_SubClass", "Spec_ReleaseSeries", "Sub_Release"),
            ("Spec_ReleaseSeries", "Spec_VariantModifier", "Release_Variant")
        ]

        self.freq_cols = [
            "VendorPartnerID",
            "RegionCode",
            "ProductConfigID",
            "Spec_BaseClass",
            "Spec_SubClass",
            "Spec_ReleaseSeries",
            "Spec_VariantModifier"
        ]

        self.target_encode_cols = [
            "VendorPartnerID",
            "ProductConfigID",
            "Spec_BaseClass",
            "Spec_SubClass",
            "Base_Sub",
            "Sub_Release",
            "Release_Variant"
        ]

        self.agg_specs = [
            ("VendorPartnerID", "OperationalHoursMeter", "Vendor_AvgHours"),
            ("VendorPartnerID", "AssetAge", "Vendor_AvgAge"),
            ("ProductConfigID", "OperationalHoursMeter", "Config_AvgHours")
        ]

    # 1. Basic Feature Engineering

    def _base_features(self, df):

        df = df.copy()

        # Fill categorical missing values
        cat_cols = df.select_dtypes(
            include=["object", "category", "string"]
        ).columns

        for col in cat_cols:
            df[col] = df[col].astype(object).fillna("Missing")

        # Date features
        df["TransactionDate"] = pd.to_datetime(df["TransactionDate"])

        df["TransactionYear"] = df["TransactionDate"].dt.year
        df["TransactionMonth"] = df["TransactionDate"].dt.month

        # Age and usage features
        df["AssetAge"] = (
            df["TransactionYear"] - df["ManufactureYear"]
        ).clip(lower=1)

        df["HoursPerYear"] = (
            df["OperationalHoursMeter"] / df["AssetAge"]
        )

        # Age groups used only for interaction
        age_group = pd.cut(
            df["AssetAge"],
            bins=[0, 3, 7, 12, 20, np.inf],
            labels=["VeryNew", "New", "Mid", "Old", "VeryOld"]
        ).astype("string").fillna("Missing")

        df["Usage_Age"] = (
            df["UtilizationTier"].astype(str) + "_" + age_group
        )

        # Categorical interactions
        for col1, col2, new_col in self.interactions:

            df[new_col] = (
                df[col1].astype(str) + "_" + df[col2].astype(str)
            )

        return df.drop(
            columns=["TransactionDate", "TransactionID"],
            errors="ignore"
        )

    # 2. Out-of-Fold Group Aggregation

    def _oof_mean(self, df, group_col, value_col):

        kfold = KFold(
            n_splits=self.n_folds,
            shuffle=True,
            random_state=self.random_state
        )

        result = np.full(len(df), np.nan)

        for train_idx, val_idx in kfold.split(df):

            train = df.iloc[train_idx]
            val = df.iloc[val_idx]

            group_means = train.groupby(group_col)[value_col].mean()

            result[val_idx] = (
                val[group_col]
                .map(group_means)
                .fillna(train[value_col].mean())
                .to_numpy()
            )

        return result

    # 3. Apply Learned Features

    def _add_features(self, df, training=False):

        df = df.copy()

        # Cap extreme HoursPerYear values
        df["HoursPerYear"] = df["HoursPerYear"].replace(
            [np.inf, -np.inf], np.nan
        ).clip(upper=self.hours_cap_)

        # Frequency encoding
        for col in self.freq_cols:

            df[f"{col}_freq"] = (
                df[col].map(self.freq_maps_[col]).fillna(0)
            )

        # Group average features
        for group_col, value_col, out_col in self.agg_specs:

            if training:

                df[out_col] = self._oof_mean(
                    df, group_col, value_col
                )

            else:

                df[out_col] = (
                    df[group_col]
                    .map(self.group_maps_[out_col])
                    .fillna(self.global_means_[value_col])
                )

        # Deviation features
        df["HoursAboveVendorAvg"] = (
            df["OperationalHoursMeter"] - df["Vendor_AvgHours"]
        )

        df["AgeAboveVendorAvg"] = (
            df["AssetAge"] - df["Vendor_AvgAge"]
        )

        return df

    # 4. Learn Training Statistics

    def _fit(self, train_df):

        df = self._base_features(train_df)

        # Remove high-cardinality interactions
        self.dropped_cols_ = []

        for _, _, col in self.interactions:

            ratio = df[col].nunique() / len(df)

            if ratio > self.cardinality_ratio:
                self.dropped_cols_.append(col)

        df = df.drop(columns=self.dropped_cols_)

        # Select available target encoding columns
        self.target_cols_ = [
            col for col in self.target_encode_cols
            if col in df.columns
        ]

        # Learn outlier cap
        self.hours_cap_ = (
            df["HoursPerYear"]
            .replace([np.inf, -np.inf], np.nan)
            .quantile(self.winsorize_pct / 100)
        )

        # Learn frequency mappings
        self.freq_maps_ = {}

        for col in self.freq_cols:

            self.freq_maps_[col] = (
                df[col].value_counts(dropna=False).to_dict()
            )

        # Learn group averages
        self.group_maps_ = {}
        self.global_means_ = {}

        for group_col, value_col, out_col in self.agg_specs:

            self.group_maps_[out_col] = (
                df.groupby(group_col)[value_col].mean().to_dict()
            )

            self.global_means_[value_col] = df[value_col].mean()

        # Target encoding with automatic cross-fitting
        self.target_encoder_ = TargetEncoder(
            target_type="continuous",
            smooth=self.smoothing,
            cv=self.n_folds,
            shuffle=True,
            random_state=self.random_state
        )

        encoded = self.target_encoder_.fit_transform(
            df[self.target_cols_].astype(str),
            np.log1p(df[self.target_col])
        )

        # Generate training features
        df = self._add_features(df, training=True)

        for i, col in enumerate(self.target_cols_):
            df[f"{col}_target_enc"] = encoded[:, i]

        # Learn numeric imputation
        self.numeric_cols_ = (
            df.select_dtypes(include="number")
            .columns.drop(self.target_col, errors="ignore")
            .tolist()
        )

        self.imputer_ = SimpleImputer(
            strategy="median",
            keep_empty_features=True
        )

        self.imputer_.fit(
            df[self.numeric_cols_].replace(
                [np.inf, -np.inf], np.nan
            )
        )

        return df

    # 5. Final Imputation and Formatting

    def _finish(self, df):

        df[self.numeric_cols_] = self.imputer_.transform(
            df[self.numeric_cols_].replace(
                [np.inf, -np.inf], np.nan
            )
        )

        cat_cols = df.select_dtypes(
            include=["object", "category", "string"]
        ).columns

        for col in cat_cols:

            df[col] = (
                df[col].astype(object)
                .fillna("Missing")
                .astype("category")
            )

        return df

    # 6. Fit

    def fit(self, train_df):

        self._fit(train_df)

        return self

    # 7. Transform Validation or Test Data

    def transform(self, df):

        df = self._base_features(df)

        df = df.drop(
            columns=self.dropped_cols_,
            errors="ignore"
        )

        encoded = self.target_encoder_.transform(
            df[self.target_cols_].astype(str)
        )

        df = self._add_features(df)

        for i, col in enumerate(self.target_cols_):
            df[f"{col}_target_enc"] = encoded[:, i]

        return self._finish(df)

    # 8. Fit and Transform Training Data

    def fit_transform(self, train_df):

        df = self._fit(train_df)

        return self._finish(df)
