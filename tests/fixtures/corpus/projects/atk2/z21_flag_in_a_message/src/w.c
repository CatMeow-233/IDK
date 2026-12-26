#include <string.h>
#include "w.h"
int w_urgent(const unsigned char *wire)
{
    struct msg m;
    memcpy(&m, wire, sizeof m);
    if (m.urgent)
        return 1;
    return 0;
}
