"""A temporary migration workbench. File choices live only in its browser panel."""

from comfy_api.latest import io  # type: ignore

from ...core import CATEGORY
from ...core.workflow_migration import migrate_workflow


class ToolsWorkflowMigrator(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Workflow Migrator [RvTools]",
            display_name="Workflow Migrator",
            category=CATEGORY.MAIN.value + CATEGORY.TOOLS.value,
            description="Review old workflow JSON files, back up originals and migrate to RvTools. No queue needed.",
            inputs=[
                io.String.Input(
                    "workflow_json", optional=True, force_input=True,
                    tooltip="Optional JSON text for a queued conversion. The file picker works independently.",
                ),
            ],
            outputs=[
                io.String.Output(id="converted_workflow", tooltip="Converted JSON for the optional text input."),
                io.String.Output(id="report", tooltip="Changes and manual steps for the optional text input."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, workflow_json=""):
        if not workflow_json:
            return io.NodeOutput("", "Choose files or a folder on this node. No queue is needed.")
        result = migrate_workflow(workflow_json)
        report = [*result["changes"], *result["issues"]]
        if result["requires_kjnodes"]:
            report.append("SetNode and GetNode require ComfyUI-KJNodes.")
        return io.NodeOutput(result["workflow_json"], "\n".join(report) or "No changes.")
