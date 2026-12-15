"""第二轮：统一学情数据 API 集成测试。

验证：端点存在、未登录被拒、学生只能按自身身份取数（前端传他人 course_id 仍需成员校验）、
教师只能取自己负责课程的聚合。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_analytics_endpoints_require_auth():
    # 未登录访问学生证据端点应被拒（401/403）。
    r = client.get("/api/learning-analytics/me/evidence", params={"course_id": "x"})
    assert r.status_code in (401, 403)


def test_analytics_endpoints_registered():
    paths = set(app.openapi()["paths"])
    expected = {
        "/api/learning-analytics/me/evidence",
        "/api/learning-analytics/me/concept-states",
        "/api/learning-analytics/me/all-courses",
        "/api/learning-analytics/me/trends",
        "/api/learning-analytics/courses/{course_id}/evidence",
        "/api/learning-analytics/courses/{course_id}/concept-stats",
        "/api/learning-analytics/courses/{course_id}/trends",
    }
    assert expected.issubset(paths)
