from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"


class Settings(BaseSettings):
    """后端统一配置，全部来自环境变量 / backend/.env。"""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    # Benchmark 专用评测模式：默认关闭；仅允许在独立测试环境显式启用。
    benchmark_eval_mode: bool = False
    benchmark_env_marker: str = "BENCH-EVAL-LOCAL"
    benchmark_db_root: str = "./data/benchmark_eval"
    app_name: str = "AI 智播课堂"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"

    database_url: str = "sqlite+aiosqlite:///./data/app.db"
    checkpointer_backend: str = "sqlite"
    langgraph_checkpoint_db: str = "./data/langgraph_checkpoints.db"
    langgraph_store_db: str = "./data/langgraph_store.db"

    # SSE 多进程广播：配置 REDIS_URL 后使用 Redis Pub/Sub，留空则退化为进程内广播
    redis_url: str = ""
    event_channel_prefix: str = "classroom:sse:"

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    deepseek_thinking_enabled: bool = False

    # Volcengine Ark uses the OpenAI-compatible Chat Completions API. Its model
    # value is usually a deployed endpoint ID (or an Ark model ID).
    ark_api_key: str = ""
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    ark_model: str = ""

    max_output_tokens: int = 1600
    max_context_tokens: int = 3000
    task_token_budget: int = 32000
    task_max_model_calls: int = 8
    task_max_messages: int = 12
    task_max_turns: int = 10
    task_max_seconds: int = 120
    # 讨论收尾预留：每轮调用前若剩余预算不足以覆盖该值，提前进入收尾
    task_final_reserve_tokens: int = 800

    # 工具执行预算与并发控制
    task_max_tool_calls: int = 12
    tool_max_parallel: int = 3
    tool_retry_delay_seconds: float = 0.2

    # 文件工具授权范围：用户文件只能来自这些目录（逗号分隔，相对路径基于 backend 目录）。
    # 留空表示完全禁用文件读取/搜索/导出，避免默认放开服务器任意文件。
    file_access_roots: str = "./data/user_files"
    # 项目知识库目录：Knowledge Retrieval 只读取这里的文档（纳入版本管理）
    knowledge_base_dir: str = "./knowledge"
    # 单个文件读取上限，防止超大文件拖垮进程
    file_max_read_bytes: int = 20 * 1024 * 1024
    # 导出文件统一落在授权根目录下的子目录
    file_export_subdir: str = "exports"

    # Skill 结果机器校验：无效结果最多允许模型修复的次数
    skill_repair_attempts: int = 2
    skill_plan_limit: int = 3

    memory_retrieval_limit: int = 3
    memory_retrieval_min_score: float = 0.35
    memory_extraction_enabled: bool = True
    memory_extraction_transcript_chars: int = 600

    experience_extraction_enabled: bool = True
    experience_extraction_transcript_chars: int = 700
    experience_extraction_max_per_agent: int = 2
    experience_retrieval_limit: int = 3
    experience_retrieval_min_score: float = 0.4
    # 教学经验升级为 active 前，至少需要多少个不同用例通过验证
    teaching_experience_min_validations: int = 2

    # 学生个体记忆：按学校/课程/学生隔离，只在课堂对话中注入当前学生本人记忆
    student_memory_enabled: bool = True
    student_memory_retrieval_limit: int = 3
    student_memory_retrieval_min_score: float = 0.35

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # 用户会话：PostgreSQL 会话表是唯一权威源，Cookie 只保存随机 Token
    session_cookie_name: str = "ai_classroom_session"
    session_token_bytes: int = 32
    session_absolute_days: int = 7
    session_idle_hours: int = 24
    # 滑动续期写库最小间隔，避免每次请求都写数据库
    session_renew_interval_seconds: int = 300
    session_cleanup_interval_seconds: int = 3600
    session_cookie_secure: bool = False
    session_cookie_samesite: str = "lax"
    # 登录失败限流（进程内，单实例；后续多实例再引入共享存储）
    login_max_failures: int = 5
    login_lock_seconds: int = 300

    # 首个管理员一次性初始化凭据：仅当数据库不存在管理员时生效
    admin_bootstrap_email: str = ""
    admin_bootstrap_password: str = ""
    admin_bootstrap_name: str = "平台管理员"
    # 注册默认学校：优先按 code 匹配，为空时取第一个启用的学校
    default_school_code: str = ""
    default_school_name: str = "武汉理工大学"

    # 邀请码约束（后端强校验，前端限制不作为依据）
    invitation_default_valid_days: int = 7
    invitation_min_valid_days: int = 1
    invitation_max_valid_days: int = 30
    invitation_default_max_uses: int = 100
    invitation_min_max_uses: int = 1
    invitation_max_max_uses: int = 500

    # 培养方案原件存储：原始文件永久保留，与临时文件分离
    upload_root: str = "./data/uploads"
    curriculum_max_upload_bytes: int = 50 * 1024 * 1024
    curriculum_allowed_extensions: str = "pdf,docx,xlsx"
    curriculum_max_courses: int = 400
    curriculum_parse_max_pages: int = 300

    # 专业知识资料与培养方案原件分开存储，共用单文件大小上限
    knowledge_allowed_extensions: str = "pdf,docx,xlsx,txt,md"

    # 学习事件保留期（天）：到期由管理员清理接口删除，默认 2 年
    learning_event_retention_days: int = 730

    # 课程 PPTX：原件与解析图片分离；LibreOffice 独立容器通过宿主目录交换
    presentation_max_upload_bytes: int = 100 * 1024 * 1024
    presentation_max_slides: int = 200
    presentation_max_uncompressed_bytes: int = 500 * 1024 * 1024
    presentation_render_timeout_seconds: int = 180
    presentation_render_output_max_bytes: int = 200 * 1024 * 1024
    presentation_render_image: str = "ai-classroom-libreoffice-renderer:local"
    presentation_render_work_root: str = "./data/render_jobs"

    @property
    def session_cookie_secure_effective(self) -> bool:
        return self.session_cookie_secure or self.app_env == "production"

    @property
    def admin_bootstrap_configured(self) -> bool:
        return bool(self.admin_bootstrap_email.strip() and self.admin_bootstrap_password)

    @property
    def session_absolute_seconds(self) -> int:
        return self.session_absolute_days * 86400

    @property
    def session_idle_seconds(self) -> int:
        return self.session_idle_hours * 3600

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def upload_root_path(self) -> Path:
        path = Path(self.upload_root)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def curriculum_allowed_extension_set(self) -> set[str]:
        return {
            item.strip().lower().lstrip(".")
            for item in self.curriculum_allowed_extensions.split(",")
            if item.strip()
        }

    @property
    def knowledge_allowed_extension_set(self) -> set[str]:
        return {
            item.strip().lower().lstrip(".")
            for item in self.knowledge_allowed_extensions.split(",")
            if item.strip()
        }

    @property
    def presentation_render_work_root_path(self) -> Path:
        path = Path(self.presentation_render_work_root)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def benchmark_db_root_path(self) -> Path:
        path = Path(self.benchmark_db_root)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def sqlite_path(self) -> Path | None:
        if not self.is_sqlite:
            return None
        raw = self.database_url.split("///", 1)[-1]
        path = Path(raw)
        if not path.is_absolute():
            path = (BACKEND_DIR / raw).resolve()
        return path

    @property
    def sync_database_url(self) -> str:
        """Alembic 用的同步 URL。"""
        return (
            self.database_url.replace("+aiosqlite", "")
            .replace("+asyncpg", "+psycopg")
        )

    @property
    def model_configured(self) -> bool:
        return bool(self.model_api_key.strip())

    @property
    def model_provider(self) -> str:
        return "ark" if self.ark_api_key.strip() else "deepseek"

    @property
    def model_api_key(self) -> str:
        return self.ark_api_key.strip() or self.deepseek_api_key.strip()

    @property
    def model_base_url(self) -> str:
        return self.ark_base_url if self.ark_api_key.strip() else self.deepseek_base_url

    @property
    def model_name(self) -> str:
        return self.ark_model.strip() if self.ark_api_key.strip() else self.deepseek_model

    def ensure_data_dir(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = self.sqlite_path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
