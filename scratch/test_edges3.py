from google.adk.workflow import Edge
import inspect

print("Edge class:")
print(Edge)
if hasattr(Edge, 'model_fields'):
    print("Edge fields:")
    for name, field in Edge.model_fields.items():
        print(f"  {name}: {field.annotation}")
else:
    print("No model_fields")
