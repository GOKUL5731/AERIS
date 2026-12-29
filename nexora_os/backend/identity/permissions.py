from enum import IntEnum

class PermissionLevel(IntEnum):
    CONVERSATION = 0
    READ_ONLY = 1
    WEB_SEARCH = 2
    FILE_READ = 3
    FILE_WRITE = 4
    COMMAND_EXEC = 5
    SYSTEM_ADMIN = 6

class Role(str):
    GUEST = "guest"
    RESTRICTED = "restricted"
    LIMITED = "limited"
    ADMIN = "admin"

ROLE_PERMISSIONS = {
    Role.GUEST: PermissionLevel.CONVERSATION,
    Role.RESTRICTED: PermissionLevel.READ_ONLY,
    Role.LIMITED: PermissionLevel.FILE_READ,
    Role.ADMIN: PermissionLevel.SYSTEM_ADMIN
}
