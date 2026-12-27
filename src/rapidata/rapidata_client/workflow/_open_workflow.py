from __future__ import annotations

from typing import TYPE_CHECKING, Mapping

from rapidata.rapidata_client.workflow._base_workflow import Workflow
from rapidata.rapidata_client.workflow._rapid_spec import simple_workflow

if TYPE_CHECKING:
    from rapidata.api_client.models.i_order_workflow_input import IOrderWorkflowInput
    from rapidata.api_client.models.i_rapid_payload import IRapidPayload
    from rapidata.rapidata_client.datapoints._datapoint import Datapoint
    from rapidata.rapidata_client.job.open_inputs import OpenInput


class OpenWorkflow(Workflow):
    """An Open rapid the authoring agent writes from ``instruction``, reading ``inputs``."""

    task_type = "Open"
    MAX_INSTRUCTION_LENGTH = 4000

    def __init__(self, instruction: str, inputs: Mapping[str, OpenInput]):
        super().__init__(type="SimpleWorkflowConfig")
        if not isinstance(instruction, str) or not instruction.strip():
            raise ValueError("instruction must be a non-empty string")
        if len(instruction) > self.MAX_INSTRUCTION_LENGTH:
            raise ValueError(
                f"instruction must be at most {self.MAX_INSTRUCTION_LENGTH} characters"
            )
        if not inputs:
            raise ValueError("inputs needs at least one input")
        self._instruction = instruction
        self._inputs = dict(inputs)

    def _get_instruction(self) -> str:
        return self._instruction

    def _required_segments(self) -> set[str]:
        return {i.segment for i in self._inputs.values() if i.segment is not None}

    def _to_model(self) -> IOrderWorkflowInput:
        from rapidata.api_client.models.i_rapid_spec_open_rapid_spec import (
            IRapidSpecOpenRapidSpec,
        )

        return simple_workflow(
            IRapidSpecOpenRapidSpec(
                _t="Open",
                instruction=self._instruction,
                inputs={key: i._to_model() for key, i in self._inputs.items()},
            )
        )

    def _to_payload(self, datapoint: Datapoint) -> IRapidPayload:
        raise NotImplementedError("An authored Open rapid has no payload until built.")

    def __str__(self) -> str:
        return f"OpenWorkflow(instruction={self._instruction!r})"

    def __repr__(self) -> str:
        return (
            f"OpenWorkflow(instruction={self._instruction!r}, inputs={self._inputs!r})"
        )
