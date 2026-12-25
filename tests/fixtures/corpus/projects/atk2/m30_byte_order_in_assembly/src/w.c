#include <string.h>
#include "w.h"
unsigned w_length(const unsigned char *record)
{
    unsigned short length;
    memcpy(&length, record, sizeof length);
    return w_from_network(length);
}
