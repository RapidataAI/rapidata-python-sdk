from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from rapidata import (
    OpenAssetInput,
    OpenOptionsInput,
    OpenPick,
    OpenResponse,
    OpenResultRow,
    OpenTextInput,
    RapidataClassifyFlow,
    RapidataOpenFlow,
)
from rapidata.api_client.models.flow_item_state import FlowItemState
from rapidata.rapidata_client.flow.rapidata_flow_item import RapidataFlowItem
from rapidata.rapidata_client.flow.rapidata_flow_manager import RapidataFlowManager

UPLOADER = "rapidata.rapidata_client.datapoints._asset_uploader.AssetUploader"

INPUTS = {
    "question": OpenTextInput(literal="Is this polite?"),
    "item": OpenAssetInput(),
    "note": OpenTextInput(segment="context"),
    "choices": OpenOptionsInput(literal=["yes", ("Not at all", "no")]),
}

EXPECTED_BINDINGS = {
    "question": {"_t": "Text", "literal": "Is this polite?"},
    "item": {"_t": "Asset", "segment": "asset"},
    "note": {"_t": "Text", "segment": "context"},
    "choices": {
        "_t": "Options",
        "literal": [
            {"label": "yes", "value": "yes"},
            {"label": "Not at all", "value": "no"},
        ],
    },
}


def _openapi_service() -> MagicMock:
    svc = MagicMock()
    svc.flow.simple_flow_api.flow_simple_post.return_value = MagicMock(flow_id="flw-o")
    svc.flow.ranking_flow_api.flow_ranking_post.return_value = MagicMock(
        flow_id="flw-r"
    )
    svc.flow.ranking_flow_item_api.flow_ranking_item_flow_item_id_get.return_value.state = (
        FlowItemState.COMPLETED
    )
    return svc


def _bindings(inputs) -> dict:
    return {name: binding.to_dict() for name, binding in inputs.items()}


def test_create_open_flow_uploads_the_bundle_and_sends_its_inputs():
    svc = _openapi_service()
    with patch(UPLOADER) as uploader:
        uploader.return_value.upload_asset.return_value = "bundle-1.html"
        flow = RapidataFlowManager(svc).create_open_flow(
            name="Politeness", bundle="dist/index.html", inputs=INPUTS
        )

    uploader.return_value.upload_asset.assert_called_once_with("dist/index.html")
    sent = svc.flow.simple_flow_api.flow_simple_post.call_args.kwargs[
        "create_simple_flow_endpoint_input"
    ]
    blueprint = sent.blueprint.to_dict()
    assert blueprint["_t"] == "OpenBlueprint"
    assert blueprint["bundleFileName"] == "bundle-1.html"
    assert blueprint["inputs"] == EXPECTED_BINDINGS
    assert isinstance(flow, RapidataOpenFlow)
    assert (flow.id, flow._flow_type) == ("flw-o", "simple")


def test_create_ranking_flow_sends_the_open_bundle_and_pick():
    svc = _openapi_service()
    with patch(UPLOADER) as uploader:
        uploader.return_value.upload_asset.return_value = "bundle-2.html"
        RapidataFlowManager(svc).create_ranking_flow(
            name="Pairs",
            instruction="Which is better?",
            open_bundle="pair.html",
            open_inputs={"question": OpenTextInput(literal="Which is better?")},
            pick=OpenPick(path="/choice", a="left", b="right"),
        )

    sent = svc.flow.ranking_flow_api.flow_ranking_post.call_args.kwargs[
        "create_flow_endpoint_input"
    ].to_dict()
    assert sent["bundleFileName"] == "bundle-2.html"
    assert _bindings(
        svc.flow.ranking_flow_api.flow_ranking_post.call_args.kwargs[
            "create_flow_endpoint_input"
        ].inputs
    ) == {"question": {"_t": "Text", "literal": "Which is better?"}}
    assert sent["pick"] == {"path": "/choice", "a": "left", "b": "right"}


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: OpenTextInput(), "exactly one"),
        (lambda: OpenTextInput(literal="a", segment="context"), "exactly one"),
        (lambda: OpenOptionsInput(literal=[]), "at least one"),
        (
            lambda: RapidataFlowManager(_openapi_service()).create_ranking_flow(
                name="n", instruction="i", open_bundle="b.html"
            ),
            "together",
        ),
        (
            lambda: RapidataFlowManager(_openapi_service()).create_ranking_flow(
                name="n", instruction="i", open_inputs={}
            ),
            "needs an open_bundle",
        ),
    ],
)
def test_rejects_invalid_open_input(call, message):
    with pytest.raises(ValueError, match=message):
        call()


@pytest.mark.parametrize(
    ("blueprint_type", "expected"),
    [("OpenBlueprint", RapidataOpenFlow), ("ClassifyBlueprint", RapidataClassifyFlow)],
)
def test_get_flow_by_id_tells_open_from_classify(blueprint_type, expected):
    svc = _openapi_service()
    svc.flow.flow_api.flow_flow_id_get.return_value.to_dict.return_value = {
        "_t": "SimpleFlow",
        "id": "flw-1",
        "name": "My Flow",
        "blueprint": {"_t": blueprint_type},
    }

    assert type(RapidataFlowManager(svc).get_flow_by_id("flw-1")) is expected


def test_get_raw_results_pages_through_every_row_and_parses_answers():
    svc = _openapi_service()

    def raw_row(identifier: str, answer: str) -> MagicMock:
        return MagicMock(
            identifier=identifier,
            private_metadata=None,
            inputs={"question": "Is this polite?"},
            responses=[MagicMock(user_id="u1", user_score=0.9, answer=answer)],
        )

    svc.flow.flow_api.flow_item_flow_item_id_raw_results_get.side_effect = [
        MagicMock(items=[raw_row("a", '{"polite": true}')], total_pages=2),
        MagicMock(items=[raw_row("b", '"no"')], total_pages=2),
    ]

    rows = RapidataFlowItem("fli-1", "flw-1", svc, flow_type="simple").get_raw_results()

    assert rows == [
        OpenResultRow(
            identifier=identifier,
            private_metadata=None,
            inputs={"question": "Is this polite?"},
            responses=[OpenResponse(user_id="u1", user_score=0.9, answer=answer)],
        )
        for identifier, answer in [("a", {"polite": True}), ("b", "no")]
    ]
    pages = [
        call.kwargs["page"]
        for call in svc.flow.flow_api.flow_item_flow_item_id_raw_results_get.call_args_list
    ]
    assert pages == [1, 2]
