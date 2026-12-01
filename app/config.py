import os

MIN_RATINGS_PER_STATISTIC = 0
MIN_PROBLEM_PERCENTAGE = 5.0
MAX_SCORE_STD_DEV = 1.5

def min_ratings_per_statistic() -> int:
    """
    Returns the minimum number of ratings required to calculate statistics.
    This value is defined in the configuration file.
    """
    return MIN_RATINGS_PER_STATISTIC

def min_problem_percentage() -> float:
    return MIN_PROBLEM_PERCENTAGE

def max_score_std_dev() -> float:
    return MAX_SCORE_STD_DEV

# Days before the cached stops of a line (line_stops) are fetched again
# from SPTrans. If SPTrans fails, the old cache keeps being used.
LINE_STOPS_MAX_AGE_DAYS = 30

def line_stops_max_age_days() -> int:
    return LINE_STOPS_MAX_AGE_DAYS


# Sites allowed to call the API from the browser (CORS). In production set
# CORS_ORIGINS with the front-end URLs separated by commas, for example
# "https://bus-rate.vercel.app,https://www.bus-rate.com.br".
# Without it, only the Vite dev server is allowed.
DEFAULT_CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")

def cors_origins(value: str | None = None) -> list[str]:
    """Allowed origins: CORS_ORIGINS (comma-separated) or the Vite dev server.

    Spaces and a final "/" are removed, because the browser sends the
    origin without them and CORS compares the text exactly.
    """
    if value is None:
        value = os.getenv("CORS_ORIGINS", "")
    origins = [
        origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()
    ]
    return origins or list(DEFAULT_CORS_ORIGINS)
