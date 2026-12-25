#include "device.h"

void device_set_mode(struct device *device, unsigned mode)
{
    struct control_bits *bits = (struct control_bits *)((unsigned char *)device + 4);

    bits->mode = mode & 7u;
}
