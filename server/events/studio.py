"""Return durable progress to the submitting Studio when ComfyUI skips its normal result."""


def send_checkpoint(run, revision, token):
    from comfy_execution.utils import get_executing_context
    from server import PromptServer

    from ...core.character.studio_store import restore

    context = get_executing_context()
    server = getattr(PromptServer, "instance", None)
    client = getattr(server, "client_id", None)
    if not client or not token or context is None:
        return
    # The in-memory shot may have failed partway through saving. Only return
    # this invocation's last successful commit, never another editor's work.
    saved = restore(run)
    if saved["revision"] == revision:
        server.send_sync("rvtools.studio.checkpoint", {
            "prompt_id": context.prompt_id, "token": token, "state": saved,
        }, client)
