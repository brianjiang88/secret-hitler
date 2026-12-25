from enum import Enum

class ROLE(Enum):
    HITLER = 0
    FASCIST = 1
    LIBERAL = 2

class Player:

    def __init__(self, name=""):
        self.name = name
        self.role = None
        self.is_alive = None

    def set_role(self, role: ROLE):
        self.role = role
        self.is_alive = True

    def execute(self):
        self.is_alive = False