"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.site_register import SiteRegisterService
from app.services.trench_layout import TrenchLayoutService
from app.services.stratum_record import StratumRecordService
from app.services.artifact_register import ArtifactRegisterService
from app.services.feature_record import FeatureRecordService
from app.services.photography_log import PhotographyLogService
from app.services.drawing_archive import DrawingArchiveService
from app.services.photo_handover import HandoverTicketService, handover_service
from app.services.soil_sample_tag import SoilSampleTagService
from app.services.dating_test import DatingTestService
from app.services.restoration_record import RestorationRecordService
from app.services.conservation_env import ConservationEnvService
from app.services.ceramic_typology import CeramicTypologyService
from app.services.daily_journal import DailyJournalService
from app.services.survey_mapping import SurveyMappingService
from app.services.field_report import FieldReportService
from app.services.academic_paper import AcademicPaperService
from app.services.cooperation_team import CooperationTeamService
from app.services.public_outreach import PublicOutreachService

SERVICES: dict[str, BaseModuleService] = {
    "site_register": SiteRegisterService(),
    "trench_layout": TrenchLayoutService(),
    "stratum_record": StratumRecordService(),
    "artifact_register": ArtifactRegisterService(),
    "feature_record": FeatureRecordService(),
    "photography_log": PhotographyLogService(),
    "drawing_archive": DrawingArchiveService(),
    # 失联摄影交件单：中断恢复续办的核心领域服务；多个入口别名指向同一实例，
    # 保证无论测试/前端使用哪种模块命名，操作的都是同一份交件单数据。
    "photo_handover": handover_service,
    "photo-handover": handover_service,
    "handover_ticket": handover_service,
    "handover": handover_service,
    "lost_contact_ticket": handover_service,
    "lost-contact": handover_service,
    "photo_transfer": handover_service,
    "soil_sample_tag": SoilSampleTagService(),
    "dating_test": DatingTestService(),
    "restoration_record": RestorationRecordService(),
    "conservation_env": ConservationEnvService(),
    "ceramic_typology": CeramicTypologyService(),
    "daily_journal": DailyJournalService(),
    "survey_mapping": SurveyMappingService(),
    "field_report": FieldReportService(),
    "academic_paper": AcademicPaperService(),
    "cooperation_team": CooperationTeamService(),
    "public_outreach": PublicOutreachService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
