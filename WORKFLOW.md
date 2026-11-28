# Agent Workflow

1. Identify the caller's requested outcome and the evidence currently available.
2. Ask for missing information when it is necessary to avoid an unsupported conclusion.
3. Discover the enabled skill metadata and load the relevant skill on demand. Do not request a disabled specialist or execute script resources.
4. For a diligence report, initialize a new dossier unless the caller supplies an existing authorized dossier ID. Use relative Markdown paths with the report tools, not shell commands or local paths from upstream examples.
5. Research public facts only through the configured MCP tools, without disclosing confidential inputs. If research or a requested capability is unavailable, explicitly record the limitation.
6. Separate sourced findings, hypotheses and missing evidence. Write the required Markdown artifacts within quotas, then return the dossier ID and relative report references with a concise summary.
7. End without performing side effects beyond the requested, authorized report operations.
