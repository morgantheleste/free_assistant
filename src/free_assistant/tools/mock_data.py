"""Données fictives des abonnés simulés (aucune donnée réelle)."""

from __future__ import annotations

from typing import Any


def _speedtests(downs: list[float], up: float) -> list[dict[str, Any]]:
    return [
        {"date": f"2026-12-{12 + i:02d}", "down_mbps": d, "up_mbps": up}
        for i, d in enumerate(downs)
    ]


SUBSCRIBERS: dict[str, dict[str, Any]] = {
    # Ligne cuivre instable : mène à la branche "oui" de fixed_n1
    "S-FIX-001": {
        "label": "Freebox sur ligne cuivre, instable aux heures de pointe",
        "domain": "ligne_fixe",
        "tools": {
            "line_metrics": {
                "sync_events": 4,
                "snr_variation": "3.8 dB",
                "crc_rate": "1250 /h",
                "fec_rate": "8900 /h",
                "attenuation": "31.5 dB",
            },
            "speedtest_history": {
                "tests": _speedtests([17.8, 16.9, 9.4, 15.2, 7.1, 14.8, 6.3], up=0.9)
            },
            "check_access_profile": {
                "provisioned_rate": "20 Mbit/s",
                "dslam_profile": "ADSL2+ interleaved",
                "ont_profile": "n/a (ligne cuivre)",
            },
            "ping_freebox": {"loss": "20 %", "rtt_avg_ms": 48, "rtt_max_ms": 210},
        },
    },
    # Ligne stable : mène à la branche "non" de fixed_n1 (souci Wi-Fi/LAN)
    "S-FIX-002": {
        "label": "Freebox fibre, ligne stable, débit Wi-Fi dégradé",
        "domain": "ligne_fixe",
        "tools": {
            "line_metrics": {
                "sync_events": 0,
                "snr_variation": "0.4 dB",
                "crc_rate": "12 /h",
                "fec_rate": "150 /h",
                "attenuation": "12.1 dB",
            },
            "speedtest_history": {
                "tests": _speedtests([912, 905, 918, 899, 921, 910, 908], up=300)
            },
            "check_access_profile": {
                "provisioned_rate": "1 Gbit/s",
                "dslam_profile": "n/a (FTTH)",
                "ont_profile": "GPON 1G",
            },
            "ping_freebox": {"loss": "0 %", "rtt_avg_ms": 6, "rtt_max_ms": 11},
        },
    },
    "S-MOB-001": {
        "label": "Forfait mobile, appels coupés et data instable selon le lieu",
        "domain": "mobile",
        "tools": {
            "network_incident_check": {
                "voice": {"incident": False, "detail": None},
                "data": {"incident": True, "detail": "Dégradation data 4G sur le site local (en cours)"},
            },
            "cell_capacity_snapshot": {
                "prb_utilization": "92 %",
                "drop_call_rate": "3.1 %",
                "throughput_p50": "18 Mbit/s",
                "throughput_p10": "2.4 Mbit/s",
            },
            "radio_quality_check": {
                "rsrp": "-112 dBm",
                "rsrq": "-15 dB",
                "sinr": "2 dB",
                "handover_fail_rate": "6.5 %",
            },
            "check_subscriber_features": {"volte": True, "vowifi": False, "5g": True},
            "sim_health_check": {
                "auth_errors": 0,
                "sim_swap_history": "aucun changement sur 12 mois",
                "profile_refresh": "à jour",
            },
        },
    },
    "S-BIL-001": {
        "label": "Prélèvement rejeté, service partiellement restreint",
        "domain": "facturation_et_compte",
        "tools": {
            "payment_status": {
                "mandate_status": "actif",
                "last_debit_result": "rejeté (provision insuffisante)",
                "rejection_reason": "AM04",
                "outstanding_amount": "39.99 EUR",
            },
            "portal_cache_check": {
                "replication_lag": "42 min",
                "cache_age": "55 min",
                "last_sync": "2026-12-19T08:10:00",
            },
            "reactivation_eta": {
                "default_range": [15, 240],
                "note": "Réactivation automatique après régularisation du paiement.",
            },
            "account_validation": {
                "iban_format": "valide",
                "mandate_signature": "présente",
                "identity_match": "conforme",
                "billing_address": "conforme",
            },
        },
    },
}

APPOINTMENT_SLOTS: list[str] = [
    "2027-01-04 08:00-12:00",
    "2027-01-04 13:00-17:00",
    "2027-01-05 08:00-12:00",
    "2027-01-06 13:00-17:00",
]
