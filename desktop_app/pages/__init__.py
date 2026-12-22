"""《指语连心》一功能一模块一页 —— 全部 10 个独立页面模块。"""

from desktop_app.pages.page_anti_hallucination import AntiHallucinationPage
from desktop_app.pages.page_avatar_stage import AvatarStagePage
from desktop_app.pages.page_dialect_studio import DialectStudioPage
from desktop_app.pages.page_downlink_asr import DownlinkAsrPage
from desktop_app.pages.page_gov_plain import GovPlainPage
from desktop_app.pages.page_medical_triage import MedicalTriagePage
from desktop_app.pages.page_ollama_config import OllamaConfigPage
from desktop_app.pages.page_overview import OverviewPage
from desktop_app.pages.page_privacy_audit import PrivacyAuditPage
from desktop_app.pages.page_uplink_sign import UplinkSignPage

__all__ = [
    "OverviewPage",
    "UplinkSignPage",
    "DownlinkAsrPage",
    "AvatarStagePage",
    "MedicalTriagePage",
    "GovPlainPage",
    "AntiHallucinationPage",
    "DialectStudioPage",
    "PrivacyAuditPage",
    "OllamaConfigPage",
]
