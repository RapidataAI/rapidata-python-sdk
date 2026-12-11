from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from rapidata.api_client.models.i_open_input_binding import IOpenInputBinding


@dataclass(frozen=True)
class OpenTextInput:
    """A text input of an Open bundle: a fixed ``literal`` shown on every rapid, or the datapoint's ``segment`` (``"context"``).

    A literal is translated for annotators; text hardcoded in the bundle is not.
    """

    literal: str | None = None
    segment: str | None = None

    def __post_init__(self) -> None:
        if (self.literal is None) == (self.segment is None):
            raise ValueError("OpenTextInput takes exactly one of literal or segment.")


@dataclass(frozen=True)
class OpenOptionsInput:
    """An options input of an Open bundle: values, or ``(label, value)`` pairs, shown on every rapid."""

    literal: list[str] | list[tuple[str, str]]

    def __post_init__(self) -> None:
        if not self.literal:
            raise ValueError("OpenOptionsInput needs at least one option.")


@dataclass(frozen=True)
class OpenAssetInput:
    """An asset input of an Open bundle, read from the datapoint's ``segment`` (``"asset"`` or ``"context_asset"``)."""

    segment: str = "asset"


OpenInput = Union[OpenTextInput, OpenOptionsInput, OpenAssetInput]


@dataclass(frozen=True)
class OpenPick:
    """Turns an Open answer into a ranking vote: the answer value at ``path`` equal to ``a`` votes for the first asset, ``b`` for the second.

    ``path`` names answer properties separated by dots (``"verdict.winner"``), not a JSON pointer.
    """

    path: str
    a: str
    b: str


def map_open_inputs(inputs: dict[str, OpenInput]) -> dict[str, IOpenInputBinding]:
    """Map the SDK's Open inputs onto the API's bindings, keyed by the bundle manifest's input names."""
    from rapidata.api_client.models.i_open_input_binding import IOpenInputBinding
    from rapidata.api_client.models.i_open_input_binding_asset_binding import (
        IOpenInputBindingAssetBinding,
    )
    from rapidata.api_client.models.i_open_input_binding_options_binding import (
        IOpenInputBindingOptionsBinding,
    )
    from rapidata.api_client.models.i_open_input_binding_text_binding import (
        IOpenInputBindingTextBinding,
    )
    from rapidata.api_client.models.options_binding_option import OptionsBindingOption

    def map_open_input(value: OpenInput) -> IOpenInputBinding:
        if isinstance(value, OpenTextInput):
            # A binding names its literal or its segment; the other key stays off the wire.
            if value.literal is not None:
                text = IOpenInputBindingTextBinding(_t="Text", literal=value.literal)
            else:
                text = IOpenInputBindingTextBinding(_t="Text", segment=value.segment)
            return IOpenInputBinding(text)
        if isinstance(value, OpenOptionsInput):
            return IOpenInputBinding(
                IOpenInputBindingOptionsBinding(
                    _t="Options",
                    literal=[
                        (
                            OptionsBindingOption(label=option, value=option)
                            if isinstance(option, str)
                            else OptionsBindingOption(label=option[0], value=option[1])
                        )
                        for option in value.literal
                    ],
                )
            )
        if isinstance(value, OpenAssetInput):
            return IOpenInputBinding(
                IOpenInputBindingAssetBinding(_t="Asset", segment=value.segment)
            )
        raise TypeError(
            f"Open inputs must be OpenTextInput, OpenOptionsInput or OpenAssetInput, got {type(value).__name__}."
        )

    return {name: map_open_input(value) for name, value in inputs.items()}
