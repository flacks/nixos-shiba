/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_CLOCK_OBSERVER_H
#define SHIBA_CLOCK_OBSERVER_H

void shiba_map(struct device *dev, const struct resource *res, void __iomem *ptr);
void shiba_unmap(void __iomem *ptr);

#endif
