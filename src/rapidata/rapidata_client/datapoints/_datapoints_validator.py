from itertools import zip_longest
from typing import Literal, Sequence, cast, Iterable
from rapidata.rapidata_client.datapoints._datapoint import (
    Datapoint,
    coerce_datapoint_media_context,
)
from rapidata.rapidata_client.datapoints.assets.uploaded_asset import UploadedAsset


class DatapointsValidator:
    @staticmethod
    def validate_datapoints(
        datapoints: (
            Sequence[str | UploadedAsset] | Sequence[Sequence[str | UploadedAsset]]
        ),
        contexts: list[str] | None = None,
        media_contexts: (
            Sequence[Sequence[str | UploadedAsset]] | Sequence[str] | None
        ) = None,
        sentences: list[str] | None = None,
        private_metadata: list[dict[str, str]] | None = None,
        groups: list[str] | None = None,
        multi_asset: bool = False,
        answer_options: list[list[str]] | None = None,
    ) -> None:
        if not datapoints:
            raise ValueError("datapoints is empty: pass at least one datapoint.")
        if multi_asset and any(
            isinstance(datapoint, (str, UploadedAsset)) for datapoint in datapoints
        ):
            raise ValueError(
                "Datapoints must be a list of lists of strings or UploadedAsset"
            )
        if not multi_asset and any(
            isinstance(datapoint, list) for datapoint in datapoints
        ):
            raise ValueError("Datapoints must be a list of strings or UploadedAsset")
        if contexts and len(contexts) != len(datapoints):
            raise ValueError("Number of contexts must match number of datapoints")
        if media_contexts is not None and len(media_contexts) != len(datapoints):
            raise ValueError("Number of media contexts must match number of datapoints")
        if sentences and len(sentences) != len(datapoints):
            raise ValueError("Number of sentences must match number of datapoints")
        if private_metadata and len(private_metadata) != len(datapoints):
            raise ValueError(
                "Number of private metadata entries must match number of datapoints"
            )
        if answer_options is not None:
            if len(answer_options) != len(datapoints):
                raise ValueError(
                    "Number of answer option lists must match number of datapoints"
                )
            for index, options in enumerate(answer_options):
                if not 2 <= len(options) <= 8:
                    raise ValueError(
                        f"Datapoint {index} must have between 2 and 8 answer options, got {len(options)}"
                    )
                if any(not option for option in options) or len(set(options)) != len(
                    options
                ):
                    raise ValueError(
                        f"Answer options of datapoint {index} must be non-empty and unique"
                    )
        if groups and (
            len(groups) != len(datapoints) or len(groups) != len(set(groups))
        ):
            raise ValueError(
                "Number of groups must match number of datapoints and must be unique."
            )

    @staticmethod
    def map_datapoints(
        datapoints: (
            Sequence[str | UploadedAsset] | Sequence[Sequence[str | UploadedAsset]]
        ),
        contexts: list[str] | None = None,
        media_contexts: (
            Sequence[Sequence[str | UploadedAsset]] | Sequence[str] | None
        ) = None,
        sentences: list[str] | None = None,
        private_metadata: list[dict[str, str]] | None = None,
        groups: list[str] | None = None,
        data_type: Literal["text", "media"] = "media",
        multi_asset: bool = False,
        answer_options: list[list[str]] | None = None,
    ) -> list[Datapoint]:
        DatapointsValidator.validate_datapoints(
            datapoints=datapoints,
            contexts=contexts,
            media_contexts=media_contexts,
            sentences=sentences,
            private_metadata=private_metadata,
            groups=groups,
            multi_asset=multi_asset,
            answer_options=answer_options,
        )
        datapoints_list = [
            Datapoint(
                asset=asset,
                data_type=data_type,
                context=context,
                media_context=coerce_datapoint_media_context(media_context),
                sentence=sentence,
                private_metadata=private_tag,
                group=group,
            )
            for asset, context, media_context, sentence, private_tag, group in cast(
                "Iterable[tuple[str | UploadedAsset | list[str | UploadedAsset], str | None, str | list[str | UploadedAsset] | None, str | None, dict[str, str] | None, str | None]]",  # because iterator only supports 5 arguments with specific type casting
                zip_longest(
                    datapoints,
                    contexts or [],
                    media_contexts or [],
                    sentences or [],
                    private_metadata or [],
                    groups or [],
                ),
            )
        ]
        for datapoint, options in zip(datapoints_list, answer_options or []):
            datapoint.answer_options = options
        return datapoints_list
