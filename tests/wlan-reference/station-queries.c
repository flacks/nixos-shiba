// SPDX-License-Identifier: GPL-2.0-only
/* Run the DHD lookup and cfg80211 adapters. Stop at the firmware boundary. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef uint8_t u8;
enum { DHD_MAX_IFS = 16, DHD_BAD_IF = -0xf, NL80211_IFTYPE_STATION = 2 };
#define DHD_ERROR(args)

struct net_device { struct wireless_dev *ieee80211_ptr; };
struct wireless_dev {
	struct wiphy *wiphy;
	struct net_device *netdev;
	int iftype;
};
struct dhd_if { struct net_device *net; };
typedef struct { struct dhd_if *iflist[DHD_MAX_IFS]; } dhd_info_t;
typedef struct { dhd_info_t *info; } dhd_pub_t;
struct bcm_cfg80211 { void *pub; };
struct wiphy { struct bcm_cfg80211 priv; };
#define wiphy_priv(wiphy) (&(wiphy)->priv)

struct station_info {
	struct net_device *target;
	unsigned int gets, dumps;
};
static struct wiphy radio;
static u8 addr[6];

static int wl_cfg80211_get_station(struct wiphy *wiphy, struct net_device *dev,
				  const u8 *mac, struct station_info *sinfo)
{
	assert(wiphy == &radio && dev == sinfo->target && mac == addr);
	sinfo->gets++;
	return 0;
}

static int wl_cfg80211_dump_station(struct wiphy *wiphy, struct net_device *dev,
				   int idx, u8 *mac, struct station_info *sinfo)
{
	assert(wiphy == &radio && dev == sinfo->target && mac == addr && idx == 0);
	sinfo->dumps++;
	return 0;
}

#include "station-ops.h"

static void query(struct wireless_dev *wdev, bool forwarded)
{
	struct station_info info = { .target = wdev ? wdev->netdev : NULL };
	int rc = forwarded ? 0 : -ENOENT;

	assert(dhd_op_get_station(&radio, wdev, addr, &info) == rc);
	assert(dhd_op_dump_station(&radio, wdev, 0, addr, &info) == rc);
	assert(info.gets == forwarded && info.dumps == forwarded);
}

int main(void)
{
	struct net_device primary, secondary, nmi;
	struct wireless_dev sta = { &radio, &primary, NL80211_IFTYPE_STATION };
	struct wireless_dev other = { &radio, &secondary, NL80211_IFTYPE_STATION };
	struct wireless_dev aware = { &radio, &nmi, NL80211_IFTYPE_STATION };
	struct dhd_if first = { &primary }, third = { &secondary };
	dhd_info_t dhd = { .iflist = { [0] = &first, [2] = &third } };
	dhd_pub_t pub = { .info = &dhd };
	struct wiphy foreign = { 0 };

	radio.priv.pub = &pub;
	primary.ieee80211_ptr = &sta;
	secondary.ieee80211_ptr = &other;
	nmi.ieee80211_ptr = &aware;
	query(&sta, true);
	query(&other, true);
	/* NAN management shares the wiphy and type but has no DHD iflist entry. */
	query(&aware, !FIXED);
	if (!FIXED) {
		puts("Before fix, both station queries reached the backend for the NMI");
		return 0;
	}

	dhd.iflist[2] = NULL;
	query(&other, false);
	sta.wiphy = &foreign;
	query(&sta, false);
	sta.wiphy = &radio;
	primary.ieee80211_ptr = &other;
	query(&sta, false);
	primary.ieee80211_ptr = &sta;
	sta.netdev = NULL;
	query(&sta, false);
	sta.netdev = &primary;
	query(NULL, false);
	pub.info = NULL;
	query(&sta, false);
	radio.priv.pub = NULL;
	query(&sta, false);
	puts("After fix, both station queries reached only registered DHD interfaces");
	return 0;
}
