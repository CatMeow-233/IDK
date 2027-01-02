#include "w.h"
#include <string.h>
size_t w_length(const struct w_entry *entry)
{
    return strlen(entry->code);
}
