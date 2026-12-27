from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rapidata.api_client.models.query_examples_for_audience_endpoint_output import (
        QueryExamplesForAudienceEndpointOutput,
    )
    from rapidata.api_client.models.example_box_shape import ExampleBoxShape
    from rapidata.api_client.models.i_asset import IAsset
    from rapidata.api_client.models.i_example_truth import IExampleTruth
    from rapidata.rapidata_client.validation.rapids.box import Box


class ExampleFormatter:
    @staticmethod
    def format_to_columns(
        items: list[QueryExamplesForAudienceEndpointOutput],
        asset_url_prefix: str,
    ) -> dict[str, list[str | None]]:
        return {
            "id": [item.id for item in items],
            "asset": [
                ExampleFormatter._format_asset(item.asset, asset_url_prefix)
                for item in items
            ],
            "truth": [ExampleFormatter._format_truth(item.truth) for item in items],
            "context": [item.context for item in items],
            "contextAsset": [
                ExampleFormatter._format_asset(item.context_asset, asset_url_prefix)
                for item in items
            ],
        }

    @staticmethod
    def _format_asset(asset: IAsset | None, asset_url_prefix: str) -> str | None:
        if asset is None or asset.actual_instance is None:
            return None

        from rapidata.api_client.models.i_asset_file_asset import (
            IAssetFileAsset,
        )
        from rapidata.api_client.models.i_asset_multi_asset import (
            IAssetMultiAsset,
        )
        from rapidata.api_client.models.i_asset_text_asset import (
            IAssetTextAsset,
        )

        instance = asset.actual_instance
        if isinstance(instance, IAssetFileAsset):
            return f"{asset_url_prefix}{instance.file_name}"
        if isinstance(instance, IAssetMultiAsset):
            return str(
                [
                    ExampleFormatter._format_asset(a, asset_url_prefix)
                    for a in instance.assets
                ]
            )
        if isinstance(instance, IAssetTextAsset):
            return instance.text
        return None

    @staticmethod
    def _format_truth(truth: IExampleTruth | None) -> str | None:
        if truth is None or truth.actual_instance is None:
            return None

        from rapidata.api_client.models.i_example_truth_classify_example_truth import (
            IExampleTruthClassifyExampleTruth,
        )
        from rapidata.api_client.models.i_example_truth_compare_example_truth import (
            IExampleTruthCompareExampleTruth,
        )
        from rapidata.api_client.models.i_example_truth_line_example_truth import (
            IExampleTruthLineExampleTruth,
        )
        from rapidata.api_client.models.i_example_truth_locate_example_truth import (
            IExampleTruthLocateExampleTruth,
        )
        from rapidata.api_client.models.i_example_truth_transcription_example_truth import (
            IExampleTruthTranscriptionExampleTruth,
        )

        instance = truth.actual_instance
        if isinstance(instance, IExampleTruthClassifyExampleTruth):
            return str(instance.correct_categories)
        if isinstance(instance, IExampleTruthCompareExampleTruth):
            return instance.winner_id
        if isinstance(
            instance, (IExampleTruthLocateExampleTruth, IExampleTruthLineExampleTruth)
        ):
            return str(
                [
                    ExampleFormatter._convert_to_box(shape)
                    for shape in instance.bounding_boxes or []
                ]
            )
        if isinstance(instance, IExampleTruthTranscriptionExampleTruth):
            return str(
                [(word.word_index, word.word) for word in instance.correct_words]
            )
        return None

    @staticmethod
    def _convert_to_box(shape: ExampleBoxShape) -> Box:
        """The box in image ratios, as add_locate_example and add_draw_example take it."""
        from rapidata.rapidata_client.validation.rapids.box import Box

        def to_ratio(percent: float | None) -> float:
            return round((percent or 0) / 100, 4)

        # model_construct: a stored box the validators would refuse must not fail the listing.
        return Box.model_construct(
            x_min=to_ratio(shape.x_min),
            y_min=to_ratio(shape.y_min),
            x_max=to_ratio(shape.x_max),
            y_max=to_ratio(shape.y_max),
        )
