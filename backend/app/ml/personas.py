"""Synthetic customer profiles and historical transactions for personalised anomaly detection.

All personas, transactions, and handles are 100% synthetic demonstration data. No real Paytm
user records or bank histories exist anywhere in this codebase.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

# Anchor reference date for deterministic synthetic histories
_REF_NOW = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)


@dataclass(frozen=True)
class HistoricalTransaction:
    """One synthetic historical transaction belonging to a demo persona."""

    transaction_id: str
    occurred_at: datetime
    amount: Decimal
    currency: str
    category: str
    merchant_id: str | None
    recipient_label: str


@dataclass(frozen=True)
class CustomerPersona:
    """A synthetic customer profile with representative payment behaviour."""

    profile_id: str
    display_name: str
    display_name_hi: str
    typical_behaviour: str
    typical_behaviour_hi: str
    transactions: tuple[HistoricalTransaction, ...]


def _tx(
    tx_id: str,
    days_ago: int,
    hour: int,
    amount: str,
    category: str,
    merchant_id: str | None,
    recipient_label: str,
) -> HistoricalTransaction:
    ts = (_REF_NOW - timedelta(days=days_ago)).replace(
        hour=hour, minute=15, second=0, microsecond=0
    )
    return HistoricalTransaction(
        transaction_id=tx_id,
        occurred_at=ts,
        amount=Decimal(amount),
        currency="INR",
        category=category,
        merchant_id=merchant_id,
        recipient_label=recipient_label,
    )


def _household_customer() -> CustomerPersona:
    # Includes the exact July-November electricity history (median INR 510, range 480-550)
    # plus regular broadband, gas, water, and kirana purchases (20 transactions total).
    txs = (
        _tx(
            "hh-el-jul", 150, 10, "480.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"
        ),
        _tx(
            "hh-el-aug", 120, 11, "525.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"
        ),
        _tx("hh-el-sep", 90, 10, "510.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("hh-el-oct", 60, 12, "495.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("hh-el-nov", 30, 11, "550.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx(
            "hh-bb-1",
            105,
            19,
            "799.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "hh-bb-2",
            75,
            19,
            "799.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "hh-bb-3",
            45,
            18,
            "799.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "hh-bb-4",
            15,
            20,
            "799.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx("hh-gs-1", 110, 14, "810.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx("hh-gs-2", 65, 15, "795.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx("hh-gs-3", 20, 14, "820.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx(
            "hh-wt-1",
            95,
            9,
            "320.00",
            "water",
            "mch_greenfield_water",
            "Greenfield Water Board",
        ),
        _tx(
            "hh-wt-2",
            35,
            9,
            "340.00",
            "water",
            "mch_greenfield_water",
            "Greenfield Water Board",
        ),
        _tx(
            "hh-kr-1", 28, 17, "420.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "hh-kr-2", 21, 18, "385.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "hh-kr-3", 14, 17, "510.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx("hh-kr-4", 9, 19, "460.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("hh-kr-5", 5, 18, "395.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("hh-kr-6", 2, 17, "440.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
    )
    return CustomerPersona(
        profile_id="household_customer",
        display_name="Household customer",
        display_name_hi="घरेलू ग्राहक",
        typical_behaviour="Recurring bills and groceries (electricity ₹480–₹550, median ₹510)",
        typical_behaviour_hi="नियमित बिल और किराना खर्च (बिजली ₹480–₹550, माध्य ₹510)",
        transactions=txs,
    )


def _college_student() -> CustomerPersona:
    txs = (
        _tx("cs-kr-1", 28, 13, "95.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx(
            "cs-kr-2", 25, 20, "140.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "cs-kr-3", 22, 14, "110.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "cs-kr-4", 18, 21, "180.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "cs-kr-5", 15, 13, "125.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "cs-kr-6", 11, 19, "160.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx("cs-kr-7", 8, 16, "90.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("cs-kr-8", 4, 20, "210.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("cs-kr-9", 2, 18, "135.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("cs-mb-1", 120, 15, "299.00", "broadband", "mch_harbour_mobile", "Harbour Mobile"),
        _tx("cs-mb-2", 90, 16, "299.00", "broadband", "mch_harbour_mobile", "Harbour Mobile"),
        _tx("cs-mb-3", 60, 15, "349.00", "broadband", "mch_harbour_mobile", "Harbour Mobile"),
        _tx("cs-mb-4", 30, 17, "299.00", "broadband", "mch_harbour_mobile", "Harbour Mobile"),
        _tx("cs-ed-1", 100, 11, "450.00", "education", "mch_lakeview_academy", "Lakeview Academy"),
        _tx("cs-ed-2", 70, 11, "480.00", "education", "mch_lakeview_academy", "Lakeview Academy"),
        _tx("cs-ed-3", 40, 12, "420.00", "education", "mch_lakeview_academy", "Lakeview Academy"),
        _tx("cs-ed-4", 10, 11, "460.00", "education", "mch_lakeview_academy", "Lakeview Academy"),
        _tx("cs-el-1", 32, 14, "350.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
    )
    return CustomerPersona(
        profile_id="college_student",
        display_name="College student",
        display_name_hi="कॉलेज छात्र",
        typical_behaviour="Small-value food, local retail (₹90–₹210), and mobile plans",
        typical_behaviour_hi="कम राशि के भोजन, स्थानीय खरीद (₹90–₹210) और मोबाइल प्लान",
        transactions=txs,
    )


def _salaried_professional() -> CustomerPersona:
    txs = (
        _tx("sp-el-1", 150, 10, "1420.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sp-el-2", 120, 10, "1510.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sp-el-3", 90, 11, "1380.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sp-el-4", 60, 10, "1460.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sp-el-5", 30, 10, "1490.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx(
            "sp-bb-1",
            120,
            9,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "sp-bb-2",
            90,
            9,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "sp-bb-3",
            60,
            9,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "sp-bb-4",
            30,
            9,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx("sp-gs-1", 75, 19, "920.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx("sp-gs-2", 25, 19, "940.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx("sp-ed-1", 95, 11, "3200.00", "education", "mch_lakeview_academy", "Lakeview Academy"),
        _tx("sp-ed-2", 35, 11, "3200.00", "education", "mch_lakeview_academy", "Lakeview Academy"),
        _tx(
            "sp-kr-1", 20, 20, "850.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sp-kr-2", 12, 19, "920.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx("sp-kr-3", 6, 20, "780.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("sp-kr-4", 2, 19, "890.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
    )
    return CustomerPersona(
        profile_id="salaried_professional",
        display_name="Salaried professional",
        display_name_hi="वेतनभोगी पेशेवर",
        typical_behaviour="Monthly utility bills (₹1,380–₹1,950) and recurring purchases",
        typical_behaviour_hi="मासिक उपयोगिता बिल (₹1,380–₹1,950) और नियमित खरीद",
        transactions=txs,
    )


def _senior_citizen() -> CustomerPersona:
    txs = (
        _tx("sc-el-1", 150, 9, "610.00", "electricity", "mch_ujala_vidyut", "उजाला विद्युत निगम"),
        _tx("sc-el-2", 120, 9, "640.00", "electricity", "mch_ujala_vidyut", "उजाला विद्युत निगम"),
        _tx("sc-el-3", 90, 10, "590.00", "electricity", "mch_ujala_vidyut", "उजाला विद्युत निगम"),
        _tx("sc-el-4", 60, 9, "620.00", "electricity", "mch_ujala_vidyut", "उजाला विद्युत निगम"),
        _tx("sc-el-5", 30, 10, "635.00", "electricity", "mch_ujala_vidyut", "उजाला विद्युत निगम"),
        _tx(
            "sc-wt-1", 110, 10, "260.00", "water", "mch_greenfield_water", "Greenfield Water Board"
        ),
        _tx("sc-wt-2", 80, 10, "275.00", "water", "mch_greenfield_water", "Greenfield Water Board"),
        _tx("sc-wt-3", 50, 10, "265.00", "water", "mch_greenfield_water", "Greenfield Water Board"),
        _tx("sc-wt-4", 20, 10, "270.00", "water", "mch_greenfield_water", "Greenfield Water Board"),
        _tx("sc-gs-1", 95, 11, "799.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx("sc-gs-2", 45, 11, "799.00", "gas", "mch_nilgiri_gas", "Nilgiri Gas Services"),
        _tx(
            "sc-kr-1", 24, 11, "340.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sc-kr-2", 18, 10, "310.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sc-kr-3", 12, 11, "365.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx("sc-kr-4", 7, 10, "330.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("sc-kr-5", 3, 11, "350.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
    )
    return CustomerPersona(
        profile_id="senior_citizen",
        display_name="Senior citizen",
        display_name_hi="वरिष्ठ नागरिक",
        typical_behaviour="Regular daytime utility and household expenses (₹260–₹799)",
        typical_behaviour_hi="दिन के समय नियमित बिजली, पानी, गैस और घरेलू खर्च (₹260–₹799)",
        transactions=txs,
    )


def _small_merchant() -> CustomerPersona:
    txs = (
        _tx(
            "sm-kr-1", 28, 10, "4800.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-2", 25, 11, "5200.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-3", 22, 10, "4950.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-4", 19, 12, "5400.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-5", 16, 10, "5100.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-6", 13, 11, "4700.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-7", 10, 10, "5300.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-8", 7, 11, "5050.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-9", 4, 10, "4900.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx(
            "sm-kr-10", 2, 11, "5150.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"
        ),
        _tx("sm-el-1", 120, 14, "2400.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sm-el-2", 90, 14, "2550.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sm-el-3", 60, 15, "2480.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx("sm-el-4", 30, 14, "2620.00", "electricity", "mch_sunrise_power", "Sunrise Power Ltd"),
        _tx(
            "sm-bb-1",
            90,
            16,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "sm-bb-2",
            60,
            16,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
        _tx(
            "sm-bb-3",
            30,
            16,
            "1950.00",
            "broadband",
            "mch_skyline_broadband",
            "Skyline Broadband",
        ),
    )
    return CustomerPersona(
        profile_id="small_merchant",
        display_name="Small merchant",
        display_name_hi="छोटा व्यापारी",
        typical_behaviour="Frequent supplier settlements (₹4,700–₹5,400) and shop utilities",
        typical_behaviour_hi="नियमित सप्लायर भुगतान (₹4,700–₹5,400) और दुकान के बिल",
        transactions=txs,
    )


def _new_customer() -> CustomerPersona:
    txs = (
        _tx("nc-1", 14, 15, "250.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
        _tx("nc-2", 6, 18, "320.00", "local_retail", "mch_corner_kirana", "Corner Kirana Store"),
    )
    return CustomerPersona(
        profile_id="new_customer",
        display_name="New customer (sparse history)",
        display_name_hi="नया ग्राहक (कम इतिहास)",
        typical_behaviour="Only 2 recorded payments — demonstrates insufficient-history handling",
        typical_behaviour_hi="केवल 2 पिछले भुगतान — अपर्याप्त इतिहास स्थिति का उदाहरण",
        transactions=txs,
    )


_PERSONAS: dict[str, CustomerPersona] = {
    p.profile_id: p
    for p in (
        _household_customer(),
        _college_student(),
        _salaried_professional(),
        _senior_citizen(),
        _small_merchant(),
        _new_customer(),
    )
}


def list_personas() -> list[CustomerPersona]:
    """Return all synthetic customer profiles in display order."""
    return list(_PERSONAS.values())


def get_persona(profile_id: str) -> CustomerPersona | None:
    """Return a synthetic customer profile by id, or None if unknown."""
    return _PERSONAS.get(profile_id)
