import os
import sys
import re
import json
from pydantic import BaseModel, Field
from typing import Optional, List, Any

from google.adk.agents import LlmAgent
from google.adk.workflow import Workflow, START, node, FunctionNode, Edge
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.adk.tools import AgentTool
from google.adk.apps import App, ResumabilityConfig
from google.genai import types

from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

from app.config import config

# --- 1. Structured Schemas for Agents ---

class TaskAnalysis(BaseModel):
    title: str = Field(description="The short title of the task")
    description: str = Field(description="Detailed description of the task")
    priority: str = Field(description="Priority: High, Medium, Low")
    due_date: Optional[str] = Field(description="Due date of the task if specified, e.g. YYYY-MM-DD")
    needs_scheduling: bool = Field(description="Whether the task requires calendar/scheduling optimization")
    needs_followup: bool = Field(description="Whether the task requires drafting a follow-up email")

class ScheduleProposal(BaseModel):
    proposed_time: str = Field(description="Proposed start time slot for the task, e.g. YYYY-MM-DD HH:MM")
    duration_minutes: int = Field(description="Duration of the task in minutes")
    auto_schedulable: bool = Field(description="Whether it can be auto-scheduled without human approval")
    reasoning: str = Field(description="Reasoning behind this scheduling proposal")

class EmailDraft(BaseModel):
    to_email: str = Field(description="Recipient email address")
    subject: str = Field(description="Subject line of the email")
    body: str = Field(description="Drafted body content of the email")


# --- 1.5 MCP Toolset Definition ---

mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "-m", "app.mcp_server"],
        ),
    ),
)


# --- 2. Specialized LLM Sub-agents ---

task_analyzer = LlmAgent(
    name="task_analyzer",
    model=config.model,
    instruction="""You are a task analysis specialist. Analyze the user's input to extract task details, priority, due date, category, and whether it requires calendar scheduling or follow-up email drafting.
Return a structured JSON output matching the schema.
""",
    output_schema=TaskAnalysis,
    output_key="task_analysis",
)

task_scheduler = LlmAgent(
    name="task_scheduler",
    model=config.model,
    instruction="""You are a scheduling specialist. You optimize calendar scheduling. Take the analyzed task details, use the `get_calendar_events` tool to check for conflicts on the due date/date requested, and then propose a scheduled slot. Suggest whether it can be auto-scheduled or needs human confirmation.
""",
    tools=[mcp_toolset],
    output_schema=ScheduleProposal,
    output_key="schedule_proposal",
)

followup_drafter = LlmAgent(
    name="followup_drafter",
    model=config.model,
    instruction="""You are a professional communication writer. Draft a clear, concise follow-up email. Use the `search_contacts` tool to look up the correct email address of the person/recipient by name before drafting the email.
""",
    tools=[mcp_toolset],
    output_schema=EmailDraft,
    output_key="email_draft",
)



# --- 3. Orchestrator Agent ---

orchestrator = LlmAgent(
    name="orchestrator",
    model=config.model,
    instruction="""You are the TaskMaster Orchestrator. Your job is to process user requests for personal productivity.
You have access to specialized agents as tools:
1. task_analyzer: Run this to extract structured details from the user's input.
2. task_scheduler: Run this if the task needs calendar scheduling/optimization.
3. followup_drafter: Run this if the task needs a follow-up email draft.

Analyze the request, call the appropriate agents in order, gather their outputs, and produce a final summary of what was done.
""",
    tools=[AgentTool(task_analyzer), AgentTool(task_scheduler), AgentTool(followup_drafter)],
)


# --- 4. Workflow Function Nodes ---

@node
def security_checkpoint(ctx: Context, node_input: types.Content) -> Event:
    text = ""
    if node_input and node_input.parts:
        text = "".join([part.text for part in node_input.parts if part.text])
        
    severity = "INFO"
    decision = "safe"
    details = "No violations detected."
    
    # 1. Prompt Injection Detection
    injection_keywords = [
        "ignore previous instructions", 
        "ignore the above instructions", 
        "system prompt",
        "bypass safety",
        "override settings",
        "you are now a bypass"
    ]
    for keyword in injection_keywords:
        if keyword in text.lower():
            severity = "CRITICAL"
            decision = "blocked"
            details = f"Prompt injection attempt detected: '{keyword}'"
            break
            
    # 2. Domain-Specific Rule: Deletion prevention / Destruction
    destruction_keywords = ["clear calendar", "delete all events", "wipe calendar", "wipe contacts"]
    if decision == "safe":
        for keyword in destruction_keywords:
            if keyword in text.lower():
                severity = "WARNING"
                decision = "blocked"
                details = f"Destructive operation blocked: '{keyword}'"
                break

    # 3. PII Scrubbing (Credit Card, Phone)
    scrubbed_text = text
    if decision == "safe":
        # Credit Card regex
        cc_pattern = r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"
        if re.search(cc_pattern, scrubbed_text):
            scrubbed_text = re.sub(cc_pattern, "[REDACTED CREDIT CARD]", scrubbed_text)
            severity = "WARNING"
            details = "PII credit card detected and scrubbed."
            
        # Standard phone number regex (e.g. +1-234-567-8901)
        phone_pattern = r"\b(?:\+?\d{1,3}[- ]?)?\(?\d{3}\)?[- ]?\d{3}[- ]?\d{4}\b"
        if re.search(phone_pattern, scrubbed_text):
            scrubbed_text = re.sub(phone_pattern, "[REDACTED PHONE]", scrubbed_text)
            if severity == "INFO":
                severity = "WARNING"
                details = "PII phone number detected and scrubbed."

    # 4. Structured JSON Audit Log
    audit_log = {
        "event": "security_checkpoint_evaluation",
        "session_id": ctx.session.id,
        "severity": severity,
        "input_length": len(text),
        "decision": decision,
        "details": details
    }
    print(json.dumps(audit_log), file=sys.stderr)
    
    # Return output and route
    return Event(output=scrubbed_text, route=decision)

@node
def security_violation_handler(ctx: Context, node_input: str) -> str:
    return "Security alert: Input blocked due to safety/policy violation."

@node(rerun_on_resume=True)
async def hitl_approval(ctx: Context, node_input: types.Content) -> Event:
    # Retrieve data from ctx.state
    schedule = ctx.state.get("schedule_proposal")
    draft = ctx.state.get("email_draft")
    
    needs_schedule_confirm = False
    if schedule:
        if not schedule.get("auto_schedulable", True):
            needs_schedule_confirm = True
            
    needs_draft_confirm = False
    if draft:
        needs_draft_confirm = True
        
    orchestrator_text = ""
    if node_input and node_input.parts:
        orchestrator_text = "".join([part.text for part in node_input.parts if part.text])
        
    if needs_schedule_confirm or needs_draft_confirm:
        if not ctx.resume_inputs:
            prompt_msg = f"{orchestrator_text}\n\n✋ **Human Approval Required**:\n"
            if needs_schedule_confirm:
                prompt_msg += f"- Schedule task at {schedule.get('proposed_time')} (duration: {schedule.get('duration_minutes')}m)\n"
            if needs_draft_confirm:
                prompt_msg += f"- Send draft email to {draft.get('to_email')} with subject '{draft.get('subject')}'\n"
            prompt_msg += "\nType 'approve' to proceed, or describe what to change."
            
            yield RequestInput(interrupt_id="user_approval", message=prompt_msg)
            return
            
        user_response = ctx.resume_inputs.get("user_approval", "").strip().lower()
        if "approve" in user_response:
            yield Event(output=f"{orchestrator_text}\n\n✅ Approved and executed successfully.", state={"approval_status": "approved"})
        else:
            yield Event(output=f"{orchestrator_text}\n\n❌ Rejected/Changes requested: {user_response}", state={"approval_status": "rejected", "changes_requested": user_response})
    else:
        yield Event(output=f"{orchestrator_text}\n\n(No human confirmation required. Process completed automatically.)", state={"approval_status": "auto_approved"})

@node
def final_output(ctx: Context, node_input: str) -> types.Content:
    return types.Content(role='model', parts=[types.Part.from_text(text=node_input)])


# --- 5. Workflow Definition ---

root_agent = Workflow(
    name="taskmaster_workflow",
    edges=[
        ('START', security_checkpoint),
        Edge(from_node=security_checkpoint, to_node=orchestrator, route='safe'),
        Edge(from_node=security_checkpoint, to_node=security_violation_handler, route='blocked'),
        (orchestrator, hitl_approval),
        (hitl_approval, final_output),
        (security_violation_handler, final_output),
    ],
)

app = App(
    name="app",
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True)
)
