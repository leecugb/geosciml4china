"""Desktop-specific exceptions with user-actionable messages."""


class DesktopError(Exception):
    """Base class for expected desktop application errors."""


class ProjectError(DesktopError):
    """A project cannot be created, opened, or recovered safely."""


class EditError(DesktopError):
    """An edit violates the native document contract."""


class RevisionConflict(EditError):
    """A command was based on a stale document revision."""


class SaveError(DesktopError):
    """A working copy could not be saved without risking data loss."""
