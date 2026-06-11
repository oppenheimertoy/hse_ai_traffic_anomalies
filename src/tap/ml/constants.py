# имена тиров фиксируют порядок входа stacking-модели
TIER_NAMES = (
    "tier1_rules",
    "tier2_zscore",
    "tier3_iforest",
    "tier4_ft",
    "tier5_patchtst",
    "tier6_chronos",
)

STACK_DIM = 2 * len(TIER_NAMES)
