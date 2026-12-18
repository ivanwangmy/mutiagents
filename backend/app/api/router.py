from fastapi import APIRouter

from app.api.routes import (
    admin,
    admin_curriculum,
    agents,
    auth,
    benchmark_eval,
    classroom,
    conversations,
    courses,
    experiences,
    knowledge,
    learning,
    learning_analytics,
    learning_extraction,
    memories,
    presentations,
    system,
    tasks,
    teacher,
    teaching,
    tools,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(benchmark_eval.router)
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(admin_curriculum.router)
api_router.include_router(knowledge.admin_router)
api_router.include_router(knowledge.router)
api_router.include_router(courses.router)
api_router.include_router(courses.curriculum_router)
api_router.include_router(teacher.router)
api_router.include_router(teaching.router)
api_router.include_router(presentations.router)
api_router.include_router(classroom.router)
api_router.include_router(learning.router)
api_router.include_router(learning.admin_router)
api_router.include_router(learning_analytics.router)
api_router.include_router(learning_extraction.router)
api_router.include_router(agents.router)
api_router.include_router(memories.router)
api_router.include_router(experiences.router)
api_router.include_router(conversations.router)
api_router.include_router(tasks.router)
api_router.include_router(tools.router)
