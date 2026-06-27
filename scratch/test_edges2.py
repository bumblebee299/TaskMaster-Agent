from google.adk.workflow import Workflow, START
import inspect

try:
    from google.adk.workflow.edge import Edge
    print("Edge fields:", Edge.model_fields if hasattr(Edge, 'model_fields') else Edge.__fields__)
except Exception as e:
    print("Could not import Edge:", e)

try:
    from google.adk.workflow import Edge
    print("Edge imported from google.adk.workflow directly")
except Exception as e:
    print("Could not import Edge from google.adk.workflow:", e)
