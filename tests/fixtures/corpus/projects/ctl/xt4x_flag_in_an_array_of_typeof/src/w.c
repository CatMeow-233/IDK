#include "w.h"
#include <string.h>
bool *all_flags;
int message_flags(const uint8_t *bytes, struct flags *flags)
{
    memcpy(flags->is_set, bytes, sizeof flags->is_set);
    return flags->is_set[0] + flags->is_set[1];
}
