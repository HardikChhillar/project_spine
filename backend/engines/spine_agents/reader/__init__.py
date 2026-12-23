"""The plan reader: an existing drawing in, a checked-by-a-person trace out.

One bounded job. It reads DXF, PDF, PNG and JPEG files and reports what it saw, with the basis of every
item. It never makes a plan, never sets a size nobody printed, and sends nothing off this computer.
"""

from spine_agents.reader.model import ReadError, Reading
from spine_agents.reader.run import read_plan

__all__ = ["ReadError", "Reading", "read_plan"]
