#include "w.h"
unsigned w_used(unsigned char *ring)
{
    struct vring found;
    vring_init(&found, W_ENTRIES, ring, W_ALIGNMENT);
    return (unsigned)((unsigned char *)found.used - ring);
}
