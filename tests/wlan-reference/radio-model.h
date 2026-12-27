/* SPDX-License-Identifier: GPL-2.0-only */
/* Select shared model cases without enabling any RAM-only driver paths
 * in the awake test. The driver snippets see only their actual config.
 */
#if defined(CONFIG_SHIBA_RAM_WLAN_TEST) || defined(CONFIG_SHIBA_WLAN_AWAKE_TEST)
#define TEST_CYCLES
#endif
#if defined(CONFIG_SHIBA_RAM_WLAN_RESTART) || defined(CONFIG_SHIBA_WLAN_AWAKE_TEST)
#define TEST_RESTART
#endif
#if defined(CONFIG_SHIBA_RAM_WLAN_REPEAT) || defined(CONFIG_SHIBA_WLAN_AWAKE_TEST)
#define TEST_REPEAT
#endif
#if defined(CONFIG_SHIBA_RAM_WLAN_RADIO) || defined(CONFIG_SHIBA_WLAN_AWAKE_TEST)
#define TEST_RADIO
#endif
#if defined(CONFIG_SHIBA_RAM_WLAN_ATTACH) || defined(TEST_RADIO)
#define TEST_CLIENT
#endif
