from src.domain.errors import DomainError


class ProjectNotFoundError(DomainError):
    pass


class ProjectAccessDeniedError(DomainError):
    pass


class ProjectNotTrainedError(DomainError):
    pass


class TrainingRunNotFoundError(DomainError):
    pass


class TestRunNotFoundError(DomainError):
    pass


class InvalidProjectTypeError(DomainError):
    pass