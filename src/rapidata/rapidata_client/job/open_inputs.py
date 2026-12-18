from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from rapidata.rapidata_client.datapoints._default_segments import (
    ANSWER_OPTIONS_SEGMENT_KEY,
    ASSET_SEGMENT_KEY,
    CONTEXT_ASSET_SEGMENT_KEY,
    CONTEXT_SEGMENT_KEY,
)

if TYPE_CHECKING:
    from rapidata.api_client.models.i_open_input_binding import IOpenInputBinding


def _check_segment(segment: str, allowed: tuple[str, ...]) -> None:
    if segment not in allowed:
        raise ValueError(
            f"Unknown segment {segment!r}; use one of {', '.join(allowed)}."
        )


def _check_one_of(segment: object, literal: object) -> None:
    if (segment is None) == (literal is None):
        raise ValueError("Set exactly one of segment and literal.")


@dataclass(frozen=True)
class AssetInput:
    """An Open rapid input showing each datapoint's media.

    Args:
        segment: ``"asset"`` (the datapoint) or ``"context_asset"`` (its media context).
    """

    segment: str = ASSET_SEGMENT_KEY

    def __post_init__(self) -> None:
        _check_segment(self.segment, (ASSET_SEGMENT_KEY, CONTEXT_ASSET_SEGMENT_KEY))

    def _to_model(self) -> IOpenInputBinding:
        from rapidata.api_client.models.i_open_input_binding import IOpenInputBinding
        from rapidata.api_client.models.i_open_input_binding_asset_binding import (
            IOpenInputBindingAssetBinding,
        )

        return IOpenInputBinding(
            actual_instance=IOpenInputBindingAssetBinding(
                _t="Asset", segment=self.segment
            )
        )


@dataclass(frozen=True)
class TextInput:
    """An Open rapid input showing text: the same ``literal`` for every datapoint, or a ``segment``.

    Args:
        segment: ``"context"`` to read each datapoint's context.
        literal: Fixed text, such as the question.
        language: ``"English"`` shows the segment's English translation, ``"Original"`` the text as uploaded.
    """

    segment: str | None = None
    literal: str | None = None
    language: Literal["Original", "English"] | None = None

    def __post_init__(self) -> None:
        _check_one_of(self.segment, self.literal)
        if self.segment is not None:
            _check_segment(self.segment, (CONTEXT_SEGMENT_KEY,))

    def _to_model(self) -> IOpenInputBinding:
        from rapidata.api_client.models.i_open_input_binding import IOpenInputBinding
        from rapidata.api_client.models.i_open_input_binding_text_binding import (
            IOpenInputBindingTextBinding,
        )
        from rapidata.api_client.models.segment_text_language import (
            SegmentTextLanguage,
        )

        return IOpenInputBinding(
            actual_instance=IOpenInputBindingTextBinding(
                _t="Text",
                segment=self.segment,
                literal=self.literal,
                language=(
                    SegmentTextLanguage(self.language) if self.language else None
                ),
            )
        )


@dataclass(frozen=True)
class OptionsInput:
    """An Open rapid input with answer options: the same ``literal`` list for every datapoint,
    or ``segment="answer_options"`` to read each datapoint's ``answer_options``.

    Args:
        segment: ``"answer_options"``.
        literal: The options, shown with these labels and stored as the same values.
    """

    segment: str | None = None
    literal: list[str] | None = None

    def __post_init__(self) -> None:
        _check_one_of(self.segment, self.literal)
        if self.segment is not None:
            _check_segment(self.segment, (ANSWER_OPTIONS_SEGMENT_KEY,))
        if self.literal is not None and (
            not self.literal or len(set(self.literal)) != len(self.literal)
        ):
            raise ValueError("OptionsInput needs a non-empty list of unique options.")

    def _to_model(self) -> IOpenInputBinding:
        from rapidata.api_client.models.i_open_input_binding import IOpenInputBinding
        from rapidata.api_client.models.i_open_input_binding_options_binding import (
            IOpenInputBindingOptionsBinding,
        )
        from rapidata.api_client.models.options_binding_option import (
            OptionsBindingOption,
        )

        return IOpenInputBinding(
            actual_instance=IOpenInputBindingOptionsBinding(
                _t="Options",
                segment=self.segment,
                literal=(
                    [OptionsBindingOption(label=o, value=o) for o in self.literal]
                    if self.literal is not None
                    else None
                ),
            )
        )


OpenInput = AssetInput | TextInput | OptionsInput
