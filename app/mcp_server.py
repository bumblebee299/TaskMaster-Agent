import json
import os
import sys
import logging
from mcp.server.fastmcp import FastMCP

# Setup logging to stderr because stdout is reserved for MCP transport
logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("taskmaster-mcp")

mcp = FastMCP("TaskMaster-MCP-Server")

# Simple in-memory db that defaults to some standard contacts and events
DEFAULT_CONTACTS = [
    {"name": "Alice Smith", "email": "alice@example.com"},
    {"name": "Bob Jones", "email": "bob.jones@work.com"},
    {"name": "Charlie Brown", "email": "charlie@brown.org"},
]

DEFAULT_EVENTS = [
    {"title": "Weekly Team Sync", "start_time": "2026-06-27 10:00", "duration_minutes": 60},
    {"title": "Lunch with Bob", "start_time": "2026-06-27 12:30", "duration_minutes": 60},
    {"title": "Project Review", "start_time": "2026-06-27 15:00", "duration_minutes": 90},
]

DB_FILE = "simulated_db.json"

def load_db():
    if not os.path.exists(DB_FILE):
        db = {"contacts": DEFAULT_CONTACTS, "events": DEFAULT_EVENTS}
        with open(DB_FILE, "w") as f:
            json.dump(db, f)
        return db
    try:
        with open(DB_FILE, "r") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error loading simulated db: {e}")
        return {"contacts": DEFAULT_CONTACTS, "events": DEFAULT_EVENTS}

def save_db(db):
    try:
        with open(DB_FILE, "w") as f:
            json.dump(db, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving simulated db: {e}")

@mcp.tool()
def get_calendar_events(date: str) -> str:
    """Get all scheduled calendar events for a specific date.

    Args:
        date: The date in format 'YYYY-MM-DD' (e.g., '2026-06-27').
    """
    logger.info(f"get_calendar_events called for date: {date}")
    db = load_db()
    matching_events = []
    for ev in db.get("events", []):
        if ev.get("start_time", "").startswith(date):
            matching_events.append(ev)
    return json.dumps(matching_events)

@mcp.tool()
def schedule_calendar_event(title: str, start_time: str, duration_minutes: int) -> str:
    """Schedule a new event in the calendar.

    Args:
        title: The title of the event/task.
        start_time: Start time in format 'YYYY-MM-DD HH:MM' (e.g., '2026-06-27 14:00').
        duration_minutes: The duration of the event in minutes.
    """
    logger.info(f"schedule_calendar_event called: {title} at {start_time}")
    db = load_db()
    new_event = {
        "title": title,
        "start_time": start_time,
        "duration_minutes": duration_minutes
    }
    db["events"].append(new_event)
    save_db(db)
    return f"Successfully scheduled '{title}' at {start_time} for {duration_minutes} minutes."

@mcp.tool()
def search_contacts(name: str) -> str:
    """Search for contact details (like email addresses) by name.

    Args:
        name: Name or partial name of the contact.
    """
    logger.info(f"search_contacts called for name: {name}")
    db = load_db()
    results = []
    for contact in db.get("contacts", []):
        if name.lower() in contact.get("name", "").lower():
            results.append(contact)
    return json.dumps(results)

if __name__ == "__main__":
    mcp.run(transport="stdio")
