"""Build internal security context from validated request fields.

The presence of a document is treated conservatively as untrusted.
This function does not authenticate the document's actual origin.
"""

from guardhop.core.models import ChatRequest, GuardInput, TrustedContext


def prepare_guarded_input(
    request: ChatRequest,
) -> tuple[GuardInput, TrustedContext]:
    """Prepare guard input and server-derived document-presence context."""
    content = GuardInput(
        prompt=request.prompt,
        external_document=request.external_document,
    )

    context = TrustedContext(
        has_external_document=request.external_document is not None,
    )

    return content, context
