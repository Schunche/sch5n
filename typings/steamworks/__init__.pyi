# Copyright (c) 2026 Schunche
# Stubs for the part of steamworks-bindings the game uses. It is an optional
# extra (`uv sync --extra steam`) that needs a Steamworks SDK to build, so
# these let type checkers work without it. Names follow the C++ API.

from collections.abc import Callable
from enum import IntEnum
from typing import Any

class ESteamAPIInitResult(IntEnum):
    k_ESteamAPIInitResult_OK = 0
    k_ESteamAPIInitResult_FailedGeneric = 1
    k_ESteamAPIInitResult_NoSteamClient = 2
    k_ESteamAPIInitResult_VersionMismatch = 3

class EResult(IntEnum):
    k_EResultOK = 1
    k_EResultFail = 2
    k_EResultLimitExceeded = 25

class ELobbyType(IntEnum):
    k_ELobbyTypePrivate = 0
    k_ELobbyTypeFriendsOnly = 1
    k_ELobbyTypePublic = 2
    k_ELobbyTypeInvisible = 3

class EChatRoomEnterResponse(IntEnum):
    k_EChatRoomEnterResponseSuccess = 1
    k_EChatRoomEnterResponseDoesntExist = 2
    k_EChatRoomEnterResponseNotAllowed = 3
    k_EChatRoomEnterResponseFull = 4

k_nSteamNetworkingSend_Reliable: int

class CSteamID:
    def __init__(self, ulSteamID: int = 0) -> None: ...
    def __int__(self) -> int: ...
    def IsValid(self) -> bool: ...

class SteamNetworkingIdentity:
    def __init__(self) -> None: ...
    def SetSteamID64(self, steamID: int) -> None: ...
    def GetSteamID64(self) -> int: ...

class SteamNetConnectionInfo_t:
    m_identityRemote: SteamNetworkingIdentity
    m_eEndReason: int
    m_szEndDebug: str

class SteamNetworkingMessage_t:
    m_identityPeer: SteamNetworkingIdentity
    m_cbSize: int
    def GetData(self) -> bytes: ...
    def Release(self) -> None: ...

# Callbacks and call results.

class GameLobbyJoinRequested_t:
    m_steamIDLobby: CSteamID
    m_steamIDFriend: CSteamID

class GameRichPresenceJoinRequested_t:
    m_steamIDFriend: CSteamID
    m_rgchConnect: str

class SteamNetworkingMessagesSessionRequest_t:
    m_identityRemote: SteamNetworkingIdentity

class SteamNetworkingMessagesSessionFailed_t:
    m_info: SteamNetConnectionInfo_t

class LobbyCreated_t:
    m_eResult: EResult
    m_ulSteamIDLobby: int

class LobbyEnter_t:
    m_ulSteamIDLobby: int
    m_EChatRoomEnterResponse: int

class CCallback:
    def __init__(
        self,
        callback_type: type[Any],
        func: Callable[[Any], None] | None = ...,
    ) -> None: ...
    def Unregister(self) -> None: ...

class CCallResult:
    def __init__(self, callback_type: type[Any] | None = ...) -> None: ...
    def Set(
        self, hAPICall: int, func: Callable[[Any, bool], None]
    ) -> None: ...
    def Cancel(self) -> None: ...

# Interfaces.

class ISteamUserStats:
    def SetAchievement(self, pchName: str) -> bool: ...
    def ClearAchievement(self, pchName: str) -> bool: ...
    def StoreStats(self) -> bool: ...

class ISteamFriends:
    def GetPersonaName(self) -> str: ...
    def GetPlayerNickname(self, steamIDPlayer: CSteamID) -> str | None: ...
    def SetRichPresence(self, pchKey: str, pchValue: str) -> bool: ...
    def ClearRichPresence(self) -> None: ...
    def ActivateGameOverlayInviteDialog(
        self, steamIDLobby: CSteamID
    ) -> None: ...

class ISteamUser:
    def GetSteamID(self) -> CSteamID: ...

class ISteamMatchmaking:
    def CreateLobby(self, eLobbyType: ELobbyType, cMaxMembers: int) -> int: ...
    def JoinLobby(self, steamIDLobby: CSteamID) -> int: ...
    def LeaveLobby(self, steamIDLobby: CSteamID) -> None: ...
    def SetLobbyData(
        self, steamIDLobby: CSteamID, pchKey: str, pchValue: str
    ) -> bool: ...
    def GetLobbyData(self, steamIDLobby: CSteamID, pchKey: str) -> str: ...
    def GetLobbyOwner(self, steamIDLobby: CSteamID) -> CSteamID: ...
    def GetNumLobbyMembers(self, steamIDLobby: CSteamID) -> int: ...
    def GetLobbyMemberByIndex(
        self, steamIDLobby: CSteamID, iMember: int
    ) -> CSteamID: ...

class ISteamNetworkingMessages:
    def SendMessageToUser(
        self,
        identityRemote: SteamNetworkingIdentity,
        pubData: bytes,
        nSendFlags: int,
        nRemoteChannel: int,
    ) -> EResult: ...
    def ReceiveMessagesOnChannel(
        self, nLocalChannel: int, nMaxMessages: int
    ) -> list[SteamNetworkingMessage_t]: ...
    def AcceptSessionWithUser(
        self, identityRemote: SteamNetworkingIdentity
    ) -> bool: ...

def SteamAPI_InitEx() -> tuple[ESteamAPIInitResult, str]: ...
def SteamAPI_RunCallbacks() -> None: ...
def SteamAPI_Shutdown() -> None: ...
def SteamFriends() -> ISteamFriends | None: ...
def SteamUserStats() -> ISteamUserStats | None: ...
def SteamUser() -> ISteamUser | None: ...
def SteamMatchmaking() -> ISteamMatchmaking | None: ...
def SteamNetworkingMessages() -> ISteamNetworkingMessages | None: ...
