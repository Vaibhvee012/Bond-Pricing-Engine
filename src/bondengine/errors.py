"""Domain-specific exceptions for the bond pricing engine."""


class BondEngineError(Exception):
    """Base exception for bond engine errors."""


class TermSheetError(BondEngineError):
    """Raised when a term sheet is invalid."""


class ScheduleError(BondEngineError):
    """Raised when a bond schedule cannot be constructed."""


class PricingError(BondEngineError):
    """Raised when a bond cannot be priced."""
