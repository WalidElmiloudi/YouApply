"""Registry of available job sources. Add a new adapter class to ADAPTERS to enable it."""

from app.core.config import settings
from app.services.job_discovery.base import JobSourceAdapter
from app.services.job_discovery.sources.arbeitnow import ArbeitnowAdapter
from app.services.job_discovery.sources.ats import GreenhouseAdapter, LeverAdapter
from app.services.job_discovery.sources.demo import DemoAdapter
from app.services.job_discovery.sources.himalayas import HimalayasAdapter
from app.services.job_discovery.sources.manual import ManualImportAdapter
from app.services.job_discovery.sources.remoteok import RemoteOKAdapter
from app.services.job_discovery.sources.remotive import RemotiveAdapter
from app.services.job_discovery.sources.rss import CustomRSSAdapter, DreamjobAdapter, WeWorkRemotelyAdapter

ADAPTERS: dict[str, type[JobSourceAdapter]] = {
    cls.key: cls
    for cls in (
        DemoAdapter,
        DreamjobAdapter,
        RemotiveAdapter,
        RemoteOKAdapter,
        HimalayasAdapter,
        ArbeitnowAdapter,
        WeWorkRemotelyAdapter,
        GreenhouseAdapter,
        LeverAdapter,
        CustomRSSAdapter,
        ManualImportAdapter,
    )
}


def default_enabled(key: str) -> bool:
    if key == "demo":
        return settings.demo_mode
    if key == "greenhouse":
        return bool(settings.greenhouse_boards)
    if key == "lever":
        return bool(settings.lever_boards)
    if key == "custom_rss":
        return bool(settings.extra_rss_feeds)
    if key == "manual":
        return True
    return not settings.demo_mode  # live sources run when demo mode is off


def get_adapter(key: str) -> JobSourceAdapter:
    return ADAPTERS[key]()
