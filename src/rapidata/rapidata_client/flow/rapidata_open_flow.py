from __future__ import annotations

from rapidata.rapidata_client.flow._rapidata_simple_flow import RapidataSimpleFlow


class RapidataOpenFlow(RapidataSimpleFlow):
    """A flow that shows each datapoint in a custom Open bundle; read its answers with ``RapidataFlowItem.get_raw_results()``."""
