"""FastAPI 应用入口：uvicorn app.main:app。

每个模块提供一个 APIRouter（变量名 router），在这里挂接到 /api/v1。
U3、U4 只在下面增加自己的 include_router 这一行。
"""

from fastapi import FastAPI
from starlette.routing import Route

from app.agent_runs import api as agent_runs_api
from app.agent_runs import models as agent_run_models  # noqa: F401
from app.assistant import api as assistant_api
from app.core.errors import install_error_handling
from app.identity import api as identity_api

# 导入表模型，登记到 Base.metadata（建表、恢复初始数据、迁移都依赖它）
from app.identity import models as identity_models  # noqa: F401
from app.masterdata import models as masterdata_models  # noqa: F401
from app.mcp_gateway.auth import mcp_token_router
from app.mcp_gateway.server import mcp_asgi, mcp_lifespan
from app.purchase import api as purchase_api
from app.simulation import api as simulation_api

app = FastAPI(title="栖木采购 API", version="v1", lifespan=mcp_lifespan)
install_error_handling(app)

app.include_router(identity_api.router, prefix="/api/v1")

app.include_router(purchase_api.router, prefix="/api/v1")
app.include_router(simulation_api.router, prefix="/api/v1")

app.include_router(assistant_api.router, prefix="/api/v1")
app.include_router(mcp_token_router, prefix="/api/v1")
app.include_router(agent_runs_api.router, prefix="/api/v1")
app.router.routes.append(Route("/mcp", endpoint=mcp_asgi, methods=["GET", "POST", "DELETE"]))
