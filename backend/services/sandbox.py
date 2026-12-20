class SandboxAdsDisabledError(RuntimeError):
    """Compatibility exception used by the app's shared error handler."""

    error_code = "CONFIG_ERR"

    def __init__(self) -> None:
        super().__init__("Sandbox ad creation is disabled in operational settings.")
