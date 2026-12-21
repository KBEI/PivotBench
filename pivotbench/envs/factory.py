"""Single construction point for the shared enterprise-network environment.

集中创建企业网络环境，供不同评测接口复用。
"""

from __future__ import annotations

from typing import Any


def create_enterprise_env(config: dict[str, Any]):
    """Create a shared enterprise environment for any resource source. The scenario loader and
    resource adapters handle source selection for all evaluation interfaces.

    为不同资源来源创建统一的企业网络环境。场景加载器和资源模块负责选择具体来源，各评测接口共用此入口。
    """
    from pivotbench.envs.enterprise.env import EnterpriseEnv

    return EnterpriseEnv(config)


__all__ = ["create_enterprise_env"]
