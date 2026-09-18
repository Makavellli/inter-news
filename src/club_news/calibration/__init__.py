"""编辑策略校准: 采集纠偏信号 + LLM 调整提案(确定性校验, 不自动改配置)。"""

from club_news.calibration.proposer import (
    CalibrationProposer,
    MockCalibrationProposer,
    OpenAICompatCalibrationProposer,
    build_calibration_prompt,
    build_calibration_proposer,
    resolve_calibration_system_prompt,
    validate_proposal,
)
from club_news.calibration.signals import collect_calibration_signals

__all__ = [
    "CalibrationProposer",
    "MockCalibrationProposer",
    "OpenAICompatCalibrationProposer",
    "build_calibration_prompt",
    "build_calibration_proposer",
    "collect_calibration_signals",
    "resolve_calibration_system_prompt",
    "validate_proposal",
]
