from __future__ import annotations

from rapidata.rapidata_client.flow._rapidata_simple_flow import RapidataSimpleFlow


class RapidataClassifyFlow(RapidataSimpleFlow):
    """A flow that sorts each datapoint into one of its categories."""
