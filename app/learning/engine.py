from __future__ import annotations

import hashlib
import random
from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean, median
from typing import Any

from app.config.settings import Settings


def _feature_row(row: dict[str, Any]) -> dict[str, Any]:
    published_at = datetime.fromisoformat(row["published_at"])
    return {
        "category": row["category"],
        "format": row["format"],
        "hook_type": row.get("hook_type") or "unknown",
        "duration_seconds": float(row["duration_seconds"]),
        "publish_weekday": float(published_at.weekday()),
        "publish_hour": float(published_at.hour),
    }


def _candidate_features(
    category: str,
    content_format: str,
    hook_type: str,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    stats = _group_stats(rows)
    timestamps = [datetime.fromisoformat(row["published_at"]) for row in rows]
    return {
        "category": category,
        "format": content_format,
        "hook_type": hook_type,
        "duration_seconds": float(stats["duration_median_seconds"]),
        "publish_weekday": mean(timestamp.weekday() for timestamp in timestamps),
        "publish_hour": mean(timestamp.hour for timestamp in timestamps),
    }


def _eligible_model_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row for row in rows
        if row.get("category")
        and row.get("format")
        and row.get("hook_type") not in {None, "", "unknown"}
        and isinstance(row.get("duration_seconds"), (int, float))
        and row["duration_seconds"] > 0
        and row.get("published_at")
        and isinstance(row.get("views"), int)
        and row["views"] >= 0
    ]


def _group_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    views = [int(row["views"]) for row in rows]
    durations = [float(row["duration_seconds"]) for row in rows if row.get("duration_seconds")]
    audiences = [row["target_audience"] for row in rows if row.get("target_audience")]
    engagement_rates = [
        float(row["engagement_rate_internal"])
        for row in rows
        if row.get("engagement_rate_internal") is not None
    ]
    average_watch_times = [
        float(row["average_watch_time_ms"])
        for row in rows
        if row.get("average_watch_time_ms") is not None
    ]
    providers = Counter(str(row.get("provider") or "unknown") for row in rows)
    metric_definitions: dict[str, Any] = {}
    provider_fields: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        provider = str(row.get("provider") or "unknown")
        definitions = row.get("metric_definitions") or {}
        if isinstance(definitions, dict):
            metric_definitions.setdefault(provider, definitions)
        fields = row.get("provider_fields") or []
        if isinstance(fields, list):
            provider_fields[provider].update(str(field) for field in fields)
    return {
        "sample_size": len(rows),
        "views_mean": round(mean(views), 2) if views else None,
        "views_median": round(median(views), 2) if views else None,
        "engagement_rate_internal_mean": round(mean(engagement_rates), 4) if engagement_rates else None,
        "average_watch_time_ms_mean": round(mean(average_watch_times), 2) if average_watch_times else None,
        "duration_median_seconds": round(median(durations), 1) if durations else None,
        "target_audience": Counter(audiences).most_common(1)[0][0] if audiences else "Audiens umum",
        "provider_counts": dict(providers),
        "provider_fields": {key: sorted(value) for key, value in provider_fields.items()},
        "metric_definitions_by_provider": metric_definitions,
    }


def _bootstrap_mean_interval(rows: list[dict[str, Any]], seed_label: str) -> dict[str, Any] | None:
    values = [int(row["views"]) for row in rows]
    if len(values) < 3:
        return None
    seed = int.from_bytes(hashlib.sha256(seed_label.encode("utf-8")).digest()[:8], "big")
    rng = random.Random(seed)
    draw_size = min(len(values), 1000)
    estimates = sorted(
        mean(rng.choices(values, k=draw_size))
        for _ in range(500)
    )
    return {
        "lower": round(estimates[int(0.025 * (len(estimates) - 1))], 2),
        "upper": round(estimates[int(0.975 * (len(estimates) - 1))], 2),
        "confidence_level": 0.95,
        "method": "percentile_bootstrap",
        "resamples": len(estimates),
        "draw_size": draw_size,
    }


def _evaluate_clustering(rows: list[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    if len(rows) < settings.learning_min_samples_per_platform:
        return {
            "status": "INSUFFICIENT_DATA",
            "sample_size": len(rows),
            "minimum_required": settings.learning_min_samples_per_platform,
        }

    try:
        from sklearn.cluster import KMeans
        from sklearn.feature_extraction import DictVectorizer
        from sklearn.metrics import silhouette_score
        from sklearn.preprocessing import StandardScaler

        features = [_feature_row(row) for row in rows]
        matrix = DictVectorizer(sparse=True).fit_transform(features)
        matrix = StandardScaler(with_mean=False).fit_transform(matrix)
        best: dict[str, Any] | None = None
        max_clusters = min(6, len(rows) // settings.learning_min_group_size)
        for cluster_count in range(2, max_clusters + 1):
            labels = KMeans(n_clusters=cluster_count, n_init=10, random_state=42).fit_predict(matrix)
            sizes = Counter(int(label) for label in labels)
            if min(sizes.values(), default=0) < settings.learning_min_group_size:
                continue
            score = float(
                silhouette_score(
                    matrix,
                    labels,
                    metric="euclidean",
                    sample_size=min(len(rows), 2000),
                    random_state=42,
                )
            )
            profiles = {}
            for label in sorted(sizes):
                members = [row for row, assigned in zip(rows, labels) if int(assigned) == label]
                profiles[str(label)] = {
                    "sample_size": len(members),
                    "top_categories": Counter(row["category"] for row in members).most_common(3),
                    "top_formats": Counter(row["format"] for row in members).most_common(3),
                    "top_hook_types": Counter(row.get("hook_type", "unknown") for row in members).most_common(3),
                    "median_duration_seconds": round(
                        median(float(row["duration_seconds"]) for row in members), 1
                    ),
                    "views_7d_median_posthoc": round(
                        median(int(row["views"]) for row in members), 2
                    ),
                }
            if best is None or score > best["silhouette_score"]:
                best = {
                    "status": "COMPLETED",
                    "algorithm": "KMeans",
                    "feature_version": "prepublication-v1",
                    "sample_size": len(rows),
                    "cluster_count": cluster_count,
                    "silhouette_score": round(score, 4),
                    "cluster_sizes": {str(key): value for key, value in sorted(sizes.items())},
                    "cluster_profiles": profiles,
                    "silhouette_sample_size": min(len(rows), 2000),
                }
        if best is None:
            return {
                "status": "EVALUATION_FAILED",
                "sample_size": len(rows),
                "error_code": "NO_VALID_CLUSTER_PARTITION",
            }
        if best["silhouette_score"] <= 0:
            best["status"] = "EVALUATION_FAILED"
            best["error_code"] = "NON_SEPARABLE_CLUSTERS"
        return best
    except Exception as exc:
        return {
            "status": "EVALUATION_FAILED",
            "sample_size": len(rows),
            "error_code": type(exc).__name__,
        }


def _evaluate_prediction(rows: list[dict[str, Any]], settings: Settings) -> tuple[dict[str, Any], Any | None]:
    sample_size = len(rows)
    if sample_size < settings.learning_min_samples_per_platform:
        return ({
            "status": "INSUFFICIENT_DATA",
            "sample_size": sample_size,
            "minimum_required": settings.learning_min_samples_per_platform,
        }, None)

    try:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.feature_extraction import DictVectorizer
        from sklearn.metrics import mean_absolute_error
        from sklearn.pipeline import Pipeline

        ordered = sorted(rows, key=lambda row: (row["published_at"], row["publication_id"]))
        features = [_feature_row(row) for row in ordered]
        targets = [float(row["views"]) for row in ordered]
        train_end = int(sample_size * 0.70)
        validation_end = int(sample_size * 0.85)
        if train_end < 30 or validation_end - train_end < 10 or sample_size - validation_end < 10:
            return ({
                "status": "EVALUATION_FAILED",
                "sample_size": sample_size,
                "error_code": "TEMPORAL_SPLIT_TOO_SMALL",
            }, None)

        validation_scores: list[tuple[float, int | None, int]] = []
        for max_depth in (6, None):
            for min_samples_leaf in (2, 4):
                candidate = Pipeline(
                    [
                        ("features", DictVectorizer(sparse=True)),
                        (
                            "model",
                            RandomForestRegressor(
                                n_estimators=200,
                                max_depth=max_depth,
                                min_samples_leaf=min_samples_leaf,
                                random_state=42,
                                n_jobs=1,
                            ),
                        ),
                    ]
                )
                candidate.fit(features[:train_end], targets[:train_end])
                predicted = candidate.predict(features[train_end:validation_end])
                score = float(mean_absolute_error(targets[train_end:validation_end], predicted))
                validation_scores.append((score, max_depth, min_samples_leaf))

        validation_mae, selected_depth, selected_leaf = min(validation_scores, key=lambda item: item[0])
        final_model = Pipeline(
            [
                ("features", DictVectorizer(sparse=True)),
                (
                    "model",
                    RandomForestRegressor(
                        n_estimators=200,
                        max_depth=selected_depth,
                        min_samples_leaf=selected_leaf,
                        random_state=42,
                        n_jobs=1,
                    ),
                ),
            ]
        )
        final_model.fit(features[:validation_end], targets[:validation_end])
        holdout_targets = targets[validation_end:]
        holdout_predictions = final_model.predict(features[validation_end:])
        model_mae = float(mean_absolute_error(holdout_targets, holdout_predictions))
        baseline_value = median(targets[:train_end])
        baseline_mae = float(mean_absolute_error(holdout_targets, [baseline_value] * len(holdout_targets)))
        improvement = (baseline_mae - model_mae) / baseline_mae if baseline_mae > 0 else 0.0
        ready = baseline_mae > 0 and improvement >= settings.learning_min_model_improvement_pct

        return ({
            "status": "READY" if ready else "EVALUATION_FAILED",
            "algorithm": "RandomForestRegressor",
            "model_version": "random-forest-views-7d-v1",
            "feature_version": "prepublication-v1",
            "target": "views_7d",
            "sample_size": sample_size,
            "split": {
                "train": train_end,
                "validation": validation_end - train_end,
                "holdout": sample_size - validation_end,
                "order": "published_at_ascending",
            },
            "validation_mae": round(validation_mae, 4),
            "holdout_mae": round(model_mae, 4),
            "baseline": "training_median",
            "baseline_holdout_mae": round(baseline_mae, 4),
            "relative_mae_improvement": round(improvement, 6),
            "minimum_improvement_required": settings.learning_min_model_improvement_pct,
            "selected_parameters": {
                "max_depth": selected_depth,
                "min_samples_leaf": selected_leaf,
                "n_estimators": 200,
            },
            "holdout_period": {
                "start": ordered[validation_end]["published_at"],
                "end": ordered[-1]["published_at"],
            },
            "activation_note": "READY indicates evaluation passed; the model may rank this run's human-reviewed recommendations but is not deployed as a general prediction service.",
        }, final_model if ready else None)
    except Exception as exc:
        return ({
            "status": "EVALUATION_FAILED",
            "sample_size": sample_size,
            "error_code": type(exc).__name__,
        }, None)


def _platform_results(
    platform: str,
    rows: list[dict[str, Any]],
    analysis_period: str,
    settings: Settings,
) -> dict[str, Any]:
    views = [int(row["views"]) for row in rows]
    model_rows = _eligible_model_rows(rows)
    category_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    group_rows: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    hook_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    feedback_rows: list[dict[str, Any]] = []
    for row in rows:
        category = row.get("category") or "Tidak diketahui"
        content_format = row.get("format") or "Format belum tercatat"
        hook_type = row.get("hook_type") or "unknown"
        category_rows[category].append(row)
        group_rows[(category, content_format, hook_type)].append(row)
        hook_rows[hook_type].append(row)
        if row.get("source_learning_recommendation_id"):
            feedback_rows.append(row)

    insights: list[dict[str, Any]] = []
    overview = {
        "sample_size": len(rows),
        "views_mean": round(mean(views), 2) if views else None,
        "views_median": round(median(views), 2) if views else None,
        "snapshot_stage": "7D",
        "metric_definition": "platform-reported views at the 7D snapshot; platform definitions may differ",
    }
    insights.append(
        {
            "platform": platform,
            "category": None,
            "insight_type": "PLATFORM_OVERVIEW",
            "insight": (
                f"{platform} memiliki {len(rows)} publikasi dengan snapshot views 7D lengkap "
                f"pada periode {analysis_period}; median views {overview['views_median']}."
            ),
            "confidence": None,
            "recommendation": None,
            "evidence_json": overview,
            "source_publication_ids": [row["publication_id"] for row in rows[:100]],
        }
    )

    for category, group in sorted(category_rows.items()):
        stats = _group_stats(group)
        insights.append(
            {
                "platform": platform,
                "category": category,
                "insight_type": "CATEGORY_PERFORMANCE",
                "insight": (
                    f"Kategori {category} memiliki {stats['sample_size']} publikasi; "
                    f"rata-rata views 7D {stats['views_mean']} dan median {stats['views_median']} "
                    "pada data historis yang dianalisis."
                ),
                "confidence": None,
                "recommendation": None,
                "evidence_json": stats | {"snapshot_stage": "7D", "analysis_period": analysis_period},
                "source_publication_ids": [row["publication_id"] for row in group[:100]],
            }
        )

    for hook_type, group in sorted(hook_rows.items()):
        if hook_type == "unknown":
            continue
        stats = _group_stats(group)
        insights.append(
            {
                "platform": platform,
                "category": None,
                "insight_type": "HOOK_PERFORMANCE",
                "insight": (
                    f"Hook bertipe {hook_type} muncul pada {stats['sample_size']} publikasi; "
                    f"median views 7D {stats['views_median']} pada data historis."
                ),
                "confidence": None,
                "recommendation": None,
                "evidence_json": stats | {
                    "hook_type": hook_type,
                    "snapshot_stage": "7D",
                    "analysis_period": analysis_period,
                },
                "source_publication_ids": [row["publication_id"] for row in group[:100]],
            }
        )

    if feedback_rows:
        feedback_stats = _group_stats(feedback_rows)
        insights.append(
            {
                "platform": platform,
                "category": None,
                "insight_type": "RECOMMENDATION_FEEDBACK",
                "insight": (
                    f"Terdapat {len(feedback_rows)} publikasi dengan ide yang berasal dari "
                    f"rekomendasi Learning; median views 7D {feedback_stats['views_median']}. "
                    "Angka ini observasional dan tidak membuktikan dampak rekomendasi."
                ),
                "confidence": None,
                "recommendation": None,
                "evidence_json": feedback_stats | {
                    "recommendation_ids": sorted({
                        row["source_learning_recommendation_id"] for row in feedback_rows
                    }),
                    "snapshot_stage": "7D",
                    "causal_claim": False,
                },
                "source_publication_ids": [row["publication_id"] for row in feedback_rows[:100]],
            }
        )

    clustering = _evaluate_clustering(model_rows, settings)
    prediction, predictive_model = _evaluate_prediction(model_rows, settings)
    if clustering.get("status") == "COMPLETED":
        insights.append(
            {
                "platform": platform,
                "category": None,
                "insight_type": "CLUSTERING_EVALUATION",
                "insight": (
                    f"K-Means membentuk {clustering['cluster_count']} cluster dengan "
                    f"silhouette score {clustering['silhouette_score']}; cluster adalah pola "
                    "eksploratif dan bukan segmen kausal."
                ),
                "confidence": None,
                "recommendation": None,
                "evidence_json": clustering,
                "source_publication_ids": [row["publication_id"] for row in model_rows[:100]],
            }
        )
    insights.append(
        {
            "platform": platform,
            "category": None,
            "insight_type": "PREDICTION_EVALUATION",
            "insight": (
                "Evaluasi prediksi views 7D lulus gate temporal. Model hanya membantu "
                "memeringkat kandidat rekomendasi yang tetap menunggu review manusia; "
                "tidak ada endpoint prediksi umum."
                if prediction.get("status") == "READY"
                else f"Model prediksi belum siap: {prediction.get('status')} ({prediction.get('error_code', 'data_gate')})."
            ),
            "confidence": None,
            "recommendation": None,
            "evidence_json": prediction,
            "source_publication_ids": [row["publication_id"] for row in model_rows[:100]],
        }
    )

    qualifying_groups = [
        (key, group, None)
        for key, group in group_rows.items()
        if len(group) >= settings.learning_min_group_size and key[2] != "unknown"
    ]
    if predictive_model is not None:
        ranked_groups = []
        for key, group, _ in qualifying_groups:
            if _group_stats(group)["duration_median_seconds"] is None:
                continue
            features = _candidate_features(*key, group)
            predicted_views = float(predictive_model.predict([features])[0])
            ranked_groups.append((key, group, predicted_views))
        if ranked_groups:
            qualifying_groups = ranked_groups
    recommendation: dict[str, Any] | None = None
    if qualifying_groups:
        (category, content_format, hook_type), best_group, predicted_views = max(
            qualifying_groups,
            key=lambda item: (
                item[2] if item[2] is not None else mean(int(row["views"]) for row in item[1]),
                len(item[1]),
                item[0][0],
                item[0][1],
                item[0][2],
            ),
        )
        stats = _group_stats(best_group)
        duration_text = (
            f" durasi sekitar {int(round(stats['duration_median_seconds']))} detik"
            if stats["duration_median_seconds"] is not None
            else ""
        )
        suggested_idea = (
            f"Kembangkan sudut pandang baru untuk konten kategori {category}, "
            f"dengan hook {hook_type}, format {content_format}{duration_text}, "
            f"bagi audiens {stats['target_audience']}. "
            "Gunakan data ini sebagai arah eksplorasi, bukan menyalin konten terdahulu."
        )
        group_mean = stats["views_mean"]
        rationale = (
            f"Pada {analysis_period}, kelompok kategori {category}, format {content_format}, "
            f"dan hook {hook_type} "
            f"memiliki {stats['sample_size']} publikasi pada {platform}, rata-rata {group_mean} "
            f"views dan median {stats['views_median']} pada snapshot 7D. Ini perbandingan "
            "deskriptif, bukan bukti bahwa format tersebut menyebabkan views lebih tinggi."
        )
        if predicted_views is not None:
            rationale += (
                f" Model {prediction['model_version']} yang lolos evaluasi temporal "
                f"memperkirakan {round(predicted_views, 2)} views 7D untuk profil ini; "
                "angka tersebut bukan jaminan hasil."
            )
        confidence_interval = _bootstrap_mean_interval(
            best_group, f"{platform}:{category}:{content_format}:{hook_type}:{analysis_period}"
        )
        evidence = stats | {
            "platform": platform,
            "category": category,
            "format": content_format,
            "hook_type": hook_type,
            "snapshot_stage": "7D",
            "analysis_period": analysis_period,
            "views_mean_bootstrap_interval": confidence_interval,
            "predicted_views_7d": round(predicted_views, 2) if predicted_views is not None else None,
            "prediction_model_version": prediction.get("model_version") if predicted_views is not None else None,
            "source_publication_ids": [row["publication_id"] for row in best_group[:100]],
            "metric_provenance_counts": stats["provider_counts"],
        }
        recommendation = {
            "platform": platform,
            "category": category,
            "content_format": content_format,
            "suggested_idea": suggested_idea,
            "target_audience": stats["target_audience"],
            "rationale": rationale,
            "evidence_json": evidence,
            "sample_size": stats["sample_size"],
            "analysis_period": analysis_period,
            "model_version": (
                prediction["model_version"] if predicted_views is not None else "learning-descriptive-v1"
            ),
            "confidence": confidence_interval["confidence_level"] if confidence_interval else None,
            "caveats": (
                "Confidence adalah tingkat interval bootstrap untuk rata-rata views historis, "
                "bukan peluang keberhasilan ide baru. Estimasi model, bila tersedia, bukan "
                "jaminan. Analisis memakai snapshot 7D lengkap; hasil historis tidak menjamin "
                "performa konten berikutnya."
            ),
        }

    return {
        "summary": {
            "publication_count": len(rows),
            "eligible_model_count": len(model_rows),
            "views_mean": overview["views_mean"],
            "views_median": overview["views_median"],
            "clustering": clustering,
            "prediction": prediction,
        },
        "insights": insights,
        "recommendations": [recommendation] if recommendation else [],
    }


def analyze_learning_dataset(
    datasets: dict[str, list[dict[str, Any]]],
    *,
    analysis_period: str,
    settings: Settings,
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for platform, rows in datasets.items():
        try:
            results[platform] = _platform_results(platform, rows, analysis_period, settings)
        except Exception as exc:
            results[platform] = {
                "summary": {
                    "publication_count": len(rows),
                    "eligible_model_count": len(_eligible_model_rows(rows)),
                    "status": "FAILED",
                    "error_code": type(exc).__name__,
                },
                "insights": [],
                "recommendations": [],
            }

    return {
        "analysis_period": analysis_period,
        "platforms": results,
    }
