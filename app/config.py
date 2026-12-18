from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings

from app.utils.paths import data_path, env_file

DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"

# What the setup page offers: (model id, name, one-line note). Any other id can
# still be typed in by hand.
MODEL_CHOICES = (
    ("claude-sonnet-5-5", "Sonnet 5.5", "추천 · 빠르고 정확해요"),
    ("claude-opus-5-5", "Opus 5.5", "가장 꼼꼼해요 · 비용 약 2배"),
    ("claude-haiku-5-5", "Haiku 5.5", "가장 싸고 빨라요 · 분류 품질은 확인 필요"),
    ("claude-sonnet-5", "Sonnet 5", "이전 기본값"),
)

_RETIRED_MODELS = {
    "claude-sonnet-4-20250514": DEFAULT_CLAUDE_MODEL,
    "claude-sonnet-4-5": DEFAULT_CLAUDE_MODEL,
    "claude-sonnet-4-6": DEFAULT_CLAUDE_MODEL,
    "claude-sonnet-4-6-20250627": DEFAULT_CLAUDE_MODEL,
    "claude-3-5-sonnet-20241022": DEFAULT_CLAUDE_MODEL,
    "claude-3-5-sonnet-20240620": DEFAULT_CLAUDE_MODEL,
    "claude-3-sonnet-20240229": DEFAULT_CLAUDE_MODEL,
}


class Settings(BaseSettings):
    # TheBell credentials
    THEBELL_ID: str = ""
    THEBELL_PW: str = ""
    # This PC's thebell device key: the contents of ejqpffhrmdls.tbl, uploaded
    # on the setup page. When set, login answers the page's security-program
    # check with it, so the program need not be installed (or registered) here.
    THEBELL_DEVICE_KEY: str = ""

    # Set when the first-run setup has been completed once.
    ONBOARDED: bool = False

    # Claude API
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = DEFAULT_CLAUDE_MODEL

    @field_validator("CLAUDE_MODEL", mode="after")
    @classmethod
    def _upgrade_retired_model(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            return DEFAULT_CLAUDE_MODEL
        return _RETIRED_MODELS.get(v, v)

    # --- Token economy (see app/services/llm_usage.py) ---
    # Model for the title+summary triage step. Empty = same as CLAUDE_MODEL.
    # "claude-haiku-4-5" halves that step's price; check quality with
    # tools/eval_llm.py before switching.
    RECOMMEND_MODEL: str = ""
    # Reasoning depth for classification. The API default is "high"; a fixed
    # taxonomy rarely needs it. A user-requested re-classification uses "high".
    CLASSIFY_EFFORT: str = "medium"
    # Characters of each article body sent for classification.
    CLASSIFY_BODY_CHARS: int = 1500
    # Send the triage step through the Message Batches API (50% cheaper, but
    # results can take minutes to an hour). Only used by unattended runs.
    LLM_USE_BATCH: bool = False
    # Where the bug report page addresses its mail. Empty = the maintainer.
    BUG_REPORT_TO: str = ""
    # Won per US dollar for the cost estimate on the settings page.
    COST_KRW_PER_USD: float = 1400.0
    # Stop a run that has used this many tokens in total. 0 = no limit.
    LLM_TOKEN_BUDGET: int = 800_000
    # Days to keep saved model inputs/outputs for tools/eval_llm.py.
    EVAL_KEEP_DAYS: int = 30
    # How many recent human corrections (selection / table of contents) to show
    # the model as examples. 0 = off.
    LEARN_FROM_EDITS: int = 8

    # App settings
    OUTPUT_DIR: Path = data_path("output")
    # Print the merged PDF and the Word contents on Claude's ivory paper
    # colour. False = plain white pages, which saves toner when printed.
    REPORT_PARCHMENT: bool = True
    LOG_LEVEL: str = "INFO"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Browser settings
    BROWSER_HEADLESS: bool = True
    CRAWL_TIMEOUT_MS: int = 30000
    NAVIGATION_TIMEOUT_MS: int = 30000
    MAX_CONCURRENT_PAGES: int = 3
    BROWSER_PROFILE_DIR: Path = data_path("browser_profile")

    # Cleanup
    CLEANUP_HOURS: int = 24

    # Logs: one file per day under LOG_DIR.
    LOG_DIR: Path = data_path("logs")
    LOG_KEEP_DAYS: int = 30

    # Extra non-working / working days the built-in calendar cannot know about
    # (임시공휴일, 회사 휴무, 대체 근무일). Comma-separated YYYY-MM-DD.
    EXTRA_HOLIDAYS: str = ""
    EXTRA_WORKDAYS: str = ""

    # --- Unattended run (TheBellNewsClipper.exe --auto) ---
    # "full": deliver when every quality check passes, otherwise hold for review.
    # "approve": always stop before delivery and wait for a person to confirm.
    AUTO_MODE: str = "full"
    # Show the browser window during an unattended run. Headless has not been
    # confirmed against thebell's device check, so the default keeps the window.
    AUTO_HEADLESS: bool = False
    # Roughly how many articles to pick. 0 = let the model decide.
    AUTO_MAX_COUNT: int = 0
    AUTO_RUN_TIME: str = "10:10"
    AUTO_PROFILE_DIR: Path = data_path("browser_profile_auto")
    # If runs were missed, reach back at most this many days.
    AUTO_MAX_LOOKBACK_DAYS: int = 5
    # Every run's files are kept here (never auto-deleted unless KEEP_DAYS > 0).
    ARCHIVE_DIR: Path = data_path("archive")
    ARCHIVE_KEEP_DAYS: int = 0
    STATE_DIR: Path = data_path("state")
    LEDGER_KEEP_DAYS: int = 14

    # Where finished clippings are copied (e.g. a shared drive). Empty = archive only.
    DELIVERY_DIR: str = ""

    # Chosen on the setup page with checkboxes; both are comma-separated codes.
    # Industries with their own heading under "피투자회사 업종 동향" (catalog in
    # app/services/taxonomy.py). Empty = the defaults; "none" = none.
    TOC_INDUSTRIES: str = ""
    # thebell list areas a run reads (catalog in app/services/sections.py).
    # Empty = the defaults: everything except Industry - 문화콘텐츠.
    CRAWL_SECTIONS: str = ""

    # Notifications. Either or both; a run with neither still writes its report.
    NOTIFY_WEBHOOK_URL: str = ""        # Teams / Slack incoming webhook
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = True
    MAIL_FROM: str = ""
    MAIL_TO: str = ""                   # comma-separated
    MAIL_ATTACH_MAX_MB: int = 15        # larger PDFs are linked, not attached

    # Quality checks. A failed check holds the run for review instead of delivering.
    GATE_MIN_ARTICLES: int = 20         # fewer crawled than this = something is wrong
    GATE_MIN_SELECTED: int = 5
    GATE_MAX_SELECTED: int = 80
    GATE_MAX_FETCH_FAILED: int = 0      # articles allowed to be missing
    GATE_MAX_UNCLASSIFIED: int = 2

    model_config = {
        "env_file": str(env_file()),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    def validate_required(self) -> list[str]:
        errors = []
        if not self.ANTHROPIC_API_KEY:
            errors.append("ANTHROPIC_API_KEY is not set")
        return errors

    @property
    def has_thebell_credentials(self) -> bool:
        return bool(self.THEBELL_ID and self.THEBELL_PW)

    @property
    def has_device_key(self) -> bool:
        return bool(self.THEBELL_DEVICE_KEY.strip())

    @property
    def is_configured(self) -> bool:
        """True once the app has everything it needs to run."""
        return bool(self.ANTHROPIC_API_KEY)


# Values kept in the Windows Credential Manager instead of .env when available.
SECRET_FIELDS = ("ANTHROPIC_API_KEY", "THEBELL_PW", "THEBELL_DEVICE_KEY",
                 "SMTP_PASSWORD", "NOTIFY_WEBHOOK_URL")


def _overlay_secrets(s: Settings) -> Settings:
    """Fill secrets that .env leaves empty from the OS credential store."""
    try:
        from app.utils import secrets
        for name in SECRET_FIELDS:
            if not getattr(s, name):
                value = secrets.get(name)
                if value:
                    object.__setattr__(s, name, value)
    except Exception:
        pass
    return s


settings = _overlay_secrets(Settings())


def reload_settings(env_path: Path | None = None) -> Settings:
    """Re-read .env after the setup page writes it, updating `settings` in place.

    Callers hold a reference to the module-level `settings` object, so the
    values are copied onto it rather than rebinding the name.
    """
    fresh = _overlay_secrets(Settings(_env_file=str(env_path)) if env_path else Settings())
    for name in fresh.__class__.model_fields:
        object.__setattr__(settings, name, getattr(fresh, name))
    return settings
