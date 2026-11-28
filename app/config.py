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
