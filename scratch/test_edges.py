from google.adk.workflow import Workflow, START, node
from google.adk.agents import LlmAgent
from app.config import config
import inspect

print("Workflow edges inspect:")
print(inspect.signature(Workflow.__init__))

# Let's try importing Edge
try:
    from google.adk.workflow import Edge
    print("Edge fields:", Edge.model_fields if hasattr(Edge, 'model_fields') else Edge.__fields__)
except Exception as e:
    print("Could not import Edge:", e)
