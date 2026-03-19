"""Adapter factory and registry.

Provides ``get_adapter()`` to instantiate the correct channel adapter
based on a string key and config dict.
"""

from .base import MessageAdapter
from .email_smtp import EmailSmtpAdapter
from .whatsapp_link import WhatsAppLinkAdapter
from .whatsapp_twilio import WhatsAppTwilioAdapter

ADAPTER_REGISTRY: dict[str, type[MessageAdapter]] = {
    "whatsapp_link": WhatsAppLinkAdapter,
    "whatsapp_twilio": WhatsAppTwilioAdapter,
    "email_smtp": EmailSmtpAdapter,
}


def get_adapter(adapter_key: str, config: dict | None = None) -> MessageAdapter:
    """Create and return an adapter instance.

    Args:
        adapter_key: One of ``"whatsapp_link"``, ``"whatsapp_twilio"``,
                     ``"email_smtp"``.
        config: Provider credentials / settings dict.

    Returns:
        An initialised ``MessageAdapter`` subclass.

    Raises:
        KeyError: If ``adapter_key`` is not in the registry.
    """
    adapter_cls = ADAPTER_REGISTRY.get(adapter_key)
    if adapter_cls is None:
        raise KeyError(
            f"Unknown adapter '{adapter_key}'. "
            f"Available: {', '.join(ADAPTER_REGISTRY)}"
        )
    return adapter_cls(config or {})
