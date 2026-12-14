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
