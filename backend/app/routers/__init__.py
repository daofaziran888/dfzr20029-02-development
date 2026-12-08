"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import handover, resource, sentiment_api

# handover 必须排在 resource 之前：/api/handover/{no} 这类固定前缀路径
# 要先于 /api/{module}/{entry_id} 的整型路径参数匹配。
ROUTERS = [handover, resource, sentiment_api]
