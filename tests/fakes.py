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
