#include <sourcemod>
#include <l4d2_mission_manager>
#include <adminmenu>
#include <ondemand_maps>
#define OD_MISSION_OFFSET 10000

#pragma semicolon 1
#pragma newdecls required

#define MMAM_MC_INFO_LEN 20
#define MMAM_MC_INFO_ALL "All maps"
#define MMAM_MC_INFO_MISSION "Mission"
#define MMAM_MC_NAME_LEN 20
#define MMAM_MC_TITLE "Switch Map/Mission"

/*========================================================
#########       Mission Change SDKCall Method     #######
========================================================*/
bool g_bMapChanger = false;
bool g_bOnDemandMaps = false;
native void L4D2_ChangeLevel(const char[] sMap);

public APLRes AskPluginLoad2(Handle myself, bool late, char[] error, int err_max)
{
	MarkNativeAsOptional("L4D2_ChangeLevel");
	return APLRes_Success;
}

TopMenu g_TopMenu_AdminMenu = null;

LMM_GAMEMODE g_iGameMode;

public Plugin myinfo = {
	name = "L4D2 MissionManager AdminMenu",
	author = "Rikka0w0",
	description = "Map/Campaign menu for server admins, see Admin Menu -> Server Commands",
	version = "v1.0.0",
	url = "http://forums.alliedmods.net/showthread.php?t=308708"
}

public void OnPluginStart(){
	LoadTranslations("l4d2_mm_adminmenu");

	/* See if the menu plugin is already ready */
	TopMenu topmenu;
	if (LibraryExists("adminmenu") && ((topmenu = GetAdminTopMenu()) != null)) {
		OnAdminMenuReady(topmenu);
	}
	g_bMapChanger = LibraryExists("l4d2_changelevel");
	g_bOnDemandMaps = LibraryExists("ondemand_maps");
}

public void OnLibraryAdded(const char[] sName)
{
	if(StrEqual(sName, "l4d2_changelevel")) g_bMapChanger = true;
	else if(StrEqual(sName, "ondemand_maps")) g_bOnDemandMaps = true;
}

public void OnLibraryRemoved(const char[] name) {
	if (StrEqual(name, "adminmenu", false)) g_TopMenu_AdminMenu = null;
	else if(StrEqual(name, "l4d2_changelevel")) g_bMapChanger = false;
	else if(StrEqual(name, "ondemand_maps")) g_bOnDemandMaps = false;
}

bool IsOdCampInLmm(LMM_GAMEMODE gm, int odIdx) {
	if (!g_bOnDemandMaps) return false;
	char key[OD_MAX_KEY_LEN], disp[OD_MAX_DISPLAY_LEN], mis[OD_MAX_MISSION_LEN], map0[OD_MAX_MAP_LEN];
	if (!OnDemand_GetCampaignInfo(odIdx, key, sizeof(key), disp, sizeof(disp), mis, sizeof(mis))) return true;
	if (mis[0] != '\0' && LMM_FindMissionIndexByName(gm, mis) >= 0) return true;
	int dummy = -1;
	if (OnDemand_GetChapterInfo(odIdx, 0, map0, sizeof(map0), disp, sizeof(disp)) && map0[0] != '\0' && LMM_FindMapIndexByName(gm, dummy, map0) >= 0) return true;
	return false;
}


public void OnMapStart() {	
	//Set the game mode
	g_iGameMode = LMM_GetCurrentGameMode();
}
/* ========== Admin Menu ========== */
public void OnAdminMenuReady(Handle hTopMenu) {
	TopMenu topmenu = TopMenu.FromHandle(hTopMenu);
	
	/* Block us from being called twice */
	if (topmenu == g_TopMenu_AdminMenu) {
		return;
	}
	g_TopMenu_AdminMenu = topmenu;
	
	// Add menu entries
	TopMenuObject adminmenu_servercommands = FindTopMenuCategory(topmenu, ADMINMENU_SERVERCOMMANDS);
	if (adminmenu_servercommands == INVALID_TOPMENUOBJECT )
		PrintToChatAll("Admin Menu -> Server Commands is not ready!");
	
	AddToTopMenu(topmenu, "switch_mapmission", TopMenuObject_Item, ItemHandler, adminmenu_servercommands);
}

void ShowAdminMissionMenu(int clientID, int page = 0) {
	Menu chooser = CreateMenu(MissionChooserMenuHandler, MenuAction_Select | MenuAction_Cancel | MenuAction_DisplayItem | MenuAction_Display | MenuAction_End);
	chooser.SetTitle("%T", MMAM_MC_TITLE, clientID);
	chooser.AddItem(MMAM_MC_INFO_ALL, "all maps");
	char menuName[MMAM_MC_NAME_LEN];
	for (int mIdx = 0; mIdx < LMM_GetNumberOfMissions(g_iGameMode); mIdx++) {
		if (LMM_GetNumberOfMaps(g_iGameMode, mIdx) > 0) {
			IntToString(mIdx, menuName, sizeof(menuName));
			chooser.AddItem(MMAM_MC_INFO_MISSION, menuName);
		}
	}
	if (g_bOnDemandMaps && g_iGameMode != LMM_GAMEMODE_SCAVENGE) {
		for (int odIdx = 0; odIdx < OnDemand_GetCampaignCount(); odIdx++) {
			if (!IsOdCampInLmm(g_iGameMode, odIdx) && OnDemand_GetChapterCount(odIdx) > 0) {
				IntToString(OD_MISSION_OFFSET + odIdx, menuName, sizeof(menuName));
				chooser.AddItem(MMAM_MC_INFO_MISSION, menuName);
			}
		}
	}
	chooser.ExitButton = true;
	chooser.ExitBackButton = true;
	chooser.DisplayAt(clientID, page, MENU_TIME_FOREVER);
}

public void ItemHandler(Handle topmenu, TopMenuAction action, TopMenuObject object_id, int clientID, char[] buffer, int maxlength) {
	if (action == TopMenuAction_DisplayOption) Format(buffer, maxlength, "%T", MMAM_MC_TITLE, clientID);
	else if (action == TopMenuAction_SelectOption) ShowAdminMissionMenu(clientID, 0);
}

public int MissionChooserMenuHandler(Menu menu, MenuAction action, int param1, int param2) {
	if (action == MenuAction_End) { delete menu; return 0; }
	if (action == MenuAction_Cancel) {
		if (param2 == MenuCancel_ExitBack) DisplayTopMenu(g_TopMenu_AdminMenu, param1, TopMenuPosition_LastCategory);
		return 0;
	}
	char menuInfo[MMAM_MC_INFO_LEN], menuName[MMAM_MC_NAME_LEN], localizedName[LEN_LOCALIZED_NAME];
	if (action == MenuAction_Select) {
		menu.GetItem(param2, menuInfo, sizeof(menuInfo), _, menuName, sizeof(menuName));
		IntToString(menu.Selection, menuInfo, sizeof(menuInfo));
		Menu chooser = CreateMenu(MapChooserMenuHandler, MenuAction_Select | MenuAction_DisplayItem | MenuAction_End | MenuAction_Cancel);
		chooser.SetTitle("%T", "Choose a Map", param1);
		if (param2 == 0) {
			for (int mIdx = 0; mIdx < LMM_GetNumberOfMissions(g_iGameMode); mIdx++)
				for (int mapIdx = 0; mapIdx < LMM_GetNumberOfMaps(g_iGameMode, mIdx); mapIdx++) {
					Format(menuName, sizeof(menuName), "%d,%d", mIdx, mapIdx);
					chooser.AddItem(menuInfo, menuName);
				}
			if (g_bOnDemandMaps && g_iGameMode != LMM_GAMEMODE_SCAVENGE) {
				for (int odIdx = 0; odIdx < OnDemand_GetCampaignCount(); odIdx++) {
					if (IsOdCampInLmm(g_iGameMode, odIdx)) continue;
					for (int mapIdx = 0; mapIdx < OnDemand_GetChapterCount(odIdx); mapIdx++) {
						Format(menuName, sizeof(menuName), "%d,%d", OD_MISSION_OFFSET + odIdx, mapIdx);
						chooser.AddItem(menuInfo, menuName);
					}
				}
			}
		} else {
			int mIdx = StringToInt(menuName);
			int cnt = (mIdx >= OD_MISSION_OFFSET) ? (g_bOnDemandMaps ? OnDemand_GetChapterCount(mIdx - OD_MISSION_OFFSET) : 0) : LMM_GetNumberOfMaps(g_iGameMode, mIdx);
			for (int mapIdx = 0; mapIdx < cnt; mapIdx++) {
				Format(menuName, sizeof(menuName), "%d,%d", mIdx, mapIdx);
				chooser.AddItem(menuInfo, menuName);
			}
		}
		chooser.ExitButton = true;
		chooser.ExitBackButton = true;
		chooser.Display(param1, MENU_TIME_FOREVER);
	} else if (action == MenuAction_DisplayItem) {
		menu.GetItem(param2, menuInfo, sizeof(menuInfo), _, menuName, sizeof(menuName));
		if (StrEqual(menuInfo, MMAM_MC_INFO_MISSION, false)) {
			int mIdx = StringToInt(menuName);
			if (mIdx >= OD_MISSION_OFFSET && g_bOnDemandMaps) { char k[OD_MAX_KEY_LEN]; OnDemand_GetCampaignInfo(mIdx - OD_MISSION_OFFSET, k, sizeof(k), localizedName, sizeof(localizedName)); }
			else LMM_GetMissionLocalizedName(g_iGameMode, mIdx, localizedName, sizeof(localizedName), param1);
		} else Format(localizedName, sizeof(localizedName), "%T", menuInfo, param1);
		RedrawMenuItem(localizedName);
	} else if (action == MenuAction_Display) {
		Format(localizedName, sizeof(localizedName), "%T", MMAM_MC_TITLE, param1);
		Panel panel = view_as<Panel>(param2);
		panel.SetTitle(localizedName);
	}
	return 0;
}

public int MapChooserMenuHandler(Menu menu, MenuAction action, int param1, int item) {
	if (action == MenuAction_End) { delete menu; return 0; }
	char menuInfo[MMAM_MC_INFO_LEN], menuName[MMAM_MC_NAME_LEN], localizedName[LEN_LOCALIZED_NAME], localizedName2[LEN_LOCALIZED_NAME], colorizedName[LEN_LOCALIZED_NAME*2+LEN_MAP_FILENAME], mapName[LEN_MAP_FILENAME], split[3][MMAM_MC_NAME_LEN];
	if (action == MenuAction_Cancel) {
		if (item == MenuCancel_ExitBack) { menu.GetItem(0, menuInfo, sizeof(menuInfo)); ShowAdminMissionMenu(param1, StringToInt(menuInfo)); }
	} else if (action == MenuAction_DisplayItem) {
		menu.GetItem(item, menuInfo, sizeof(menuInfo), _, menuName, sizeof(menuName));
		ExplodeString(menuName, ",", split, 3, MMAM_MC_NAME_LEN);
		int mIdx = StringToInt(split[0]), mapIdx = StringToInt(split[1]);
		if (mIdx >= OD_MISSION_OFFSET && g_bOnDemandMaps) OnDemand_GetChapterInfo(mIdx - OD_MISSION_OFFSET, mapIdx, mapName, sizeof(mapName), localizedName, sizeof(localizedName));
		else LMM_GetMapLocalizedName(g_iGameMode, mIdx, mapIdx, localizedName, sizeof(localizedName), param1);
		RedrawMenuItem(localizedName);
	} else if (action == MenuAction_Select) {
		if (item < 0) return 0;
		menu.GetItem(item, menuInfo, sizeof(menuInfo), _, menuName, sizeof(menuName));
		ExplodeString(menuName, ",", split, 3, MMAM_MC_NAME_LEN);
		int mIdx = StringToInt(split[0]), mapIdx = StringToInt(split[1]);
		if (mIdx >= OD_MISSION_OFFSET && g_bOnDemandMaps) {
			char k[OD_MAX_KEY_LEN];
			OnDemand_GetCampaignInfo(mIdx - OD_MISSION_OFFSET, k, sizeof(k), localizedName, sizeof(localizedName));
			OnDemand_GetChapterInfo(mIdx - OD_MISSION_OFFSET, mapIdx, mapName, sizeof(mapName), localizedName2, sizeof(localizedName2));
		} else {
			LMM_GetMissionLocalizedName(g_iGameMode, mIdx, localizedName, sizeof(localizedName), param1);
			LMM_GetMapName(g_iGameMode, mIdx, mapIdx, mapName, sizeof(mapName));
			LMM_GetMapLocalizedName(g_iGameMode, mIdx, mapIdx, localizedName2, sizeof(localizedName2), param1);
		}
		Format(colorizedName, sizeof(colorizedName), "\x04%s\x01.\x04%s (%s)\x01", localizedName, localizedName2, mapName);
		PrintToChatAll("\x03[SM]\x01 %t", "Admin is forcing a map change", colorizedName);
		DataPack dp; CreateDataTimer(3.0, Timer_ChangeMap, dp); dp.WriteString(mapName);
	}
	return 0;
}

public Action Timer_ChangeMap(Handle timer, DataPack dp) {
	char mapName[LEN_MAP_FILENAME];
	
	dp.Reset();
	dp.ReadString(mapName, sizeof(mapName));
	
	if (g_bOnDemandMaps) {
		char mountedKey[OD_MAX_KEY_LEN];
		bool hasMounted = OnDemand_GetMountedCampaign(mountedKey, sizeof(mountedKey));
		if (OnDemand_IsColdMap(mapName) || hasMounted) {
			ShutDownScriptedMode();
			OnDemand_ChangeLevel(mapName, "Admin forced a map change");
			return Plugin_Stop;
		}
	}
	if(g_bMapChanger)
	{
		L4D2_ChangeLevel(mapName);
	}
	else
	{
		ShutDownScriptedMode();
		ForceChangeLevel(mapName, "Admin forced a map change");
	}
	return Plugin_Stop;
}