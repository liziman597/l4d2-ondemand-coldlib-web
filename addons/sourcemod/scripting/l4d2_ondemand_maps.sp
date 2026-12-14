#pragma semicolon 1
#pragma newdecls required

#include <sourcemod>
#include <sdktools>
#include <ondemand_maps>

#define PLUGIN_VERSION "1.0.0"

#define CONFIG_REL_PATH    "configs/ondemand_maps.cfg"
#define IPC_REL_DIR        "data/ondemand_maps"

#define POLL_INTERVAL      0.15
#define POLL_MAX_TICKS     55      // ~8.25s timeout waiting for helper response
#define VALID_RETRY_DELAY  0.40
#define VALID_MAX_RETRIES  5       // ~2.0s max waiting for engine VPK scan
#define HEARTBEAT_TTL      15      // seconds before helper considered offline

public Plugin myinfo =
{
	name        = "[L4D2] On-Demand Cold Map Loader",
	author      = "WolF / Antigravity",
	description = "Zero-copy Windows NTFS junction on-demand third-party map loader for existing vote plugins",
	version     = PLUGIN_VERSION,
	url         = ""
};

enum struct ChapterInfo
{
	char map[OD_MAX_MAP_LEN];
	char display[OD_MAX_DISPLAY_LEN];
}

enum struct CampaignInfo
{
	char key[OD_MAX_KEY_LEN];
	char display[OD_MAX_DISPLAY_LEN];
	char mission[OD_MAX_MISSION_LEN];
	ArrayList chapters; // ArrayList<ChapterInfo>
}

enum PendingAction
{
	Action_None = 0,
	Action_LoadAndChange,
	Action_UnloadAndChange,
	Action_SilentUnload
}

ArrayList g_aCampaigns = null;   // ArrayList<CampaignInfo>
StringMap g_smMapToCamp = null;  // lower(mapName) -> campaign index
StringMap g_smKeyToCamp = null;  // lower(key) -> campaign index

char g_sIpcDir[PLATFORM_MAX_PATH];
char g_sReqPath[PLATFORM_MAX_PATH];
char g_sResPath[PLATFORM_MAX_PATH];
char g_sHeartbeatPath[PLATFORM_MAX_PATH];
char g_sMountedPath[PLATFORM_MAX_PATH];

char g_sMountedKey[OD_MAX_KEY_LEN];

PendingAction g_ePendingAction = Action_None;
int g_iReqSeq = 0;
int g_iActiveReqId = 0;
int g_iPollTicks = 0;
int g_iValidRetries = 0;
char g_sPendingKey[OD_MAX_KEY_LEN];
char g_sPendingMap[OD_MAX_MAP_LEN];
char g_sPendingDisplay[OD_MAX_DISPLAY_LEN];
char g_sPendingReason[128];

Handle g_hPollTimer = null;
Handle g_hValidTimer = null;

ConVar g_cvVerbose = null;
bool g_bVerbose = true;

public APLRes AskPluginLoad2(Handle myself, bool late, char[] error, int err_max)
{
	if (GetEngineVersion() != Engine_Left4Dead2)
	{
		strcopy(error, err_max, "Plugin only supports Left 4 Dead 2.");
		return APLRes_SilentFailure;
	}

	CreateNative("OnDemand_GetCampaignCount", Native_GetCampaignCount);
	CreateNative("OnDemand_GetCampaignInfo", Native_GetCampaignInfo);
	CreateNative("OnDemand_GetChapterCount", Native_GetChapterCount);
	CreateNative("OnDemand_GetChapterInfo", Native_GetChapterInfo);
	CreateNative("OnDemand_IsColdMap", Native_IsColdMap);
	CreateNative("OnDemand_GetMountedCampaign", Native_GetMountedCampaign);
	CreateNative("OnDemand_ChangeLevel", Native_ChangeLevel);
	CreateNative("OnDemand_ReloadConfig", Native_ReloadConfig);

	RegPluginLibrary("ondemand_maps");
	return APLRes_Success;
}

public void OnPluginStart()
{
	g_cvVerbose = CreateConVar("l4d2_ondemand_verbose", "1", "Broadcast loading hints to chat (1=yes, 0=no)", FCVAR_NOTIFY, true, 0.0, true, 1.0);
	g_cvVerbose.AddChangeHook(OnCvarChanged);
	g_bVerbose = g_cvVerbose.BoolValue;

	CreateConVar("l4d2_ondemand_version", PLUGIN_VERSION, "L4D2 On-Demand Cold Map Loader version", FCVAR_NOTIFY | FCVAR_DONTRECORD);

	BuildPath(Path_SM, g_sIpcDir, sizeof(g_sIpcDir), "%s", IPC_REL_DIR);
	if (!DirExists(g_sIpcDir))
	{
		CreateDirectory(g_sIpcDir, 511);
	}
	FormatEx(g_sReqPath, sizeof(g_sReqPath), "%s/req.txt", g_sIpcDir);
	FormatEx(g_sResPath, sizeof(g_sResPath), "%s/res.txt", g_sIpcDir);
	FormatEx(g_sHeartbeatPath, sizeof(g_sHeartbeatPath), "%s/heartbeat.txt", g_sIpcDir);
	FormatEx(g_sMountedPath, sizeof(g_sMountedPath), "%s/mounted.txt", g_sIpcDir);

	RegAdminCmd("sm_od_reload", Cmd_Reload, ADMFLAG_CHANGEMAP, "Reload configs/ondemand_maps.cfg");
	RegAdminCmd("sm_od_status", Cmd_Status, ADMFLAG_GENERIC, "Show on-demand cold map library status");
	RegAdminCmd("sm_od_unload", Cmd_Unload, ADMFLAG_CHANGEMAP, "Manually unmount current cold campaign to _empty");
	RegAdminCmd("sm_od_map", Cmd_OdMap, ADMFLAG_CHANGEMAP, "Mount cold campaign if needed and changelevel to <map>");

	LoadCatalog();
	ReadMountedState();

	// If server booted or plugin reloaded on an official map while cold mode is active, ensure _empty is mounted.
	char curMap[OD_MAX_MAP_LEN];
	GetCurrentMap(curMap, sizeof(curMap));
	int campIdx = FindCampaignIndexByMap(curMap);
	if (campIdx >= 0)
	{
		CampaignInfo camp;
		g_aCampaigns.GetArray(campIdx, camp);
		strcopy(g_sMountedKey, sizeof(g_sMountedKey), camp.key);
	}
	else if (g_sMountedKey[0] != '\0' && IsHelperReady())
	{
		StartSilentUnload();
	}
}

public void OnPluginEnd()
{
	ResetPendingState();
	FreeCatalog();
}

void OnCvarChanged(ConVar convar, const char[] oldValue, const char[] newValue)
{
	g_bVerbose = g_cvVerbose.BoolValue;
}

public void OnMapStart()
{
	ResetPendingState();
	ReadMountedState();

	char curMap[OD_MAX_MAP_LEN];
	GetCurrentMap(curMap, sizeof(curMap));

	int campIdx = FindCampaignIndexByMap(curMap);
	if (campIdx >= 0)
	{
		CampaignInfo camp;
		g_aCampaigns.GetArray(campIdx, camp);
		strcopy(g_sMountedKey, sizeof(g_sMountedKey), camp.key);
	}
	else if (g_sMountedKey[0] != '\0' && IsHelperReady())
	{
		// Returned to an official map via standard changelevel/vote -> release cold campaign junction.
		StartSilentUnload();
	}
}

public void OnServerEnterHibernation()
{
	if (g_ePendingAction != Action_None)
		return;

	char curMap[OD_MAX_MAP_LEN];
	GetCurrentMap(curMap, sizeof(curMap));
	if (FindCampaignIndexByMap(curMap) == -1 && g_sMountedKey[0] != '\0' && IsHelperReady())
	{
		StartSilentUnload();
	}
}

// =========================================================================
// Catalog Loading
// =========================================================================

void FreeCatalog()
{
	if (g_aCampaigns != null)
	{
		for (int i = 0; i < g_aCampaigns.Length; i++)
		{
			CampaignInfo camp;
			g_aCampaigns.GetArray(i, camp);
			delete camp.chapters;
		}
		delete g_aCampaigns;
	}
	delete g_smMapToCamp;
	delete g_smKeyToCamp;
}

void LoadCatalog()
{
	FreeCatalog();

	g_aCampaigns = new ArrayList(sizeof(CampaignInfo));
	g_smMapToCamp = new StringMap();
	g_smKeyToCamp = new StringMap();

	char cfgPath[PLATFORM_MAX_PATH];
	BuildPath(Path_SM, cfgPath, sizeof(cfgPath), "%s", CONFIG_REL_PATH);
	if (!FileExists(cfgPath))
	{
		LogMessage("[OnDemandMaps] Config not found yet: %s (run sync_workshop_maps.py to generate)", cfgPath);
		return;
	}

	KeyValues kv = new KeyValues("OnDemandMaps");
	if (!kv.ImportFromFile(cfgPath))
	{
		LogError("[OnDemandMaps] Failed to parse KeyValues config: %s", cfgPath);
		delete kv;
		return;
	}

	int totalMaps = 0;
	if (kv.GotoFirstSubKey(false))
	{
		do
		{
			CampaignInfo camp;
			kv.GetSectionName(camp.key, sizeof(camp.key));
			TrimString(camp.key);
			if (camp.key[0] == '\0')
				continue;

			kv.GetString("display", camp.display, sizeof(camp.display), camp.key);
			kv.GetString("mission", camp.mission, sizeof(camp.mission), "");
			camp.chapters = new ArrayList(sizeof(ChapterInfo));

			if (kv.JumpToKey("chapters", false))
			{
				if (kv.GotoFirstSubKey(false))
				{
					do
					{
						ChapterInfo chap;
						kv.GetString("map", chap.map, sizeof(chap.map), "");
						kv.GetString("display", chap.display, sizeof(chap.display), chap.map);
						TrimString(chap.map);
						if (chap.map[0] != '\0')
						{
							camp.chapters.PushArray(chap);
						}
					}
					while (kv.GotoNextKey(false));
					kv.GoBack();
				}
				kv.GoBack();
			}

			if (camp.chapters.Length == 0)
			{
				delete camp.chapters;
				continue;
			}

			int campIdx = g_aCampaigns.PushArray(camp);

			char lowerKey[OD_MAX_KEY_LEN];
			strcopy(lowerKey, sizeof(lowerKey), camp.key);
			StrToLower(lowerKey);
			g_smKeyToCamp.SetValue(lowerKey, campIdx);

			for (int c = 0; c < camp.chapters.Length; c++)
			{
				ChapterInfo chap;
				camp.chapters.GetArray(c, chap);

				char lowerMap[OD_MAX_MAP_LEN];
				strcopy(lowerMap, sizeof(lowerMap), chap.map);
				StrToLower(lowerMap);
				if (!g_smMapToCamp.ContainsKey(lowerMap))
				{
					g_smMapToCamp.SetValue(lowerMap, campIdx);
				}
				totalMaps++;
			}
		}
		while (kv.GotoNextKey(false));
	}

	delete kv;
	LogMessage("[OnDemandMaps] Loaded %d cold campaigns (%d chapters) from %s.", g_aCampaigns.Length, totalMaps, CONFIG_REL_PATH);
}

int FindCampaignIndexByMap(const char[] mapName)
{
	if (g_smMapToCamp == null || mapName[0] == '\0')
		return -1;

	char lowerMap[OD_MAX_MAP_LEN];
	strcopy(lowerMap, sizeof(lowerMap), mapName);
	StrToLower(lowerMap);

	int idx = -1;
	if (g_smMapToCamp.GetValue(lowerMap, idx))
		return idx;

	return -1;
}

// =========================================================================
// Helper Status & IPC
// =========================================================================

bool GetHelperHeartbeat(int &ageSec, bool &coldModeEnabled)
{
	ageSec = 999999;
	coldModeEnabled = false;

	if (!FileExists(g_sHeartbeatPath))
		return false;

	File f = OpenFile(g_sHeartbeatPath, "r");
	if (f == null)
		return false;

	char line[128];
	bool ok = f.ReadLine(line, sizeof(line));
	delete f;
	if (!ok)
		return false;

	TrimString(line);
	char parts[3][32];
	int count = ExplodeString(line, "|", parts, sizeof(parts), sizeof(parts[]));
	if (count < 1)
		return false;

	int ts = StringToInt(parts[0]);
	if (ts <= 0)
		return false;

	int now = GetTime();
	ageSec = now - ts;
	if (ageSec < 0)
		ageSec = 0;

	coldModeEnabled = (count >= 2 && StringToInt(parts[1]) == 1);
	return (ageSec <= HEARTBEAT_TTL);
}

bool IsHelperReady()
{
	int age;
	bool coldMode;
	return GetHelperHeartbeat(age, coldMode) && coldMode;
}

void ReadMountedState()
{
	g_sMountedKey[0] = '\0';
	if (!FileExists(g_sMountedPath))
		return;

	File f = OpenFile(g_sMountedPath, "r");
	if (f == null)
		return;

	char line[OD_MAX_KEY_LEN];
	if (f.ReadLine(line, sizeof(line)))
	{
		TrimString(line);
		strcopy(g_sMountedKey, sizeof(g_sMountedKey), line);
	}
	delete f;
}

bool SendHelperRequest(const char[] verb, const char[] key, int &reqId)
{
	g_iReqSeq++;
	reqId = (GetTime() % 100000) * 100 + (g_iReqSeq % 100);

	if (FileExists(g_sResPath))
	{
		DeleteFile(g_sResPath);
	}

	char tmpPath[PLATFORM_MAX_PATH];
	FormatEx(tmpPath, sizeof(tmpPath), "%s/req.tmp", g_sIpcDir);

	File f = OpenFile(tmpPath, "w");
	if (f == null)
	{
		LogError("[OnDemandMaps] Unable to write IPC request: %s", tmpPath);
		return false;
	}
	f.WriteLine("%s|%s|%d", verb, key, reqId);
	delete f;

	if (FileExists(g_sReqPath))
	{
		DeleteFile(g_sReqPath);
	}
	if (!RenameFile(g_sReqPath, tmpPath))
	{
		// Fallback direct write
		File f2 = OpenFile(g_sReqPath, "w");
		if (f2 == null)
		{
			DeleteFile(tmpPath);
			return false;
		}
		f2.WriteLine("%s|%s|%d", verb, key, reqId);
		delete f2;
		DeleteFile(tmpPath);
	}

	return true;
}

void ResetPendingState()
{
	delete g_hPollTimer;
	delete g_hValidTimer;
	g_ePendingAction = Action_None;
	g_iActiveReqId = 0;
	g_iPollTicks = 0;
	g_iValidRetries = 0;
	g_sPendingKey[0] = '\0';
	g_sPendingMap[0] = '\0';
	g_sPendingDisplay[0] = '\0';
	g_sPendingReason[0] = '\0';
}

void StartSilentUnload()
{
	if (g_ePendingAction != Action_None)
		return;

	int reqId;
	if (!SendHelperRequest("UNLOAD", "-", reqId))
		return;

	g_ePendingAction = Action_SilentUnload;
	g_iActiveReqId = reqId;
	g_iPollTicks = 0;
	g_sPendingKey[0] = '\0';

	delete g_hPollTimer;
	g_hPollTimer = CreateTimer(POLL_INTERVAL, Timer_PollHelper, _, TIMER_REPEAT);
}

bool RequestChangeLevelInternal(const char[] mapName, const char[] reason)
{
	if (mapName[0] == '\0')
		return false;

	if (g_ePendingAction != Action_None && g_ePendingAction != Action_SilentUnload)
	{
		if (g_bVerbose)
		{
			PrintToChatAll("\x04[按需地图]\x01 正在加载上一张地图，请稍候...");
		}
		return false;
	}

	// Cancel any in-flight silent unload if a real map switch just came in.
	if (g_ePendingAction == Action_SilentUnload)
	{
		ResetPendingState();
	}

	int campIdx = FindCampaignIndexByMap(mapName);

	// Case 1: Official or unmanaged map (not in ondemand_maps.cfg)
	if (campIdx == -1)
	{
		if (g_sMountedKey[0] != '\0' && IsHelperReady())
		{
			int reqId;
			if (SendHelperRequest("UNLOAD", "-", reqId))
			{
				g_ePendingAction = Action_UnloadAndChange;
				g_iActiveReqId = reqId;
				g_iPollTicks = 0;
				strcopy(g_sPendingMap, sizeof(g_sPendingMap), mapName);
				strcopy(g_sPendingReason, sizeof(g_sPendingReason), reason);

				if (g_bVerbose)
				{
					PrintToChatAll("\x04[按需地图]\x01 正在卸载当前三方图并切回官方图...");
				}

				delete g_hPollTimer;
				g_hPollTimer = CreateTimer(POLL_INTERVAL, Timer_PollHelper, _, TIMER_REPEAT);
				return true;
			}
		}

		ForceChangeLevel(mapName, reason);
		return true;
	}

	// Case 2: Cold third-party campaign map
	CampaignInfo camp;
	g_aCampaigns.GetArray(campIdx, camp);

	// Already mounted and valid -> switch immediately!
	if (StrEqual(g_sMountedKey, camp.key, false) && IsMapValid(mapName))
	{
		ForceChangeLevel(mapName, reason);
		return true;
	}

	// If cold mode is NOT enabled (e.g. legacy full workshop still mounted) and map is already valid -> direct switch!
	if (!IsHelperReady())
	{
		if (IsMapValid(mapName))
		{
			ForceChangeLevel(mapName, reason);
			return true;
		}

		int age;
		bool coldMode;
		bool alive = GetHelperHeartbeat(age, coldMode);
		if (!alive)
		{
			LogError("[OnDemandMaps] Helper offline while trying to load '%s' (%s).", camp.key, mapName);
			PrintToChatAll("\x04[按需地图]\x03 挂载助手未运行！请通过 l4d2.bat 启动服务端后再加载三方图。");
		}
		else if (!coldMode)
		{
			LogError("[OnDemandMaps] Cold mode disabled and map '%s' not valid.", mapName);
			PrintToChatAll("\x04[按需地图]\x03 未开启冷库按需模式，且当前未找到地图 %s。", mapName);
		}
		return false;
	}

	int reqId;
	if (!SendHelperRequest("LOAD", camp.key, reqId))
	{
		PrintToChatAll("\x04[按需地图]\x03 无法写入挂载请求，请检查 data/ondemand_maps 目录权限。");
		return false;
	}

	g_ePendingAction = Action_LoadAndChange;
	g_iActiveReqId = reqId;
	g_iPollTicks = 0;
	g_iValidRetries = 0;
	strcopy(g_sPendingKey, sizeof(g_sPendingKey), camp.key);
	strcopy(g_sPendingMap, sizeof(g_sPendingMap), mapName);
	strcopy(g_sPendingDisplay, sizeof(g_sPendingDisplay), camp.display);
	strcopy(g_sPendingReason, sizeof(g_sPendingReason), reason);

	if (g_bVerbose)
	{
		PrintToChatAll("\x04[按需地图]\x01 正在瞬时挂载三方图「\x05%s\x01」...", camp.display);
	}

	delete g_hPollTimer;
	g_hPollTimer = CreateTimer(POLL_INTERVAL, Timer_PollHelper, _, TIMER_REPEAT);
	return true;
}

Action Timer_PollHelper(Handle timer)
{
	if (g_ePendingAction == Action_None)
	{
		g_hPollTimer = null;
		return Plugin_Stop;
	}

	g_iPollTicks++;
	if (FileExists(g_sResPath))
	{
		File f = OpenFile(g_sResPath, "r");
		if (f != null)
		{
			char line[256];
			bool hasLine = f.ReadLine(line, sizeof(line));
			delete f;

			if (hasLine)
			{
				TrimString(line);
				char parts[3][128];
				int n = ExplodeString(line, "|", parts, sizeof(parts), sizeof(parts[]));
				if (n >= 2 && StringToInt(parts[1]) == g_iActiveReqId)
				{
					DeleteFile(g_sResPath);
					g_hPollTimer = null;

					bool isOk = StrEqual(parts[0], "OK", false);
					if (!isOk)
					{
						char errMsg[128];
						if (n >= 3)
							strcopy(errMsg, sizeof(errMsg), parts[2]);
						else
							strcopy(errMsg, sizeof(errMsg), "unknown");

						LogError("[OnDemandMaps] Helper returned error for req %d: %s", g_iActiveReqId, errMsg);
						if (g_ePendingAction == Action_LoadAndChange)
						{
							PrintToChatAll("\x04[按需地图]\x03 挂载三方图失败：%s", errMsg);
						}
						else if (g_ePendingAction == Action_UnloadAndChange)
						{
							// Even if unload failed, still transition to official map.
							char fallbackMap[OD_MAX_MAP_LEN];
							char fallbackReason[128];
							strcopy(fallbackMap, sizeof(fallbackMap), g_sPendingMap);
							strcopy(fallbackReason, sizeof(fallbackReason), g_sPendingReason);
							ResetPendingState();
							ForceChangeLevel(fallbackMap, fallbackReason);
							return Plugin_Stop;
						}
						ResetPendingState();
						return Plugin_Stop;
					}

					// Helper succeeded!
					if (g_ePendingAction == Action_SilentUnload)
					{
						g_sMountedKey[0] = '\0';
						ServerCommand("update_addon_paths");
						ServerCommand("mission_reload");
						ServerExecute();
						LogMessage("[OnDemandMaps] Silently unmounted cold campaign -> _empty.");
						ResetPendingState();
						return Plugin_Stop;
					}

					if (g_ePendingAction == Action_UnloadAndChange)
					{
						g_sMountedKey[0] = '\0';
						ServerCommand("update_addon_paths");
						ServerCommand("mission_reload");
						ServerExecute();

						char targetMap[OD_MAX_MAP_LEN];
						char targetReason[128];
						strcopy(targetMap, sizeof(targetMap), g_sPendingMap);
						strcopy(targetReason, sizeof(targetReason), g_sPendingReason);
						ResetPendingState();
						ForceChangeLevel(targetMap, targetReason);
						return Plugin_Stop;
					}

					if (g_ePendingAction == Action_LoadAndChange)
					{
						strcopy(g_sMountedKey, sizeof(g_sMountedKey), g_sPendingKey);
						ServerCommand("update_addon_paths");
						ServerCommand("mission_reload");
						ServerExecute();

						g_iValidRetries = 0;
						delete g_hValidTimer;
						g_hValidTimer = CreateTimer(VALID_RETRY_DELAY, Timer_VerifyAndChange, _, TIMER_REPEAT);
						return Plugin_Stop;
					}
				}
			}
		}
	}

	if (g_iPollTicks >= POLL_MAX_TICKS)
	{
		LogError("[OnDemandMaps] Timeout waiting for junction_helper.py (req %d, action %d).", g_iActiveReqId, view_as<int>(g_ePendingAction));
		g_hPollTimer = null;

		if (g_ePendingAction == Action_UnloadAndChange)
		{
			char fallbackMap[OD_MAX_MAP_LEN];
			char fallbackReason[128];
			strcopy(fallbackMap, sizeof(fallbackMap), g_sPendingMap);
			strcopy(fallbackReason, sizeof(fallbackReason), g_sPendingReason);
			ResetPendingState();
			ForceChangeLevel(fallbackMap, fallbackReason);
			return Plugin_Stop;
		}

		if (g_ePendingAction == Action_LoadAndChange)
		{
			PrintToChatAll("\x04[按需地图]\x03 挂载超时（助手未响应），已取消切图。");
		}
		ResetPendingState();
		return Plugin_Stop;
	}

	return Plugin_Continue;
}

Action Timer_VerifyAndChange(Handle timer)
{
	if (g_ePendingAction != Action_LoadAndChange)
	{
		g_hValidTimer = null;
		return Plugin_Stop;
	}

	g_iValidRetries++;
	if (IsMapValid(g_sPendingMap))
	{
		g_hValidTimer = null;

		char targetMap[OD_MAX_MAP_LEN];
		char targetReason[128];
		char targetDisplay[OD_MAX_DISPLAY_LEN];
		strcopy(targetMap, sizeof(targetMap), g_sPendingMap);
		strcopy(targetReason, sizeof(targetReason), g_sPendingReason);
		strcopy(targetDisplay, sizeof(targetDisplay), g_sPendingDisplay);

		ResetPendingState();

		if (g_bVerbose)
		{
			PrintToChatAll("\x04[按需地图]\x01 挂载完成，正在进入「\x05%s\x01」(%s)...", targetDisplay, targetMap);
		}
		ForceChangeLevel(targetMap, targetReason);
		return Plugin_Stop;
	}

	if (g_iValidRetries == 2)
	{
		// Second nudge in case the first update_addon_paths happened mid-frame.
		ServerCommand("update_addon_paths");
		ServerCommand("mission_reload");
		ServerExecute();
	}

	if (g_iValidRetries >= VALID_MAX_RETRIES)
	{
		g_hValidTimer = null;
		LogError("[OnDemandMaps] Campaign '%s' mounted, but map '%s' is still not valid after %d retries.", g_sPendingKey, g_sPendingMap, g_iValidRetries);
		PrintToChatAll("\x04[按需地图]\x03 已挂载「%s」，但引擎未识别关卡 %s（请检查 VPK 是否完整）。", g_sPendingDisplay, g_sPendingMap);
		ResetPendingState();
		return Plugin_Stop;
	}

	return Plugin_Continue;
}

// =========================================================================
// Admin Commands
// =========================================================================

Action Cmd_Reload(int client, int args)
{
	LoadCatalog();
	ReadMountedState();
	ReplyToCommand(client, "[OnDemandMaps] 已重载配置，共 %d 张冷库三方图。", g_aCampaigns.Length);
	return Plugin_Handled;
}

Action Cmd_Status(int client, int args)
{
	int age;
	bool coldMode;
	bool alive = GetHelperHeartbeat(age, coldMode);
	ReadMountedState();

	char curMap[OD_MAX_MAP_LEN];
	GetCurrentMap(curMap, sizeof(curMap));

	ReplyToCommand(client, "=== [OnDemandMaps v%s] ===", PLUGIN_VERSION);
	ReplyToCommand(client, "冷库战役数量: %d", g_aCampaigns.Length);
	ReplyToCommand(client, "当前运行关卡: %s", curMap);
	ReplyToCommand(client, "当前已挂载冷库: %s", g_sMountedKey[0] != '\0' ? g_sMountedKey : "(无 / _empty)");
	ReplyToCommand(client, "挂载助手状态: %s (心跳 %ds 前) | 冷库按需模式: %s",
		alive ? "在线" : "离线",
		alive ? age : -1,
		coldMode ? "已开启" : "未开启");
	return Plugin_Handled;
}

Action Cmd_Unload(int client, int args)
{
	if (!IsHelperReady())
	{
		ReplyToCommand(client, "[OnDemandMaps] 挂载助手未在线或冷库模式未开启。");
		return Plugin_Handled;
	}

	StartSilentUnload();
	ReplyToCommand(client, "[OnDemandMaps] 已发送卸载请求（junction -> _empty）。");
	return Plugin_Handled;
}

Action Cmd_OdMap(int client, int args)
{
	if (args < 1)
	{
		ReplyToCommand(client, "用法: sm_od_map <关卡名，如 uf1_boulevard 或 c1m1_hotel>");
		return Plugin_Handled;
	}

	char mapName[OD_MAX_MAP_LEN];
	GetCmdArg(1, mapName, sizeof(mapName));
	TrimString(mapName);

	if (RequestChangeLevelInternal(mapName, "sm_od_map"))
	{
		ReplyToCommand(client, "[OnDemandMaps] 已触发切图: %s", mapName);
	}
	return Plugin_Handled;
}

// =========================================================================
// Natives
// =========================================================================

int Native_GetCampaignCount(Handle plugin, int numParams)
{
	return (g_aCampaigns != null) ? g_aCampaigns.Length : 0;
}

int Native_GetCampaignInfo(Handle plugin, int numParams)
{
	int index = GetNativeCell(1);
	if (g_aCampaigns == null || index < 0 || index >= g_aCampaigns.Length)
		return false;

	CampaignInfo camp;
	g_aCampaigns.GetArray(index, camp);

	SetNativeString(2, camp.key, GetNativeCell(3));
	SetNativeString(4, camp.display, GetNativeCell(5));
	if (numParams >= 7 && GetNativeCell(7) > 0)
	{
		SetNativeString(6, camp.mission, GetNativeCell(7));
	}
	return true;
}

int Native_GetChapterCount(Handle plugin, int numParams)
{
	int campIdx = GetNativeCell(1);
	if (g_aCampaigns == null || campIdx < 0 || campIdx >= g_aCampaigns.Length)
		return 0;

	CampaignInfo camp;
	g_aCampaigns.GetArray(campIdx, camp);
	return (camp.chapters != null) ? camp.chapters.Length : 0;
}

int Native_GetChapterInfo(Handle plugin, int numParams)
{
	int campIdx = GetNativeCell(1);
	int chapIdx = GetNativeCell(2);
	if (g_aCampaigns == null || campIdx < 0 || campIdx >= g_aCampaigns.Length)
		return false;

	CampaignInfo camp;
	g_aCampaigns.GetArray(campIdx, camp);
	if (camp.chapters == null || chapIdx < 0 || chapIdx >= camp.chapters.Length)
		return false;

	ChapterInfo chap;
	camp.chapters.GetArray(chapIdx, chap);

	SetNativeString(3, chap.map, GetNativeCell(4));
	SetNativeString(5, chap.display, GetNativeCell(6));
	return true;
}

int Native_IsColdMap(Handle plugin, int numParams)
{
	char mapName[OD_MAX_MAP_LEN];
	GetNativeString(1, mapName, sizeof(mapName));
	return (FindCampaignIndexByMap(mapName) >= 0);
}

int Native_GetMountedCampaign(Handle plugin, int numParams)
{
	int maxlen = GetNativeCell(2);
	SetNativeString(1, g_sMountedKey, maxlen);
	return (g_sMountedKey[0] != '\0');
}

int Native_ChangeLevel(Handle plugin, int numParams)
{
	char mapName[OD_MAX_MAP_LEN];
	char reason[128];
	GetNativeString(1, mapName, sizeof(mapName));
	GetNativeString(2, reason, sizeof(reason));
	if (reason[0] == '\0')
	{
		strcopy(reason, sizeof(reason), "OnDemand Map Change");
	}
	return RequestChangeLevelInternal(mapName, reason);
}

int Native_ReloadConfig(Handle plugin, int numParams)
{
	LoadCatalog();
	ReadMountedState();
	return 0;
}

// =========================================================================
// Helpers
// =========================================================================

void StrToLower(char[] str)
{
	int len = strlen(str);
	for (int i = 0; i < len; i++)
	{
		str[i] = CharToLower(str[i]);
	}
}
