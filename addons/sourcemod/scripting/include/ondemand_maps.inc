#if defined _ondemand_maps_included
 #endinput
#endif
#define _ondemand_maps_included

#define OD_MAX_KEY_LEN      64
#define OD_MAX_DISPLAY_LEN  128
#define OD_MAX_MAP_LEN      64
#define OD_MAX_MISSION_LEN  64

/**
 * Returns total number of cold campaigns loaded from configs/ondemand_maps.cfg.
 */
native int OnDemand_GetCampaignCount();

/**
 * Retrieves campaign metadata by 0-based index.
 *
 * @param index       Campaign index (0 .. OnDemand_GetCampaignCount()-1).
 * @param key         Buffer to receive campaign directory key.
 * @param keyLen      Size of key buffer.
 * @param display     Buffer to receive display title.
 * @param displayLen  Size of display buffer.
 * @param mission     Optional buffer to receive mission Name from mission file.
 * @param missionLen  Size of mission buffer.
 * @return            True on success, false if index out of bounds.
 */
native bool OnDemand_GetCampaignInfo(int index, char[] key, int keyLen, char[] display, int displayLen, char[] mission = "", int missionLen = 0);

/**
 * Returns number of chapters in a cold campaign.
 */
native int OnDemand_GetChapterCount(int campIndex);

/**
 * Retrieves chapter metadata by 0-based campaign and chapter index.
 */
native bool OnDemand_GetChapterInfo(int campIndex, int chapIndex, char[] mapName, int mapLen, char[] display, int displayLen);

/**
 * Checks whether a map belongs to any cold campaign in configs/ondemand_maps.cfg.
 */
native bool OnDemand_IsColdMap(const char[] mapName);

/**
 * Gets the currently mounted cold campaign key (empty string if none).
 * Returns true if a cold campaign is currently mounted.
 */
native bool OnDemand_GetMountedCampaign(char[] key, int keyLen);

/**
 * Mounts (or unmounts if official) the required campaign via junction_helper.py,
 * refreshes addon paths & missions, and calls ForceChangeLevel.
 *
 * @param mapName     Target BSP map name (without .bsp).
 * @param reason      Reason string passed to ForceChangeLevel.
 * @return            True if transition started or executed, false on error/busy.
 */
native bool OnDemand_ChangeLevel(const char[] mapName, const char[] reason = "OnDemand Map Change");

/**
 * Reloads configs/ondemand_maps.cfg from disk.
 */
native void OnDemand_ReloadConfig();

public SharedPlugin __pl_ondemand_maps =
{
	name = "ondemand_maps",
	file = "l4d2_ondemand_maps.smx",
#if defined REQUIRE_PLUGIN
	required = 1,
#else
	required = 0,
#endif
};

#if !defined REQUIRE_PLUGIN
public void __pl_ondemand_maps_SetNTVOptional()
{
	MarkNativeAsOptional("OnDemand_GetCampaignCount");
	MarkNativeAsOptional("OnDemand_GetCampaignInfo");
	MarkNativeAsOptional("OnDemand_GetChapterCount");
	MarkNativeAsOptional("OnDemand_GetChapterInfo");
	MarkNativeAsOptional("OnDemand_IsColdMap");
	MarkNativeAsOptional("OnDemand_GetMountedCampaign");
	MarkNativeAsOptional("OnDemand_ChangeLevel");
	MarkNativeAsOptional("OnDemand_ReloadConfig");
}
#endif
