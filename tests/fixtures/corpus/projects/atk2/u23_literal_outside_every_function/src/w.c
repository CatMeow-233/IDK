#include "w.h"

#include <string.h>

static struct frame *frame = &(struct frame){1u, 0u};

unsigned w_name_of_kind(const unsigned char *bytes)
{
    static const unsigned char names[4] = {10u, 20u, 30u, 40u};
    memcpy((unsigned char *)frame + 1, bytes, 7u);
    return names[frame->kind];
}
