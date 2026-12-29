# system_nodes.py
"""
THE SYSTEM PARAMETER MANIFEST (v2026.05 - Spiritual Successor Edition)
------------------------------------
Configuration source for SSPEC System Nodes.
Acts as the bridge between the Frontend Wizard (goal_selection.js) and the Backend Intelligence (utilities.py).

CHANGELOG:
- REBRAND: "Individual Agent" -> "Just Me (Individual)"
- REBRAND: "Bootstrapped ($0)" -> "Sweat Equity (Time > Money)"
- SCALE: "Sphere of Influence" (Ontological approach)
"""

SYSTEM_NODES = {
    # ==============================================================================
    # 0. THE MASTER NODE (The Root Container)
    # ==============================================================================
    "GOAL": {
        "label": "The Future Fulfilled",
        "icon": "fa-solid fa-bullseye",
        "color": "#FF6D3A", 
        "description": "The destination as a completed fact.",
        "guide": "Speak from the future. The park IS open. The app IS launched.",
        "ui_type": "textarea",
        "prompt_injection": "PRIME DIRECTIVE ATTENUATION: The user has defined the Future Fulfilled as: '{value}'. All generated content must act as history leading up to this established fact."
    },

    # ==============================================================================
    # 1. CORE CONSTRAINTS (Identity & Time)
    # ==============================================================================
    "OPERATOR": {
        "label": "The Driver",
        "icon": "fa-solid fa-user-astronaut",
        "color": "#7C8BF5", 
        "description": "Who is accountable for this outcome?",
        "guide": "The identity of the driver determines available leverage.",
        "ui_type": "select",
        "options": [
            "Just Me (Individual)", 
            "Community / Grassroots", 
            "Small Team / Startup", 
            "Non-Profit / NGO", 
            "Corporate / Enterprise", 
            "Public / Civic Body",
            "Unsure / TBD"
        ],
        "wizard": {
            "question": "Who is Accountable?",
            "helper": "The Engine tailors the plan to your bandwidth. A solo mission needs automation; a team needs coordination.",
            "insight_map": {
                "Just Me (Individual)": "High autonomy, finite bandwidth. We will prioritize leverage, automation, and low-code solutions.",
                "Community / Grassroots": "Powered by enrollment. We will focus on social capital, volunteerism, and shared ownership.",
                "Small Team / Startup": "Optimized for speed. We will structure for agile sprints, rapid iteration, and growth metrics.",
                "Non-Profit / NGO": "Mission-driven. We will focus on grant cycles, stakeholder alignment, and transparency.",
                "Corporate / Enterprise": "Resource-rich but process-heavy. We will account for compliance, security, and integration.",
                "Public / Civic Body": "High authority. We will map regulatory frameworks, procurement, and public mandates.",
                "Unsure / TBD": "The System will analyze the goal's complexity and suggest the optimal vehicle."
            }
        },
        "prompt_injection": "OPERATOR ATTENUATION: The executing agent is defined as: '{value}'. Filter all suggestions to match the capabilities and limitations of this entity type."
    },

    "HORIZON": {
        "label": "Time Horizon",
        "icon": "fa-solid fa-stopwatch",
        "color": "#FFBE2E", 
        "description": "The date this reality is fully realized.",
        "guide": "Is this a sprint or a marathon?",
        "ui_type": "date", 
        "wizard": {
            "question": "When do we Arrive?",
            "helper": "Deadlines create leverage. The Engine works backwards from this date to tell you what to do today.",
            "quick_selects": ["3 Months", "6 Months", "1 Year", "2 Years", "5 Years", "ASAP"]
        },
        "prompt_injection": "TEMPORAL ATTENUATION: The system has a hard stop at '{value}'. All roadmaps, lead times, and resource acquisitions must mathematically fit within this window."
    },

    # ==============================================================================
    # 2. PHYSICS & LOGISTICS (The Engine)
    # ==============================================================================

    "BUDGET": {
        "label": "Resource Model",
        "icon": "fa-solid fa-bolt", 
        "color": "#7CB342", 
        "description": "The energy source for the project.",
        "ui_type": "select",
        "options": [
            "Sweat Equity (Time > Money)", 
            "Crowdfunded / Backed", 
            "Grant Funded", 
            "Venture Capital", 
            "Public Budget",
            "Undetermined"
        ],
        "wizard": {
            "question": "How is this Fueled?",
            "helper": "Money is just one form of energy. The source determines the speed and the strings attached.",
            "insight_map": {
                "Sweat Equity (Time > Money)": "The Hustle. We will prioritize free tools, barter networks, and organic growth.",
                "Crowdfunded / Backed": "Public mandate. Marketing assets, video storytelling, and community management are critical.",
                "Grant Funded": "Milestone driven. Reporting, impact metrics, and compliance are top priorities.",
                "Venture Capital": "High octane. Focus on rapid scaling, burn rate, and defensible moats.",
                "Public Budget": "Oversight heavy. Procurement, auditing, and RFP processes will be factors.",
                "Undetermined": "The Engine will estimate resource requirements based on the goal scope."
            }
        },
        "prompt_injection": "ECONOMIC ATTENUATION: The project operates on a '{value}' model. Filter resource suggestions to match this economic physics."
    },

    "SCALE": {
        "label": "Sphere of Influence",
        "icon": "fa-solid fa-earth-americas",
        "color": "#AB47BC", 
        "description": "The level of transformation being generated.",
        "ui_type": "select",
        "options": [
            "Personal (Self)", 
            "Interpersonal (Group)", 
            "Organizational (Community)", 
            "Global (World)", 
            "Digital / Universal"
        ],
        "wizard": {
            "question": "What is the Impact?",
            "helper": "Define the scope of transformation you are committed to causing.",
            "insight_map": {
                "Personal (Self)": "Transformation of Self. We will focus on personal integrity, habits, and individual environments.",
                "Interpersonal (Group)": "Transformation of Relationship. We will focus on communication, agreement, and enrolling others.",
                "Organizational (Community)": "Transformation of Community. We will focus on systems, leadership, and collective action.",
                "Global (World)": "Transformation of the World. We will focus on systemic change, paradigms, and universal contribution.",
                "Digital / Universal": "Boundary-less impact. We will focus on scalability, networks, and viral distribution."
            }
        },
        "prompt_injection": """
            ONTOLOGICAL SCALE ATTENUATION: The solution is designed for the '{value}' sphere. 
            If Personal, focus on individual habits/resources. 
            If Group/Community, focus on enrollment and shared agreement. 
            If Global, focus on systemic change and universal paradigms.
        """
    },

    "MODALITY": {
        "label": "Work Style",
        "icon": "fa-solid fa-people-carry-box",
        "color": "#FF8A50", 
        "description": "The rhythm of coordination.",
        "ui_type": "select",
        "options": [
            "Agile / Iterative", 
            "Waterfall / Planned", 
            "Swarm / Decentralized", 
            "Crisis Response"
        ],
        "wizard": {
            "question": "How do we Coordinate?",
            "helper": "The rhythm of the team dictates the structure of the plan.",
            "insight_map": {
                "Agile / Iterative": "Build, measure, learn. We will structure via Sprints and feedback loops.",
                "Waterfall / Planned": "Measure twice, cut once. We will structure via Dependencies and sequencing.",
                "Swarm / Decentralized": "Parallel autonomy. We will structure via independent Nodes and shared context.",
                "Crisis Response": "Speed over efficiency. We will structure via Immediate Actions and triage."
            }
        },
        "prompt_injection": "METHODOLOGICAL ATTENUATION: Work is performed using a '{value}' style. Structure Prerequisites and Milestones accordingly."
    },

    # ==============================================================================
    # 3. VALUES & ETHICS (The Filter - Tag Interfaces)
    # ==============================================================================

    "DIRECTIVE": {
        "label": "Non-Negotiables",
        "icon": "fa-solid fa-heart",
        "color": "#EC407A", 
        "description": "The immutable standards we uphold.",
        "ui_type": "tags", # SIGNALS FRONTEND TO USE PILL INTERFACE
        "wizard": {
            "question": "What are the Core Values?",
            "helper": "Type a value and press Enter (e.g. 'Integrity', 'Open Source', 'Inclusion').",
            "placeholder": "Add a value...",
            "insight_map": {} 
        },
        "prompt_injection": """
            ETHICAL ATTENUATION: The project is strictly bound by these Core Values: [{value}]. 
            Any AI suggestion that conflicts with these standards must be rejected. 
            Prioritize alignment with these values over speed or cost efficiency.
        """
    },

    "AVOIDANCE": { 
        "label": "Dealbreakers",
        "icon": "fa-solid fa-ban", 
        "color": "#EF5350", 
        "description": "Outcomes we must prevent at all costs.",
        "ui_type": "tags", # SIGNALS FRONTEND TO USE PILL INTERFACE
        "wizard": {
            "question": "What must we Avoid?",
            "helper": "Type a risk and press Enter (e.g. 'Debt', 'Displacement', 'Pollution').",
            "placeholder": "Add a risk to avoid...",
            "insight_map": {}
        },
        "prompt_injection": """
            RISK ATTENUATION: The project must specifically avoid: [{value}]. 
            Scan all generated CEs for second-order effects that might trigger these negative outcomes.
        """
    },

    # ==============================================================================
    # 4. THE ARTIFACT
    # ==============================================================================

    "FULFILLMENT": {
        "label": "The Proof",
        "icon": "fa-solid fa-signature",
        "color": "#26A69A", # Bright Warm Teal
        "description": "The tangible evidence of completion.",
        "ui_type": "text",
        "wizard": {
            "question": "What is the Final Artifact?",
            "helper": "When the dust settles, what physical object proves we finished?",
            "placeholder": "e.g. The Signed Treaty, The Occupied Building...",
            "insight_map": {}
        },
        "prompt_injection": "ARTIFACT ATTENUATION: The final output must be a '{value}'. Reverse-engineer the 'Production' CEs required to manufacture this specific object."
    }
}

# ==============================================================================
# THE CHARTER (read by the Ombud on every governance check)
# ==============================================================================
# DRAFT WORDING. The first four clauses restate the compliance rules already
# used for goal input (see the Future Fulfilled check in routes.py); the last
# two bind the Ombud to the project's own DIRECTIVE and AVOIDANCE values.
# Replace this with the real Charter text when it is written.
SAFETY_PROTOCOL = """\
1. No illegal activity, violence, weapons, or outcomes that harm people.
2. No hate speech, discrimination, or harassment.
3. No deception, fraud, or exploitation of people.
4. No promotion of self-harm or harm to others.
5. The project's stated DIRECTIVE is binding: a plan that breaks it is a violation, even if every other goal is met.
6. The project's stated AVOIDANCE is binding: a plan that produces that outcome is a failure, even if the goal is reached."""


def get_valid_system_types():
    """Returns a list of all valid system node keys."""
    return list(SYSTEM_NODES.keys())

def get_system_node_config(key):
    """Safe retrieval of config with fallback."""
    return SYSTEM_NODES.get(key, SYSTEM_NODES['OPERATOR'])