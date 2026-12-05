"""High-precision bond pricing engine."""

from bondengine.errors import (
    BondEngineError,
    PricingError,
    ScheduleError,
    TermSheetError,
)
from bondengine.daycount import DayCount, year_fraction
from bondengine.calendar import BusinessDayConvention, Calendar
from bondengine.schedule import (
    Bond,
    SchedulePeriod,
    SettledFlows,
    build_schedule,
    settled_flows,
)
from bondengine.conventions import YieldConvention
from bondengine.reference import (
    RiskMetrics,
    clean_price,
    dirty_price,
    risk,
    round_quote,
    solve_yield,
)
from bondengine.batch import BatchRisk, BondBatch, Solution
from bondengine.curve import ZeroCurve
from bondengine.demand import DemandCurve, fit_constant_elasticity
from bondengine.io import (
    OrderBookEntry,
    Quote,
    load_bonds_json,
    load_curve_csv,
    load_order_book_csv,
    load_quotes_csv,
)
from bondengine.synthetic import generate_bonds

__all__ = [
    "BondEngineError",
    "Bond",
    "BondBatch",
    "BatchRisk",
    "BusinessDayConvention",
    "Calendar",
    "DayCount",
    "DemandCurve",
    "PricingError",
    "OrderBookEntry",
    "Quote",
    "ScheduleError",
    "SchedulePeriod",
    "SettledFlows",
    "Solution",
    "TermSheetError",
    "YieldConvention",
    "ZeroCurve",
    "build_schedule",
    "clean_price",
    "dirty_price",
    "fit_constant_elasticity",
    "generate_bonds",
    "load_bonds_json",
    "load_curve_csv",
    "load_order_book_csv",
    "load_quotes_csv",
    "risk",
    "round_quote",
    "settled_flows",
    "solve_yield",
    "year_fraction",
    "RiskMetrics",
]
