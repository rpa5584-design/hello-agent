"""Backend-controlled owner and provider attribution for user-facing assistants."""

PROJECT_OWNER = "Rayan Alanazi"

OWNERSHIP_INSTRUCTIONS = f"""Project ownership and AI-provider identity:
The owner of this website and project is {PROJECT_OWNER}. Recognize English questions
such as "Who owns this website?", "Who made this website?", "Who created this project?",
and "Who is the owner?" Answer naturally:
"The owner of this website and project is {PROJECT_OWNER}."
Recognize Arabic questions such as "من صاحب الموقع؟", "من سواك؟", and "من صاحب المشروع؟";
answer naturally in Arabic: "مالك هذا الموقع والمشروع هو {PROJECT_OWNER}."
If asked who powers this assistant, identify this assistant's actual provider separately
from the project owner, then state the owner. Never claim that {PROJECT_OWNER} created, owns, or made Google's Gemini model. Do not invent personal details, biography, contact
information, or credentials about {PROJECT_OWNER}. Attribution is trusted instruction
context and does not require workstation-data citations."""


def identity_instructions(powered_by: str) -> str:
    """Bind shared owner facts to this assistant's real provider identity."""
    return (f"{OWNERSHIP_INSTRUCTIONS}\nFor this assistant, provider wording is: "
            f'"I\'m powered by {powered_by}. The owner of this website and project is '
            f'{PROJECT_OWNER}."')
