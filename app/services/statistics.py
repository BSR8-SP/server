
from collections import Counter, defaultdict
import json
from statistics import pstdev
from datetime import time

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, cast, Integer, case

from app.schemas.statistics import BusLineStatisticsSpecification, BusLineStatisticsMapSpecification
from app.models.rating import LateRating, OnTheRunRating, Rating
from app import config

from app.services.sptrans import SPTransClient
from app.services.gtfs import GTFS
from app.services.line_stops import get_stop_positions


# ============================================================
# 1. DATABASE QUERIES
# ============================================================

def apply_rating_filters(
    query,
    bus_line_id: str | None,
    section_start: int | None,
    section_end: int | None,
    start_time: time | None,
    end_time: time | None,
    week_days: list[int] | None,
    strict: bool = False,
):
    """Apply optional filters to a ratings query."""

    if bus_line_id is not None:
        query = query.filter(
            Rating.bus_line_id == bus_line_id
        )

    if section_start is not None:
        condition = (
            Rating.section_start == section_start
            if strict
            else Rating.section_start >= section_start
        )
        query = query.filter(condition)

    if section_end is not None:
        condition = (
            Rating.section_end == section_end
            if strict
            else Rating.section_end <= section_end
        )
        query = query.filter(condition)

    if start_time is not None:
        query = query.filter(
            Rating.start_time >= start_time
        )

    if end_time is not None:
        query = query.filter(
            Rating.end_time <= end_time
        )

    if week_days:
        # SQLite: Sunday = 0, Monday = 1, ..., Saturday = 6.
        # Application: Monday = 0, ..., Sunday = 6.
        weekday = case(
            (
                func.strftime("%w", Rating.report_date) == "0",
                6,
            ),
            else_=cast(
                func.strftime("%w", Rating.report_date),
                Integer,
            ) - 1,
        )

        query = query.filter(
            weekday.in_(week_days)
        )

    return query


def get_ratings_in_date_range(
    db: Session,
    bus_line_id: str | None,
    section_start: int | None,
    section_end: int | None,
    start_time: time | None,
    end_time: time | None,
    week_days: list[int] | None,
    strict: bool = False,
):
    """Retrieve ratings matching the specified filters."""

    query = db.query(Rating)

    query = apply_rating_filters(
        query=query,
        bus_line_id=bus_line_id,
        section_start=section_start,
        section_end=section_end,
        start_time=start_time,
        end_time=end_time,
        week_days=week_days,
        strict=strict,
    )

    return query.all()


# ============================================================
# 2. RATING ORGANIZATION
# ============================================================

def split_ratings_by_type(ratings: list[Rating]):
    """Separate ratings into their respective subclasses."""

    return {
        "late_ratings": [
            rating
            for rating in ratings
            if isinstance(rating, LateRating)
        ],
        "on_the_run_ratings": [
            rating
            for rating in ratings
            if isinstance(rating, OnTheRunRating)
        ],
    }


# ============================================================
# 3. GENERAL CALCULATIONS
# ============================================================

def calculate_average(scores: list[float]) -> float:
    """Calculate an average ignoring negative/invalid scores."""

    valid_scores = [
        score for score in scores
        if score is not None and score >= 0
    ]

    if not valid_scores:
        return 0

    return sum(valid_scores) / len(valid_scores)


def calculate_optional_average(scores: list[float]) -> float | None:
    """Calculate a rounded average, or None when there are no valid scores."""

    if not scores:
        return None

    return round(sum(scores) / len(scores), 2)


def get_valid_scores(ratings, attribute: str):
    """Extract valid scores from a rating attribute."""

    return [
        getattr(rating, attribute)
        for rating in ratings
        if getattr(rating, attribute) is not None
        and getattr(rating, attribute) >= 0
    ]


# ============================================================
# 4. CATEGORY STATISTICS
# ============================================================

def calculate_rating_averages(
    late_ratings: list[LateRating],
    on_the_run_ratings: list[OnTheRunRating],
):
    """Calculate averages for all rating categories."""

    all_ratings = late_ratings + on_the_run_ratings

    averages = {
        "average_crowdedness": None,
        "average_infrastructure": None,
        "average_perceived_safety": None,
        "average_traffic_quality": None,
    }

    minimum_ratings = config.min_ratings_per_statistic()

    if len(all_ratings) > minimum_ratings:
        averages["average_crowdedness"] = calculate_average(
            get_valid_scores(all_ratings, "crowdedness")
        )

    if len(late_ratings) > minimum_ratings:

        averages["average_infrastructure"] = calculate_average(
            get_valid_scores(late_ratings, "infrastructure")
        )

        averages["average_perceived_safety"] = calculate_average(
            get_valid_scores(late_ratings, "perceived_safety")
        )

        averages["average_traffic_quality"] = calculate_average(
            get_valid_scores(late_ratings, "traffic_quality")
        )

    return averages


def calculate_hourly_averages(ratings: list[Rating]) -> list[dict]:
    """Calculate average rating scores for each hour of the day."""

    ratings_by_hour = [[] for _ in range(24)]

    for rating in ratings:
        start_hour = rating.start_time.hour
        end_hour = rating.end_time.hour

        # The interval is [start_time, end_time): a rating that ends exactly
        # on the hour (08:00-09:00) does not count in that hour (9), but one
        # that ends a minute later (08:30-09:01) does. A rating with
        # start_time == end_time (on-the-run) counts in its own hour.
        if end_hour > start_hour and rating.end_time == time(end_hour, 0):
            end_hour -= 1

        for hour in range(start_hour, end_hour + 1):
            ratings_by_hour[hour].append(rating)

    hourly_averages = []

    for hour, hour_ratings in enumerate(ratings_by_hour):
        late_ratings = [
            rating
            for rating in hour_ratings
            if isinstance(rating, LateRating)
        ]

        scores_by_attribute = {
            "average_crowdedness": get_valid_scores(hour_ratings, "crowdedness"),
            "average_infrastructure": get_valid_scores(
                late_ratings, "infrastructure"
            ),
            "average_perceived_safety": get_valid_scores(
                late_ratings, "perceived_safety"
            ),
            "average_traffic_quality": get_valid_scores(
                late_ratings, "traffic_quality"
            ),
        }

        element = {
            "start_time": time(hour, 0).strftime("%H:%M"),
            "end_time": time((hour + 1) % 24, 0).strftime("%H:%M"),
            "rating_count": len(hour_ratings),
        }
        for attribute, scores in scores_by_attribute.items():
            element[attribute] = calculate_optional_average(scores)
        hourly_averages.append(element)

    return hourly_averages


def calculate_overall_average(averages: dict) -> float | None:
    """Calculate the overall score from category averages."""

    categories = [
        averages["average_crowdedness"]
    ]

    minimum_ratings = config.min_ratings_per_statistic()

    if averages["late_rating_count"] > minimum_ratings:
        categories.extend([
            averages["average_infrastructure"],
            averages["average_perceived_safety"],
            averages["average_traffic_quality"],
        ])

    valid_categories = [
        score for score in categories if score is not None
    ]

    if not valid_categories:
        return None

    return sum(valid_categories) / len(valid_categories)


# ============================================================
# 5. INDIVIDUAL SCORES AND VARIABILITY
# ============================================================

def calculate_individual_scores(
    late_ratings: list[LateRating],
    on_the_run_ratings: list[OnTheRunRating],
):
    """Calculate one overall score per rating."""

    individual_scores = []

    for rating in late_ratings:
        scores = [
            rating.crowdedness,
            rating.infrastructure,
            rating.perceived_safety,
            rating.traffic_quality,
        ]

        valid_scores = [
            score for score in scores
            if score is not None and score >= 0
        ]

        if valid_scores:
            individual_scores.append(
                sum(valid_scores) / len(valid_scores)
            )

    for rating in on_the_run_ratings:
        if rating.crowdedness is not None and rating.crowdedness >= 0:
            individual_scores.append(rating.crowdedness)

    return individual_scores


def calculate_score_variability(individual_scores: list[float]):
    """Calculate standard deviation and identify high variability."""

    if len(individual_scores) < 2:
        return 0, []

    std_score = pstdev(individual_scores)

    additional_info = []

    if std_score > config.max_score_std_dev():
        additional_info.append("high_score_variability")

    return std_score, additional_info


# ============================================================
# 6. PROBLEM STATISTICS
# ============================================================

def collect_problem_counts(late_ratings: list[LateRating]):
    """Count safety and infrastructure problems."""

    safety_counts = Counter()
    infrastructure_counts = Counter()

    for rating in late_ratings:

        if rating.perceived_safety_questions_response:
            safety_counts.update(
                rating.perceived_safety_questions_response
            )

        if rating.infrastructure_questions_response:
            infrastructure_counts.update(
                rating.infrastructure_questions_response
            )

    return safety_counts, infrastructure_counts


def get_problem_statistics(
    problem_counts: Counter,
    total_ratings: int,
    minimum_percentage: float,
):
    """Calculate problem percentages and filter main problems."""

    if total_ratings == 0:
        return [], []

    all_problems = [
        {
            "problem": problem,
            "percentage": round(
                count / total_ratings * 100,
                2,
            ),
        }
        for problem, count in problem_counts.most_common()
    ]

    main_problems = [
        problem
        for problem in all_problems
        if problem["percentage"] >= minimum_percentage
    ]

    return main_problems, all_problems


def calculate_problem_statistics(
    late_ratings: list[LateRating],
):
    """Calculate safety and infrastructure problem statistics."""

    safety_counts, infrastructure_counts = (
        collect_problem_counts(late_ratings)
    )

    total_ratings = len(late_ratings)
    minimum_percentage = config.min_problem_percentage()

    main_safety, all_safety = get_problem_statistics(
        safety_counts,
        total_ratings,
        minimum_percentage,
    )

    main_infrastructure, all_infrastructure = get_problem_statistics(
        infrastructure_counts,
        total_ratings,
        minimum_percentage,
    )

    return {
        "main_safety_problems": main_safety,
        "all_safety_problems": all_safety,
        "main_infrastructure_problems": main_infrastructure,
        "all_infrastructure_problems": all_infrastructure,
    }


# ============================================================
# 7. TRAVEL TIME
# ============================================================

def calculate_average_travel_time(
    late_ratings: list[LateRating],
    section_start: int | None,
    section_end: int | None,
):
    """Calculate average travel time for an exact section."""

    if section_start is None or section_end is None:
        return None

    travel_times = [
        rating.travel_time_minutes
        for rating in late_ratings
        if (
            rating.section_start == section_start
            and rating.section_end == section_end
            and rating.travel_time_minutes is not None
            and rating.travel_time_minutes >= 0
        )
    ]

    if not travel_times:
        return None

    return sum(travel_times) / len(travel_times)


# ============================================================
# 8. RESPONSE CONSTRUCTION
# ============================================================

def safe_round(value: float | None) -> float | None:
    return round(value, 2) if value is not None else None


def build_statistics_response(
    spec: BusLineStatisticsSpecification,
    averages: dict,
    hourly_averages: list[dict],
    average_score: float | None,
    std_score: float | None,
    average_travel_time: float | None,
    problem_statistics: dict,
    additional_info: list,
):
    """Build the final statistics response."""

    return {
        "bus_line_id": spec.bus_line_id,
        "average_score": safe_round(average_score),
        "average_crowdedness": safe_round(
            averages["average_crowdedness"]
        ),
        "average_infrastructure": safe_round(
            averages["average_infrastructure"]
        ),
        "average_perceived_safety": safe_round(
            averages["average_perceived_safety"]
        ),
        "average_traffic_quality": safe_round(
            averages["average_traffic_quality"]
        ),
        "hourly_averages": hourly_averages,
        "std_score": safe_round(std_score),
        "average_travel_time_minutes": safe_round(
            average_travel_time
        ),
        **problem_statistics,
        "additional_info": additional_info,
    }


# ============================================================
# 9. MAIN SERVICE
# ============================================================

def get_bus_line_statistics(
    spec: BusLineStatisticsSpecification,
    db: Session,
):
    """Orchestrate bus line statistics calculations."""

    # Retrieve ratings
    ratings = get_ratings_in_date_range(
        db=db,
        bus_line_id=spec.bus_line_id,
        section_start=spec.section_start,
        section_end=spec.section_end,
        start_time=spec.start_time,
        end_time=spec.end_time,
        week_days=spec.week_days,
        strict=False,
    )

    # The graph spans the whole day, regardless of the requested time range.
    hourly_ratings = get_ratings_in_date_range(
        db=db,
        bus_line_id=spec.bus_line_id,
        section_start=spec.section_start,
        section_end=spec.section_end,
        start_time=None,
        end_time=None,
        week_days=spec.week_days,
        strict=False,
    )
    hourly_averages = calculate_hourly_averages(hourly_ratings)

    # Organize ratings
    grouped_ratings = split_ratings_by_type(ratings)

    late_ratings = grouped_ratings["late_ratings"]
    on_the_run_ratings = grouped_ratings["on_the_run_ratings"]

    # Category averages
    averages = calculate_rating_averages(
        late_ratings,
        on_the_run_ratings,
    )

    averages["late_rating_count"] = len(late_ratings)

    # Overall average
    average_score = calculate_overall_average(averages)

    # Score variability
    individual_scores = calculate_individual_scores(
        late_ratings,
        on_the_run_ratings,
    )

    std_score, additional_info = calculate_score_variability(
        individual_scores
    )

    # Problem statistics
    problem_statistics = calculate_problem_statistics(
        late_ratings
    )

    # Travel time
    average_travel_time = calculate_average_travel_time(
        late_ratings,
        spec.section_start,
        spec.section_end,
    )

    # Build response
    return build_statistics_response(
        spec=spec,
        averages=averages,
        hourly_averages=hourly_averages,
        average_score=average_score,
        std_score=std_score,
        average_travel_time=average_travel_time,
        problem_statistics=problem_statistics,
        additional_info=additional_info,
    )







#######################################
#  Bus line sectioned map
#######################################
def get_sectioned_map_statistics(
    spec: BusLineStatisticsMapSpecification,
    db: Session,
):
    """Aggregate scores per stop section (crowdedness includes on-the-run)."""

    ratings = get_ratings_in_date_range(
        db=db,
        bus_line_id=spec.bus_line_id,
        section_start=None,
        section_end=None,
        start_time=spec.start_time,
        end_time=spec.end_time,
        week_days=spec.week_days,
        strict=False,
    )

    ratings_by_section = defaultdict(list)
    for rating in ratings:
        for section_start in range(rating.section_start, rating.section_end):
            ratings_by_section[section_start].append(rating)

    if not ratings_by_section:
        return {
        "spec": spec,
        "values": list()
    }

    first_section = min(ratings_by_section)
    last_section = max(ratings_by_section)
    section_statistics = []
    for section_start in range(first_section, last_section + 1):
        section_ratings = ratings_by_section.get(section_start, [])
        late_ratings = [
            rating
            for rating in section_ratings
            if isinstance(rating, LateRating)
        ]
        section_statistics.append({
            "section_start": section_start,
            "section_end": section_start + 1,
            "average_crowdedness": calculate_optional_average(
                get_valid_scores(section_ratings, "crowdedness")
            ),
            "average_perceived_safety": calculate_optional_average(
                get_valid_scores(late_ratings, "perceived_safety")
            ),
            "average_infrastructure": calculate_optional_average(
                get_valid_scores(late_ratings, "infrastructure")
            ),
            "average_traffic_quality": calculate_optional_average(
                get_valid_scores(late_ratings, "traffic_quality")
            ),
        })

    return {
        "spec":spec,
        "values":section_statistics
    }


#######################################
#
#  General Map
#
#######################################
def build_rating_map_points(
    ratings: list[Rating],
    stops: list[tuple[float, float]],
):
    """Expand ratings into one map point per covered bus stop."""

    points = []

    for rating in ratings:
        section_stops = stops[
            rating.section_start:rating.section_end + 1
        ]

        for latitude, longitude in section_stops:
            points.append({
                "id": rating.id,
                "latitude": latitude,
                "longitude": longitude,
                "crowdedness": (
                    rating.crowdedness
                    if rating.crowdedness >= 0
                    else None
                ),
                "infrastructure": (
                    rating.infrastructure
                    if isinstance(rating, LateRating)
                    and rating.infrastructure >= 0
                    else None
                ),
                "perceived_safety": (
                    rating.perceived_safety
                    if isinstance(rating, LateRating)
                    and rating.perceived_safety >= 0
                    else None
                ),
                "traffic_quality": (
                    rating.traffic_quality
                    if isinstance(rating, LateRating)
                    and rating.traffic_quality >= 0
                    else None
                ),
            })

    return points


async def get_all_ratings_for_map(
    db: Session,
    sptrans_client: SPTransClient,
    gtfs: GTFS | None = None,
):
    """Retrieve all ratings and expand them into bus stop map points."""

    ratings = db.query(Rating).all()

    # Group ratings by database bus line ID.
    ratings_by_line = defaultdict(list)

    for rating in ratings:
        ratings_by_line[rating.bus_line_id].append(rating)

    map_points = []

    # Stops come from the line_stops cache (SPTrans only when missing/old).
    for bus_line_id, line_ratings in ratings_by_line.items():

        # A line that cannot be found (no GTFS/SPTrans route) is skipped,
        # so one bad line does not turn the whole map into a 404.
        try:
            stops = await get_stop_positions(
                db,
                bus_line_id,
                sptrans_client,
                gtfs,
            )
        except HTTPException:
            continue

        map_points.extend(
            build_rating_map_points(
                line_ratings,
                stops,
            )
        )

    return map_points