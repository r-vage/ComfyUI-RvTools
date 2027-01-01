"""Register the shared routes once per ComfyUI server."""


def register(root):
    from server import PromptServer

    from ..core.downloads import initialize_endpoints
    from ..core.models.diffusion.configuration_endpoints import register_configuration_endpoints
    from .routes import llm, media, migration, models, wd14, workspace

    server = PromptServer.instance
    if getattr(server, "_rvtools_routes", False):
        return
    workspace.initialize_endpoints(str(root / "wildcards"))
    media.initialize_endpoints()
    server.routes.get("/rvtools/workflow/migration-sources")(migration.sources)
    server.routes.post("/rvtools/workflow/migrate")(migration.migrate)
    models.initialize_endpoints()
    initialize_endpoints()
    register_configuration_endpoints(server.routes)
    llm.initialize_endpoints()
    server.routes.post("/rvtools/wd14/training")(wd14.training)
    server._rvtools_routes = True
