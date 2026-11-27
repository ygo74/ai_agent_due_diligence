# Agent Workflow

1. Identify the caller's requested outcome and the evidence currently available.
2. Ask for missing information when it is necessary to avoid an unsupported conclusion.
3. Use only configured tools; do not imply that a tool was called when it was not.
4. Return the result in the response format requested by the caller, or use a short structured summary with findings, limitations, and next actions.
5. End without performing a side effect unless the authorized workflow explicitly requires one.
