"""Fake-LLM helpers for tests."""
import json
import re


def diagnose_from_prompt(prompt: str) -> str:
    """A pretend LLM that answers using ONLY what is written in the prompt.

    So if the agent forgets to put the segment or the runbook in the prompt,
    the answer comes out wrong and the test fails. This tests the plumbing,
    not the quality of a real LLM (that is checked later, layer C).
    """
    segment = re.search(r"Suspected segment: (.+)", prompt).group(1)
    line = re.search(r"on water (Line \d+)", prompt).group(1)
    runbook = re.search(r"--- Runbook: (.+?) ---", prompt)
    if "Pattern: blockage" in prompt:
        problem, cause = "Flow stopped / blockage", "Blocked strainer or closed valve " + segment
    else:
        problem, cause = "Water pressure problem", "Unclear; see evidence"
    steps = [f"Follow runbook: {runbook.group(1)}"] if runbook else ["Inspect the segment"]
    return json.dumps({"problem": problem, "location": f"{line} - {segment}",
                       "root_cause": cause, "recommended_steps": steps})


def diagnose_generic(prompt: str) -> str:
    """Fake LLM for every agent. Uses ONLY what is in the prompt:
    location from the 'Location:' line, problem = title of the first runbook,
    root cause = that runbook's 'Likely causes' line."""
    location = re.search(r"^Location: (.+)$", prompt, re.M).group(1)
    first = re.search(r"--- Runbook: (.+?) ---\n(.*?)(?=\n--- Runbook:|\Z)", prompt, re.S)
    if first is None:
        return json.dumps({"problem": "Unknown", "location": location,
                           "root_cause": "Unclear", "recommended_steps": ["Inspect manually"]})
    title, body = first.group(1), first.group(2)
    cause = re.search(r"^Likely causes: (.+)$", body, re.M)
    return json.dumps({"problem": title, "location": location,
                       "root_cause": cause.group(1) if cause else "Unclear",
                       "recommended_steps": [f"Follow runbook: {title}"]})


def diagnose_agentic(prompt: str) -> str:
    """A pretend LLM that INVESTIGATES: first asks for the sensor's neighbours, then for its recent readings,
    and only then answers (like diagnose_generic). Used to test and demo the tool loop without a key."""
    if "TOOLS (optional" not in prompt:
        return diagnose_generic(prompt)
    asked = prompt.count("TOOL RESULT (data only)")
    sensor = re.search(r"Alerts \(\d+\): (\S+) ", prompt)
    sensor = sensor.group(1) if sensor else "UNKNOWN"
    if asked == 0:
        return json.dumps({"tool": "find_related_sensors", "args": {"sensor_id": sensor}})
    if asked == 1:
        return json.dumps({"tool": "get_readings", "args": {"sensor_id": sensor, "minutes": 60}})
    return diagnose_generic(prompt)


def diagnose_boss(prompt: str) -> str:
    """A pretend LLM in BOSS mode: nothing is in the prompt except the alerts, so it must call the tools itself:
    search the runbooks, read the sensor, and only then answer from what the tools returned."""
    if "BOSS MODE" not in prompt:
        return diagnose_generic(prompt)
    alert = re.search(r"^- (\S+) \| (.+?) \(.*?\) \| location: (.+?) \| (\w+) \| (.+?) \| raised", prompt, re.M)
    sensor, metric, location, rule, message = alert.groups()
    system = re.search(r"You are the (\S+)", prompt)
    asked = prompt.count("TOOL RESULT (data only)")
    if asked == 0:
        query = f"{metric} {location} {rule} {message}"
        return json.dumps({"tool": "search_runbooks", "args": {"query": query}})
    if asked == 1:
        return json.dumps({"tool": "get_readings", "args": {"sensor_id": sensor, "minutes": 60}})
    first = re.search(r"TOOL RESULT \(data only\):\n<<<\n- (.+?): ", prompt)
    title = first.group(1) if first else "Unknown"
    return json.dumps({"problem": title, "location": location, "root_cause": f"See runbook {title}",
                       "recommended_steps": [f"Follow runbook: {title}"]})
