import re
import json
from dataclasses import dataclass, asdict, field
from typing import List, Optional, Dict

@dataclass
class Regulation:
    rule_type: str  # "Size Limit", "Bag Limit", "Season", "Gear"
    region: str     # "Gulf", "Atlantic", "Statewide", "Monroe", etc.
    value: str      # e.g., "20 inches", "10 per day", "Open Mar 1 - May 31"
    details: str    # Full text of the rule
    source_section: str # e.g., "68B-14.0035"
    harvest_type: str = "All" # Recreational, Commercial, or All

@dataclass
class Species:
    name: str
    scientific_name: Optional[str] = None
    regulations: List[Regulation] = field(default_factory=list)
    uncategorized_content: List[Dict] = field(default_factory=list)

    def to_dict(self, with_uncategorized_content: bool = False):
        return {
            "name": self.name,
            "scientific_name": self.scientific_name,
            "regulations": [asdict(r) for r in self.regulations],
            "uncategorized_content": self.uncategorized_content if with_uncategorized_content else []
        }

class FishingRegulationParser:
    def __init__(self):
        self.species_map: Dict[str, Species] = {}
        self.unparsed_lines: List[Dict] = []
        self.current_section = ""
        self.current_rule_type = "General"
        self.current_harvest_type_default = "All"
        self.context_stack = [] # To track hierarchy (1) -> (a) -> 1.

    def parse_file(self, file_path: str):
        with open(file_path, 'r') as f:
            lines = f.readlines()

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Detect Section Headers
            if line.startswith("**68B-14."):
                self.current_section = line.strip("*")
                self._determine_rule_type(line)
                self.context_stack = [] # Reset stack on new section
                continue

            # Detect Hierarchy
            # (1) Level
            match_1 = re.match(r'^\((\d+)\)\s+(.*)', line)
            if match_1:
                self.context_stack = [f"({match_1.group(1)}) {match_1.group(2)}"]
                self._process_line(match_1.group(2))
                continue

            # (a) Level
            match_a = re.match(r'^\(([a-z])\)\s+(.*)', line)
            if match_a:
                # Maintain level 1 if exists, else start new
                if self.context_stack and re.match(r'^\(\d+\)', self.context_stack[0]):
                    self.context_stack = self.context_stack[:1] + [f"({match_a.group(1)}) {match_a.group(2)}"]
                else:
                    self.context_stack = [f"({match_a.group(1)}) {match_a.group(2)}"]
                self._process_line(match_a.group(2))
                continue

            # 1. Level
            match_num = re.match(r'^(\d+)\.\s+(.*)', line)
            if match_num:
                 # Maintain up to level 2
                if len(self.context_stack) >= 2:
                    self.context_stack = self.context_stack[:2] + [f"{match_num.group(1)}. {match_num.group(2)}"]
                elif len(self.context_stack) == 1:
                    self.context_stack.append(f"{match_num.group(1)}. {match_num.group(2)}")
                else:
                    self.context_stack = [f"{match_num.group(1)}. {match_num.group(2)}"]
                self._process_line(match_num.group(2))
                continue
            
            # a. Level (nested under 1.)
            match_sub_a = re.match(r'^([a-z])\.\s+(.*)', line)
            if match_sub_a:
                 # Maintain up to level 3
                if len(self.context_stack) >= 3:
                    self.context_stack = self.context_stack[:3] + [f"{match_sub_a.group(1)}. {match_sub_a.group(2)}"]
                elif len(self.context_stack) >= 1:
                     self.context_stack.append(f"{match_sub_a.group(1)}. {match_sub_a.group(2)}")
                else:
                    self.context_stack = [f"{match_sub_a.group(1)}. {match_sub_a.group(2)}"]
                self._process_line(match_sub_a.group(2))
                continue

            # Continuation lines or unnumbered paragraphs
            # For now, append to last context if it exists, or treat as general info
            if self.context_stack:
                self._process_line(line)
            else:
                # Capture top-level unparsed lines that aren't headers
                if not line.startswith("*Rulemaking Authority"):
                    self.unparsed_lines.append({
                        "text": line,
                        "section": self.current_section,
                        "reason": "No context stack"
                    })

    def _determine_rule_type(self, header_line):
        lower_line = header_line.lower()
        if "size limits" in lower_line:
            self.current_rule_type = "Size Limit"
        elif "bag limits" in lower_line:
            self.current_rule_type = "Bag Limit"
        elif "season" in lower_line:
            self.current_rule_type = "Season"
        elif "gear" in lower_line:
            self.current_rule_type = "Gear"
        else:
            self.current_rule_type = "General"
        
        # Determine default harvest type for section
        if "recreational" in lower_line:
            self.current_harvest_type_default = "Recreational"
        elif "commercial" in lower_line:
            self.current_harvest_type_default = "Commercial"
        else:
            self.current_harvest_type_default = "All"

    def _get_or_create_species(self, species_name: str) -> Species:
        if species_name not in self.species_map:
            self.species_map[species_name] = Species(name=species_name)
        return self.species_map[species_name]

    def _process_line(self, text):
        # Heuristics to extract species and values
        
        species_list = [
            "Amberjack", "Greater amberjack", "Lesser amberjack", "Almaco jack", "Banded rudderfish",
            "Black sea bass", "Gray triggerfish", 
            "Grouper", "Black grouper", "Gag", "Gag grouper", "Red grouper", "Scamp", "Yellowfin grouper", "Yellowmouth grouper", "Goliath grouper", "Nassau grouper", "Snowy grouper", "Speckled hind", "Warsaw grouper",
            "Hogfish", "Red porgy", 
            "Snapper", "Red snapper", "Vermilion snapper", "Lane snapper", "Cubera snapper", "Dog snapper", "Gray snapper", "Mangrove snapper", "Mahogany snapper", "Mutton snapper", "Schoolmaster", "Silk snapper", "Wenchman", "Yellowtail snapper",
            "Tilefish", "Golden tilefish", "Blueline tilefish"
        ]

        found_species = None
        # Look for species in the text, prioritize longer matches (e.g. "Greater amberjack" over "Amberjack")
        sorted_species = sorted(species_list, key=len, reverse=True)
        for species in sorted_species:
            if species.lower() in text.lower():
                found_species = species
                break
        
        # If not found in text, check context stack
        if not found_species:
            for context in reversed(self.context_stack):
                for species in sorted_species:
                    if species.lower() in context.lower():
                        found_species = species
                        break
                if found_species:
                    break
        
        if not found_species:
            self.unparsed_lines.append({
                "text": text,
                "section": self.current_section,
                "context": self.context_stack[-1] if self.context_stack else None,
                "reason": "No species found"
            })
            return

        species_obj = self._get_or_create_species(found_species)

        # Extract Scientific Name (simple heuristic: look for italics *Latin name*)
        # Only if not already set
        if not species_obj.scientific_name:
            match_sci = re.search(r'\*([A-Z][a-z]+\s+[a-z]+)\*', text)
            if match_sci:
                species_obj.scientific_name = match_sci.group(1)

        # Extract Value based on rule type
        value = ""
        region = "Statewide" # Default
        harvest_type = self.current_harvest_type_default
        
        # Harvest Type detection overrides
        lower_text = text.lower()
        if "recreational" in lower_text:
            harvest_type = "Recreational"
        elif "commercial" in lower_text or "sale" in lower_text or "sell" in lower_text:
            harvest_type = "Commercial"

        # Region detection
        if "gulf" in lower_text or "gulf" in str(self.context_stack).lower():
            region = "Gulf"
        if "atlantic" in lower_text or "atlantic" in str(self.context_stack).lower():
            if region == "Gulf": region = "Gulf & Atlantic"
            else: region = "Atlantic"
        if "monroe" in lower_text:
            region += " (incl. Monroe)"

        # Value detection logic
        if self.current_rule_type == "Size Limit":
            # Look for inches
            match = re.search(r'(\d+(\.\d+)?\s*inches)', text)
            if match:
                value = match.group(1)
        elif self.current_rule_type == "Bag Limit":
            # Look for "X per day" or "X [species]"
            match = re.search(r'(\d+)\s+(?:fish|per day|%s)' % re.escape(found_species), text, re.IGNORECASE)
            if match:
                value = f"{match.group(1)} per day"
        elif self.current_rule_type == "Season":
            # Look for dates
            # Very basic date extraction
            match = re.search(r'([A-Z][a-z]+\s+\d+\s+through\s+[A-Z][a-z]+\s+\d+)', text)
            if match:
                value = match.group(1)
            elif "closed" in lower_text:
                value = "Closed"
            elif "open" in lower_text:
                value = "Open"

        if value:
            # Check if we already have this exact rule to avoid duplicates
            for reg in species_obj.regulations:
                if reg.rule_type == self.current_rule_type and reg.value == value and reg.source_section == self.current_section and reg.harvest_type == harvest_type:
                    return

            species_obj.regulations.append(Regulation(
                rule_type=self.current_rule_type,
                region=region,
                value=value,
                details=text,
                source_section=self.current_section,
                harvest_type=harvest_type
            ))
        else:
             species_obj.uncategorized_content.append({
                "text": text,
                "section": self.current_section,
                "context": self.context_stack[-1] if self.context_stack else None,
                "reason": "Species found but no value extracted"
            })

def main():
    parser = FishingRegulationParser()
    parser.parse_file("data/68B-14.md")
    
    # Output JSON - List of Species objects
    # Convert species_map values to list
    species_list = list(parser.species_map.values())
    
    output = {
        # "species": [asdict(s) for s in species_list],
        "unparsed_content": parser.unparsed_lines
    }
    print(json.dumps(output, indent=2))


    # Save species_list to JSON
    with open("data/68B-14.json", "w") as f:
        json.dump([s.to_dict(with_uncategorized_content=False) for s in species_list], f, indent=1)

    # Save species_list to JSON
    with open("data/68B-14_uncategorized.json", "w") as f:
        json.dump([s.to_dict(with_uncategorized_content=True) for s in species_list], f, indent=1)

    # Save unparsed_content to JSON
    with open("data/68B-14_unparsed.json", "w") as f:
        json.dump(parser.unparsed_lines, f, indent=2)

if __name__ == "__main__":
    main()
