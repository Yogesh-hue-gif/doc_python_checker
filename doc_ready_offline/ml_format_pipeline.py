from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

from format_profiler import extract_document_snapshot


def is_ml_available() -> bool:
    try:
        import sklearn  # noqa: F401
        import numpy  # noqa: F401
        import pandas  # noqa: F401
        return True
    except ImportError:
        return False


def _snapshot_to_feature_row(snap: dict[str, Any]) -> dict[str, float]:
    chars = max(1, int(snap.get("char_count", 0)))
    words = max(1, int(snap.get("word_count", 0)))
    lines = max(1, int(snap.get("line_count", 0)))
    return {
        "char_count": float(snap.get("char_count", 0)),
        "word_count": float(snap.get("word_count", 0)),
        "line_count": float(snap.get("line_count", 0)),
        "heading_count": float(len(snap.get("headings", []))),
        "column_count": float(len(snap.get("columns", []))),
        "trailing_ws_ratio": float(snap.get("trailing_whitespace_lines", 0)) / lines,
        "repeated_space_ratio": float(snap.get("repeated_space_count", 0)) / chars,
        "avg_word_len": chars / words,
    }


def _snapshot_to_corpus_text(snap: dict[str, Any]) -> str:
    parts = [
        snap.get("extension", ""),
        " ".join(snap.get("headings", [])),
        " ".join(snap.get("columns", [])),
        " ".join(snap.get("json_keys", [])),
    ]
    return " ".join(p for p in parts if p).strip() or "empty_doc"


def train_ml_format_model(format_name: str, sample_paths: list[Path], model_dir: Path) -> Path:
    if not is_ml_available():
        raise RuntimeError("scikit-learn is not installed in .venv; add offline wheels first.")
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import IsolationForest
    from sklearn.feature_extraction.text import TfidfVectorizer

    if not sample_paths:
        raise ValueError("At least one sample document is required.")

    snapshots = [extract_document_snapshot(p) for p in sample_paths]
    corpus = [_snapshot_to_corpus_text(s) for s in snapshots]
    feat_df = pd.DataFrame([_snapshot_to_feature_row(s) for s in snapshots])

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
    tfidf_matrix = vectorizer.fit_transform(corpus)

    iso = IsolationForest(n_estimators=100, contamination="auto", random_state=42)
    iso.fit(feat_df.to_numpy(dtype=np.float64))

    model_dir.mkdir(parents=True, exist_ok=True)
    safe_slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in format_name.strip()).strip("_").lower() or "format"
    artifact_path = model_dir / f"{safe_slug}_ml_model.pkl"

    bundle = {
        "format_name": format_name,
        "sample_count": len(sample_paths),
        "source_samples": [p.name for p in sample_paths],
        "feature_columns": list(feat_df.columns),
        "vectorizer": vectorizer,
        "reference_tfidf": tfidf_matrix,
        "isolation_forest": iso,
    }
    with artifact_path.open("wb") as f:
        pickle.dump(bundle, f)
    return artifact_path


def score_document_with_ml(doc_path: Path, artifact_path: Path) -> dict[str, Any]:
    if not is_ml_available():
        raise RuntimeError("scikit-learn is not installed in .venv; add offline wheels first.")
    import numpy as np
    import pandas as pd
    from sklearn.metrics.pairwise import cosine_similarity

    with artifact_path.open("rb") as f:
        bundle = pickle.load(f)

    snap = extract_document_snapshot(doc_path)
    doc_text = _snapshot_to_corpus_text(snap)
    feat_df = pd.DataFrame([_snapshot_to_feature_row(snap)])[bundle["feature_columns"]]

    query_vec = bundle["vectorizer"].transform([doc_text])
    sims = cosine_similarity(query_vec, bundle["reference_tfidf"]).ravel()
    max_sim = float(np.max(sims)) if len(sims) else 0.0
    mean_sim = float(np.mean(sims)) if len(sims) else 0.0

    iso_pred = int(bundle["isolation_forest"].predict(feat_df.to_numpy(dtype=np.float64))[0])
    anomaly_score = float(bundle["isolation_forest"].decision_function(feat_df.to_numpy(dtype=np.float64))[0])

    findings: list[dict[str, Any]] = []
    if max_sim < 0.25:
        findings.append(
            {
                "code": "ml_low_format_similarity",
                "severity": "warning",
                "auto_fixable": False,
                "message": f"Low ML similarity ({max_sim:.2f}) to format '{bundle['format_name']}'.",
                "suggested_fix": "Verify whether a different sample format profile applies.",
            }
        )
    if iso_pred == -1:
        findings.append(
            {
                "code": "ml_structural_outlier",
                "severity": "warning",
                "auto_fixable": False,
                "message": f"IsolationForest flagged structural outlier (score={anomaly_score:.3f}).",
                "suggested_fix": "Review layout, headings, columns, and spacing against reference samples.",
            }
        )

    return {
        "format_name": bundle["format_name"],
        "max_cosine_similarity": round(max_sim, 4),
        "mean_cosine_similarity": round(mean_sim, 4),
        "is_outlier": iso_pred == -1,
        "anomaly_score": round(anomaly_score, 4),
        "findings": findings,
    }
