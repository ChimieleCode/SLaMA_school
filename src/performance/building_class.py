"""
Risk classes of the Italian seismic classification of buildings (Sismabonus).

`get_ISV_risk_class` (IS-V ratio [-]), `get_PAM_risk_class` (PAM in % of the reconstruction cost)
and `get_risk_class`, the worse of the two, as `RiskClass`.

Changes from Michele's original implementation (commit 1a29efe):
- `RiskClass` is imported from `src.enums` (was `model.enums`); arguments and returns documented.
- The commented-out duplicate of `get_PAM_risk_class` is removed. Thresholds are unchanged.
"""
from src.enums import RiskClass


def get_ISV_risk_class(IS_V: float) -> RiskClass:
    """
    Returns the risk class given IS-V

    Args:
        IS_V (float): ratio between the life-safety capacity and demand accelerations [-]

    Returns:
        RiskClass: class from A+ (IS-V above 1) to F (IS-V up to 0.15)
    """
    if IS_V > 1:
        return RiskClass.Ap

    if IS_V > 0.8:
        return RiskClass.A

    if IS_V > 0.6:
        return RiskClass.B

    if IS_V > 0.45:
        return RiskClass.C

    if IS_V > 0.3:
        return RiskClass.D

    if IS_V > 0.15:
        return RiskClass.E

    return RiskClass.F


def get_PAM_risk_class(PAM: float) -> RiskClass:
    """
    Returns the risk class given PAM

    Args:
        PAM (float): average annual loss as a percentage of the reconstruction cost [%]

    Returns:
        RiskClass: class from A+ (PAM up to 0.5 %) to G (PAM above 7.5 %)
    """
    if PAM <= 0.5 :
        return RiskClass.Ap

    if PAM <= 1.:
        return RiskClass.A

    if PAM <= 1.5:
        return RiskClass.B

    if PAM <= 2.5:
        return RiskClass.C

    if PAM <= 3.5:
        return RiskClass.D

    if PAM <= 4.5:
        return RiskClass.E

    if PAM <= 7.5:
        return RiskClass.F

    return RiskClass.G


def get_risk_class(IS_V: float, PAM: float) -> RiskClass:
    """
    Returns the lowest risk class given IS-V and PAM

    Args:
        IS_V (float): life-safety capacity/demand ratio [-]
        PAM (float): average annual loss [%]

    Returns:
        RiskClass: the worse of the classes given by IS-V and PAM
    """
    return max(
        get_ISV_risk_class(IS_V),
        get_PAM_risk_class(PAM)
    )
