/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GKI_RADIO_KMI_H
#define GKI_RADIO_KMI_H

/* The normal module_layout and vermagic checks must already have succeeded.
 * The private load_info flag is never set while checking module_layout.
 */
static inline bool radio_kmi_release(const char *magic)
{
	static const char prefix[] = "6.12.38-android16-5-";
	size_t len;

	if (!magic || strncmp(magic, prefix, sizeof(prefix) - 1))
		return false;
	len = strcspn(magic, " ");
	return len >= sizeof(prefix) + 1 &&
	       !strncmp(magic + len - 3, "-4k", 3);
}

#ifdef GKI_RADIO_KMI_VERSIONS
/* No wildcards at load time. The build writes exact symbol/CRC pairs
 * from the hash-pinned official 6.12.38 ARM64 module set.
 */
static bool radio_kmi_version(const char *symbol, u32 requested)
{
	static const struct {
		const char *name;
		u32 crc;
	} versions[] = {
#include "radio-kmi-versions.inc"
	};
	size_t i;

	for (i = 0; i < ARRAY_SIZE(versions); i++)
		if (requested == versions[i].crc && !strcmp(symbol, versions[i].name))
			return true;
	return false;
}
#endif
#endif
