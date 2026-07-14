from __future__ import annotations

from src.enrichment.duplicate_detection import UNIQUE
from src.enrichment.enrichment_pipeline import STAGE_CLASSES, run_enrichment
from tests.conftest import build_context, make_artwork


def test_run_enrichment_produces_one_result_per_album(album_factory, report_factory):
    albums = [
        album_factory(path="/music/Tamil/A", album="A", folder_name="A", composer=""),
        album_factory(path="/music/Tamil/B", album="B", folder_name="B", composer="AR Rahman"),
    ]
    report = report_factory(albums=albums)
    context = build_context(report, providers={}, settings={})

    results, summary = run_enrichment(report, context=context)

    assert len(results) == 2
    assert summary.albums_analyzed == 2
    assert all(r.duplicate_classification == UNIQUE for r in results)


def test_run_enrichment_reports_progress_through_every_stage(album_factory, report_factory):
    album = album_factory(path="/music/Tamil/A", album="A")
    report = report_factory(albums=[album])
    context = build_context(report, providers={}, settings={})

    seen_stages = []

    def on_progress(progress):
        seen_stages.append(progress["current_stage"])

    run_enrichment(report, progress_callback=on_progress, context=context)

    expected_stage_names = [cls().name for cls in STAGE_CLASSES]
    assert seen_stages == expected_stage_names  # exactly one album, so one progress emission per stage
    assert seen_stages[-1] == "Duplicate Detection"


def test_run_enrichment_alias_normalizes_composer_without_provider_calls(album_factory, report_factory):
    album = album_factory(path="/music/Tamil/A", album="A", composer="Illayaraja")
    report = report_factory(albums=[album])
    context = build_context(report, providers={}, settings={})

    results, summary = run_enrichment(report, context=context)

    composer_changes = [c for c in results[0].changes if c.field == "composer"]
    assert len(composer_changes) == 1
    assert composer_changes[0].proposed_value == "Ilaiyaraaja"
    assert summary.composer_fixes == 1


def test_run_enrichment_flags_low_res_artwork(album_factory, report_factory):
    album = album_factory(path="/music/Tamil/A", album="A", artwork=make_artwork(width=400, height=400))
    report = report_factory(albums=[album])
    context = build_context(report, providers={}, settings={})

    results, summary = run_enrichment(report, context=context)

    artwork_changes = [c for c in results[0].changes if c.field == "artwork"]
    assert len(artwork_changes) == 1
    assert summary.artwork_fixes == 1
