"""vc-diligence skill resource: Excalidraw JSON structural validator.

Source: reused with explicit author permission from
harryl6798/vc-diligence-skill@9978984d26051a1f2fd64f4272a201ba14f80c39
(skills/vc-diligence/validate_excalidraw.py). See ../PROVENANCE.json for the
exact upstream blob hash.

Deployment note: this deployment has no Excalidraw renderer and does not
generate ``.excalidraw`` files, so this validator is never executed by the
agent. It is bundled unmodified (aside from this header comment) as a
read-only reference resource -- e.g. for a human who takes the skill's
text-only Visual Design Specification and hand-authors an Excalidraw file
later and wants to sanity-check its JSON structure offline. The skills
provider in this deployment intentionally registers no script-execution
tool, so this file is only ever reachable via ``read_skill_resource``, never
run automatically.
"""

import json
import sys

def validate(file_path):
    with open(file_path, 'r') as f:
        data = json.load(f)
    
    elements = data.get('elements', [])
    for i, el in enumerate(elements):
        el_type = el.get('type')
        el_id = el.get('id', f'index_{i}')
        
        # Check required arrays
        if not isinstance(el.get('groupIds'), list):
            print(f"ERROR: {el_id} ({el_type}) groupIds is not a list")
        
        if el.get('boundElements') is not None and not isinstance(el.get('boundElements'), list):
            print(f"ERROR: {el_id} ({el_type}) boundElements is not a list or null")
            
        # Check for mandatory properties
        required = ['seed', 'version', 'versionNonce', 'isDeleted', 'index']
        for prop in required:
            if prop not in el:
                print(f"ERROR: {el_id} ({el_type}) missing {prop}")

    print("Basic validation complete.")

if __name__ == "__main__":
    validate(sys.argv[1])
