
from abc import ABC, abstractmethod

from models.user import User


class UserRepository(ABC):

    @abstractmethod
    def add(self, user: User):
        pass

    @abstractmethod
    def get_by_id(self, user_id: int):
        pass

    @abstractmethod
    def get_by_email(self, email: str):
        pass

    @abstractmethod
    def update(self, user: User):
        pass

    @abstractmethod
    def delete(self, user_id: int):
        pass
